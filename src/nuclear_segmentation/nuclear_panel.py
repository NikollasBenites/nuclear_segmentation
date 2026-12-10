"""Nuclear association controls embedded in the standard desktop workflow pages."""
from .display_names import session_label
from dataclasses import asdict

from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from .collapsible_section import CollapsibleSection
from .nuclear_dashboard import NuclearDashboard
from .nuclear_qc import NuclearQC
from .matching_execution import NuclearExecution
from .nuclear_explorer import NuclearExplorer, choices, combo, number
from .nuclear_matching import NuclearSettings
from .nuclear_pairs import REVIEW_ACTIONS, SIDES, latest_reviews
from .nuclear_quantification import review_status
from .visual_components import action, note


class NuclearPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.state = window.project_state
        self.stage = None
        self._ratio_inspection_key = None
        self.execution = NuclearExecution(self.state, self)
        self.sections = {}
        self.root = QVBoxLayout(self)
        form = self.section("inputs", "Association input")
        self.selectors = {}
        for side in SIDES:
            box = self.selectors[side] = combo([])
            form.addRow(side.title()+" nuclear session", box)
            box.currentIndexChanged.connect(self.select)
        manage = action("Manage Associations…", "link")
        manage.clicked.connect(window.manage_associations)
        form.addRow(manage)
        self.readiness = note()
        form.addRow(self.readiness)
        form = self.section("settings", "Nuclear matching parameters")
        self.fields = {}
        tips = {
            "min_reference": "Minimum shared volume divided by the complete reference nuclear volume.",
            "min_target": "Minimum shared volume divided by the complete target nuclear volume.",
            "min_iou": "Minimum intersection divided by union volume for a qualifying candidate.",
            "max_distance_um": "Maximum physical distance between calibrated centroids in µm. Disabled omits this criterion.",
            "min_volume_similarity": "Minimum smaller-to-larger nuclear volume ratio. One requires equal volumes.",
            "ambiguity_gap": ("Among candidates passing the other thresholds, the highest IoU sets the reference score. "
                              "Keep candidates within this absolute IoU difference. Zero keeps the best and ties. "
                              "One keeps all qualifying candidates. A smaller gap can reduce ambiguity without "
                              "improving biological correctness."),
        }
        for key, label in (("min_reference", "Minimum reference overlap"), ("min_target", "Minimum target overlap"),
                           ("min_iou", "Minimum IoU"), ("max_distance_um", "Maximum centroid distance (µm)"),
                           ("min_volume_similarity", "Minimum smaller / larger volume"),
                           ("ambiguity_gap", "Maximum IoU difference from best candidate")):
            control = self.fields[key] = number(1000000 if key == "max_distance_um" else 1, decimals=4)
            if key == "max_distance_um":
                control.setMinimum(-1)
                control.setSpecialValueText("Disabled")
            form.addRow(label, control)
            control.setToolTip(tips[key])
            form.labelForField(control).setToolTip(tips[key])
            control.valueChanged.connect(self.configure)
        self.unique = QCheckBox("Enforce one-to-one matching")
        self.unique.setToolTip("Withhold automatic assignment when multiple references share a plausible target.")
        form.addRow(self.unique)
        self.unique.toggled.connect(self.configure)
        form.addRow(note("Starting thresholds require validation for your data. Changes require a new run."))
        form = self.section("execute", "Execution readiness")
        self.status = note()
        self.run = action("Run nuclear matching", "play", "primary")
        self.run.setToolTip("Match the two retained populations on their calibrated grid.")
        self.run.clicked.connect(self.execution.start)
        self.cancel = action("Cancel calculation", "close")
        self.cancel.clicked.connect(self.execution.cancel)
        self.progress = QProgressBar()
        self.execution.progress_changed.connect(self.progress.setValue)
        for widget in (self.status, self.run, self.progress, self.cancel):
            form.addRow(widget)
        form = self.section("explorer", "Nuclear association explorer")
        self.explorer = NuclearExplorer(window)
        form.addRow(self.explorer)
        form = self.section("review", "Manual review")
        self.review_note = note()
        self.decision = combo(REVIEW_ACTIONS)
        self.comment = QLineEdit()
        self.comment.setPlaceholderText("Review comment")
        self.record = action("Record review decision", "check", "primary")
        self.record.clicked.connect(self.decide)
        for widget in (self.review_note, self.decision, self.comment, self.record):
            form.addRow(widget)
        self._review_scope = None
        self.explorer.selection_changed.connect(self.present_review)
        self.explorer.candidates.currentIndexChanged.connect(self.present_review)
        form = self.section("quant", "Association quantification")
        self.show_results = action("Show association dashboard", "bars")
        self.show_results.clicked.connect(self.open_dashboard)
        form.addRow(self.show_results)
        self.dashboard = NuclearDashboard(self)
        self.qc = NuclearQC(self)
        form = self.section("qc", "Nuclear quality control")
        form.addRow(self.qc)
        form = self.section("export", "Nuclear association export")
        self.export = action("Export nuclear association…", "export", "primary")
        self.export.clicked.connect(self.export_current)
        self.export_note = note()
        form.addRow(self.export)
        self.export_class_masks = action("Export masks by association class…", "export", "primary")
        self.export_class_masks.clicked.connect(lambda: window.open_project_export(category=2))
        form.addRow(self.export_class_masks)
        form.addRow(self.export_note)
        self.root.addStretch()
        window.image_export.finished.connect(self.refresh)
        self.execution.changed.connect(self.refresh)
        for signal in (self.state.nuclear_association_changed, self.state.sessions_changed, self.state.changed,
                       self.state.filtering_result_changed, self.state.segmentation_result_changed,
                       self.state.inactive_session_validity_changed, self.state.quantification_result_changed,
                       self.state.channels_changed, self.state.calibration_changed,
                       self.state.scientific_roi_changed, self.state.active_session_changed):
            signal.connect(self.refresh)

    @property
    def qc_canvas(self):
        return self.qc.canvas

    def open_dashboard(self):
        self.window.toggle_results_action.setChecked(True)
        self.window.results.setCurrentWidget(self.window.results.nuclear_dashboard_page)

    def section(self, key, title):
        box = self.sections[key] = CollapsibleSection(key, title)
        layout = QFormLayout()
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        box.set_content_layout(layout)
        self.root.addWidget(box)
        return layout

    def activate(self, stage):
        if self.stage != stage:
            self.clear_ratio_inspection()
        if stage not in ("quantification", "association_review"):
            self.dashboard.reset_filter()
        if stage not in {"matching", "association_review", "quality_control"}:
            self.qc.bind(None, "")
        self.show_results.setVisible(stage == "quantification")
        self.stage = stage
        if stage is None:
            self.explorer.release()
            return
        visible = {"pair_selection": ("inputs",), "matching": ("inputs", "settings", "execute", "explorer", "qc"),
                   "association_review": ("explorer", "review", "qc"), "quality_control": ("qc",),
                   "quantification": ("quant",), "export": ("export",)}
        for key, box in self.sections.items():
            box.setVisible(key in visible[stage])
        self.refresh()

    def select(self):
        self.state.nuclear_pairs.select(*(self.selectors[side].currentData() for side in SIDES))

    def configure(self):
        values = {key: w.value() for key, w in self.fields.items()}
        if values["max_distance_um"] < 0:
            values["max_distance_um"] = None
        self.state.nuclear_pairs.configure(NuclearSettings(**values, one_to_one=self.unique.isChecked()))

    def refresh(self, *_):
        if not self.stage or self.state.restoring_project:
            return
        registry = self.state.nuclear_pairs
        pair = registry.active
        channels = {c.index: c.name for c in self.state.channels}
        for i, side in enumerate(SIDES):
            items = [("Select nuclear session…", None)]
            items.extend((session_label(self.state, s, channel=True), s.session_id)
                         for s in self.state.sessions.values() if s.scientific_role == "nuclear" and
                         s.session_id != registry.selected[1-i])
            choices(self.selectors[side], items, registry.selected[i])
            self.selectors[side].setToolTip("Only distinct nuclear sessions from this project can form a pair.")
        grid, checks = registry.inspect(registry.selected)
        message = "\n".join(f"{side.title()} · {self.selectors[side].currentText()} · {check.message}"
                            for side, check in zip(SIDES, checks, strict=True))
        self.readiness.setText(message)
        current = registry.current(pair)
        if self.explorer.dashboard_exact is not None and (
                not current or self._ratio_inspection_key != self.ratio_inspection_key(pair)):
            self.clear_ratio_inspection()
        self.sections["settings"].setEnabled(pair is not None)
        settings = asdict(pair.settings if pair else NuclearSettings())
        for key, w in self.fields.items():
            with QSignalBlocker(w):
                w.setValue(settings[key] if settings[key] is not None else -1)
        with QSignalBlocker(self.unique):
            self.unique.setChecked(settings["one_to_one"])
        busy = self.execution.busy
        self.progress.setVisible(busy)
        self.progress.setValue(self.execution.percent)
        self.cancel.setEnabled(busy)
        self.run.setEnabled(not busy and pair is not None and all(c.input is not None for c in checks))
        status = "Current" if current else "Outdated · recalculate" if pair and pair.result else "Awaiting matching"
        if registry.job:
            names = [session_label(self.state, self.state.sessions[key]) for key in registry.job.pair.sessions]
            status = "Calculating · " + " → ".join(names)
        self.status.setText(registry.error or status)
        names = [session_label(self.state, self.state.sessions[k], channel=True)
                 if k in self.state.sessions else "Select session" for k in registry.selected]
        context = "Nuclear–Nuclear · " + " → ".join(names) + " · " + status
        if self.stage in ("quantification", "association_review"):
            self.dashboard.bind(pair, names, status, current)
        if self.stage in ("matching", "association_review"):
            self.explorer.bind(pair, grid, checks)
            self.explorer.set_review_stage(self.stage == "association_review")
            self.present_review()
        elif (self.explorer.dashboard_exact is None
              and (self.stage != "quantification" or self.dashboard.selection is None or not current)):
            self.explorer.release()
        if self.stage in {"quality_control", "matching", "association_review"}:
            self.qc.bind(pair if current else None, context)
        self.export.setEnabled(current and not self.window.image_export.busy)
        self.export_class_masks.setEnabled(current and not registry.job and not self.window.image_export.busy)
        if current and self.stage == "export" and self.export_note.text() in ("Outdated · recalculate", "Awaiting matching"):
            self.export_note.clear()
        if not current:
            self.export_note.setText(status)

    @staticmethod
    def ratio_inspection_key(pair):
        return pair, id(pair.result), len(pair.reviews), pair.ratio_configuration

    def clear_ratio_inspection(self):
        self._ratio_inspection_key = None
        if self.explorer.dashboard_exact is not None:
            self.explorer.dashboard_exact = None
            self.explorer.release()

    def inspect_ratio_rows(self, pair, rows):
        registry = self.state.nuclear_pairs
        if registry.active is pair and registry.current(pair):
            if self.dashboard.selection is not None:
                self.dashboard.reset_filter()
            self._ratio_inspection_key = self.ratio_inspection_key(pair)
            self.explorer.dashboard_population = None
            self.explorer.dashboard_exact = {side: {row[f"{side}_label_id"] for row in rows} for side in SIDES}
            self.explorer.bind(pair, *registry.inspect(pair.sessions))

    def review_object(self):
        ex = self.explorer
        return ((ex.objects.currentData(), ex.candidates.currentData()) if ex.side == "reference"
                else (ex.candidates.currentData(), ex.objects.currentData()))

    def present_review(self):
        pair = self.state.nuclear_pairs.active
        ref, target = self.review_object()
        current = self.state.nuclear_pairs.current(pair)
        scope = (pair.association_id if pair else None, ref)
        if scope != self._review_scope:
            self.comment.clear()
            self._review_scope = scope
        self.record.setEnabled(current and ref is not None)
        if current and ref is not None:
            event = latest_reviews(pair).get(ref)
            self.review_note.setText(f"Reference #{ref} · candidate {target or '—'} · automatic "
                                     f"{pair.result['automatic'][ref]['classification']} · {review_status(event, pair)}"
                                     + (f" · {event['comment']}" if event else ""))
        else:
            self.review_note.setText("Select a current reference object to review.")

    def decide(self):
        ref, target = self.review_object()
        try:
            self.state.nuclear_pairs.decide(ref, self.decision.currentText(), target, self.comment.text())
        except ValueError as error:
            self.review_note.setText(str(error))
        else:
            self.comment.clear()

    def export_current(self):
        controller = self.window.image_export
        pair = self.state.nuclear_pairs.active
        if pair:
            self.window.open_project_export(("association", pair.association_id, "results"))
        self.export.setEnabled(not controller.busy)
