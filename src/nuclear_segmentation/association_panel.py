"""Proofreading controls for association decisions on retained scientific objects."""
from collections import Counter
from weakref import ref

from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton, QVBoxLayout

from .association_review import STATES
from .collapsible_section import CollapsibleSection
from .matching_navigation import sources
from .matching_inspection import add_population, focus_population
from .matching_appearance import MaskAppearance, relationships
from .matching_explorer import AssociationIndex, ResultSelection
from .matching_pair import MATCHING_ROLES
from .visual_components import MetricGrid, action, navigation_row


class AssociationPanel(CollapsibleSection):
    def __init__(self, window):
        super().__init__("association_review", "Manual Association Review", expanded=False)
        self.window = window
        self.state = window.project_state
        self.result = None
        self.active = False
        self.keep_dashboard = False
        self.expansion_chosen = False
        self.pick_ids = {}
        self.renderer = MaskAppearance(window.embedding.viewer, self.state)
        self.index = None
        self.focus_role = "nuclear"
        self.inspected_parent = None
        matching = window.context_panel.matching_page
        self.display_controls = matching.display_controls
        self.styles, self.visibility, self.opacity = matching.styles, matching.visibility, matching.opacity
        self.layers = []
        self.previous_layer = None
        self.display_result = None
        form = QVBoxLayout()
        self.set_content_layout(form)
        self.message = QLabel()
        self.message.setWordWrap(True)
        form.addWidget(self.message)
        self.metrics = MetricGrid()
        self._metric_key = None
        form.addWidget(self.metrics)
        self.editing_summary = QLabel()
        self.editing_summary.setWordWrap(True)
        form.addWidget(self.editing_summary)
        def combo(title, values=()):
            form.addWidget(QLabel(title))
            control = QComboBox()
            control.addItems(values)
            form.addWidget(control)
            return control
        def button(title, callback):
            control = QPushButton(title)
            form.addWidget(control)
            control.clicked.connect(callback)
            return control
        self.classes = combo("Automatic classification (nucleus list)", ["All", "MATCH", "AMBIGUOUS", "NO_MATCH"])
        self.filter = combo("Review status (nucleus list)", ["All", *STATES, "Requires Review"])
        self.nuclei = combo("Nuclear object")
        self.previous, self.next = navigation_row(form, "nucleus")
        self.previous.clicked.connect(lambda: self.nuclei.setCurrentIndex(max(0, self.nuclei.currentIndex() - 1)))
        self.next.clicked.connect(lambda: self.nuclei.setCurrentIndex(min(self.nuclei.count() - 1, self.nuclei.currentIndex() + 1)))
        self.targets = combo("Cytoplasmic candidate or retained ID")
        self.targets.setEditable(True)
        self.follow = QCheckBox("Follow selected object")
        self.follow.setChecked(True)
        form.addWidget(self.follow)
        for role in MATCHING_ROLES:
            self.styles[role].currentIndexChanged.connect(self._render)
            self.visibility[role].toggled.connect(self._appearance)
            self.opacity[role].valueChanged.connect(self._appearance)
        self.display_controls.changed.connect(self._render)
        self.display_controls.defaults_requested.connect(self._reset_display)
        button("Focus nucleus", lambda: self.inspect(False, self.isolation.isChecked()))
        button("Focus target", lambda: self.inspect(True, self.isolation.isChecked()))
        self.isolation = QCheckBox("Isolate selected nucleus and target")
        form.addWidget(self.isolation)
        self.isolation.toggled.connect(self._render)
        self.expanded_changed.connect(self._expanded_changed)
        self.decision = combo("Manual decision", STATES)
        self.comment = QLineEdit()
        self.comment.setPlaceholderText("Reviewer comment")
        form.addWidget(self.comment)
        self.confirm_button = button("Confirm automatic match", lambda: self.save(True))
        self.confirm_button.setProperty("priority", "analysis")
        self.record_button = action("Record manual decision", "check", "primary")
        self.record_button.clicked.connect(lambda: self.save(False))
        form.addWidget(self.record_button)
        self.undo_button = button("Undo last decision", self.undo)
        self.inspect_automatic = QPushButton("Inspect automatic associations")
        form.addWidget(self.inspect_automatic)
        self.edit_geometry = action("Edit selected geometry…", "paint", "inspection")
        form.addWidget(self.edit_geometry)
        self.decision.currentIndexChanged.connect(self._decision_actions)
        self._decision_actions()
        self.classes.currentIndexChanged.connect(self._filter_changed)
        self.filter.currentIndexChanged.connect(self._filter_changed)
        self.nuclei.currentIndexChanged.connect(self._choose_nucleus)
        self.targets.currentTextChanged.connect(self._target_changed)
        for signal in (self.state.matching_result_changed, self.state.matching_selection_changed,
                       self.state.sessions_changed, self.state.inactive_session_validity_changed,
                       self.state.segmentation_result_changed, self.state.filtering_result_changed,
                       self.state.calibration_changed, self.state.changed):
            signal.connect(self.refresh)
        self.state.association_review_changed.connect(self.display_controls.invalidate)
        self.state.association_review_changed.connect(self.populate)
        self.state.association_review_changed.connect(self._update_metrics)
        self.renderer.viewer.dims.events.order.connect(self._render)
        self.renderer.viewer.dims.events.ndisplay.connect(self._render)

    @property
    def review(self):
        return self.state.matching_pair.review

    def refresh(self, *args):
        current = self.state.matching_pair.current_result if self.active else None
        if current is not self.result:
            self.result = current
            self.index = AssociationIndex(current) if current else None
            self.edit_geometry.setEnabled(current is not None)
            self._update_metrics()
            self.populate(restore_selection=True)

    def _update_metrics(self):
        counts = Counter(self.review.status(self.result, row.nuclear_id) for row in self.result.nuclei) if self.result else {}
        value = (self.result, tuple(counts.items()))
        if value == self._metric_key:
            return
        self._metric_key = value
        self.metrics.set_metrics(
            ((title, f"{counts.get(title, 0):,}") for title in (*STATES, "Requires Review")) if self.result else ())

    def _filter_changed(self):
        self.populate()
        self._remember_nucleus()

    def _choose_nucleus(self):
        self.show_object()
        self._remember_nucleus()

    def _remember_nucleus(self):
        if self.active and self.result and self.nuclei.currentText():
            self.window.matching_display.remember_review_nucleus(self.result, int(self.nuclei.currentText()))

    def populate(self, *args, restore_selection=False):
        if self.display_result is not self.result:
            self.restore()
        selected = self.nuclei.currentText()
        unavailable = False
        parent_only = None
        loc = None
        if restore_selection and self.result:
            label, unavailable = self.window.matching_display.review_nucleus(self.result)
            selected = str(label) if label is not None else ""
            loc = self.window.matching_display.location()
            if label is None and loc and not loc.preferences.mode:
                parent_only = loc.parent
            if label is not None:
                row = self.index.nuclei[label]
                with QSignalBlocker(self.classes), QSignalBlocker(self.filter):
                    if self.classes.currentText() not in ("All", row.auto_class):
                        self.classes.setCurrentIndex(0)
                    if self.filter.currentText() not in ("All", self.review.status(self.result, label)):
                        self.filter.setCurrentIndex(0)
        with QSignalBlocker(self.nuclei):
            self.nuclei.clear()
            for row in self.result.nuclei if self.result else ():
                status = self.review.status(self.result, row.nuclear_id)
                if self.classes.currentText() in ("All", row.auto_class) and self.filter.currentText() in ("All", status):
                    self.nuclei.addItem(str(row.nuclear_id))
            index = self.nuclei.findText(selected)
            if unavailable or parent_only is not None:
                self.nuclei.setCurrentIndex(-1)
            else:
                self.nuclei.setCurrentIndex(max(0, index) if self.nuclei.count() else -1)
        pair = self.review.key(None)[:2]
        self.absent_count = sum(1 for key in self.review.records if key[:2] == pair
                                and self.result and key[2] not in self.result.statistics.nuclear_voxels)
        self.inspected_parent = (parent_only if parent_only is not None and loc.revisions == sources(self.result)
                                 and parent_only in self.result.associations else None)
        self.show_object()
        if loc and selected and not unavailable and loc.inspected_nucleus == int(selected):
            target = loc.candidate_focus if loc.preferences.mode else loc.parent
            if target in self.result.associations:
                with QSignalBlocker(self.targets):
                    self.targets.setCurrentText(str(target))
                self._render()
        if unavailable:
            self.message.setText("Previous nuclear selection unavailable for the current geometry.")
        elif parent_only is not None:
            message = f"Cytoplasmic object {parent_only} · Select a nucleus for manual review."
            if self.inspected_parent is None:
                message = f"Previous cytoplasmic selection {parent_only} unavailable."
            self.message.setText(message)
            if self.display_result is not None:
                self.window.navigation.set_legend("association_review", message)

    def _decision_actions(self):
        current = self.result is not None and self.result is self.state.matching_pair.current_result
        text = self.nuclei.currentText()
        row = self.index.nuclei.get(int(text)) if current and text else None
        target = self.targets.currentText()
        valid_target = bool(current and target.isdecimal() and int(target) in self.result.associations)
        self.confirm_button.setEnabled(row is not None and row.accepted_cytoplasmic_id is not None)
        self.record_button.setEnabled(row is not None and (self.decision.currentText() != "Matched" or valid_target))
        self.undo_button.setEnabled(any(key[:2] == self.review.key(None)[:2] for _, key, _ in self.review.stack))

    def _target_changed(self):
        self._decision_actions()
        self.focus_role = "cytoplasmic"
        self._render(focus=self.focus_role if self.follow.isChecked() else None)

    def show_object(self, *args, follow=True):
        self.focus_role = "nuclear"
        index = self.nuclei.currentIndex()
        if index >= 0:
            self.inspected_parent = None
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(0 <= index < self.nuclei.count() - 1)
        with QSignalBlocker(self.targets):
            self.targets.clear()
            self.comment.clear()
            self.decision.setCurrentIndex(0)
            absent = (f" · {self.absent_count} historical decisions on absent nuclei require review"
                      if getattr(self, "absent_count", 0) else "")
            if not self.nuclei.currentText():
                self.message.setText(
                    ("Select a nucleus for manual review." if self.nuclei.count() else "No nuclei in this view.") + absent
                    if self.result else "Run automatic matching for a measured pair."
                )
                self._decision_actions()
                self._render()
                return
            label = int(self.nuclei.currentText())
            row = next(r for r in self.result.nuclei if r.nuclear_id == label)
            counts = sorted(((count, c) for (n,c),count in self.result.statistics.intersections.items() if n == label),
                            key=lambda item: (-item[0], item[1]))
            self.targets.addItems([str(c) for _,c in counts])
            record = self.review.records.get(self.review.key(label))
            status = self.review.status(self.result, label)
            self.message.setText(f"Automatic {row.auto_class} ({row.classification_reason}) · "
                                 f"automatic target {row.accepted_cytoplasmic_id or '—'} · manual {status} · "
                                 f"final target {record['cytoplasmic_id'] if status == 'Matched' else '—'}{absent}")
            if record:
                self.comment.setText(record["comment"])
                if status != "Requires Review":
                    self.decision.setCurrentText(status)
                    if record["cytoplasmic_id"] is not None:
                        self.targets.setCurrentText(str(record["cytoplasmic_id"]))
        self._decision_actions()
        self._render(focus="nuclear" if follow and self.follow.isChecked() else None)

    def editing_target(self, role=None):
        """Resolve the reviewed IDs against the session that owns the new transaction."""
        if self.display_result is None or self.result is not self.state.matching_pair.current_result:
            return None
        pair = self.state.matching_pair
        if role is None:
            role = self.state.active_session.scientific_role
            if pair.session_id(role) != self.state.active_session_id:
                return None
        if role not in MATCHING_ROLES:
            return None
        nucleus = int(self.nuclei.currentText()) if self.nuclei.currentText() else None
        text = self.targets.currentText()
        target = int(text) if text.isdecimal() and int(text) in self.result.associations else self.inspected_parent
        label, reference = (nucleus, target) if role == "nuclear" else (target, nucleus)
        if label is None:
            return None
        context = ResultSelection(ref(self.result), self.result.statistics.population_identity)
        return context, role, label, (reference,) if reference is not None else ()

    def selection(self):
        if (not self.window._project_idle() or self.window._project_job is not None or self.result is None
                or self.state.matching_pair.current_result is not self.result or not self.nuclei.currentText()):
            raise ValueError("Finish active operations and select a current matching result and nucleus.")
        return int(self.nuclei.currentText())

    def save(self, confirm):
        try:
            label = self.selection()
            status = "Matched" if confirm else self.decision.currentText()
            target = None
            if confirm:
                target = next(r.accepted_cytoplasmic_id for r in self.result.nuclei if r.nuclear_id == label)
            elif status == "Matched":
                target = int(self.targets.currentText())
            self.review.decide(self.result, label, status, target, self.comment.text())
            self.state.association_review_changed.emit()
        except ValueError as error:
            self.message.setText(str(error))

    def undo(self):
        try:
            if not self.window._project_idle() or self.window._project_job is not None:
                raise ValueError("Finish the active operation before undo.")
            self.review.undo()
            self.state.association_review_changed.emit()
        except ValueError as error:
            self.message.setText(str(error))

    def _expanded_changed(self, _, expanded):
        self.expansion_chosen = True
        if expanded or self.keep_dashboard:
            self._render(focus="nuclear" if expanded and self.follow.isChecked() else None)
        else:
            self.restore()

    def select_object(self, role, label):
        if not self.result:
            return
        if role == "nuclear":
            # A viewer filter and the manual review list can have different membership.
            if self.nuclei.findText(str(label)) < 0:
                with QSignalBlocker(self.classes), QSignalBlocker(self.filter):
                    self.classes.setCurrentIndex(0)
                    self.filter.setCurrentIndex(0)
                self.populate()
            with QSignalBlocker(self.nuclei):
                self.nuclei.setCurrentText(str(label))
            self.show_object(follow=False)
            self._remember_nucleus()
        else:
            candidates = {n for n, _ in self.index.overlaps[label]}
            previous = self.nuclei.currentText()
            if not previous or int(previous) not in candidates:
                row = next((i for i in range(self.nuclei.count()) if int(self.nuclei.itemText(i)) in candidates), -1)
                with QSignalBlocker(self.nuclei):
                    self.nuclei.setCurrentIndex(row)
                self.show_object(follow=False)
            with QSignalBlocker(self.targets):
                self.targets.setCurrentText(str(label))
            self.focus_role = role
            self._decision_actions()
            self._render()

    def restore(self, *args):
        self.window.navigation.set_legend("association_review", None)
        self.editing_summary.clear()
        if self.display_result is None:
            return
        self.display_result = None
        self.renderer.clear()
        viewer = self.window.embedding.viewer
        for layer in self.layers:
            layer.events.visible.disconnect(self.window.matching_display._appearance_changed)
            layer.events.opacity.disconnect(self.window.matching_display._appearance_changed)
            if layer in viewer.layers:
                viewer.layers.remove(layer)
        self.layers.clear()
        self.window.mask_display.resume()
        if self.previous_layer in viewer.layers and self.previous_layer.visible:
            viewer.layers.selection.active = self.previous_layer
        self.previous_layer = None

    def _reset_display(self):
        if self.active:
            self.isolation.setChecked(False)
            self._appearance()

    def _appearance(self):
        for role, layer in zip(MATCHING_ROLES, self.layers):
            layer.visible = self.visibility[role].isChecked()
            layer.opacity = self.opacity[role].value() / 100

        self._render()

    def inspect(self, target, isolate):
        self.set_expanded(True, emit=False)
        with QSignalBlocker(self.isolation):
            self.isolation.setChecked(isolate)
        self.focus_role = "cytoplasmic" if target else "nuclear"
        self._render(focus=self.focus_role)

    def _render(self, *args, focus=None):
        if not self.active:
            self.restore()
            return
        if self.result is None or self.result is not self.state.matching_pair.current_result:
            self.display_controls.populations(None, self.review)
            self.display_controls.summarize(None, None, None, None, {}, 0., False)
            self.restore()
            return
        if (not self.expanded and not self.keep_dashboard) or self.window.geometry_panel.busy:
            self.restore()
            return
        viewer = self.window.embedding.viewer
        if self.display_result is None:
            if self.window.mask_display.suspended:
                return
            pair = self.state.matching_pair.capture()
            self.window.geometry_panel.clear_handoff()
            self.previous_layer = viewer.layers.selection.active
            self.window.mask_display.suspend(keep_hidden=True)
            self.display_result = self.result
            for role in MATCHING_ROLES:
                self.visibility[role].setEnabled(True)
                self.opacity[role].setEnabled(True)
                layer = add_population(viewer, pair, role, f"Review · {role} masks",
                                       self.visibility[role].isChecked(), self.opacity[role].value() / 100)
                self.layers.append(layer)
                layer.events.visible.connect(self.window.matching_display._appearance_changed)
                layer.events.opacity.connect(self.window.matching_display._appearance_changed)
        try:
            target = int(self.targets.currentText())
        except ValueError:
            target = self.inspected_parent
        if target not in self.result.associations:
            target = None
        nucleus = int(self.nuclei.currentText()) if self.nuclei.currentText() else None
        marks = relationships(self.index, "nuclear", nucleus) if nucleus is not None else {}
        if target is not None and (self.focus_role == "cytoplasmic" or nucleus is None):
            marks = relationships(self.index, "cytoplasmic", target)
            if nucleus is not None and ("nuclear", nucleus) not in marks:
                marks["nuclear", nucleus] = "selected"
        elif target is not None and ("cytoplasmic", target) not in marks:
            marks["cytoplasmic", target] = "selected"
        isolated = None
        if self.isolation.isChecked():
            isolated = {"nuclear": {nucleus} - {None}, "cytoplasmic": {target} - {None}}
            marks = {key: style for key, style in marks.items() if key[1] in isolated[key[0]]}
        layers = dict(zip(MATCHING_ROLES, self.layers, strict=True))
        message = f"Nucleus {nucleus} · {self.index.nuclei[nucleus].auto_class}" if nucleus else ""
        if target is not None and (self.focus_role == "cytoplasmic" or nucleus is None):
            message += f"\nCytoplasmic object {target} · {self.index.objects[target].accepted_count} accepted nuclei"
        session = self.state.active_session
        owner_role = session.scientific_role
        editing_id = nucleus if owner_role == "nuclear" else target
        owned = owner_role in MATCHING_ROLES and self.state.matching_pair.session_id(owner_role) == session.session_id
        object_text = f"ID {editing_id}" if owned and editing_id is not None else "no inspected editing target"
        self.editing_summary.setText(f"Geometry editor · {session.display_name} ({owner_role}) · {object_text}")
        self.window.navigation.set_legend("association_review", message)
        display = self.window.matching_display
        population, scope = display.display_population(self.index)
        selected, dim, accepted = self.display_controls.effects(population, isolated, scope=scope)
        self.pick_ids = {} if dim else selected
        selected_id = target if self.focus_role == "cytoplasmic" else nucleus
        focus_id = (self.focus_role, selected_id) if selected_id is not None else None
        self.display_controls.summarize(self.index, population, focus_id, isolated, selected, dim,
                                        self.visibility["nuclear"].isChecked())
        self.renderer.render(layers, self.styles, self.index, True, marks, isolated,
                             selected=selected, background_alpha=dim, accepted=accepted,
                             highlight_opacities=self.window.matching_display.panel.highlight_opacities())
        display.present_viewer_selection(self.index, layers, self.pick_ids)
        display.population_changed.emit()
        label = target if focus == "cytoplasmic" else nucleus
        if focus and label is not None:
            focus_population(viewer, self.state, layers[focus], label)
