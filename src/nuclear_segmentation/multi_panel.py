"""Common-reference association navigation, component jobs and read-only results."""

from collections import defaultdict
from functools import partial

from qtpy.QtCore import QRunnable, QSignalBlocker, QThreadPool, QTimer, Signal
from qtpy.QtWidgets import QCheckBox, QFormLayout, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from . import multi_plots as plots
from .design_system import style_plot
from .matching_pair import matching_grid
from .multi_explorer import IntegratedExplorer
from .multi_quantification import capture, project_evidence
from .nuclear_explorer import choices, combo
from .workflow_recovery import RecoveryControls
from .visual_components import MetricGrid, action, note


ASYNC_OBSERVATIONS = 5000


class ProjectionJob(QRunnable):
    def __init__(self, inputs, key, completed):
        super().__init__()
        self.inputs, self.key, self.completed = inputs, key, completed

    def run(self):
        try:
            result = project_evidence(self.inputs)
        except Exception as error:
            self.completed.emit(self.key, None, str(error))
        else:
            self.completed.emit(self.key, result, "")


class MultiPanel(QWidget):
    projection_done = Signal(object, object, str)

    def __init__(self, window):
        super().__init__()
        self.window, self.state = window, window.project_state
        self.stage = self.result = self.key = self.queue = None
        self.criteria = {}
        self.scope = None
        self.last_selection = self.dashboard_key = None
        self.pending_target = self.queue_job = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.projection_done.connect(self.projected)
        self.form = QFormLayout(self)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.ref, self.add_target, self.target = combo([]), combo([]), combo([])
        self.saved = combo([])
        self.form.addRow("Stored integrated association", self.saved)
        self.saved.currentIndexChanged.connect(self.select_saved)
        self.form.addRow("Nuclear reference", self.ref)
        self.form.addRow("Available target", self.add_target)
        self.add = self.button("Add target", "plus", self.add_session)
        self.form.addRow("Component target", self.target)
        self.remove = self.button("Remove target", "close", self.remove_session)
        self.status = note()
        self.form.addRow(self.status)
        self.run = self.button("Run missing or outdated pairs", "link", self.start)
        self.cancel = self.button("Cancel remaining calculations", "close", self.cancel_jobs)
        self.progress = note()
        self.form.addRow(self.progress)
        self.open = self.button("Open component matching", "eye", partial(self.open_pair, "matching"))
        self.review = self.button(
            "Review component relationship", "review", partial(self.open_pair, "association_review")
        )
        self.generate = self.button("Generate integrated results", "bars", self.generate_result)
        self.view = combo(["Automatic", "Reviewed"])
        self.form.addRow("Integrated outcome view", self.view)
        self.filter = combo([])
        self.form.addRow("Target state for display filter", self.filter)
        self.apply = self.button("Apply target condition", "select", self.apply_filter)
        self.reset = self.button("Reset display filters", "restore", self.reset_filter)
        self.filter_note = note()
        self.form.addRow(self.filter_note)
        self.explorer = IntegratedExplorer(self)
        self.form.addRow(self.explorer)
        self.outer = combo([])
        self.form.addRow("Expected containing target (optional)", self.outer)
        self.check = self.button("Check expected containment", "quality", self.check_containment)
        self.check_note = note()
        self.form.addRow(self.check_note)
        self.explorer.reference.currentIndexChanged.connect(self.check_note.clear)
        self.outer.currentIndexChanged.connect(self.check_note.clear)
        self.export = self.button("Export integrated evidence…", "export", self.export_result)
        self.dashboard = QScrollArea()
        body = QWidget()
        layout = QVBoxLayout(body)
        self.dashboard.setWidget(body)
        self.dashboard.setWidgetResizable(True)
        self.context = note()
        layout.addWidget(self.context)
        self.recovery_controls = RecoveryControls(window)
        layout.addWidget(self.recovery_controls)
        self.cards = MetricGrid()
        layout.addWidget(self.cards)
        self.graph_widget = QWidget()
        self.graph_layout = QVBoxLayout(self.graph_widget)
        self.canvas = None
        self.graph = combo(plots.PLOTS)
        self.form.addRow("Integrated graph", self.graph)
        self.pattern, self.measure, self.other = combo([]), combo([]), combo([])
        self.metric = combo(["reference_fraction", "iou"])
        self.form.addRow("Observed pattern", self.pattern)
        self.form.addRow("Measurement · mask and channel", self.measure)
        self.form.addRow("Second reference channel", self.other)
        self.form.addRow("Candidate metric", self.metric)
        self.bins = QSpinBox()
        self.bins.setRange(1, 250)
        self.bins.setValue(25)
        self.relative, self.separate = QCheckBox("Within-group frequencies"), QCheckBox("Separate panels")
        self.form.addRow("Histogram bins", self.bins)
        self.form.addRow(self.relative)
        self.form.addRow(self.separate)
        self.ref.currentIndexChanged.connect(self.change_reference)
        self.target.currentIndexChanged.connect(self.target_changed)
        self.target.currentIndexChanged.connect(self.check_note.clear)
        self.view.currentIndexChanged.connect(self.change_view)
        for control in (self.graph, self.measure, self.other, self.metric, self.pattern):
            control.currentIndexChanged.connect(self.plot_changed)
        self.bins.valueChanged.connect(self.plot_changed)
        self.relative.toggled.connect(self.plot_changed)
        self.separate.toggled.connect(self.plot_changed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        self.advance_timer = QTimer(self)
        self.advance_timer.setSingleShot(True)
        self.advance_timer.timeout.connect(self.advance)
        for signal in (
            self.state.multi_association_changed,
            self.state.nuclear_association_changed,
            self.state.association_review_changed,
            self.state.matching_result_changed,
            self.state.sessions_changed,
            self.state.segmentation_result_changed,
            self.state.filtering_result_changed,
            self.state.calibration_changed,
            self.state.inactive_session_validity_changed,
            self.state.quantification_result_changed,
            self.state.changed,
            self.state.channels_changed,
            self.state.scientific_roi_changed,
        ):
            signal.connect(self.schedule)
        for execution in (window.nuclear_panel.execution, window.matching_display.execution):
            execution.changed.connect(self.job_changed)
            execution.progress_changed.connect(self.percent)
        window.image_export.finished.connect(self.schedule)
        window.image_export.status_changed.connect(self.export_status)

    def button(self, title, icon, fn):
        button = action(title, icon)
        self.form.addRow(button)
        button.clicked.connect(fn)
        return button

    def label(self, k):
        s = self.state.sessions[k]
        channels = {c.index: c.name for c in self.state.channels}
        return f"{s.display_name} · {s.scientific_role} · {channels.get(s.source_channel_index, '—')}"

    def schedule(self, *_):
        if self.stage:
            self.timer.start(0)

    def activate(self, stage):
        self.stage = stage
        if stage is None:
            self.timer.stop()
            self.pool.clear()
            self.cancel_jobs()
            self.explorer.release()
            self.result = self.key = self.scope = self.last_selection = None
            self.cards.set_metrics(())
            self.dashboard_key = None
            self.criteria.clear()
            if hasattr(self.window, "results"):
                self.window.results.bind_multi_tables(None)
            if self.canvas:
                self.canvas.figure.clear()
                self.canvas.draw_idle()
            return
        self.refresh()

    def select_saved(self):
        registry = self.state.multi
        if self.saved.currentData() in registry.records:
            selected = registry.records[self.saved.currentData()]
            registry.select(selected.reference, selected.targets)
            self.refresh()

    def change_reference(self):
        key = self.ref.currentData()
        self.cancel_jobs()
        matches = [s for s in self.state.multi.records.values() if s.reference == key]
        self.state.multi.selected = None if not matches else (key, tuple(sorted(matches[-1].targets)))
        self.state.multi_association_changed.emit()
        self.refresh()

    def add_session(self):
        multi = self.state.multi
        targets = multi.active.targets if multi.active else ()
        t = self.add_target.currentData()
        if t:
            multi.select(self.ref.currentData(), (*targets, t))
            self.refresh()

    def remove_session(self):
        multi = self.state.multi
        if multi.active:
            remaining = tuple(t for t in multi.active.targets if t != self.target.currentData())
            if remaining:
                multi.select(multi.active.reference, remaining)
            else:
                multi.selected = None
                self.state.multi_association_changed.emit()
            self.refresh()

    def refresh(self):
        if not self.stage or self.state.restoring_project:
            return
        multi = self.state.multi
        selection = multi.active
        choices(
            self.saved,
            [
                ("Choose stored association…", None),
                *(
                    (
                        self.state.sessions[s.reference].display_name
                        + " → "
                        + ", ".join(self.state.sessions[t].display_name for t in s.targets),
                        k,
                    )
                    for k, s in multi.records.items()
                ),
            ],
            multi.selected,
        )
        self.saved.setEnabled(not self.queue)
        reference = selection.reference if selection else self.ref.currentData()
        choices(
            self.ref,
            [(self.label(k), k) for k, s in self.state.sessions.items() if s.scientific_role == "nuclear"],
            reference,
        )
        ref = self.ref.currentData()
        targets = selection.targets if selection else ()
        choices(
            self.add_target,
            [(self.label(k), k) for k in self.state.sessions if k != ref and k not in targets],
            self.add_target.currentData(),
        )
        displayed = selection.display.get("selected_target") if selection else None
        choices(self.target, [(self.label(k), k) for k in targets], displayed or self.target.currentData())
        if self.last_selection is not selection:
            self.explorer.release()
            self.criteria.clear()
            self.scope = None
            self.last_selection = selection
            self.key = None
            with QSignalBlocker(self.view):
                self.view.setCurrentText(
                    selection.display.get("view", "Automatic") if selection else "Automatic"
                )
            if selection:
                self.criteria.update(
                    {t: v for t, v in selection.display.get("conditions", {}).items() if t in targets}
                )
                self.restore_plot(selection.display)
        self.add.setEnabled(not self.queue and self.add_target.currentData() is not None)
        self.remove.setEnabled(not self.queue and bool(targets))
        self.ref.setEnabled(not self.queue)
        self.status.setText(
            "\n".join(self.component_message(ref, t) for t in targets)
            or "Add one or more measured target sessions."
        )
        self.run.setEnabled(bool(targets) and not self.queue)
        self.cancel.setEnabled(bool(self.queue))
        self.open.setEnabled(bool(targets) and not self.queue)
        self.review.setEnabled(bool(targets) and not self.queue)
        if selection and self.stage != "pair_selection":
            self.update_result(selection)
        else:
            self.result = self.key = None
        self.present()

    def target_changed(self):
        if self.state.multi.active:
            self.state.multi.active.display["selected_target"] = self.target.currentData()
            self.window._mark_project_dirty()
        self.present()

    def component_message(self, ref, t):
        pair, status = self.state.multi.component(ref, t)
        settings = pair.settings if pair else None
        from dataclasses import asdict

        options = (
            ", ".join(
                f"{k}={v}"
                for k, v in asdict(settings).items()
                if k not in ("denominator", "ranking", "method", "centroid_or_proximity_used")
            )
            if settings
            else "component defaults"
        )
        reason = self.state.multi.readiness(ref, t) if status != "Current" else ""
        return f"{self.label(t)} · {status} · {options}" + (f" · {reason}" if reason else "")

    def update_result(self, selection):
        state = self.state
        owner = state.sessions[selection.reference]
        components = []
        for target in selection.targets:
            pair, status = state.multi.component(selection.reference, target)
            reviews = (
                len(pair.reviews)
                if pair and hasattr(pair, "reviews")
                else sum(
                    (e["nuclear_session"], e["cytoplasmic_session"]) == (selection.reference, target)
                    for e in state.matching_pair.review.events
                )
            )
            components.append(
                (
                    target,
                    status,
                    id(pair.result) if pair else None,
                    reviews,
                    pair.settings if pair else None,
                    state.session_revision(target),
                    self.label(target),
                    state.sessions[target].measurement_revision,
                )
            )
        source = state.multi.source(selection.reference)
        key = (
            state.session_revision(selection.reference),
            source.retained_ids if source else None,
            id(owner.filtering_result),
            selection.association_id,
            tuple(components),
            owner.measurement_revision,
            owner.geometry_revision,
            owner.filtering_is_current,
            owner.quantification_is_current,
            id(owner.quantification_result),
            owner.scientific_roi_reviewed,
            self.label(selection.reference),
            matching_grid(state),
            id(owner.scientific_roi_provenance),
        )
        if key == self.key:
            return
        self.key = key
        self.check_note.clear()
        self.scope = None
        try:
            inputs = capture(state, selection)
            self.pool.clear()
            self.result = None
            if inputs.size > ASYNC_OBSERVATIONS:
                self.pool.start(ProjectionJob(inputs, key, self.projection_done))
                self.status.setText("Preparing integrated object and candidate tables…")
            else:
                self.result = project_evidence(inputs)
        except ValueError as error:
            self.result = None
            self.status.setText(str(error))
        if self.result:
            self.scope = self.filtered_ids()

    def projected(self, key, result, error):
        if not self.stage or self.state.multi.active is not self.last_selection:
            return
        self.refresh()
        if self.key == key:
            self.result = result
            self.scope = self.filtered_ids()
            if error:
                self.status.setText("Integrated analysis failed · " + error)
            self.present()
            self.window.recovery.restore_selection()

    def generate_result(self):
        self.key = None
        self.window.set_workflow("quantification")
        self.window.toggle_results_action.setChecked(True)
        self.window.results.setCurrentWidget(self.dashboard)

    def change_view(self):
        self.check_note.clear()
        selection = self.state.multi.active
        if selection:
            selection.display["view"] = self.view.currentText()
            self.window._mark_project_dirty()
        self.reset_filter()

    def filtered_ids(self):
        if not self.criteria or not self.result:
            return None
        view = self.view.currentText().lower()
        return {
            r
            for r, row in self.result.master.items()
            if all(row[t][view] == v for t, v in self.criteria.items())
        }

    def apply_filter(self):
        if self.result and self.filter.currentText():
            self.criteria[self.target.currentData()] = self.filter.currentText()
            self.scope = self.filtered_ids()
            self.state.multi.active.display["conditions"] = dict(self.criteria)
            self.window._mark_project_dirty()
            self.present()

    def reset_filter(self):
        if self.state.multi.active and self.state.multi.active.display.pop("conditions", None):
            self.window._mark_project_dirty()
        self.scope = None
        self.criteria.clear()
        self.present()

    def inspect(self, ids, title, *_):
        original = self.result
        self.refresh()
        if self.result is not original or self.result is None:
            return
        self.state.multi.active.display.pop("conditions", None)
        self.criteria.clear()
        self.scope = set(ids)
        self.present()
        self.filter_note.setText(f"Display-only · {title} · {len(ids)} reference nuclei")

    def present(self):
        if not self.stage:
            return
        result = self.result
        self.window.results.bind_multi_tables(result)
        stage = self.stage
        graphing = stage == "quality_control"
        inspecting = stage in ("matching", "association_review", "quantification")
        for w in (self.saved, self.ref, self.add_target, self.add, self.remove):
            self.form.setRowVisible(w, stage == "pair_selection")
        for w in (self.filter, self.apply, self.reset, self.filter_note):
            self.form.setRowVisible(w, inspecting)
        self.form.setRowVisible(self.view, stage != "pair_selection")
        self.form.setRowVisible(self.export, stage == "export")
        self.export.setEnabled(result is not None and not self.window.image_export.busy)
        self.form.setRowVisible(self.explorer, inspecting and result is not None)
        show_check = inspecting and result is not None and len(result.targets) > 1
        for w in (self.outer, self.check, self.check_note):
            self.form.setRowVisible(w, show_check)
        if show_check:
            choices(
                self.outer,
                [(self.label(k), k) for k in result.targets if k != self.target.currentData()],
                self.outer.currentData(),
            )
        if inspecting:
            self.explorer.bind(result, self.scope)
        else:
            self.explorer.release()
        view = self.view.currentText().lower()
        t = self.target.currentData()
        if result and t:
            values = sorted({row[t][view] for row in result.master.values()})
            choices(self.filter, [(v, v) for v in values], self.criteria.get(t, self.filter.currentText()))
        conditions = ", ".join(f"{self.state.sessions[k].display_name} {v}" for k, v in self.criteria.items())
        self.filter_note.setText(
            f"Display-only · {len(self.scope)} reference nuclei · {conditions}"
            if self.scope is not None
            else "Showing the full reference population"
        )
        if stage == "quantification":
            self.show_dashboard()
        if (graphing or stage == "export") and result:
            self.graph_sources()
        self.graph_controls(graphing)
        if graphing:
            self.draw()
        self.generate.setEnabled(self.state.multi.active is not None)

    def check_containment(self):
        label = self.explorer.reference.currentData()
        if label is None or not self.result:
            self.check_note.setText("Select a reference nucleus.")
            return
        bound = self.result.containment_bound(
            label, self.target.currentData(), self.outer.currentData(), self.view.currentText().lower()
        )
        if bound is None:
            text = "Both targets need accepted associations in this view."
        elif bound:
            text = f"Review expected containment. At least {bound} inner-target voxels inside this reference lie outside the containing target."
        else:
            text = "The measured overlaps allow containment. Their sizes alone cannot establish it."
        self.check_note.setText(text)

    def show_dashboard(self):
        r = self.result
        key = (id(r), self.view.currentText(), self.key, self.status.text())
        if self.dashboard_key == key:
            return
        self.dashboard_key = key
        self.context.setText(
            self.status.text()
            if not r
            else f"Multi-marker · {self.label(r.reference)} → "
            + ", ".join(self.state.sessions[t].display_name for t in r.targets)
        )
        cards = []
        if r:
            view = self.view.currentText().lower()

            def card(name, ids):
                ids = tuple(ids)
                n = len(r.master)
                text = f"{len(ids)}/{n} reference nuclei" + (f" · {len(ids) / n:.1%}" if n else "")
                cards.append((name, text, partial(self.inspect, ids, name)))

            card("Retained reference nuclei", r.master)
            complete = {
                i
                for i, row in r.master.items()
                if all(row[t]["automatic"] not in ("Unavailable", "Outdated") for t in r.targets)
            }
            card("Complete pairwise evidence", complete)
            card("Incomplete or outdated evidence", r.master.keys() - complete)
            card(
                "Explicit decisions for every target",
                (
                    i
                    for i, row in r.master.items()
                    if all(
                        row[t]["reviewed"] not in ("Not reviewed", "Requires review", "Unavailable", "Outdated")
                        for t in r.targets
                    )
                ),
            )
            card(
                "Unresolved or uncertain",
                (
                    i
                    for i, row in r.master.items()
                    if any(
                        row[t][view] in ("Unresolved", "Ambiguous", "Conflict", "Rejected", "Requires review")
                        for t in r.targets
                    )
                ),
            )
            for t in r.targets:
                groups = defaultdict(list)
                for i, row in r.master.items():
                    groups[row[t][view]].append(i)
                for state in dict.fromkeys(("Associated", "Unmatched", *groups)):
                    card(f"{self.state.sessions[t].display_name} · {state}", groups[state])
            card(
                "Associated with all targets",
                (i for i, row in r.master.items() if all(row[t][view] == "Associated" for t in r.targets)),
            )
            patterns = sorted(r.patterns(view).items(), key=lambda item: (-len(item[1]), item[0]))
            if len(patterns) > 20:
                self.context.setText(
                    self.context.text() + f" · showing 20 of {len(patterns)} observed patterns. "
                    "Use target conditions to inspect any combination."
                )
            for pattern, ids in patterns[:20]:
                card(plots.pattern_label(pattern), ids)
            if r.counting:
                volume = r.counting["volume_mm3"]
                densities = [
                    f"{self.state.sessions[t].display_name} · "
                    f"{sum(row[t][view] == 'Associated' for row in r.master.values()) / volume:.4g} /mm³"
                    for t in r.targets
                    if r.provenance["targets"][t]["validity"] == "Current"
                ]
                self.context.setText(
                    self.context.text()
                    + f" · eligible reference sampling volume {volume:.4g} mm³\n"
                    + f"{view.title()} associated reference densities · "
                    + ", ".join(densities)
                )
            else:
                self.context.setText(
                    self.context.text() + "\nDensity unavailable · a current eligible reference count "
                    "and effective sampling volume are required."
                )
        self.cards.set_metrics(cards)
        for card in self.cards.cards:
            card.setToolTip("Inspect distinct nuclei from the common reference population. A reference nucleus can participate in several component associations.")

    def graph_sources(self):
        r = self.result
        d = self.state.multi.active.display
        patterns = r.patterns(self.view.currentText().lower())
        choices(
            self.pattern,
            [("All patterns", None), *((plots.pattern_label(p), p) for p in patterns)],
            d.get("pattern"),
        )
        sources = plots.intensity_sources(r)
        if self.graph.currentText() == plots.SCATTER:
            sources = [s for s in sources if s[0] == r.reference]
        choices(
            self.measure,
            [(f"{self.state.sessions[s].display_name} · {c}", (s, c)) for s, c in sources],
            d.get("intensity"),
        )
        choices(
            self.other,
            [(c, c) for s, c in sources if s == r.reference and (s, c) != self.measure.currentData()],
            d.get("other"),
        )
        target = self.target.currentData()
        items = ["reference_fraction"] + (
            ["iou"] if self.state.sessions[target].scientific_role == "nuclear" else []
        )
        choices(self.metric, [(v, v) for v in items], d.get("metric"))

    def graph_controls(self, graphing):
        k = self.graph.currentText()
        for w, show in (
            (self.graph, True),
            (self.pattern, True),
            (self.measure, k in (plots.INTENSITY, plots.SCATTER)),
            (self.other, k == plots.SCATTER),
            (self.metric, k == plots.OVERLAPS),
            (self.bins, k in (plots.INTENSITY, plots.VOLUME, plots.OVERLAPS)),
            (self.relative, k in (plots.INTENSITY, plots.VOLUME)),
            (self.separate, k in (plots.INTENSITY, plots.VOLUME)),
        ):
            self.form.setRowVisible(w, graphing and show)

    def restore_plot(self, d):
        for w, setter, value in (
            (self.graph, "setCurrentText", d.get("graph", plots.RATES)),
            (self.bins, "setValue", d.get("bins", 25)),
            (self.separate, "setChecked", d.get("separate", False)),
            (self.relative, "setChecked", d.get("relative", False)),
        ):
            with QSignalBlocker(w):
                getattr(w, setter)(value)

    def options(self):
        return dict(
            view=self.view.currentText().lower(),
            target=self.target.currentData(),
            bins=self.bins.value(),
            intensity=self.measure.currentData(),
            other=self.other.currentData(),
            metric=self.metric.currentText() or "reference_fraction",
            pattern=self.pattern.currentData(),
            relative=self.relative.isChecked(),
            separate=self.separate.isChecked(),
        )

    def plot_changed(self):
        if self.stage == "quality_control" and self.result:
            self.state.multi.active.display.update(
                self.options() | dict(graph=self.graph.currentText(), view=self.view.currentText())
            )
            self.window._mark_project_dirty()
            self.graph_sources()
            self.graph_controls(True)
            self.draw()

    def draw(self):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT

        if self.canvas is None:
            self.canvas = FigureCanvasQTAgg(Figure(figsize=(7, 4), layout="constrained"))
            self.graph_layout.addWidget(NavigationToolbar2QT(self.canvas, self.graph_widget))
            self.graph_layout.addWidget(self.canvas, 1)
        if self.result:
            plots.draw(self.canvas.figure, self.result, self.graph.currentText(), **self.options())
            style_plot(self.canvas.figure)
        else:
            self.canvas.figure.clear()
        self.canvas.draw_idle()

    def open_pair(self, stage, *_):
        selection, t = self.state.multi.active, self.target.currentData()
        if not selection or not t or not self.window._project_idle():
            return
        label = self.explorer.reference.currentData()
        modality = self.state.multi.open_component(selection.reference, t)
        if not modality:
            self.window.context_panel.matching_page.sync_thresholds(self.state.matching_pair.pending_settings)
        self.window.association_modality.setCurrentIndex(modality)
        self.window.set_workflow(stage)
        if label is not None:
            if modality:
                ex = self.window.nuclear_panel.explorer
                ex.direction.setCurrentIndex(0)
                if ex.objects.findData(label) >= 0:
                    ex.objects.setCurrentIndex(ex.objects.findData(label))
            else:
                self.window.matching_display.select_object("nuclear", label)

    def start(self):
        selection = self.state.multi.active
        if not selection or not self.window._project_idle():
            return
        targets = []
        self.queue_report = []
        for target in selection.targets:
            if self.state.multi.component(selection.reference, target)[1] == "Current":
                continue
            reason = self.state.multi.readiness(selection.reference, target)
            if reason:
                self.queue_report.append(f"{self.label(target)} · {reason}")
            else:
                targets.append(target)
        self.queue = (self.state.multi, selection, targets)
        self.advance()

    def advance(self):
        if not self.queue:
            return
        registry, selection, targets = self.queue
        if registry is not self.state.multi or registry.active is not selection or not self.stage:
            self.cancel_jobs()
            return
        if self.pending_target and registry.component(selection.reference, self.pending_target)[1] != "Current":
            self.queue_report.append(
                f"{self.label(self.pending_target)} · calculation did not publish current evidence."
            )
        self.pending_target = self.queue_job = None
        if not targets:
            self.progress.setText(
                "Components requiring attention · " + "\n".join(self.queue_report)
                if self.queue_report
                else "All selected components are current."
            )
            self.queue = None
            self.refresh()
            return
        t = targets.pop(0)
        mode = registry.open_component(selection.reference, t)
        self.pending_target = t
        self.progress.setText(f"Calculating {self.label(t)}")
        execution = self.window.nuclear_panel.execution if mode else self.window.matching_display.execution
        execution.start()
        self.queue_job = self.state.nuclear_pairs.job if mode else self.state.matching_pair.job
        if not execution.busy:
            self.advance_timer.start(0)
        self.refresh()

    def job_changed(self):
        if (
            self.queue
            and self.pending_target
            and not (self.window.nuclear_panel.execution.busy or self.window.matching_display.execution.busy)
        ):
            self.advance_timer.start(0)

    def percent(self, value):
        if self.queue and self.pending_target:
            self.progress.setText(f"{self.label(self.pending_target)} · {value}%")

    def cancel_jobs(self):
        self.advance_timer.stop()
        if self.queue:
            self.queue = self.pending_target = None
            if self.queue_job is not None:
                if self.state.nuclear_pairs.job is self.queue_job:
                    self.window.nuclear_panel.execution.cancel()
                elif self.state.matching_pair.job is self.queue_job:
                    self.state.matching_pair.job = None
            self.queue_job = None
            self.progress.setText("Cancelled remaining jobs. Completed component results are available.")
            self.schedule()

    def export_status(self, message):
        if self.stage == "export":
            self.progress.setText(message)

    def export_result(self):
        selection = self.state.multi.active
        if selection:
            self.window.open_project_export(("integrated", selection.association_id, "results"))
