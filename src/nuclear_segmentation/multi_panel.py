"""Common-reference association navigation, component jobs and read-only results."""

from .display_names import session_label, association_label
from dataclasses import asdict
from functools import partial

from qtpy.QtCore import QRunnable, QSignalBlocker, QThreadPool, QTimer, Signal
from qtpy.QtWidgets import QFormLayout, QScrollArea, QTabWidget, QInputDialog, QMessageBox, QVBoxLayout, QWidget

from .association_management import rename
from .collapsible_section import CollapsibleSection
from .multi_components import ComponentRows
from .multi_graph_panel import IntegratedGraph
from .multi_summary_tables import SummaryTables
from .multi_quantification import EVALUABLE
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
        self.origin = self.pending_reference = self.summary_key = self.summary = None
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
        self.manage = self.button("Manage Associations…", "link", window.manage_associations)
        self.saved.currentIndexChanged.connect(self.select_saved)
        self.rename = self.button("Rename association…", "paint", self.rename_selection)
        self.form.addRow("Common nuclear reference", self.ref)
        self.form.addRow("Available target", self.add_target)
        self.add = self.button("Add target", "plus", self.add_session)
        self.form.addRow("Component target", self.target)
        self.remove = self.button("Remove target", "close", self.remove_session)
        self.status = note()
        self.form.addRow(self.status)
        self.components = ComponentRows(self)
        self.form.addRow(self.components)
        self.run = self.button("Run pending associations", "link", self.start)
        self.cancel = self.button("Cancel remaining calculations", "close", self.cancel_jobs)
        self.progress = note()
        self.form.addRow(self.progress)
        self.generate = self.button("View Integrated Results", "bars", self.generate_result)
        self.view = combo(["Automatic", "Reviewed"])
        self.form.addRow("Integrated outcome view", self.view)
        self.reset = self.button("Reset display filters", "restore", self.reset_filter)
        self.filter_note = note()
        self.form.addRow(self.filter_note)
        self.explorer = IntegratedExplorer(self)
        self.form.addRow(self.explorer)
        self.outer = combo([])
        self.advanced = CollapsibleSection("multi_spatial", "Advanced Spatial Checks", expanded=False)
        spatial = QFormLayout()
        spatial.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        spatial.addRow(note("Estimate a lower bound on inner-target voxels outside the containing target within "
                            "the common reference mask. Complete overlap between target masks is unknown."))
        self.inner = combo([])
        spatial.addRow("Inner target", self.inner)
        spatial.addRow("Expected containing target", self.outer)
        self.check = action("Check expected containment", "quality")
        self.check.clicked.connect(self.check_containment)
        spatial.addRow(self.check)
        self.check_note = note()
        spatial.addRow(self.check_note)
        self.advanced.set_content_layout(spatial)
        self.form.addRow(self.advanced)
        self.inner.currentIndexChanged.connect(self.spatial_targets)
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
        self.tables = SummaryTables(self.inspect)
        layout.addWidget(self.tables)
        self.graph_widget = QTabWidget()
        self.graphs = (IntegratedGraph(self), IntegratedGraph(self, secondary=True))
        for index, pane in enumerate(self.graphs, 1):
            self.graph_widget.addTab(pane, f"Graph {index}")
        self.graph = self.graphs[0].graph
        self.graph_widget.currentChanged.connect(self.draw)
        self.ref.currentIndexChanged.connect(self.change_reference)
        self.target.currentIndexChanged.connect(self.target_changed)
        self.view.currentIndexChanged.connect(self.change_view)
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
        return session_label(self.state, s, channel=True)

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
            self.summary_key = self.summary = None
            self.components.rebuild(None, None)
            self.tables.bind(None, None, self.label)
            for pane in self.graphs:
                pane.refresh()
            return
        self.refresh()

    def rename_selection(self):
        selection = self.state.multi.active
        if not selection or not self.window._project_idle():
            return
        name, ok = QInputDialog.getText(self, "Rename Association", "Name (clear to restore generated name)",
                                        text=association_label(self.state, selection))
        if ok and self.state.multi.active is selection and self.window._project_idle():
            try:
                rename(self.state, selection.association_id, name)
            except ValueError as error:
                QMessageBox.warning(self, "Rename Association", str(error))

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
                        association_label(self.state, s),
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

        self.add.setEnabled(not self.queue and self.add_target.currentData() is not None)
        self.remove.setEnabled(not self.queue and bool(targets))
        self.ref.setEnabled(not self.queue)
        self.status.setText(association_label(self.state, selection) if selection else "Add one or more measured target sessions.")
        pending = sum(multi.component(ref, t)[1] != "Current" for t in targets)
        self.run.setText(f"Run pending associations ({pending})")
        self.run.setEnabled(bool(pending) and not self.queue)
        self.rename.setEnabled(bool(selection) and not self.queue)
        self.cancel.setEnabled(bool(self.queue))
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
        configured = asdict(pair.settings) if pair and pair.settings else {}
        executed = {}
        if pair and getattr(pair, "evidence", None):
            executed = pair.evidence["settings"]
        elif pair and getattr(pair.result, "settings", None):
            executed = asdict(pair.result.settings)
        elif pair and getattr(pair, "historical", None):
            executed = pair.historical.get("settings", {})

        def describe(values):
            return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in values.items()
                             if k not in ("denominator", "ranking", "method", "centroid_or_proximity_used"))

        lines = ["Executed thresholds · " + describe(executed)] if executed else []
        if configured and configured != executed:
            lines.append("Configured thresholds · " + describe(configured))
        if status != "Current":
            lines.append(self.state.multi.readiness(ref, t) or "Inputs ready for matching.")
        return "\n".join(lines)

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
                    pair.association_id if pair else None,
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

    def set_condition(self, target, value):
        if not self.result or target not in self.result.targets:
            return
        if value:
            self.criteria[target] = value
        else:
            self.criteria.pop(target, None)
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
        inspecting = stage in ("matching", "association_review", "quantification")
        setup = stage == "pair_selection"
        matching = stage == "matching"
        selection = self.state.multi.active
        for w in (self.saved, self.manage, self.rename, self.ref, self.add_target, self.add, self.target, self.remove):
            self.form.setRowVisible(w, setup)
        for w in (self.run, self.progress):
            self.form.setRowVisible(w, matching)
        self.form.setRowVisible(self.cancel, matching and bool(self.queue))
        self.form.setRowVisible(self.generate, matching or stage == "association_review")
        for w in (self.reset, self.filter_note):
            self.form.setRowVisible(w, stage in ("association_review", "quantification"))
        self.form.setRowVisible(self.view, not setup)
        self.form.setRowVisible(self.export, stage in ("export", "quantification"))
        self.export.setEnabled(result is not None and not self.window.image_export.busy)
        self.form.setRowVisible(self.explorer, inspecting and result is not None)
        self.form.setRowVisible(self.components, setup or matching or stage == "association_review")
        show_check = inspecting and result is not None and len(result.targets) > 1
        self.form.setRowVisible(self.advanced, show_check)
        if show_check:
            choices(self.inner, [(self.label(t), t) for t in result.targets], self.inner.currentData())
            self.spatial_targets()
        view = self.view.currentText().lower()
        if result:
            result.provenance["reference_name"] = self.label(result.reference)
            for t in result.targets:
                result.provenance["targets"][t]["name"] = self.label(t)
        if (id(result), view, self.key) != self.summary_key:
            self.summary_key = (id(result), view, self.key)
            self.summary = result.summary(view) if result else None
        self.components.rebuild(selection, self.summary)
        if inspecting:
            self.explorer.bind(result, self.scope)
        else:
            self.explorer.release()
        if self.pending_reference is not None and result and inspecting:
            identity, revision, reference = self.pending_reference
            if result.identity == identity and self.state.session_revision(result.reference) == revision:
                pos = self.explorer.reference.findData(reference)
                if pos >= 0:
                    self.explorer.reference.setCurrentIndex(pos)
            self.pending_reference = None
        total = len(result.master) if result else 0
        n = len(self.scope) if self.scope is not None else total
        conditions = ", ".join(f"{self.label(k)} {v}" for k, v in self.criteria.items())
        self.filter_note.setText(f"Showing {n:,} of {total:,} retained references"
                                 + (f" ({n / total:.1%})" if total else "")
                                 + (f" · {conditions}" if conditions else ""))
        self.view.setToolTip("Changing interpretation clears display conditions. Reviewed outcomes require explicit decisions.")
        if stage == "quantification":
            self.show_dashboard()
        if stage == "quality_control" or (inspecting and self.window.results.currentWidget() is self.window.results.graph_page):
            self.draw()
        self.generate.setEnabled(selection is not None)

    def spatial_targets(self, *_):
        if self.result:
            choices(self.outer, [(self.label(k), k) for k in self.result.targets if k != self.inner.currentData()],
                    self.outer.currentData())
        self.check_note.clear()

    def check_containment(self):
        label = self.explorer.reference.currentData()
        if label is None or not self.result:
            self.check_note.setText("Select a reference nucleus.")
            return
        bound = self.result.containment_bound(
            label, self.inner.currentData(), self.outer.currentData(), self.view.currentText().lower()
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
        key = (self.summary_key, self.status.text(), tuple(self.label(t) for t in r.targets) if r else ())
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
            card("Evaluable combinations", (i for i, row in r.master.items()
                                           if all(row[t][view] in EVALUABLE for t in r.targets)))
            card(
                "Associated with all targets",
                (i for i, row in r.master.items() if all(row[t][view] == "Associated" for t in r.targets)),
            )
            if r.counting:
                self.context.setText(self.context.text() + f"\n{r.counting['eligible']:,} eligible references · "
                                     f"{r.counting['volume_mm3']:,.8g} mm³ effective sampling volume")
            else:
                self.context.setText(
                    self.context.text() + "\nDensity unavailable · a current eligible reference count "
                    "and effective sampling volume are required."
                )
        self.tables.bind(r, self.summary, self.label)
        self.cards.set_metrics(cards)
        for card in self.cards.cards:
            card.setToolTip("Inspect distinct nuclei from the common reference population. A reference nucleus can participate in several component associations.")

    @property
    def canvas(self):
        return self.graphs[0].canvas

    def draw(self, *_):
        if self.stage:
            self.graph_widget.currentWidget().refresh()

    def resolve(self, target, *_):
        recovery = self.window.recovery
        ref = self.state.multi.active.reference
        item = next((r for r in recovery.requirements() if r.owner in (ref, target)), None)
        if item:
            recovery.execute(recovery.scope(), item)

    def can_return(self):
        if not self.origin:
            return False
        project, identity, *_ = self.origin
        if (project != self.state.session_revision().project_id or
                all(r.association_id != identity for r in self.state.multi.records.values())):
            self.origin = None
            return False
        return not self.state.multi.modality

    def return_to_multi(self):
        if not self.can_return() or not self.window._project_idle():
            return
        _, identity, stage, target, reference, revision, scope, view, conditions = self.origin
        selection = next(r for r in self.state.multi.records.values() if r.association_id == identity)
        self.origin = None
        selection.display.update(selected_target=target, view=view, conditions=conditions)
        self.state.multi.select(selection.reference, selection.targets)
        self.window.association_modality.setCurrentIndex(2)
        self.window.set_workflow(stage)
        if self.state.session_revision(selection.reference) == revision:
            self.pending_reference = (selection.association_id, revision, reference)
            if self.result and scope is not None:
                self.scope = set(scope).intersection(self.result.master) if not conditions else self.filtered_ids()
            self.present()

    def open_pair(self, stage, *_, target=None):
        selection, t = self.state.multi.active, target or self.target.currentData()
        if not selection or not t or not self.window._project_idle():
            return
        label = self.explorer.reference.currentData()
        self.origin = (self.state.session_revision().project_id, selection.association_id, self.stage, t, label,
                       self.state.session_revision(selection.reference),
                       frozenset(self.scope) if self.scope is not None else None, self.view.currentText(), dict(self.criteria))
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

    def start(self, *_, only=None):
        selection = self.state.multi.active
        if not selection or not self.window._project_idle():
            return
        targets = []
        self.queue_report = []
        if only is not None and only not in selection.targets:
            return
        requested = (only,) if only is not None else selection.targets
        for target in requested:
            if only is None and self.state.multi.component(selection.reference, target)[1] == "Current":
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
                else "All selected components are current." if all(registry.component(selection.reference, t)[1] == "Current"
                                                                  for t in selection.targets) else "Component run finished. Other components are pending."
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
