"""Temporary calibrated label layers for a common reference and its selected targets."""

from collections import defaultdict

from napari.utils.colormaps import DirectLabelColormap
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QFormLayout, QHBoxLayout, QWidget

from .mask_selection import pick_world_label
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
                        "association_id": result.identity,
                    },
                )
                lock_labels(layer)
                self.layers[owner] = layer
            for edge in result.relationships:
                self.edges[edge["reference_id"]].append(edge)
            self.viewer.mouse_drag_callbacks.append(self.pick)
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
        refs = {r} if self.isolate.isChecked() else self.scope
        allowed = defaultdict(set)
        if refs is not None:
            allowed[self.result.reference] = refs
            for label in refs:
                for e in self.edges.get(label, ()):
                    allowed[e["target_session_id"]].add(e["target_id"])
        for key, layer in self.layers.items():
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
            for t in self.result.targets:
                row = self.result.master[r][t]
                lines.append(
                    f"{self.result.provenance['targets'][t]['name']} · {row['automatic']} · "
                    f"automatic #{row['automatic_target'] or '—'} · reviewed {row['reviewed']} "
                    f"#{row['reviewed_target'] or '—'}"
                )
            for edge in self.edges.get(r, ()):
                if (edge["target_session_id"], edge["target_id"]) == (owner, label):
                    lines.append(
                        f"Intersection {edge['intersection_um3']:.4g} µm³ · reference fraction "
                        f"{edge['reference_fraction']:.4g}"
                        + (f" · IoU {edge['iou']:.4g}" if "iou" in edge else "")
                    )
        self.detail.setText("\n".join(lines) or "No reference nuclei in the display selection.")

    def pick(self, viewer, event):
        owner = self.population.currentData()
        layer = self.layers.get(owner)
        if layer is None or event.button != 1 or event.modifiers or not layer.visible or not layer.opacity:
            return
        label = pick_world_label(
            layer,
            event.position,
            tuple(event.dims_displayed),
            event.view_direction,
            visible_ids=self.shown.get(owner),
        )
        if label:
            ref = (
                label
                if owner == self.result.reference
                else next(
                    (
                        r
                        for r, edges in self.edges.items()
                        if (self.scope is None or r in self.scope)
                        and any(e["target_session_id"] == owner and e["target_id"] == label for e in edges)
                    ),
                    None,
                )
            )
            if ref is not None and self.reference.findData(int(ref)) >= 0:
                self.reference.setCurrentIndex(self.reference.findData(int(ref)))
                self.objects.setCurrentIndex(self.objects.findData(int(label)))
            else:
                self.detail.setText(
                    f"Target #{label} has no candidate relationship in this reference selection."
                )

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
        if self.pick in self.viewer.mouse_drag_callbacks:
            self.viewer.mouse_drag_callbacks.remove(self.pick)
        for layer in self.layers.values():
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
