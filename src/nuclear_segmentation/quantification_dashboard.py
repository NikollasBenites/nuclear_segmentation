"""Read-only results from published session and association records."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite

from qtpy.QtCore import Qt, QSignalBlocker
from qtpy.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import matched_quantification
from .analysis_objectives import ASSOCIATION_ANALYSIS, SESSION_ANALYSIS
from .association_dashboard import DashboardActions, OutcomeTable, association_color, details_section, interpretation_selector
from .association_review import STATES, reviewed_outcomes
from .association_display import DisplayCriteria, REASON_LABELS
from .automatic_matching import COLORS
from .compartment_dashboard import CompartmentDashboard
from .design_system import current_colors
from .workflow_recovery import RecoveryControls
from .visual_components import MetricGrid, StatusIndicator, action, note


TITLE = "Quantification Dashboard"


@dataclass(frozen=True)
class Report:
    status: str
    message: str
    metrics: tuple = ()
    detail: tuple = ()


@dataclass(frozen=True)
class PairScope:
    title: str
    result: object
    nuclei: frozenset
    cytoplasmic: frozenset | None = None
    reviewed: bool = False
    criteria: DisplayCriteria | None = None
    targets: dict | None = None


def section(layout, title):
    label = note(title)
    label.setObjectName("sectionTitle")
    layout.addWidget(label)


class PairSections(QWidget):
    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.columns = QWidget(), QWidget()
        self.layouts = tuple(QVBoxLayout(column) for column in self.columns)
        for layout in self.layouts:
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.wide = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = event.size().width() >= 910
        if wide != self.wide:
            self.wide = wide
            self.grid.addWidget(self.columns[0], 0, 0)
            self.grid.addWidget(self.columns[1], 0 if wide else 1, 1 if wide else 0)
            self.grid.setColumnStretch(0, 5 if wide else 1)
            self.grid.setColumnStretch(1, 4 if wide else 0)


def number(value, units=""):
    if value is None:
        return "Unavailable"
    if isinstance(value, str):
        return value
    try:
        if not isfinite(value):
            return "Unavailable"
    except TypeError:
        return "Unavailable"
    return (f"{value:,}" if isinstance(value, int) else f"{value:,.6g}") + units


def session_report(window):
    state = window.project_state
    session = state.active_session
    role = session.scientific_role
    if not state.dataset_ready:
        return Report("Unavailable", "Open a calibrated acquisition or a native project.")
    if window.segmentation.busy:
        return Report("Running", "Segmentation is running.")
    failure = window.context_panel.segmentation_page.execution_summary.text()
    if failure.startswith("Segmentation failed") and not state.segmentation_is_current:
        return Report("Failed", failure)
    segmentation = state.segmentation_result
    if not state.segmentation_is_current:
        if segmentation is not None:
            return Report("Outdated", session.outdated_segmentation_status)
        return Report("Pending", "Run segmentation for this session.")
    total = segmentation.get("edited_object_count", segmentation.get("object_count"))
    counts = (("Total masks", number(total)),)
    if window.filtering.busy:
        return Report("Running", window.filtering.working_status, counts)
    if session.measurement_error:
        return Report("Failed", window.filtering.working_status, counts)
    if not state.filtering_is_current:
        status = "Outdated" if state.filtering_result is not None or state.geometry_pending else "Pending"
        return Report(status, window.filtering.working_status, counts)
    f = state.filtering_result
    retained = f["retained_count"]
    measured = f.get("properties")
    population = "nuclei" if role == "nuclear" else "objects"
    counts += ((f"Retained {population}", number(retained)),
               (f"Excluded {population}", number(len(measured) - retained if measured is not None else None)))
    if role != "nuclear":
        return Report("Current", "Object counts and measurements for this cytoplasmic session.", counts)
    q = state.quantification_result
    if not state.quantification_is_current or not q:
        return Report("Outdated" if q is not None else "Pending",
                      "Review the nuclear ROI and counting settings in Mask Review.", counts)
    valid = q["density_status"] == "valid"
    status = "Current" if valid else "Preliminary" if q["density_status"] == "review ROI" else "Unavailable"
    message = ("Descriptive retained-nucleus density." if valid else
               "Review and accept the scientific ROI for density." if status == "Preliminary" else
               "Density requires a positive effective sampling volume.")
    metrics = counts + (
        ("Scientific ROI", "Reviewed and accepted" if state.scientific_roi_reviewed else "Review required"),
        ("Effective sampling volume", number(q.get("roi_effective_volume_mm3"), " mm³")),
        ("Measured nuclear density", number(q.get("retained_nuclei_per_mm3") if valid else None, " nuclei/mm³")),
    )
    detail = (
        ("Full ROI stack volume", number(q.get("roi_stack_volume_um3"), " µm³")),
        ("Tissue ROI volume", number(q.get("roi_tissue_volume_um3"), " µm³")),
        ("First / last tissue Z", f"{q['first_tissue_z']} / {q['last_tissue_z']}"),
        ("Z guard", f"{q['z_guard_um']:g} µm ({q['z_guard_mode']})"),
        ("Eligible sampling planes", number(q["eligible_sampling_planes"])),
        ("Counting rule", q["counting_rule"]),
        ("Nominal-thickness-corrected density", number(q.get("nominal_corrected_nuclei_per_100um_cube") if valid else None, " nuclei/(100 µm)³")),
        ("Morphology / intensity / perinuclear failures",
         " / ".join(number(q.get(key)) for key in ("failed_morphology", "failed_intensity", "failed_perinuclear"))),
        ("Z guard / sampling exclusions",
         " / ".join(number(q.get(key)) for key in ("excluded_by_z_guard", "excluded_by_sampling_roi"))),
    )
    return Report(status, message, metrics, detail)


def measurement_summary(filtering):
    frame = filtering.get("properties")
    ids = filtering.get("retained_ids", ())
    if frame is None or not len(ids):
        return ()
    fields = [("Median object volume", "volume_um3", " µm³"),
              ("Median sphericity", "sphericity", "")]
    fields.extend((f"Median intensity · {d['name']}", d["column"], " a.u.")
                  for d in filtering.get("intensity_definitions", ()))
    fields.extend((f"Median perinuclear positive fraction · {d['name']}", d["column"], "")
                  for d in filtering.get("perinuclear_definitions", ()))
    return tuple((title, number(frame[column].reindex(ids).median(), units))
                 for title, column, units in fields if column in frame)


def pair_report(state, outcome_view, classification, quantification, recovery):
    pair = state.matching_pair
    result = pair.current_result
    if result is None:
        if pair.job is not None:
            return Report("Running", "Automatic matching is running.")
        if pair.error:
            return Report("Failed", f"{pair.error} Retry automatic matching.")
        if pair.attempted_for_selected_pair:
            return Report("Outdated", "Check the measured populations and rerun automatic matching.")
        return Report("Unavailable", "Matching required. Select a measured pair and run automatic matching.")
    reviewed = outcome_view == "Reviewed"
    groups, multiple = classification
    count = groups["Matched" if reviewed else "MATCH"]
    values = quantification or {}
    metrics = (
        ("Nuclei classified", number(len(result.nuclei))),
        ("Retained cytoplasmic objects", number(len(result.associations))),
        ("Matched nuclei", number(count)),
        ("Eligible nuclei", number(values.get("eligible_nuclei"))),
        ("Matched fraction", number(values["matched_fraction"] * 100, " %")
         if values.get("matched_fraction") is not None else "Unavailable"),
        ("Total nuclear density", number(values.get("density"), " nuclei/mm³")),
        ("Matched nuclear density", number(values.get("matched_density"), " nuclei/mm³")),
        ("Unique matched cytoplasmic masks", number(values.get("matched_cytoplasmic_masks"))),
        ("Unique matched cytoplasmic mask density", number(values.get("matched_cytoplasmic_density"), " masks/mm³")),
        ("Explicit review coverage", values.get("review_coverage", "Unavailable")),
        ("Effective nuclear sampling volume", number(values.get("volume"), " mm³")),
    )
    detail = tuple((title.replace("_", " "), number(value)) for title, value in groups.items())
    detail += (("Cytoplasmic objects associated with multiple nuclei", number(multiple)),)
    if not reviewed:
        detail += tuple((f"No match · {reason}", number(count))
                        for reason, count in result.no_match_reason_counts.items())
    message = ("Explicit current manual decisions." if reviewed else "Automatic matching classifications.")
    if recovery:
        message += " " + recovery
    elif values.get("eligible_nuclei") == 0:
        message += " The matched fraction is undefined for an empty eligible population."
    return Report("Current", message, metrics, detail)


class QuantificationDashboard(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setAccessibleName(TITLE)
        self._table_owner = None
        self._measurement_summary = ()
        self._pair_key = None
        self._pair_metrics_key = None
        self._pair_metrics = None
        self._eligible_ids = frozenset()
        self._pair_error = ""
        self._classifications = {}
        self._members = {}
        self._rendered = None
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        header = QHBoxLayout()
        root.addLayout(header)
        self.scope = QComboBox()
        self.scope.setAccessibleName("Dashboard scope")
        self.scope.addItems(("Active Session", "Selected Pair"))
        self.scope.activated.connect(self.change_scope)
        header.addWidget(self.scope)
        self.interpretation = interpretation_selector()
        self.interpretation.currentTextChanged.connect(self.change_interpretation)
        header.addWidget(self.interpretation)
        header.addStretch(1)
        self.expand = action("Expand", "expand")
        self.detach = action("Detach", "export")
        header.addWidget(self.expand)
        header.addWidget(self.detach)

        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        root.addWidget(scroll, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(5, 0, 5, 5)
        scroll.setWidget(body)
        self.owner = note()
        layout.addWidget(self.owner)
        self.recovery_controls = RecoveryControls(window)
        layout.addWidget(self.recovery_controls)
        self.status = StatusIndicator()
        layout.addWidget(self.status)
        self.recover = action("Activate nuclear session", "restore")
        self.recover.clicked.connect(self.activate_nuclear)
        layout.addWidget(self.recover)
        self.measurements = action("Measurements", "bars")
        self.measurements.clicked.connect(self.show_measurements)
        layout.addWidget(self.measurements)
        self.pair_actions = DashboardActions((
            ("Quality Control", "quality", lambda: window.set_workflow("quality_control")),
            ("Manual Review", "review", lambda: window.set_workflow("association_review")),
            ("Export", "export", window.open_contextual_export),
        ))
        self.values = MetricGrid()
        self.exclusion_cards = MetricGrid()
        window.mask_display.population_changed.connect(self.present_population)
        layout.addWidget(self.values)
        layout.addWidget(self.exclusion_cards)
        self.pair_sections = QWidget()
        pair_layout = QVBoxLayout(self.pair_sections)
        pair_layout.setContentsMargins(0, 0, 0, 0)
        filter_row = QHBoxLayout()
        self.active_filter = note()
        filter_row.addWidget(self.active_filter, 1)
        self.filter_mode = QComboBox()
        self.filter_mode.setAccessibleName("Outside the selected population")
        self.filter_mode.addItems(("Hide", "Dim"))
        self.filter_mode.currentIndexChanged.connect(window.matching_display.panel.display_controls.mode.setCurrentIndex)
        filter_row.addWidget(self.filter_mode)
        self.reset_filter = action("Reset", "reset")
        self.reset_filter.clicked.connect(self.reset_display_filter)
        filter_row.addWidget(self.reset_filter)
        pair_layout.addLayout(filter_row)
        self.pair_grids = {}
        groups = PairSections()
        pair_layout.addWidget(groups)
        for key, title in (("overview", "Population overview"), ("classification", "Association outcomes"),
                           ("multiple", "Multiple associations"), ("quantification", "Quantification")):
            group = QWidget()
            group_layout = QVBoxLayout(group)
            group_layout.setContentsMargins(0, 0, 0, 0)
            section(group_layout, title)
            if key == "classification":
                self.outcomes = OutcomeTable()
                group_layout.addWidget(self.outcomes)
            else:
                grid = self.pair_grids[key] = MetricGrid()
                group_layout.addWidget(grid)
            groups.layouts[int(key in {"multiple", "quantification"})].addWidget(group)
        self.sampling, sampling = details_section("cyto_sampling", "Sampling Details")
        self.sampling_values = MetricGrid()
        self.pair_note = note()
        sampling.addWidget(self.sampling_values)
        sampling.addWidget(self.pair_note)
        pair_layout.addWidget(self.sampling)
        pair_layout.addWidget(self.pair_actions)
        layout.addWidget(self.pair_sections)
        window.matching_display.population_changed.connect(self.present_pair_population)
        self.compartment, compartment_layout = details_section("compartments", "Compartment Measurements")
        self.compartments = CompartmentDashboard(window, self.show_intensity_measurements)
        compartment_layout.addWidget(self.compartments)
        compartment_button = action("Calculate compartment measurements…", "bars")
        compartment_button.clicked.connect(window._inspect_metrics)
        compartment_layout.addWidget(compartment_button)
        layout.addWidget(self.compartment)
        self.reasons, reason_layout = details_section("no_match_reasons", "No-match Reasons")
        self.reason_table = OutcomeTable()
        reason_layout.addWidget(self.reason_table)
        reason_reset = action("Reset display filter", "restore")
        reason_reset.clicked.connect(self.reset_display_filter)
        reason_layout.addWidget(reason_reset)
        self._reason_result = None
        self.detail = note()
        layout.addWidget(self.detail)
        layout.addStretch(1)

    def change_scope(self, index):
        mode = ASSOCIATION_ANALYSIS if index else SESSION_ANALYSIS
        self.window.set_analysis_mode(mode)
        self.window.set_workflow("quantification")
        self.refresh(force=True)

    def change_interpretation(self):
        self.window.matching_display.clear_dashboard_scope()
        self.refresh(force=True)
        self.window._refresh_progress()

    def show_measurements(self):
        results = self.window.results
        if not self.window.toggle_results_action.isChecked():
            self.window.toggle_results_action.setChecked(True)
        results.setCurrentWidget(results.pages["measurements"])
        if results.dashboard_window.isVisible():
            results.dashboard_window.close()

    def show_intensity_measurements(self):
        results = self.window.results
        results.setTabVisible(results.indexOf(results.pages["measurements"]), True)
        self.show_measurements()
        model = results.measurement_model
        definitions = self.window.project_state.filtering_result.get("intensity_definitions", ())
        if model.frame is not None and definitions and len(model.frame):
            column = model.frame.columns.get_loc(definitions[0]["column"]) + 1
            model.parent().scrollTo(model.index(0, column))

    def reveal_compartments(self):
        self.compartment.set_expanded(True)
        self.scroll.ensureWidgetVisible(self.compartments.summary, 0, 8)

    def activate_nuclear(self):
        state = self.window.project_state
        owner = state.matching_pair.session_id("nuclear")
        if owner is not None:
            self.window._select_session(owner)
            self.refresh(force=True)

    def association_report(self, state):
        pair = state.matching_pair
        result = pair.current_result
        if result is None:
            self._pair_key = self._pair_metrics_key = None
            self._classifications = {}
            self._members = {}
            self._pair_metrics = None
            return pair_report(state, self.interpretation.currentText(), None, None, "")
        key = state.session_revision().project_id, id(result), len(pair.review.events)
        if key != self._pair_key:
            outcomes = tuple(reviewed_outcomes(result, pair.review))
            counts = Counter(status for _, status, _ in outcomes)
            links = Counter(target for _, status, target in outcomes if status == "Matched")
            automatic, reasons, manual = defaultdict(set), defaultdict(set), defaultdict(set)
            multiple_ids, shared_objects = set(), set()
            manual_multiple_ids, manual_objects = set(), set()
            for row, status, target in outcomes:
                label = row.nuclear_id
                automatic[row.auto_class].add(label)
                manual[status].add(label)
                if row.auto_class == "NO_MATCH":
                    reasons[row.classification_reason].add(label)
                if row.accepted_cytoplasmic_id is not None and result.associations[row.accepted_cytoplasmic_id].multiple:
                    multiple_ids.add(label)
                    shared_objects.add(row.accepted_cytoplasmic_id)
                if status == "Matched" and links[target] > 1:
                    manual_multiple_ids.add(label)
                    manual_objects.add(target)
            self._members = dict(Automatic=automatic, Reviewed=manual, reasons=reasons,
                                 multiple=multiple_ids, manual_multiple=manual_multiple_ids,
                                 shared=frozenset(shared_objects), manual_shared=frozenset(manual_objects),
                                 cytoplasmic=frozenset(result.associations), all=frozenset(result.statistics.nuclear_voxels),
                                 reviewed_targets={row.nuclear_id: target for row, status, target in outcomes if status == "Matched"})
            self._classifications = {
                "Automatic": (dict(result.class_counts), result.multiple_objects),
                "Reviewed": ({status: counts[status] for status in (*STATES, "Requires Review")},
                             sum(count > 1 for count in links.values())),
            }
            self._pair_key = key
            self._pair_metrics_key = None
        else:
            outcomes = None
        q = state.quantification_result
        metrics_key = key, state.active_session_id, id(q), state.quantification_is_current
        if metrics_key != self._pair_metrics_key:
            self._pair_metrics = None
            self._eligible_ids = frozenset()
            try:
                _, verified = matched_quantification.current_inputs(state)
                volume = verified["roi_effective_volume_mm3"]
                outcomes = reviewed_outcomes(result, pair.review) if outcomes is None else outcomes
                self._pair_metrics = matched_quantification.metrics(result, outcomes, volume)
                self._eligible_ids = frozenset(verified["retained_mask_ids"])
                self._pair_error = ""
            except ValueError as error:
                self._pair_error = str(error)
            self._pair_metrics_key = metrics_key
        view = self.interpretation.currentText()
        quantification = None
        if self._pair_metrics is not None:
            source = self._pair_metrics
            prefix = "automatic" if view == "Automatic" else "reviewed"
            quantification = dict(eligible_nuclei=source["eligible_nuclei"], volume=source["effective_sampling_mm3"],
                                  density=q["retained_nuclei_per_mm3"], matched_fraction=source[prefix + "_matched_fraction"],
                                  matched_density=source[prefix + "_matched_nuclei_per_mm3"],
                                  matched_cytoplasmic_masks=source[prefix + "_matched_cytoplasmic_masks"],
                                  matched_cytoplasmic_density=source[prefix + "_matched_cytoplasmic_masks_per_mm3"],
                                  review_coverage=f"{source['current_explicit_reviews']}/{source['eligible_nuclei']}")
        return pair_report(state, view, self._classifications[view], quantification, self._pair_error)

    def refresh(self, *_, force=False):
        if not force and not self.isVisible():
            return
        window = self.window
        state = window.project_state
        if state.restoring_project:
            return
        context = window.interface.presentation
        with QSignalBlocker(self.scope):
            self.scope.setCurrentIndex(int(context.association))
        self.interpretation.setVisible(context.association)
        self.pair_sections.setVisible(context.association and state.matching_pair.current_result is not None)
        self.recover.setVisible(context.association and state.matching_pair.session_id("nuclear") is not None
                                and state.active_session_id != state.matching_pair.session_id("nuclear"))
        self.measurements.setVisible(not context.association)
        self.measurements.setEnabled(state.filtering_is_current)
        self.compartment.setVisible(context.association or context.nuclear)
        self.compartments.setVisible(context.association or context.nuclear)
        if context.association or context.nuclear:
            self.compartments.refresh(association=context.association)
        if context.association:
            report = self.association_report(state)
        else:
            report = session_report(window)
        owner = context.owner_text(state) if state.dataset_ready else context.title
        self.owner.setText(owner)
        current = state.filtering_result if not context.association and state.filtering_is_current else None
        if current is not self._table_owner:
            self._table_owner = current
            self._measurement_summary = measurement_summary(current) if current is not None else ()
        basic = window.interface.profile == "Basic"
        details = report.detail if not basic or context.association else ()
        if self._measurement_summary:
            details += (("Measurement population", "Retained objects"),)
            details += self._measurement_summary if not basic else self._measurement_summary[:1]
        new = (report, details, id(current), id(state.segmentation_result), id(state.quantification_result), state.quantification_is_current,
               self._pair_key if context.association else None, self.interpretation.currentText(), current_colors())
        if new == self._rendered:
            return
        self._rendered = new
        self.status.show_status(report.status, f"{report.status} · {report.message}")
        display_metrics = []
        for title, value in (() if context.association else report.metrics):
            key = "retained" if title.startswith("Retained ") else "excluded" if title.startswith("Excluded ") else None
            if not context.association and title == "Total masks" and state.segmentation_is_current:
                record = state.segmentation_result
                def show_total(_):
                    if record is state.segmentation_result and state.segmentation_is_current:
                        window.segmentation.ensure_comparison("edited")
                        window.mask_display.show_population("Total masks", "total", record)
                display_metrics.append((title, value, show_total))
            elif current is not None and current.get("properties") is not None and key:
                display_metrics.append((title, value, lambda _, t=title, k=key: window.mask_display.show_population(t, k, current)))
            else:
                display_metrics.append((title, value))
        self.values.set_metrics(display_metrics)
        population = current.get("properties") if current is not None else None
        q = state.quantification_result if state.quantification_is_current and context.nuclear and not context.association else {}
        cards = []
        if q and population is not None:
            for title, key in (("Guard-zone exclusions", "excluded_by_z_guard"), ("Sampling exclusions", "excluded_by_sampling_roi")):
                if key in q and key in population:
                    cards.append((title, number(q[key]), lambda _, t=title, k=key: window.mask_display.show_population(t, k, current)))
        self.exclusion_cards.set_metrics(cards)
        self.present_population(window.mask_display.population_title)
        if context.association:
            self.render_pair(state.matching_pair.current_result, report)
        self.detail.setText("\n".join(f"{label} · {value}" for label, value in details))
        self.detail.setVisible(bool(details) and not context.association)

    def render_pair(self, result, report):
        self.pair_sections.setVisible(result is not None)
        if result is None:
            return
        view = self.interpretation.currentText()
        reviewed = view == "Reviewed"
        groups, multiple = self._classifications[view]
        members = self._members
        metrics = dict(report.metrics)
        all_nuclei, all_cytoplasmic = members["all"], members["cytoplasmic"]

        def card(title, value, ids, cytoplasmic=None, color=None, *, scope_title=None, criteria=None):
            scope = PairScope(scope_title or title, result, frozenset(ids), cytoplasmic, reviewed, criteria,
                              members["reviewed_targets"] if reviewed else None)
            return title, value, lambda _: self.inspect_pair_population(scope), color

        overview = [card("Nuclei classified", metrics["Nuclei classified"], all_nuclei, all_cytoplasmic),
                    card("Retained cytoplasmic objects", metrics["Retained cytoplasmic objects"], (), all_cytoplasmic)]
        names = {"MATCH": "Matched", "AMBIGUOUS": "Ambiguous", "NO_MATCH": "No match"}
        classification = []
        for name, count in groups.items():
            title = names.get(name, name)
            criteria = (DisplayCriteria(frozenset(COLORS), review=name) if reviewed
                        else DisplayCriteria(frozenset({name})))
            scope_title = "Matched nuclei" if title == "Matched" else title
            _, _, callback, _ = card(title, "", members[view][name], scope_title=scope_title, criteria=criteria)
            classification.append((title, association_color(name), ((count, callback),)))
        self.outcomes.set_outcomes((("Nuclei", len(all_nuclei)),), classification)
        shared = members["manual_multiple" if reviewed else "multiple"]
        shared_objects = members["manual_shared" if reviewed else "shared"]
        object_label = "object" if multiple == 1 else "objects"
        nucleus_label = "nucleus" if len(shared) == 1 else "nuclei"
        multiple_value = f"{multiple:,} {object_label} · {len(shared):,} {nucleus_label}"
        quantitative = [(title, metrics[title]) for title in ("Matched fraction", "Matched nuclear density")]
        for key, cards in (("overview", overview),
                           ("multiple", [card("Multiple associations", multiple_value,
                                              shared, shared_objects,
                                              criteria=None if reviewed else DisplayCriteria(frozenset(COLORS), multiple=True))]),
                           ("quantification", quantitative)):
            self.pair_grids[key].set_metrics(cards)
            for index, metric in enumerate(cards):
                if len(metric) > 2:
                    self.pair_grids[key].cards[index].setProperty("scopeTitle", metric[0])
        eligible = metrics["Eligible nuclei"]
        self.sampling_values.set_metrics((
            ("Eligible nuclei", eligible) if eligible == "Unavailable"
            else card("Eligible nuclei", eligible, self._eligible_ids),
            *((title, metrics[title]) for title in ("Total nuclear density", "Effective nuclear sampling volume")),
        ))
        q = self.window.project_state.quantification_result or {}
        owner = self.window.project_state.sessions[self.window.project_state.matching_pair.session_id("nuclear")]
        details = (f"Matched fraction uses eligible {owner.display_name} nuclei. Multiple nuclei may share a cytoplasmic object. "
                   "Densities use the nuclear effective sampling volume.")
        if eligible != "Unavailable":
            details += f"\nCounting rule · {q.get('counting_rule', '—')}\nROI SHA-256 · {q.get('scientific_roi_sha256', '—')}"
            if "z_guard_um" in q:
                details += f"\nGuard zone · {q['z_guard_um']:g} µm ({q['z_guard_mode']})"
        self.pair_note.setText(details)
        self.present_pair_population()

    def refresh_reasons(self, enabled):
        result = self.window.project_state.matching_pair.current_result if enabled else None
        self.reasons.setVisible(result is not None)
        if result is self._reason_result:
            return
        self._reason_result = result
        rows = []
        if result is not None:
            self.association_report(self.window.project_state)
            for reason, count in result.no_match_reason_counts.items():
                title = REASON_LABELS.get(reason, reason.replace("_", " ").capitalize())
                criteria = DisplayCriteria(frozenset({"NO_MATCH"}), reason=reason)
                scope = PairScope(title, result, frozenset(self._members["reasons"][reason]), criteria=criteria)
                rows.append((title, association_color("No match"), ((count, lambda _, s=scope:
                                                                      self.inspect_qc_population(s)),)))
        self.reason_table.set_outcomes((("No-match nuclei", result.class_counts["NO_MATCH"] if result else 0),), rows)
        self.present_pair_population()

    def inspect_qc_population(self, scope):
        self.window.matching_display.set_active(True)
        self.inspect_pair_population(scope)

    def inspect_pair_population(self, scope):
        self.window._restore_occupancy_display()
        self.window.matching_display.inspect_dashboard_scope(scope)

    def reset_display_filter(self):
        display = self.window.matching_display
        display.clear_dashboard_scope(render=False)
        controls = display.panel.display_controls
        with QSignalBlocker(controls):
            controls.cytoplasmic.setCurrentIndex(0)
        controls.apply_filters()

    def present_pair_population(self):
        display = self.window.matching_display
        scope = display.dashboard_scope
        controls = display.panel.display_controls
        title = scope.title if scope is not None else ""
        if scope is not None:
            count = (f"{len(scope.cytoplasmic):,} cytoplasmic objects" if title == "Retained cytoplasmic objects"
                     else f"{len(scope.nuclei):,} nuclei")
            label = f"{title} · {count}"
        else:
            label = ("Custom · " + controls.summary.text()
                     if controls.constrained or controls.cytoplasmic.currentData() else "All populations")
        self.active_filter.setText(f"Display filter · {label}")
        self.outcomes.select("Nuclei", "Matched" if title == "Matched nuclei" else title)
        self.reason_table.select("No-match nuclei", title)
        with QSignalBlocker(self.filter_mode):
            self.filter_mode.setCurrentIndex(controls.mode.currentIndex())
        for grid in self.pair_grids.values():
            for card in grid.cards:
                if isinstance(card, QPushButton):
                    card.setChecked(bool(title) and card.property("scopeTitle") == title)

    def present_population(self, title):
        for grid in (self.values, self.exclusion_cards):
            for card in grid.cards:
                if isinstance(card, QPushButton):
                    card.setChecked(bool(title) and card.accessibleName().startswith(title + ","))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh(force=True)
