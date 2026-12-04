"""Bidirectional object inspection using disposable, read-only napari label layers."""
from napari.utils.colormaps import DirectLabelColormap
from qtpy.QtCore import QSignalBlocker, Signal
from qtpy.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QWidget

from .display_names import session_label
from .collapsible_section import CollapsibleSection
from .mask_selection import pick_world_label
from .matching_appearance import lock_labels
from .matching_inspection import focus_population
from .matching_pair import MATCHING_LAYER
from .nuclear_matching import CLASSES
from .nuclear_pairs import SIDES
from .nuclear_quantification import object_rows
from .visual_components import action, note


def combo(items):
    widget = QComboBox()
    widget.addItems(items)
    widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(8)
    return widget


def number(maximum=1., decimals=3):
    widget = QDoubleSpinBox()
    widget.setRange(0., maximum)
    widget.setDecimals(decimals)
    widget.setSingleStep(.05)
    return widget


def choices(widget, items, selected):
    with QSignalBlocker(widget):
        widget.clear()
        for text, value in items:
            widget.addItem(text, value)
        index = widget.findData(selected)
        widget.setCurrentIndex(index if index >= 0 else 0)


class NuclearExplorer(QWidget):
    selection_changed = Signal()

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.viewer = window.embedding.viewer
        self.state = window.project_state
        self.dashboard_population = None
        self.dashboard_exact = None
        self.layers = {}
        self.shown = {}
        self.layer_key = self.pair = None
        self.previous_layer = None
        layout = QFormLayout(self)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.direction = combo(["Reference", "Target"])
        self.classes = combo(["All", *CLASSES])
        self.review = combo(["All", "Not reviewed", "Requires review", "Matched", "Unmatched", "Rejected", "Unresolved"])
        self.metric = combo(["IoU", "Dice", "Reference overlap", "Target overlap"])
        self.minimum = number()
        self.isolate = QCheckBox("Isolate object and candidates")
        self.objects, self.candidates = combo([]), combo([])
        self.detail = note()
        self.focus = action("Go to selected nucleus", "focus", "inspection")
        self.jump = action("Inspect opposite candidate", "focus", "inspection")
        self.edit = action("Edit selected nucleus…", "paint", "analysis")
        self.focus.setToolTip("Center the viewer on an occupied voxel of the selected object.")
        self.jump.setToolTip("Switch populations and inspect the selected intersecting candidate.")
        self.edit.setToolTip("Open this object's owning session in Proofreading.")
        self.isolate.setToolTip("Show only the selected nucleus and candidates passing the display controls.")
        for title, widget in (("Navigate and pick by", self.direction), ("Object", self.objects),
                              ("Overlapping candidates", self.candidates)):
            layout.addRow(title, widget)
        layout.addRow(self.detail)
        for button in (self.focus, self.jump, self.isolate, self.edit):
            layout.addRow(button)
        filters = CollapsibleSection("nuclear_explorer_filters", "Population filters", expanded=False)
        self.filter_form = QFormLayout()
        self.filter_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for title, widget in (("Automatic class", self.classes), ("Reference review status", self.review),
                              ("Display metric", self.metric), ("Minimum displayed fraction", self.minimum)):
            self.filter_form.addRow(title, widget)
        filters.set_content_layout(self.filter_form)
        layout.addRow(filters)
        appearance = CollapsibleSection("nuclear_explorer_appearance", "Mask appearance", expanded=False)
        appearance_form = QFormLayout()
        appearance_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        appearance.set_content_layout(appearance_form)
        layout.addRow(appearance)
        self.visibility, self.opacity, self.colors = {}, {}, {}
        for side, color in zip(SIDES, ("cyan", "magenta"), strict=True):
            visible = self.visibility[side] = QCheckBox(f"Show {side} masks")
            visible.setChecked(True)
            opacity = self.opacity[side] = number()
            opacity.setValue(.45)
            hue = self.colors[side] = combo(["cyan", "magenta", "yellow", "lime", "white", "orange"])
            hue.setCurrentText(color)
            appearance_form.addRow(visible)
            appearance_form.addRow(f"{side.title()} opacity", opacity)
            appearance_form.addRow(f"{side.title()} color", hue)
        self.controls = dict(direction=(self.direction, "currentIndex"), classes=(self.classes, "currentIndex"),
                             review=(self.review, "currentIndex"), metric=(self.metric, "currentIndex"),
                             minimum=(self.minimum, "value"), isolate=(self.isolate, "isChecked"))
        for side in SIDES:
            self.controls.update({f"{side}_visible": (self.visibility[side], "isChecked"),
                                  f"{side}_opacity": (self.opacity[side], "value"),
                                  f"{side}_color": (self.colors[side], "currentIndex")})
        self.defaults = self.preferences()
        for widget, prop in self.controls.values():
            getattr(widget, {"currentIndex": "currentIndexChanged", "value": "valueChanged", "isChecked": "toggled"}[prop]).connect(self._change)
        self.objects.currentIndexChanged.connect(self._select)
        self.candidates.currentIndexChanged.connect(self._details)
        self.focus.clicked.connect(self._focus)
        self.jump.clicked.connect(self._opposite)
        self.edit.clicked.connect(self._edit)

    def set_review_stage(self, reviewing):
        # Keep the review-status filter accessible when it already limits the population.
        self.filter_form.setRowVisible(self.review, reviewing or self.review.currentIndex() > 0)

    def preferences(self):
        return {key: getattr(widget, prop)() for key, (widget, prop) in self.controls.items()}

    def _change(self):
        if self.pair:
            self.pair.display.update(self.preferences())
            self.window._mark_project_dirty()
            self.refresh()

    @property
    def side(self):
        return SIDES[self.direction.currentIndex()]

    def bind(self, pair, grid, checks):
        inputs = tuple(check.input for check in checks)
        key = (pair.association_id, grid, inputs) if pair and all(inputs) else None
        if key != self.layer_key or any(layer not in self.viewer.layers for layer in self.layers.values()):
            self.release()
            if key:
                self.layer_key = key
                self.previous_layer = self.viewer.layers.selection.active
                self.window.mask_display.suspend(keep_hidden=True)
                for side, source in zip(SIDES, inputs, strict=True):
                    layer = self.viewer.add_labels(source.labels, name=f"Nuclear association · {side} · "
                                                   f"{session_label(self.state, self.state.sessions[source.owner.session_id])}",
                                                   scale=grid.spacing_zyx_um, translate=grid.translation_zyx_um,
                                                   units=("µm",)*3, blending="additive",
                                                   metadata={MATCHING_LAYER: side, "association_id": pair.association_id,
                                                             "source_revision": source.owner})
                    lock_labels(layer)
                    self.layers[side] = layer
                    layer.events.visible.connect(self._layer_appearance)
                    layer.events.opacity.connect(self._layer_appearance)
                self.viewer.mouse_drag_callbacks.append(self._pick)
        if self.pair is not pair:
            self.pair = pair
            prefs = self.defaults | (pair.display if pair else {})
            for key, (widget, prop) in self.controls.items():
                with QSignalBlocker(widget):
                    getattr(widget, {"currentIndex": "setCurrentIndex", "value": "setValue",
                                     "isChecked": "setChecked"}[prop])(prefs[key])
        self.refresh()

    def _layer_appearance(self, event):
        layer = event.source
        side = layer.metadata[MATCHING_LAYER]
        if event.type == "visible":
            with QSignalBlocker(self.visibility[side]):
                self.visibility[side].setChecked(layer.visible)
        else:
            with QSignalBlocker(self.opacity[side]):
                self.opacity[side].setValue(layer.opacity)
        preferences = self.preferences()
        if self.pair and any(self.pair.display.get(k) != v for k, v in preferences.items()):
            self.pair.display.update(preferences)
            self.window._mark_project_dirty()

    def release(self):
        if self._pick in self.viewer.mouse_drag_callbacks:
            self.viewer.mouse_drag_callbacks.remove(self._pick)
        for layer in self.layers.values():
            layer.events.visible.disconnect(self._layer_appearance)
            layer.events.opacity.disconnect(self._layer_appearance)
            if layer in self.viewer.layers:
                self.viewer.layers.remove(layer)
        if self.layers:
            self.window.mask_display.resume()
            if self.previous_layer is not None and self.previous_layer in self.viewer.layers:
                self.viewer.layers.selection.active = self.previous_layer
        self.previous_layer = None
        self.layers.clear()
        self.layer_key = self.pair = None
        self.shown.clear()
        self.links = []
        self.edges = []
        self.by_side = {side: set() for side in SIDES}
        for widget in (self.objects, self.candidates):
            with QSignalBlocker(widget):
                widget.clear()

    def refresh(self):
        pair = self.pair
        current = self.state.nuclear_pairs.current(pair)
        self.links = []
        self.by_side = {side: set() for side in SIDES}
        rows = []
        if current:
            objects = object_rows(pair)
            edges = pair.result["candidates"]
            field = ("iou", "dice", "reference_fraction", "target_fraction")[self.metric.currentIndex()]
            refs = {r["label_id"] for r in objects["reference"] if self.review.currentIndex() == 0
                    or r["review_status"] == self.review.currentText()}
            self.links = [e for e in edges if e[field] >= self.minimum.value() and e["reference_id"] in refs]
            linked = {e[f"{self.side}_id"] for e in self.links}
            filtered = self.minimum.value() > 0 or (self.side == "target" and self.review.currentIndex() > 0)
            rows = [r for r in objects[self.side] if (not filtered or r["label_id"] in linked)
                    and (self.side != "reference" or r["label_id"] in refs)
                    and (not self.classes.currentIndex() or self.classes.currentText() == r["classification"])]
            self.by_side[self.side] = {r["label_id"] for r in rows}
            opposite = SIDES[1-self.direction.currentIndex()]
            self.by_side[opposite] = {e[f"{opposite}_id"] for e in self.links if e[f"{self.side}_id"] in self.by_side[self.side]}
            if not any((filtered, self.classes.currentIndex(), self.review.currentIndex())):
                self.by_side[opposite] = set(pair.result[opposite])
        if current and self.dashboard_population is not None:
            side, ids, *views = self.dashboard_population
            if side == "relationships":
                self.links = [e for e in edges if (e["reference_id"], e["target_id"]) in ids]
                self.by_side = {s: {edge[i] for edge in ids} for i, s in enumerate(SIDES)}
            elif side == "both":
                self.links = edges
                self.by_side = {s: set(pair.result[s]) for s in SIDES}
            else:
                opposite = "target" if side == "reference" else "reference"
                self.links = [e for e in edges if e[side + "_id"] in ids]
                self.by_side = {side: ids, opposite: {e[opposite + "_id"] for e in self.links}}
                if views == ["Reviewed"] and self.dashboard_exact is None:
                    field = "reviewed_target_id"
                    self.by_side[opposite] = {
                        row[field] if side == "reference" else row["label_id"]
                        for row in objects["reference"] if row[field] is not None
                        and (row["label_id"] if side == "reference" else row[field]) in ids
                    }
            rows = [r for r in objects[self.side] if r["label_id"] in self.by_side[self.side]]
        if current and self.dashboard_exact is not None:
            self.by_side = self.dashboard_exact
            rows = [r for r in objects[self.side] if r["label_id"] in self.by_side[self.side]]
        selection = pair.display.get(self.side + "_id") if pair else None
        choices(self.objects, ((f"#{r['label_id']} · {r['classification']}", r["label_id"]) for r in rows), selection)
        if (pair and self.dashboard_population is None and self.dashboard_exact is None
                and self.side + "_id" in pair.display and selection is None):
            with QSignalBlocker(self.objects):
                self.objects.setCurrentIndex(-1)
        self._select()

    def _select(self):
        label = self.objects.currentData()
        side, opposite = self.side, SIDES[1-self.direction.currentIndex()]
        if self.pair and label is not None and self.dashboard_population is None and self.dashboard_exact is None:
            self.pair.display[side + "_id"] = label
        self.edges = [e for e in self.links if e[side + "_id"] == label]
        choices(self.candidates, ((f"#{e[opposite+'_id']} · IoU {e['iou']:.3f}", e[opposite+"_id"]) for e in self.edges),
                self.candidates.currentData())
        allowed = dict(self.by_side)
        if self.isolate.isChecked() and self.dashboard_population is None and self.dashboard_exact is None:
            allowed = {side: {label} if label is not None else set(), opposite: {e[opposite+"_id"] for e in self.edges}}
        for role, layer in self.layers.items():
            color = self.colors[role].currentText()
            labels = allowed[role]
            current = self.state.nuclear_pairs.current(self.pair)
            self.shown[role] = labels if current else None
            mapping = {None: "transparent" if current else color, 0: "transparent"}
            mapping.update(dict.fromkeys(labels, color))
            layer.colormap = DirectLabelColormap(color_dict=mapping)
            inspecting_pairs = self.dashboard_population and self.dashboard_population[0] == "relationships"
            with layer.events.visible.blocker(self._layer_appearance), layer.events.opacity.blocker(self._layer_appearance):
                layer.visible = bool(inspecting_pairs) or self.visibility[role].isChecked()
                opacity = self.opacity[role].value()
                layer.opacity = (opacity or .45) if inspecting_pairs else opacity
        self._details()
        self.focus.setEnabled(label is not None)
        self.edit.setEnabled(label is not None)
        self.selection_changed.emit()

    def _details(self):
        index = self.candidates.currentIndex()
        edge = self.edges[index] if index >= 0 else None
        lines = []
        label = self.objects.currentData()
        if self.pair and label is not None and self.side == "reference":
            auto = self.pair.result["automatic"][label]
            lines.append(f"Automatic {auto['classification']} · {', '.join(auto['reasons']) or 'accepted overlap'}")
        if edge:
            reasons = ", ".join(edge["reasons"]) or "passes candidate criteria"
            lines.append(f"{edge['candidate_status']} · {reasons} · {edge['intersection_voxels']} shared voxels · "
                         f"Dice {edge['dice']:.3f} · distance {edge['distance_um']:.3g} µm")
        self.detail.setText("\n".join(lines) or ("No objects in this display selection." if label is None else "No visible intersecting candidates."))
        self.jump.setEnabled(edge is not None)

    def _focus(self):
        if self.side in self.layers and self.objects.currentData() is not None:
            focus_population(self.viewer, self.state, self.layers[self.side], self.objects.currentData())

    def _opposite(self):
        label = self.candidates.currentData()
        if label is not None:
            opposite = SIDES[1-self.direction.currentIndex()]
            self.pair.display[opposite+"_id"] = label
            self.classes.setCurrentIndex(0)
            self.direction.setCurrentIndex(SIDES.index(opposite))
            self.objects.setCurrentIndex(self.objects.findData(label))
            self._focus()

    def _pick(self, viewer, event):
        layer = self.layers.get(self.side)
        if event.button != 1 or event.modifiers or layer is None or not layer.visible or not layer.opacity:
            return
        label = pick_world_label(layer, event.position, tuple(event.dims_displayed), event.view_direction,
                                 visible_ids=self.shown.get(self.side))
        i = self.objects.findData(int(label)) if label else -1
        if i >= 0:
            self.objects.setCurrentIndex(i)

    def _edit(self):
        if not self.state.nuclear_pairs.current(self.pair):
            return
        label = self.objects.currentData()
        owner = self.pair.sessions[self.direction.currentIndex()]
        self.window._select_session(owner)
        if self.state.active_session_id != owner:
            return
        self._focus()
        self.window.set_workflow("proofreading", transfer_inspection=False)
        self.window.mask_display.show("filtered")
        layer = self.window.mask_display.layers.get("filtered")
        if layer is not None and self.state.owns_mask_layer(layer):
            self.viewer.layers.selection.active = layer
            self.window.viewer_toolbar.activate_tool("review")
            self.window.mask_selection.restore_selection(layer, label)
