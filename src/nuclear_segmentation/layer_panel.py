"""Event-driven, application-owned layer tree for embedded napari models."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qtpy.QtCore import QSize, Qt, Signal
import numpy as np
from qtpy.QtGui import QColor, QIcon, QPixmap, QStandardItem, QStandardItemModel
from qtpy.QtWidgets import QAbstractItemView, QTreeView, QVBoxLayout, QWidget

from .mask_selection import INTERNAL_HIGHLIGHT_KEY
from .matching_pair import MATCHING_LAYER
from .ui_icons import icon


LAYER_ROLE = int(Qt.ItemDataRole.UserRole) + 1
VISIBILITY_LAYER_ROLE = int(Qt.ItemDataRole.UserRole) + 2


class LayerTreeModel(QStandardItemModel):
    """Grouped adapter over a napari LayerList without copying layer data."""

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self._syncing = False
        self._disposed = False
        self._callbacks: dict[Any, tuple[Callable, Callable, Callable | None]] = {}
        self.setHorizontalHeaderLabels(["Layer", "Type", "Visible", "Color"])
        self.itemChanged.connect(self._on_item_changed)
        for name in ("inserted", "removed", "moved", "reordered"):
            emitter = getattr(viewer.layers.events, name, None)
            if emitter is not None:
                emitter.connect(self._rebuild_from_event)
        self.rebuild()

    @staticmethod
    def group_for(layer) -> str:
        layer_type = type(layer).__name__.lower()
        metadata = getattr(layer, "metadata", {}) or {}
        role = str(metadata.get("mask_type", "")).lower()
        if metadata.get(MATCHING_LAYER):
            return "Matching Layers"
        if any(
            metadata.get(key)
            for key in (
                "nucytoseg_scientific_roi",
                "nucytoseg_projection",
                "nucytoseg_crop_selection",
                "nucytoseg_crop_preview",
                "nucytoseg_normalization_preview",
                "nucytoseg_normalization_roi_projection",
                "nucytoseg_normalization_roi",
                "nucytoseg_z_correction_preview",
                "nucytoseg_preparation_preview",
            )
        ):
            return "Annotations & Overlays"
        if layer_type == "image":
            return "Image Layers"
        if layer_type == "labels" or role in {"nuclear", "cytoplasmic"}:
            return "Segmentation Layers"
        return "Annotations & Overlays"

    def _disconnect_layer_callbacks(self) -> None:
        for layer, callbacks in self._callbacks.items():
            layer.events.name.disconnect(callbacks[0])
            layer.events.visible.disconnect(callbacks[1])
            if callbacks[2] is not None:
                layer.events.colormap.disconnect(callbacks[2])
        self._callbacks.clear()

    @staticmethod
    def _internal(layer):
        return (getattr(layer, "metadata", None) or {}).get(INTERNAL_HIGHLIGHT_KEY, False)

    def _rebuild_from_event(self, event=None) -> None:
        if not self._internal(getattr(event, "value", None)):
            self.rebuild()

    def rebuild(self) -> None:
        if self._disposed:
            return
        self._syncing = True
        self._disconnect_layer_callbacks()
        self.removeRows(0, self.rowCount())
        groups: dict[str, QStandardItem] = {}
        group_icons = {
            "Image Layers": "image",
            "Segmentation Layers": "labels",
            "Matching Layers": "link",
            "Annotations & Overlays": "review",
        }
        for title, icon_name in group_icons.items():
            group = QStandardItem(title)
            group.setEditable(False)
            group.setSelectable(False)
            group.setIcon(icon(icon_name))
            group_font = group.font()
            group_font.setBold(True)
            group.setFont(group_font)
            type_cell = QStandardItem("")
            type_cell.setEditable(False)
            visibility_cell = QStandardItem("")
            visibility_cell.setEditable(False)
            self.appendRow((group, type_cell, visibility_cell, QStandardItem()))
            groups[title] = group
        for layer in reversed(self.viewer.layers):
            metadata = getattr(layer, "metadata", {}) or {}
            if self._internal(layer):
                continue
            name_item = QStandardItem(layer.name)
            name_item.setData(layer, LAYER_ROLE)
            layer_type = type(layer).__name__.lower()
            icon_name = (
                "image"
                if layer_type == "image"
                else "labels"
                if layer_type == "labels"
                else "other"
            )
            name_item.setIcon(icon(icon_name))
            if metadata.get(MATCHING_LAYER):
                name_item.setEditable(False)
            self._describe_layer(name_item, layer)
            type_item = QStandardItem(type(layer).__name__)
            type_item.setEditable(False)
            type_item.setData(layer, LAYER_ROLE)
            visibility_item = QStandardItem()
            visibility_item.setEditable(False)
            visibility_item.setSelectable(True)
            visibility_item.setData(layer, VISIBILITY_LAYER_ROLE)
            self._set_visibility_appearance(visibility_item, layer.visible)
            color_item = QStandardItem()
            color_item.setEditable(False)
            color_item.setData(layer, LAYER_ROLE)
            if layer_type == "image":
                self._set_colormap(color_item, layer)
            groups[self.group_for(layer)].appendRow((name_item, type_item, visibility_item, color_item))
            name_callback = lambda event, current=layer: self._sync_layer(current)
            visible_callback = lambda event, current=layer: self._sync_layer(current)
            layer.events.name.connect(name_callback)
            layer.events.visible.connect(visible_callback)
            colormap_callback = None
            if layer_type == "image":
                colormap_callback = name_callback
                layer.events.colormap.connect(colormap_callback)
            self._callbacks[layer] = (name_callback, visible_callback, colormap_callback)
        for group in tuple(groups.values()):
            if group.rowCount() == 0:
                self.removeRow(group.row())
        self._syncing = False

    @staticmethod
    def _describe_layer(item, layer):
        hint = " · Press F2 to rename" if item.isEditable() else ""
        text = f"{layer.name} · {type(layer).__name__}"
        if type(layer).__name__.lower() == "image":
            text += f" · {layer.colormap.name}"
        item.setToolTip(text + hint)

    def item_for_layer(self, layer) -> QStandardItem | None:
        for row in range(self.rowCount()):
            group = self.item(row, 0)
            for child_row in range(group.rowCount()):
                item = group.child(child_row, 0)
                if item.data(LAYER_ROLE) is layer:
                    return item
        return None

    def visibility_item_for_layer(self, layer) -> QStandardItem | None:
        item = self.item_for_layer(layer)
        return None if item is None else item.parent().child(item.row(), 2)

    @staticmethod
    def _set_visibility_appearance(item: QStandardItem, visible: bool) -> None:
        item.setIcon(icon("eye", accent=True) if visible else icon("eye_off"))
        item.setToolTip("Hide layer" if visible else "Show layer")
        item.setAccessibleText("Layer visible" if visible else "Layer hidden")

    @staticmethod
    def _set_colormap(item, layer):
        pixmap = QPixmap(12, 12)
        pixmap.fill(QColor.fromRgbF(*map(float, layer.colormap.map(np.array([1.]))[0])))
        item.setIcon(QIcon(pixmap))
        item.setToolTip(f"{layer.name} · {layer.colormap.name}")
        item.setAccessibleText(f"Colormap {layer.colormap.name}")

    def toggle_visibility(self, layer) -> bool:
        """Toggle one layer without affecting ViewerModel selection."""
        if layer not in self.viewer.layers:
            return False
        layer.visible = not layer.visible
        return True

    def _sync_layer(self, layer) -> None:
        if self._disposed or self._syncing:
            return
        item = self.item_for_layer(layer)
        if item is None:
            return
        self._syncing = True
        item.setText(layer.name)
        self._describe_layer(item, layer)
        if type(layer).__name__.lower() == "image":
            self._set_colormap(item.parent().child(item.row(), 3), layer)
        visibility_item = self.visibility_item_for_layer(layer)
        if visibility_item is not None:
            self._set_visibility_appearance(visibility_item, layer.visible)
        self._syncing = False

    def _on_item_changed(self, item: QStandardItem) -> None:
        if self._syncing:
            return
        layer = item.data(LAYER_ROLE)
        if layer is None or layer not in self.viewer.layers:
            return
        self._syncing = True
        if item.column() == 0 and layer.name != item.text():
            layer.name = item.text()
        self._syncing = False

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self._disconnect_layer_callbacks()
        for name in ("inserted", "removed", "moved", "reordered"):
            emitter = getattr(self.viewer.layers.events, name, None)
            if emitter is not None:
                emitter.disconnect(self._rebuild_from_event)
        self.removeRows(0, self.rowCount())


class LayerPanel(QWidget):
    """Tree view synchronized bidirectionally with the owned ViewerModel."""

    active_layer_changed = Signal(object)

    def __init__(self, viewer, parent: QWidget | None = None):
        super().__init__(parent)
        self.viewer = viewer
        self._syncing = False
        self._disposed = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        self.tree = QTreeView()
        self.tree.setObjectName("layerTree")
        self.tree.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree.setIconSize(QSize(22, 22))
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(
            QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.model = LayerTreeModel(viewer, self)
        self.tree.setModel(self.model)
        self.tree.expandAll()
        self.tree.setColumnHidden(1, True)
        self.tree.setIndentation(12)
        self.tree.header().setStretchLastSection(False)
        header = self.tree.header()
        header.setSectionResizeMode(0, header.ResizeMode.Stretch)
        header.setSectionResizeMode(1, header.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, header.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, header.ResizeMode.ResizeToContents)
        self.tree.setHeaderHidden(True)
        self.tree.selectionModel().currentChanged.connect(self._on_current_changed)
        self.tree.clicked.connect(self._on_tree_clicked)
        viewer.layers.selection.events.active.connect(self._on_active_changed)
        for name in ("inserted", "removed", "moved", "reordered"):
            emitter = getattr(viewer.layers.events, name, None)
            if emitter is not None:
                emitter.connect(self._after_structure_changed)
        layout.addWidget(self.tree)
        self._on_active_changed()

    def _after_structure_changed(self, event=None) -> None:
        if self.model._internal(getattr(event, "value", None)):
            return
        self.tree.expandAll()
        self._on_active_changed()

    def _on_current_changed(self, current, previous=None) -> None:
        if self._syncing:
            return
        layer = current.data(LAYER_ROLE)
        if layer is not None and layer in self.viewer.layers:
            self.viewer.layers.selection.active = layer

    def _on_tree_clicked(self, index) -> None:
        layer = index.data(VISIBILITY_LAYER_ROLE)
        if layer is None:
            return
        active = self.viewer.layers.selection.active
        self.model.toggle_visibility(layer)
        if active is not None and active in self.viewer.layers:
            item = self.model.item_for_layer(active)
            if item is not None:
                self._syncing = True
                self.tree.setCurrentIndex(item.index())
                self._syncing = False

    def _on_active_changed(self, event=None) -> None:
        if self._disposed:
            return
        layer = self.viewer.layers.selection.active
        if self.model._internal(layer):
            return
        item = self.model.item_for_layer(layer)
        if item is not None:
            self._syncing = True
            self.tree.setCurrentIndex(item.index())
            self._syncing = False
        self.active_layer_changed.emit(layer)

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self.viewer.layers.selection.events.active.disconnect(self._on_active_changed)
        for name in ("inserted", "removed", "moved", "reordered"):
            emitter = getattr(self.viewer.layers.events, name, None)
            if emitter is not None:
                emitter.disconnect(self._after_structure_changed)
        self.model.dispose()
