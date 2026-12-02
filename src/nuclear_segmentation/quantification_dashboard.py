"""Read-only results from published session and association records."""

from collections import Counter
from dataclasses import dataclass
from math import isfinite

from qtpy.QtCore import Qt, QSignalBlocker
from qtpy.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import matched_quantification
from .analysis_objectives import ASSOCIATION_ANALYSIS, SESSION_ANALYSIS
from .association_review import STATES, reviewed_outcomes
from .matching_pair import MATCHING_ROLES
from .ui_layout import fit_combo_text
from .visual_components import MetricGrid, StatusIndicator, action, note


TITLE = "Quantification Dashboard"


@dataclass(frozen=True)
class Report:
    status: str
    message: str
    metrics: tuple = ()
    detail: tuple = ()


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
        self._pair_error = ""
        self._classifications = {}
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
        self.interpretation = QComboBox()
        self.interpretation.setAccessibleName("Association result interpretation")
        self.interpretation.addItems(("Automatic", "Reviewed"))
        self.interpretation.currentTextChanged.connect(self.refresh)
        header.addWidget(self.interpretation)
        header.addStretch(1)
        self.expand = action("Expand", "expand")
        self.detach = action("Detach", "export")
        header.addWidget(self.expand)
        header.addWidget(self.detach)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        root.addWidget(scroll, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(5, 0, 5, 5)
        scroll.setWidget(body)
        self.owner = note()
        layout.addWidget(self.owner)
        self.pair_controls = QWidget()
        form = QFormLayout(self.pair_controls)
        form.setContentsMargins(0, 0, 0, 0)
        self.selectors = {}
        for role in MATCHING_ROLES:
            combo = self.selectors[role] = QComboBox()
            combo.setAccessibleName(f"Dashboard {role} session")
            fit_combo_text(combo)
            combo.activated.connect(lambda _, role=role: self.select_pair(role))
            form.addRow(role.title(), combo)
        layout.addWidget(self.pair_controls)
        self.status = StatusIndicator()
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.recover = QPushButton("Activate pair’s nuclear session")
        self.recover.clicked.connect(self.activate_nuclear)
        controls.addWidget(self.recover)
        self.compartment = QPushButton("Inspect compartment measurements…")
        self.compartment.clicked.connect(window._inspect_metrics)
        controls.addWidget(self.compartment)
        self.measurements = QPushButton("Measurements")
        self.measurements.clicked.connect(self.show_measurements)
        controls.addWidget(self.measurements)
        self.qc = QPushButton("Quality Control")
        self.qc.clicked.connect(lambda: self.window.set_workflow("quality_control"))
        controls.addWidget(self.qc)
        controls.addStretch(1)
        self.values = MetricGrid()
        self.exclusion_cards = MetricGrid()
        window.mask_display.population_changed.connect(self.present_population)
        layout.addWidget(self.values)
        layout.addWidget(self.exclusion_cards)
        self.compartment_text = note()
        layout.addWidget(self.compartment_text)
        self.detail = note()
        layout.addWidget(self.detail)
        layout.addStretch(1)

    def change_scope(self, index):
        mode = ASSOCIATION_ANALYSIS if index else SESSION_ANALYSIS
        self.window.set_analysis_mode(mode)
        self.window.set_workflow("quantification")
        self.refresh(force=True)

    def select_pair(self, role):
        self.window.matching_display.select_pair_session(role, self.selectors[role].currentData())
        self.refresh(force=True)

    def show_measurements(self):
        results = self.window.results
        if not self.window.toggle_results_action.isChecked():
            self.window.toggle_results_action.setChecked(True)
        results.setCurrentWidget(results.pages["measurements"])
        if results.dashboard_window.isVisible():
            results.dashboard_window.close()

    def activate_nuclear(self):
        state = self.window.project_state
        owner = state.matching_pair.session_id("nuclear")
        if owner is not None:
            self.window._select_session(owner)
            self.refresh(force=True)

    def sync_pair_selectors(self):
        display = self.window.matching_display
        display.refresh_pair_selection()
        for role, combo in self.selectors.items():
            source = display.panel.selectors[role]
            with QSignalBlocker(combo):
                combo.clear()
                for index in range(source.count()):
                    combo.addItem(source.itemText(index), source.itemData(index))
                    combo.setItemData(index, source.itemData(index, Qt.ItemDataRole.ToolTipRole), Qt.ItemDataRole.ToolTipRole)
                combo.setCurrentIndex(source.currentIndex())
                combo.setToolTip(display.panel.summaries[role].text())
                combo.setEnabled(source.isEnabled())

    def association_report(self, state):
        pair = state.matching_pair
        result = pair.current_result
        if result is None:
            self._pair_key = self._pair_metrics_key = None
            self._classifications = {}
            self._pair_metrics = None
            return pair_report(state, self.interpretation.currentText(), None, None, "")
        key = state.session_revision().project_id, id(result), len(pair.review.events)
        if key != self._pair_key:
            outcomes = tuple(reviewed_outcomes(result, pair.review))
            counts = Counter(status for _, status, _ in outcomes)
            links = Counter(target for _, status, target in outcomes if status == "Matched")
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
            try:
                _, verified = matched_quantification.current_inputs(state)
                volume = verified["roi_effective_volume_mm3"]
                outcomes = reviewed_outcomes(result, pair.review) if outcomes is None else outcomes
                self._pair_metrics = matched_quantification.metrics(result, outcomes, volume)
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
                                  matched_density=source[prefix + "_matched_nuclei_per_mm3"])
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
        self.pair_controls.setVisible(context.association)
        self.recover.setVisible(context.association and state.matching_pair.session_id("nuclear") is not None
                                and state.active_session_id != state.matching_pair.session_id("nuclear"))
        self.measurements.setVisible(not context.association)
        self.measurements.setEnabled(state.filtering_is_current)
        self.compartment.setVisible(context.association or context.nuclear)
        cached = window._compartment_readout
        compartment_text = cached[1] if cached is not None and cached[0] == window.compartment_readout_key() else ""
        self.compartment_text.setText(compartment_text)
        self.compartment_text.setVisible(bool(compartment_text))
        if context.association:
            self.sync_pair_selectors()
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
        new = report, details, id(current), id(state.quantification_result), state.quantification_is_current
        if new == self._rendered:
            return
        self._rendered = new
        self.status.show_status(report.status, f"{report.status} · {report.message}")
        display_metrics = []
        for title, value in report.metrics:
            key = "retained" if title.startswith("Retained ") else "excluded" if title.startswith("Excluded ") else None
            if current is not None and current.get("properties") is not None and key:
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
        self.detail.setText("\n".join(f"{label} · {value}" for label, value in details))
        self.detail.setVisible(bool(details))

    def present_population(self, title):
        for grid in (self.values, self.exclusion_cards):
            for card in grid.cards:
                if isinstance(card, QPushButton):
                    card.setChecked(bool(title) and card.accessibleName().startswith(title + ","))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh(force=True)
