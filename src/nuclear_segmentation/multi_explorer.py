"""Temporary calibrated label layers for a common reference and its selected targets."""

from collections import defaultdict

from napari.utils.colormaps import DirectLabelColormap
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QFormLayout, QHBoxLayout, QWidget

from .mask_selection import pick_population, plain_viewer_click
from .matching_appearance import lock_labels
from .matching_inspection import focus_population
from .matching_pair import MATCHING_LAYER, matching_grid
from .nuclear_explorer import choices, combo, number
from .visual_components import action, note


class IntegratedExplorer(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.viewer = panel.window.embedding.viewer
        self.layers = {}
        self.result = None
        self.inspected = None
        self.edges = defaultdict(list)
        self.reference = combo([])
        self.population = combo([])
        self.objects = combo([])
        self.visible = QCheckBox("Show population")
        self.opacity = number()
        self.color = combo(["cyan", "magenta", "yellow", "lime", "orange", "white"])
        self.isolate = QCheckBox("Isolate reference")
        self.isolate.setToolTip("Show the selected reference and its component candidates.")
        self.detail = note()
        self.focus = action("Go to selected mask", "focus", "inspection")
        self.edit = action("Edit selected session mask", "paint", "analysis")
        self.focus.clicked.connect(self.focus_object)
        self.edit.clicked.connect(self.edit_object)
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for title, widget in (
            ("Reference nucleus", self.reference),
            ("Inspect / pick population", self.population),
            ("Object in population", self.objects),
            ("Layer color", self.color),
            ("Layer opacity", self.opacity),
        ):
            form.addRow(title, widget)
        nav = QHBoxLayout()
        for title, step in (("Previous", -1), ("Next", 1)):
            button = action(title, "select")
            button.setToolTip(title + " reference nucleus")
            button.clicked.connect(lambda checked=False, step=step: self.reference.setCurrentIndex(
                max(0, min(self.reference.count() - 1, self.reference.currentIndex() + step))))
            nav.addWidget(button)
        form.addRow(nav)
        for widget in (self.visible, self.isolate, self.detail, self.focus, self.edit):
            form.addRow(widget)
        self.population.currentIndexChanged.connect(self.update_controls)
        self.reference.currentIndexChanged.connect(self.show_objects)
        self.objects.currentIndexChanged.connect(self.describe)
        self.visible.toggled.connect(self.appearance)
        self.color.currentIndexChanged.connect(self.appearance)
        self.opacity.valueChanged.connect(self.appearance)
        self.isolate.toggled.connect(self.appearance)
        self.shown = {}
        self.scope = None

    def bind(self, result, ids=None):
        if result is not None and self.result is result:
            labels = [(self.panel.label(k), k) for k in self.layers]
            if labels != [(self.population.itemText(i), self.population.itemData(i)) for i in range(self.population.count())]:
                choices(self.population, labels, self.population.currentData())
                for text, key in labels:
                    self.layers[key].name = "Multi-marker · " + text
                self.describe()
        if self.result is result and self.scope == ids:
            return
        if self.result is not result:
            self.release()
            self.result = result
            if result is None:
                return
            state = self.panel.state
            grid = matching_grid(state)
            self.previous = self.viewer.layers.selection.active
            self.panel.window.mask_display.suspend(keep_hidden=True)
            for owner in (result.reference, *result.targets):
                if owner != result.reference and result.provenance["targets"][owner]["validity"] != "Current":
                    continue
                session = state.sessions[owner]
                layer = self.viewer.add_labels(
                    session.filtering_result["filtered_masks"],
                    name=f"Multi-marker · {self.panel.label(owner)}",
                    scale=grid.spacing_zyx_um,
                    translate=grid.translation_zyx_um,
                    units=("µm",) * 3,
                    blending="additive",
                    metadata={
                        MATCHING_LAYER: "multi_marker",
                        "source_session_id": owner,
                        "source_revision": state.session_revision(owner),
                        "association_id": result.identity,
                    },
                )
                lock_labels(layer)
                self.layers[owner] = layer
                layer.events.visible.connect(self._layer_appearance)
                layer.events.opacity.connect(self._layer_appearance)
            for edge in result.relationships:
                self.edges[edge["reference_id"]].append(edge)
            self.viewer.mouse_drag_callbacks.append(self._click)
            choices(
                self.population, [(self.panel.label(k), k) for k in self.layers], result.reference
            )
            with QSignalBlocker(self.isolate):
                self.isolate.setChecked(bool(state.multi.active.display.get("isolate", False)))
        self.scope = ids
        if result:
            choices(
                self.reference,
                [(f"#{i}", i) for i in result.master if ids is None or i in ids],
                self.reference.currentData(),
            )
            self.update_controls()

    def update_controls(self):
        if not self.result:
            return
        owner = self.population.currentData()
        if owner not in self.layers:
            return
        color, opacity, visible = self.style(owner)
        for widget, setter, value in (
            (self.color, "setCurrentText", color),
            (self.opacity, "setValue", opacity),
            (self.visible, "setChecked", visible),
        ):
            with QSignalBlocker(widget):
                getattr(widget, setter)(value)
        self.show_objects()

    def style(self, owner):
        i = list(self.layers).index(owner)
        defaults = [self.color.itemText(i % self.color.count()), 0.65, True]
        return self.panel.state.multi.active.display.get("layers", {}).get(owner, defaults)

    def _layer_appearance(self, event):
        layer = event.source
        owner = layer.metadata["source_session_id"]
        color, _, _ = self.style(owner)
        self.panel.state.multi.active.display.setdefault("layers", {})[owner] = [color, layer.opacity, layer.visible]
        self.panel.window._mark_project_dirty()
        self.update_controls()

    def appearance(self):
        if not self.result or self.population.currentData() not in self.layers:
            return
        prefs = self.panel.state.multi.active.display
        prefs.setdefault("layers", {})[self.population.currentData()] = [
            self.color.currentText(),
            self.opacity.value(),
            self.visible.isChecked(),
        ]
        prefs["isolate"] = self.isolate.isChecked()
        self.panel.window._mark_project_dirty()
        self.show_objects()

    def show_objects(self):
        if not self.result:
            return
        r = self.reference.currentData()
        owner = self.population.currentData()
        ids = (
            [r]
            if owner == self.result.reference and r is not None
            else [e["target_id"] for e in self.edges.get(r, ()) if e["target_session_id"] == owner]
        )
        choices(self.objects, [(f"#{i}", i) for i in ids], self.objects.currentData())
        refs = ({r} if r is not None else set()) if self.isolate.isChecked() else self.scope
        allowed = defaultdict(set)
        if refs is not None:
            allowed[self.result.reference] = refs
            for label in refs:
                for e in self.edges.get(label, ()):
                    allowed[e["target_session_id"]].add(e["target_id"])
        for key, layer in self.layers.items():
            with layer.events.visible.blocker(self._layer_appearance), layer.events.opacity.blocker(self._layer_appearance):
                color, layer.opacity, layer.visible = self.style(key)
            shown = None if refs is None else allowed[key]
            self.shown[key] = shown
            layer.colormap = DirectLabelColormap(
                color_dict={None: color if shown is None else "transparent", 0: "transparent"}
                | dict.fromkeys(shown or (), color)
            )
        self.describe()

    def describe(self):
        r = self.reference.currentData()
        owner, label = self.population.currentData(), self.objects.currentData()
        self.focus.setEnabled(label is not None)
        self.edit.setEnabled(label is not None)
        lines = []
        if self.result and r is not None:
            if label is not None:
                role = "Reference" if owner == self.result.reference else "Target"
                lines.append(f"{self.panel.label(owner)} · {role} #{label}")
            lines.append(f"{self.panel.label(self.result.reference)} · Reference #{r}")
            for t in self.result.targets:
                row = self.result.master[r][t]
                candidates = ", ".join(f"#{e['target_id']}" for e in self.edges.get(r, ())
                                       if e["target_session_id"] == t) or "—"
                lines.append(
                    f"{self.result.provenance['targets'][t]['name']} · {row['automatic']} · "
                    f"automatic #{row['automatic_target'] or '—'} · reviewed {row['reviewed']} "
                    f"#{row['reviewed_target'] or '—'} · candidates {candidates}"
                )
            for edge in self.edges.get(r, ()):
                if owner == self.result.reference or (edge["target_session_id"], edge["target_id"]) == (owner, label):
                    lines.append(
                        f"{self.panel.label(edge['target_session_id'])} #{edge['target_id']} · "
                        f"{edge['intersection_voxels']:,} shared voxels · {edge['intersection_um3']:.4g} µm³ · "
                        f"reference {edge['reference_fraction']:.1%}"
                        + (f" · target {edge['target_fraction']:.1%}" if "target_fraction" in edge else "")
                        + (f" · IoU {edge['iou']:.3f}" if "iou" in edge else "")
                    )
        elif label is not None and owner is not None:
            lines.append(f"{self.panel.label(owner)} · Target #{label} · No candidate relationship with a reference.")
        self.detail.setText("\n".join(lines) or "No reference nuclei in the display selection.")
        self._present_inspection()

    def _present_inspection(self):
        window = self.panel.window
        summary = self.panel.inspected_mask
        if self.inspected is not None:
            owner, label, reference = self.inspected
            layer = self.layers.get(owner)
            shown = self.shown.get(owner)
            if (layer is not None and layer.visible and layer.opacity
                    and (shown is None or label in shown)
                    and (owner, label, reference) == (self.population.currentData(), self.objects.currentData(),
                                                      self.reference.currentData())):
                summary.setText(self.detail.text())
                summary.show()
                window.mask_selection.present_external(self, layer, label)
                return
        self.inspected = None
        summary.clear()
        summary.hide()
        window.mask_selection.present_external(self)

    def _click(self, viewer, event):
        result = self.result
        if (yield from plain_viewer_click(event)) and result is self.result:
            self.pick(viewer, event)

    def pick(self, viewer, event):
        if self.result is None or event.button != 1 or event.modifiers:
            return
        picked = pick_population(self.layers, self.population.currentData(), viewer, event, self.shown)
        if not picked:
            self.inspected = None
            self._present_inspection()
            return
        owner, label = picked
        if owner == self.result.reference:
            reference = label
        else:
            refs = (self.reference.itemData(i) for i in range(self.reference.count()))
            eligible = [r for r in refs if any((e["target_session_id"], e["target_id"]) == (owner, label)
                                                for e in self.edges.get(r, ()))]
            previous = self.reference.currentData()
            reference = previous if previous in eligible else next(iter(eligible), None)
        with QSignalBlocker(self.population), QSignalBlocker(self.reference):
            self.population.setCurrentIndex(self.population.findData(owner))
            self.reference.setCurrentIndex(-1 if reference is None else self.reference.findData(reference))
        self.update_controls()
        with QSignalBlocker(self.objects):
            if reference is None:
                self.objects.addItem(f"#{label}", label)
            self.objects.setCurrentIndex(self.objects.findData(label))
        self.inspected = owner, label, reference
        self.describe()

    def focus_object(self):
        owner, label = self.population.currentData(), self.objects.currentData()
        if label is not None and owner in self.layers:
            focus_population(self.viewer, self.panel.state, self.layers[owner], label)

    def edit_object(self):
        owner, label = self.population.currentData(), self.objects.currentData()
        window = self.panel.window
        if label is None or owner not in self.layers:
            return
        current = self.result
        self.panel.refresh()
        if self.result is not current:
            return
        window._select_session(owner)
        if window.project_state.active_session_id == owner:
            window.set_workflow("proofreading", transfer_inspection=False)
            window.mask_display.show("filtered")
            layer = window.mask_display.layers.get("filtered")
            if layer is not None and window.project_state.owns_mask_layer(layer):
                self.viewer.layers.selection.active = layer
                window.viewer_toolbar.activate_tool("review")
                window.mask_selection.restore_selection(layer, label)

    def release(self):
        self.inspected = None
        self._present_inspection()
        if self._click in self.viewer.mouse_drag_callbacks:
            self.viewer.mouse_drag_callbacks.remove(self._click)
        for layer in self.layers.values():
            layer.events.visible.disconnect(self._layer_appearance)
            layer.events.opacity.disconnect(self._layer_appearance)
            if layer in self.viewer.layers:
                self.viewer.layers.remove(layer)
        if self.layers:
            self.panel.window.mask_display.resume()
            if self.previous in self.viewer.layers:
                self.viewer.layers.selection.active = self.previous
        self.previous = None
        self.layers.clear()
        self.shown.clear()
        self.result = None
        self.edges.clear()
        self.detail.clear()
        for combo in (self.population, self.reference, self.objects):
            with QSignalBlocker(combo):
                combo.clear()
