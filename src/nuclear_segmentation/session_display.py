"""Display preferences for session-owned napari Labels layers."""
from __future__ import annotations

import numpy as np
from dataclasses import dataclass
from napari.utils.colormaps import DirectLabelColormap
from qtpy.QtCore import QObject, Signal

from .geometry_edit import effective_masks


@dataclass
class MaskPopulation:
    record: dict
    title: str
    key: str
    revision: object
    colormap: object
    layer: object
    layers: dict
    selected_layers: tuple
    active_layer: object


class SessionMaskDisplay(QObject):
    """Apply display settings to the current generation of session-owned layers."""

    changed = Signal()
    status = Signal(str)
    population_changed = Signal(str)

    _keys = {
        "before": "nucytoseg_before_editing",
        "edited": "nucytoseg_edited_segmentation",
        "raw": "nucytoseg_raw_segmentation",
        "filtered": "nucytoseg_filtered_segmentation",
        "roi": "nucytoseg_scientific_roi",
    }

    def __init__(self, viewer, state, selection, parent=None, *, ensure_comparison=None):
        super().__init__(parent)
        self.viewer = viewer
        self.ensure_comparison = ensure_comparison
        self.state = state
        self.selection = selection
        self.layers = {}
        self._syncing = False
        self.suspended = False
        self._keep_hidden = False
        self._population = None
        viewer.layers.events.inserted.connect(self._inserted)
        viewer.layers.events.removed.connect(self._removed)

    @property
    def preferences(self):
        return self.state.active_session.display_state

    def _inserted(self, event):
        layer = event.value
        if not self.state.owns_mask_layer(layer):
            return
        role = next((key for key, flag in self._keys.items() if layer.metadata.get(flag)), None)
        if role is None or role in self.layers:
            return
        self.layers[role] = layer
        layer.events.visible.connect(self._appearance_changed)
        layer.events.opacity.connect(self._appearance_changed)
        self._restore_layer(role, layer)
        if self._population is not None and role != "roi":
            self._population.layers[layer] = self._layer_display(layer)
            self._enforce_population()

    def _removed(self, event):
        for role, layer in tuple(self.layers.items()):
            if layer is event.value:
                self._disconnect(layer)
                del self.layers[role]
                if self._population is not None and self._population.layer is layer:
                    self.clear_population()

    def _disconnect(self, layer):
        layer.events.visible.disconnect(self._appearance_changed)
        layer.events.opacity.disconnect(self._appearance_changed)

    def _appearance_changed(self, event):
        layer = event.source
        if self._syncing or not self.state.owns_mask_layer(layer):
            return
        role = next(key for key, value in self.layers.items() if value is layer)
        if self._population is not None and role != "roi":
            if event.type == "visible":
                self._enforce_population()
            return
        if self.suspended and event.type == "visible":
            if self._keep_hidden and layer.visible:
                layer.visible = False
            return
        settings = self.preferences.setdefault(role, {})
        settings[event.type] = getattr(layer, event.type)
        if event.type == "visible" and role != "roi":
            selected_target = self._mode() == "selected" and role == self.preferences["selected_layer"]
            if not selected_target:
                for key in ("raw", "edited", "before", "filtered"):
                    other = self.layers.get(key)
                    if other is not None:
                        self.preferences.setdefault(key, {})["visible"] = other.visible
                        other.show_selected_label = False
                self.preferences["mode"] = "custom"
            self._status()
        self.changed.emit()

    def _default_mode(self):
        # An outdated filter on the same geometry is still a useful read-only view.
        # Only ProjectState.proofreading_ids may seed a retained edit.
        if self.state.proofreading_ids is not None:
            return "filtered"
        session = self.state.active_session
        record = session.filtering_result
        if (session.segmentation_is_current and record is not None and session.roi_grid_compatible
                and record.get("geometry_revision") == session.geometry_revision):
            return "filtered"
        return "raw"

    def _mode(self):
        return self.preferences.get("mode", self._default_mode())

    def _restore_layer(self, role, layer):
        settings = self.preferences.get(role, {})
        mode = self._mode()
        self._syncing = True
        try:
            if "opacity" in settings and layer.opacity != settings["opacity"]:
                layer.opacity = settings["opacity"]
            if self._keep_hidden:
                layer.visible = False
                return
            if role == "roi":
                layer.visible = settings.get("visible", False)
                return
            selected = (mode == "selected" and self.preferences.get("selected_layer") == role
                        and self.preferences.get("geometry_revision") == self.state.active_session.geometry_revision)
            if selected and layer.selected_label != self.preferences["selected_id"]:
                layer.selected_label = self.preferences["selected_id"]
            if layer.show_selected_label != selected:
                layer.show_selected_label = selected
            if mode == "custom":
                layer.visible = settings.get("visible", role == "raw")
            elif mode == "selected":
                layer.visible = selected and settings.get("visible", True)
            else:
                layer.visible = mode == role
        finally:
            self._syncing = False

    def suspend(self, *, keep_hidden=False):
        self.clear_population()
        self.suspended = True
        self._keep_hidden = keep_hidden
        for layer in self.layers.values():
            layer.visible = False

    def resume(self):
        self.suspended = False
        self._keep_hidden = False
        self.sync(restore_selection=True)

    def sync(self, *, restore_selection=False):
        if self.suspended:
            return
        if self._population:
            population = self._population
            if (self._current_population(population.key, population.record)
                    and population.revision == self.state.session_revision()
                    and self.state.owns_mask_layer(population.layer)
                    and population.layer in self.viewer.layers):
                self._enforce_population()
                return
            self.clear_population(restore=False)
        mode = self._mode()
        filtered = self.layers.get("filtered")
        retained = self.state.proofreading_ids or ()
        if mode == "selected":
            role = self.preferences["selected_layer"]
            label = self.preferences["selected_id"]
            if (self.preferences["geometry_revision"] != self.state.active_session.geometry_revision
                    or (role == "filtered" and label not in retained)):
                self.preferences["mode"] = self._default_mode()
        self.selection.invalidate_stale_selections()
        if filtered is not None:
            selected = self.selection.label_for_layer(filtered)
            if selected is not None and selected not in retained:
                self.selection.clear_selection(filtered)
        if self._mode() == "edited" and "edited" not in self.layers:
            self.preferences["mode"] = "raw"
        if self._mode() == "before" and "before" not in self.layers:
            self.preferences["mode"] = self._default_mode()
        if self._mode() == "filtered" and self._default_mode() == "raw":
            self.preferences["mode"] = "raw"
        for role, layer in self.layers.items():
            if self.state.owns_mask_layer(layer):
                self._restore_layer(role, layer)
        mode = self._mode()
        saved_selection = ((mode == "edited" or (mode == "filtered" and self.preferences.get("selected_id") in retained)) and self.preferences.get("selected_layer") == mode
                           and self.preferences.get("geometry_revision") == self.state.active_session.geometry_revision)
        if restore_selection and (mode == "selected" or saved_selection):
            layer = self.layers.get(self.preferences["selected_layer"])
            label = self.preferences["selected_id"]
            if (layer is not None and layer.visible and self.state.owns_mask_layer(layer)
                    and self.selection.label_for_layer(layer) != label):
                self.selection.restore_selection(layer, label)
        self._status()

    def _status(self):
        mode = self._mode()
        if "raw" not in self.layers:
            message = "No segmentation mask layer is available."
        elif mode == "selected":
            role = self.preferences["selected_layer"]
            layer = self.layers.get(role)
            visibility = "" if layer is not None and layer.visible else " · hidden"
            message = f"Selected only: Mask ID {self.preferences['selected_id']} ({role}){visibility}."
        elif mode == "custom":
            names = {"edited": "complete geometry (diagnostic)", "before": "filtered before editing (historical)"}
            visible = [names.get(role, role) for role in ("raw", "edited", "before", "filtered")
                       if role in self.layers and self.layers[role].visible]
            message = "Visible masks: " + (" and ".join(visible) if visible else "none") + "."
        else:
            message = {"raw": "Showing all raw segmentation masks.", "edited": "Showing complete committed geometry (diagnostic).",
                       "before": "Filtered — Before Editing (Outdated)",
                       "filtered": "Showing all retained masks."}[mode]
        self.status.emit(message)

    @property
    def population_title(self):
        return self._population.title if self._population else ""

    def check_population(self, *_):
        if self._population is not None:
            self.sync()

    def _current_population(self, key, record):
        if key == "total":
            return self.state.segmentation_is_current and record is self.state.segmentation_result
        return self.state.filtering_is_current and record is self.state.filtering_result

    @staticmethod
    def _layer_display(layer):
        return layer.visible, layer.opacity, layer.show_selected_label, layer.selected_label

    def _enforce_population(self):
        self._syncing = True
        try:
            for role, layer in self.layers.items():
                if role != "roi":
                    visible = layer is self._population.layer
                    if layer.visible != visible:
                        layer.visible = visible
        finally:
            self._syncing = False

    def inspection_layers(self):
        return (layer for role, layer in self.layers.items()
                if role in ("raw", "filtered", "edited", "before") and self.state.owns_mask_layer(layer))

    def measured_layer(self, label, record):
        """Resolve the exact published geometry before changing the display."""
        if self.suspended or not self._current_population("retained", record):
            raise ValueError("The current session masks are unavailable.")
        segmentation = self.state.segmentation_result
        if label in record["retained_ids"]:
            role, expected = "filtered", record["filtered_masks"]
        else:
            expected = effective_masks(segmentation)
            role = "edited" if segmentation.get("edited_masks") is not None else "raw"
            if role == "edited" and self.ensure_comparison:
                self.ensure_comparison(role)
        layer = self.layers.get(role)
        if not self.state.owns_mask_layer(layer) or layer.data is not expected:
            raise ValueError("The displayed mask geometry has changed. Refresh the measurements.")
        return role, layer

    def reveal_measured_layer(self, role, layer, label):
        ids = self.selection.inspection_ids
        if self._population and (self._population.layer is not layer or (ids is not None and label not in ids)):
            self.clear_population()
        if not layer.visible or (layer.show_selected_label and layer.selected_label != label):
            self.show(role)
        if layer.opacity == 0:
            layer.opacity = .45
        self.viewer.layers.selection.active = layer

    def show_population(self, title, key, record):
        """Render an inspection population over an existing calibrated labels layer."""
        if self.suspended or not self._current_population(key, record):
            return
        if self._population and self._population.title == title:
            self.clear_population()
            return
        segmentation = self.state.segmentation_result
        geometry = "edited" if segmentation.get("edited_masks") is not None else "raw"
        selected_layers = tuple(self.viewer.layers.selection)
        active_layer = self.viewer.layers.selection.active
        if geometry == "edited" and key != "retained" and self.ensure_comparison:
            self.ensure_comparison("edited")
        layer = self.layers.get("filtered" if key == "retained" else geometry)
        if layer is None or not self.state.owns_mask_layer(layer):
            return
        frame = record.get("properties")
        if key == "total":
            ids = None
        elif key == "retained":
            ids = record["retained_ids"]
        elif frame is None or (key != "excluded" and key not in frame):
            return
        elif key == "excluded":
            ids = frame.index.difference(record["retained_ids"])
        else:
            ids = frame.index[frame[key].astype(bool)]
        ids = None if ids is None else frozenset(map(int, ids))
        previous = self._population
        if previous is not None:
            previous.layer.colormap = previous.colormap
        original = layer.colormap
        self._population = MaskPopulation(
            record, title, key, self.state.session_revision(), original, layer,
            previous.layers if previous else {
                item: self._layer_display(item) for role, item in self.layers.items() if role != "roi"
            },
            previous.selected_layers if previous else selected_layers,
            previous.active_layer if previous else active_layer,
        )
        self._syncing = True
        try:
            layer.show_selected_label = False
            if ids is not None:
                labels = np.asarray(tuple(ids), dtype=layer.data.dtype)
                colors = original.map(labels) if len(labels) else ()
                color_dict = {int(label): tuple(color) for label, color in zip(labels, colors, strict=True)}
                layer.colormap = DirectLabelColormap(color_dict={**color_dict, None: "transparent", 0: "transparent"})
        finally:
            self._syncing = False
        self._enforce_population()
        self.selection.set_inspection_population(layer, ids)
        self.viewer.layers.selection.active = layer
        count = segmentation.get("edited_object_count", segmentation["object_count"]) if ids is None else len(ids)
        self.status.emit(f"Display filter · {title} · {count:,} objects")
        self.population_changed.emit(title)

    def clear_population(self, *, restore=True):
        if self._population is None:
            return
        population = self._population
        self.selection.set_inspection_population()
        self._population = None
        self._syncing = True
        try:
            if population.layer in self.viewer.layers:
                population.layer.colormap = population.colormap
            if restore and population.revision == self.state.session_revision():
                for layer, (visible, opacity, selected_only, selected) in population.layers.items():
                    if layer in self.viewer.layers and self.state.owns_mask_layer(layer):
                        layer.selected_label = selected
                        layer.show_selected_label = selected_only
                        layer.opacity = opacity
                        layer.visible = visible
                selection = self.viewer.layers.selection
                selection.clear()
                if population.active_layer in self.viewer.layers:
                    selection.active = population.active_layer
                else:
                    selection.update(item for item in population.selected_layers if item in self.viewer.layers)
        finally:
            self._syncing = False
        if restore:
            self._status()
        self.population_changed.emit("")

    def show(self, mode):
        if self.suspended:
            return
        self.clear_population()
        if mode == "filtered" and (self._default_mode() != "filtered" or "filtered" not in self.layers):
            self.status.emit(f"Calculate current filtering results to show retained masks. Current display: {self._mode()}.")
            return
        if mode == "selected":
            layer = self.selection.selected_layer
            label = self.selection.selected_mask_id
            role = next((key for key in ("raw", "edited", "filtered") if self.layers.get(key) is layer), None)
            if layer is None or label is None or role is None or not self.state.owns_mask_layer(layer):
                self.status.emit("Select a segmentation mask with Review / Select first.")
                return
            self.preferences.update(selected_layer=role, selected_id=int(label),
                                    geometry_revision=self.state.active_session.geometry_revision)
        for key in ("raw", "edited", "before", "filtered"):
            self.preferences.get(key, {}).pop("visible", None)
        previous_mode = self._mode()
        self.preferences["mode"] = mode
        if mode == "filtered" and previous_mode == "selected":
            self.selection.clear_selection(self.layers["filtered"])
        self.sync()
        if mode in ("raw", "edited", "before", "filtered") and mode in self.layers:
            self.viewer.layers.selection.active = self.layers[mode]
        self.changed.emit()

    def selection_cleared(self, layer):
        if self._population is not None:
            return
        if not self.suspended and self._mode() in ("edited", "filtered") and layer is self.layers.get(self._mode()):
            self.preferences.pop("selected_id", None)
            self.preferences.pop("selected_layer", None)
        if self._mode() == "selected" and self.layers.get(self.preferences["selected_layer"]) is layer:
            role = self.preferences["selected_layer"]
            self.show(self._default_mode() if role == "filtered" else role)

    def selection_changed(self, layer, label):
        if self._population is not None:
            return
        mode = self._mode()
        if (not self.suspended and mode in ("edited", "filtered") and label is not None
                and layer is self.layers.get(mode) and self.state.owns_mask_layer(layer)):
            self.preferences.update(selected_id=int(label), selected_layer=mode,
                                    geometry_revision=self.state.active_session.geometry_revision)
        if (not self.suspended and label is not None and self._mode() == "selected"
                and self.layers.get(self.preferences["selected_layer"]) is layer
                and self.state.owns_mask_layer(layer) and layer.show_selected_label
                and label != self.preferences["selected_id"]):
            self.preferences["selected_id"] = int(label)
            layer.selected_label = int(label)
            self._status()
            self.changed.emit()

    def dispose(self):
        self.clear_population(restore=False)
        self.viewer.layers.events.inserted.disconnect(self._inserted)
        self.viewer.layers.events.removed.disconnect(self._removed)
        for layer in self.layers.values():
            self._disconnect(layer)
        self.layers.clear()
