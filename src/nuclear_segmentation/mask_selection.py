"""Non-destructive 2D/3D mask selection for the NuCytoSeg Review tool."""
from __future__ import annotations

import numpy as np
from qtpy.QtCore import QObject, Signal
from qtpy.QtWidgets import QApplication

from .label_geometry import selected_bounds
from .matching_pair import MATCHING_LAYER


INTERNAL_HIGHLIGHT_KEY = "nucytoseg_selection_highlight"
HIGHLIGHT_COLOR = "#63d9d0"
HIGHLIGHT_OPACITY = 0.8


def bounded_highlight(layer, selected, bounds=None, *, padding=1):
    """Return a padded binary crop and its local-to-world transform."""
    data = layer.data[0] if layer.multiscale else layer.data
    if bounds is None:
        bounds = selected_bounds(data, selected)
    if bounds is None:
        return
    minimum, maximum = bounds
    slices = tuple(slice(int(low), int(high)) for low, high in zip(minimum, maximum))
    crop = np.pad((np.asarray(data[slices]) == selected).astype(np.uint8), padding)
    start = minimum.astype(float) - padding
    origin = np.asarray(layer.data_to_world(start), dtype=float)
    ndim = data.ndim
    identity = np.eye(ndim)
    linear = np.column_stack(
        [
            np.asarray(layer.data_to_world(start + identity[axis]), dtype=float)
            - origin
            for axis in range(ndim)
        ]
    )
    affine = np.eye(ndim + 1)
    affine[:ndim, :ndim] = linear
    affine[:ndim, -1] = origin
    return crop, affine


def pick_world_label(layer, position, axes, direction, *, visible_ids=None):
    """Sample a calibrated optical section or the nearest label on a 3D camera ray."""
    if len(axes) == 3 and (direction is None or not np.all(np.isfinite(direction)) or not np.any(direction)):
        return None
    value = layer.get_value(position, view_direction=direction, dims_displayed=list(axes), world=True)
    if isinstance(value, tuple):
        value = value[1]
    if not value or visible_ids is None or value in visible_ids:
        return value
    if len(axes) == 3 and visible_ids:
        # napari picks from the source array. A transparent ID can hide a visible
        # ID farther along this ray during colormap-based isolation.
        start, end = layer.get_ray_intersections(position, direction, list(axes), world=True)
        if start is not None and end is not None:
            steps = max(2, int(np.ceil(2 * np.linalg.norm(end - start))) + 1)
            samples = np.rint(np.linspace(start, end, steps)).astype(int)
            samples = np.clip(samples, 0, np.asarray(layer.data.shape) - 1)
            return next((int(v) for v in layer.data[tuple(samples.T)] if v in visible_ids), None)
    return None


def plain_viewer_click(event):
    """Wait for an unmodified click without consuming camera drag gestures."""
    if event.button != 1 or event.modifiers:
        return False
    start = np.asarray(event.pos).copy()
    yield
    while event.type == "mouse_move":
        if np.abs(event.pos - start).sum() >= QApplication.startDragDistance():
            return False
        yield
    return (event.type == "mouse_release" and not event.modifiers
            and np.abs(event.pos - start).sum() < QApplication.startDragDistance())


def pick_visible_label(layer, event, ids=None):
    if layer is None or not layer.visible or layer.opacity <= 0:
        return None
    if layer.show_selected_label:
        visible = {layer.selected_label}
        ids = visible if ids is None else visible.intersection(ids)
    label = pick_world_label(layer, event.position, event.dims_displayed, event.view_direction,
                             visible_ids=ids)
    if label and MaskSelectionController._label_visible(layer, label):
        return int(label)


def pick_population(layers, preferred, viewer, event, shown, *, prefer_active=False):
    """Try the chosen role first, then the remaining layers in viewer stack order."""
    if prefer_active:
        active = viewer.layers.selection.active
        preferred = next((key for key, item in layers.items() if item is active), preferred)
    order = (preferred, *(key for layer in reversed(viewer.layers)
                          for key, item in layers.items() if item is layer and key != preferred))
    for key in order:
        label = pick_visible_label(layers.get(key), event, shown.get(key))
        if label is not None:
            return key, label


class MaskSelectionController(QObject):
    """Own object selection separately from active-layer and editing state."""

    selection_changed = Signal(object, object)
    selection_cleared = Signal(object)
    review_appearance_changed = Signal()
    status_changed = Signal(str)

    def __init__(self, viewer, parent: QObject | None = None):
        super().__init__(parent)
        self.viewer = viewer
        self._tool = "pan_zoom"
        self._review_layer = None
        self._highlight_layer = None
        self._highlight_source = None
        self._selected_by_layer = {}
        self._updating_overlay = False
        self._disposed = False
        self.external_selection = None
        self.inspection_layers = None
        self.inspection_layer = None
        self.inspection_ids = None
        viewer.mouse_drag_callbacks.append(self._inspect_click)
        viewer.layers.selection.events.active.connect(self._on_active_layer_changed)
        viewer.layers.events.removed.connect(self._layer_removed)
        viewer.dims.events.ndisplay.connect(self._on_ndisplay_changed)

    @staticmethod
    def _is_labels(layer) -> bool:
        metadata = getattr(layer, "metadata", {}) or {}
        return (
            layer is not None
            and type(layer).__name__.lower() == "labels"
            and not (metadata.get(INTERNAL_HIGHLIGHT_KEY) or metadata.get(MATCHING_LAYER))
        )

    @property
    def selected_layer(self):
        layer = self.inspection_layer or self.viewer.layers.selection.active
        if not self._is_labels(layer) or not layer.visible:
            return None
        return layer

    @property
    def selected_mask_id(self) -> int | None:
        layer = self.selected_layer
        label = self.label_for_layer(layer)
        if ((self.inspection_layer is None and self.inspection_layers is None)
                or self._label_visible(layer, label)):
            return label

    @property
    def review_enabled(self):
        return self._tool == "review"

    def set_tool(self, tool: str) -> None:
        if tool == self._tool:
            return
        self._deactivate_review_layer()
        self._tool = tool
        if tool == "review":
            self._activate_review_layer(self.viewer.layers.selection.active)
        self._emit_selection()

    def _on_active_layer_changed(self, event=None) -> None:
        if self._disposed or self._updating_overlay or self.external_selection is not None:
            return
        if self.inspection_layer is not None and self._review_layer is self.inspection_layer:
            return
        self._deactivate_review_layer()
        if self._tool == "review":
            self._activate_review_layer(self.inspection_layer or self.viewer.layers.selection.active)
        self._emit_selection()

    def present_external(self, owner, layer=None, label=None, *, highlight=True):
        if layer is None:
            if self.external_selection and self.external_selection[0] is owner:
                self.external_selection = None
                self._remove_highlight()
                self._on_active_layer_changed()
            return
        selection = owner, layer, label
        if self.external_selection == selection and (not highlight or self._highlight_layer is not None):
            return
        self._deactivate_review_layer()
        self.external_selection = selection
        if highlight:
            self._update_highlight(layer, label)
        self.selection_changed.emit(layer, label)

    def set_inspection_population(self, layer=None, ids=None):
        previous = self.inspection_layer
        if previous is not None and previous is not layer:
            self.clear_selection(previous)
        self.inspection_layer, self.inspection_ids = layer, ids
        if layer is not None:
            selected = self.label_for_layer(layer)
            if selected is not None and (ids is not None and selected not in ids):
                self.clear_selection(layer)
        self._on_active_layer_changed()

    def _inspect_click(self, viewer, event):
        if (self.inspection_layer is None and self.inspection_layers is None
                or self._tool not in ("review", "pan_zoom")):
            return
        source = self.inspection_layer
        scope = self.inspection_ids
        if not (yield from plain_viewer_click(event)) or source is not self.inspection_layer or scope is not self.inspection_ids:
            return
        layer = self.inspection_layer
        if self._tool not in ("review", "pan_zoom") or (layer is None and self.inspection_layers is None):
            return
        if layer is not None:
            # A card filter is independent of the active napari layer.
            value = pick_visible_label(layer, event, self.inspection_ids)
        else:
            layers = {layer: layer for layer in self.inspection_layers()}
            result = pick_population(layers, self.selected_layer, viewer, event, {})
            if result is None:
                self.clear_selection()
                return
            layer, value = result
            if viewer.layers.selection.active is not layer:
                viewer.layers.selection.active = layer
        if layer is not self._review_layer:
            self._deactivate_review_layer()
            self._activate_review_layer(layer)
        self._select_visible_mask(layer, value)

    def _activate_review_layer(self, layer) -> None:
        if not self._is_labels(layer) or layer not in self.viewer.layers:
            return
        self._review_layer = layer
        if self._on_mouse_press not in layer.mouse_drag_callbacks:
            layer.mouse_drag_callbacks.append(self._on_mouse_press)
        layer.events.visible.connect(self._on_review_visibility_changed)
        layer.events.name.connect(self._on_review_name_changed)
        layer.events.opacity.connect(self._on_review_appearance_changed)
        layer.events.colormap.connect(self._on_review_appearance_changed)
        layer.events.show_selected_label.connect(self._on_review_appearance_changed)
        layer.events.selected_label.connect(self._on_review_appearance_changed)
        selected = self.label_for_layer(layer)
        if self._label_visible(layer, selected):
            self._update_highlight(layer, selected)

    def _deactivate_review_layer(self) -> None:
        layer = self._review_layer
        if layer is not None:
            if self._on_mouse_press in layer.mouse_drag_callbacks:
                layer.mouse_drag_callbacks.remove(self._on_mouse_press)
            layer.events.visible.disconnect(self._on_review_visibility_changed)
            layer.events.name.disconnect(self._on_review_name_changed)
            layer.events.opacity.disconnect(self._on_review_appearance_changed)
            layer.events.colormap.disconnect(self._on_review_appearance_changed)
            layer.events.show_selected_label.disconnect(self._on_review_appearance_changed)
            layer.events.selected_label.disconnect(self._on_review_appearance_changed)
        self._remove_highlight()
        self._review_layer = None

    def _on_review_visibility_changed(self, event=None) -> None:
        self._on_review_appearance_changed()
        if self._review_layer is not self.inspection_layer:
            self._emit_selection()

    @staticmethod
    def _label_visible(layer, value):
        if (layer is None or not layer.visible or layer.opacity <= 0 or value is None
                or (layer.show_selected_label and layer.selected_label != value)):
            return False
        color = layer.get_color(value)
        return color is not None and color[3] > 0

    def _on_review_appearance_changed(self, event=None):
        layer = self._review_layer
        selected = self.label_for_layer(layer)
        if self._label_visible(layer, selected):
            if self._highlight_layer is None:
                self._update_highlight(layer, selected)
        else:
            self._remove_highlight()
        self.review_appearance_changed.emit()
        if layer is self.inspection_layer or self.inspection_layers is not None:
            self._emit_selection()

    def _on_review_name_changed(self, event=None) -> None:
        self._emit_selection()

    def _on_ndisplay_changed(self, event=None) -> None:
        if self._highlight_layer is not None:
            self._highlight_layer.contour = 2 if self.viewer.dims.ndisplay == 2 else 0

    def prepare_display_change(self, dimensions: int) -> None:
        """Disable 2D contours before napari constructs a 3D Labels view."""
        if dimensions == 3 and self._highlight_layer is not None:
            self._highlight_layer.contour = 0

    def _on_mouse_press(self, layer, event) -> None:
        if (
            self._disposed
            or getattr(event, "button", 1) != 1
            or (self.inspection_layer is not None or self.inspection_layers is not None)
            or self._tool != "review"
            or layer is not self._review_layer
            or not layer.visible
        ):
            return
        if self.viewer.dims.ndisplay == 3 and event.view_direction is None:
            self.status_changed.emit("3D selection unavailable for this camera event")
            return
        visible_ids = {layer.selected_label} if layer.show_selected_label else None
        value = pick_world_label(layer, event.position, event.dims_displayed, event.view_direction,
                                 visible_ids=visible_ids)
        if not self._label_visible(layer, value):
            value = None
        self.select_mask(layer, value)

    @staticmethod
    def _normalize_value(value):
        if isinstance(value, tuple) and len(value) == 2:
            return value[1]
        return value

    def pick_from_ray(
        self,
        layer,
        position,
        view_direction,
        dims_displayed,
        *,
        world: bool = True,
    ) -> int | None:
        """Pick the camera-nearest non-background label along a 3D ray."""
        if (
            self._tool != "review"
            or layer is not self.selected_layer
            or not layer.visible
            or len(dims_displayed) != 3
        ):
            return None
        value = layer.get_value(
            position,
            view_direction=view_direction,
            dims_displayed=list(dims_displayed),
            world=world,
        )
        return self.select_mask(layer, self._normalize_value(value))

    def select_at_data_position(self, layer, position) -> int | None:
        """Select at a data coordinate; exposed for deterministic 2D tests."""
        if (
            self._tool != "review"
            or layer is not self.selected_layer
            or self.viewer.dims.ndisplay != 2
        ):
            return None
        data = layer.data[0] if layer.multiscale else layer.data
        coordinates = tuple(int(round(float(value))) for value in position)
        if len(coordinates) != data.ndim or any(
            value < 0 or value >= data.shape[index]
            for index, value in enumerate(coordinates)
        ):
            value = None
        else:
            value = data[coordinates]
        return self.select_mask(layer, value)

    def select_mask(self, layer, value) -> int | None:
        if (
            self._tool != "review"
            or layer is not self.selected_layer
            or layer is not self._review_layer
        ):
            return None
        return self._select_visible_mask(layer, value)

    def _select_visible_mask(self, layer, value):
        background = int(layer.colormap.background_value)
        selected = background if value is None else int(value)
        if selected == background or (layer is self.inspection_layer and not self._label_visible(layer, selected)):
            self.clear_selection(layer)
            return None
        reuse = self.label_for_layer(layer) == selected and self._highlight_source is layer.data
        self._selected_by_layer[layer] = (self._owner(layer), selected)
        if not reuse:
            self._update_highlight(layer, selected)
        self._emit_selection()
        self.status_changed.emit(f"Selected Mask ID: {selected}")
        return selected

    def _update_highlight(self, layer, selected: int) -> None:
        self._remove_highlight()
        geometry = bounded_highlight(layer, selected)
        if geometry is None:
            return
        crop, affine = geometry
        active = self.viewer.layers.selection.active
        self._updating_overlay = True
        try:
            overlay = self.viewer.add_labels(
                crop,
                name="Selected mask highlight",
                colormap={None: "transparent", 0: "transparent", 1: HIGHLIGHT_COLOR},
                opacity=HIGHLIGHT_OPACITY,
                # The highlight shares the selected surface, including its depth in 3D.
                blending="translucent_no_depth",
                affine=affine, units=layer.units,
                metadata={INTERNAL_HIGHLIGHT_KEY: True},
            )
            overlay.editable = False
            overlay.contour = 2 if self.viewer.dims.ndisplay == 2 else 0
            self._highlight_layer = overlay
            if isinstance(layer.data, np.ndarray) and not layer.data.flags.writeable:
                self._highlight_source = layer.data
            if active in self.viewer.layers:
                self.viewer.layers.selection.active = active
        finally:
            self._updating_overlay = False

    def _remove_highlight(self) -> None:
        overlay = self._highlight_layer
        self._highlight_layer = None
        self._highlight_source = None
        if overlay is None or overlay not in self.viewer.layers:
            return
        active = self.viewer.layers.selection.active
        self._updating_overlay = True
        try:
            self.viewer.layers.remove(overlay)
            if active in self.viewer.layers:
                self.viewer.layers.selection.active = active
        finally:
            self._updating_overlay = False

    def _layer_removed(self, event):
        self._selected_by_layer.pop(event.value, None)
        if self.external_selection is not None and self.external_selection[1] is event.value:
            self.present_external(self.external_selection[0])
        if event.value is self._highlight_layer:
            self._highlight_layer = None
            self._highlight_source = None
        if event.value is self._review_layer:
            self._deactivate_review_layer()

    @staticmethod
    def _owner(layer):
        return tuple(layer.metadata.get(key) for key in ("project_id", "session_id", "geometry_revision"))

    def label_for_layer(self, layer):
        record = self._selected_by_layer.get(layer)
        if record is not None and record[0] == self._owner(layer):
            return record[1]

    def invalidate_stale_selections(self):
        """A session layer can be reused when a new geometry revision is published."""
        for layer in tuple(self._selected_by_layer):
            if self.label_for_layer(layer) is None:
                self.clear_selection(layer)

    def restore_selection(self, layer, label):
        """Reconnect a saved selection to its newly created Labels layer."""
        self._selected_by_layer[layer] = (self._owner(layer), label)
        if not layer.visible:
            return
        if self.viewer.layers.selection.active is not layer:
            self.viewer.layers.selection.active = layer
        elif self._tool == "review" and layer.visible:
            self._update_highlight(layer, label)
        self._emit_selection()

    def clear_selection(self, layer=None) -> None:
        layer = layer or self.selected_layer
        if layer is None:
            return
        previous = self._selected_by_layer.pop(layer, None)
        if layer is self._review_layer:
            self._remove_highlight()
        self._emit_selection()
        if previous is not None:
            self.selection_cleared.emit(layer)
        self.status_changed.emit("Mask selection cleared")

    def clear_all(self) -> None:
        self._selected_by_layer.clear()
        self._remove_highlight()
        self._emit_selection()

    def _emit_selection(self) -> None:
        if self.external_selection is not None:
            _, layer, label = self.external_selection
            self.selection_changed.emit(layer, label)
        else:
            layer = self.selected_layer
            self.selection_changed.emit(layer, self.selected_mask_id)

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self.viewer.mouse_drag_callbacks.remove(self._inspect_click)
        self._deactivate_review_layer()
        self.viewer.layers.selection.events.active.disconnect(
            self._on_active_layer_changed
        )
        self.viewer.layers.events.removed.disconnect(self._layer_removed)
        self.viewer.dims.events.ndisplay.disconnect(self._on_ndisplay_changed)
        self._selected_by_layer.clear()
