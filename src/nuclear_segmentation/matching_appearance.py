"""Display-only label boundaries and scientific colors shared by Matching and Review."""
import numpy as np
from scipy import ndimage
from napari.utils.colormaps import CyclicLabelColormap, DirectLabelColormap
from qtpy.QtWidgets import QComboBox, QLabel

from .automatic_matching import COLORS
from .label_geometry import measured_bounds
from .mask_selection import INTERNAL_HIGHLIGHT_KEY, bounded_highlight

ROLE_COLORS = {"nuclear": (.16, .8, 1., 1.), "cytoplasmic": (1., .52, .16, 1.)}
STYLES = ("Filled masks", "Outlines only", "Filled masks with outlines")
EDGE_COLORS = {"selected": "white", "accepted": "cyan", "candidate": "#be70ff"}
HIGHLIGHT_OPACITIES = {"selected": 90, "accepted": 80, "candidate": 70}


def appearance_control(layout, role):
    title = f"{role.title()} appearance"
    label = QLabel(title)
    box = QComboBox()
    box.setAccessibleName(title)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(10)
    box.setToolTip("Select filled masks, outlines only, or filled masks with outlines.")
    box.addItems(STYLES)
    label.setBuddy(box)
    layout.addWidget(label)
    layout.addWidget(box)
    return box


def relationships(index, role, label, reviewed_targets=None):
    marks = {(role, label): "selected"}
    if role == "nuclear":
        accepted = (index.nuclei[label].accepted_cytoplasmic_id if reviewed_targets is None
                    else reviewed_targets.get(label))
        for cyto in index.by_nucleus[label]:
            marks["cytoplasmic", cyto] = "accepted" if cyto == accepted else "candidate"
        if accepted is not None:
            marks["cytoplasmic", accepted] = "accepted"
    else:
        for nucleus, _ in index.overlaps[label]:
            accepted = (index.nuclei[nucleus].accepted_cytoplasmic_id if reviewed_targets is None
                        else reviewed_targets.get(nucleus)) == label
            marks["nuclear", nucleus] = "accepted" if accepted else "candidate"
        if reviewed_targets is not None:
            marks.update({("nuclear", nucleus): "accepted" for nucleus, target in reviewed_targets.items() if target == label})
    return marks


def footprint(axes):
    shape = tuple(3 if axis in axes else 1 for axis in range(3))
    return np.ones(shape, dtype=bool)


def highlight_ring(crop, axes, kind):
    structure = footprint(axes)
    inner = ndimage.binary_dilation(crop, structure=structure) if kind == "selected" else crop
    ring = ndimage.binary_dilation(inner, structure=structure) & ~inner
    if len(axes) == 3:
        # Three intersecting contours leave the shell open in every viewing direction.
        contours = np.zeros(ring.shape, dtype=bool)
        for axis, size in enumerate(ring.shape):
            middle = size // 2
            width = max(1, min(2, size // 20))
            np.moveaxis(contours, axis, 0)[middle - width + 1:middle + width + 1] = True
        ring &= contours
    return ring.astype(np.uint8)


def population_edges(data, axes):
    # Compare exact integer IDs, including adjacent objects and the volume border.
    edge = np.zeros(data.shape, dtype=bool)
    for axis in axes:
        planes = np.moveaxis(data, axis, 0)
        out = np.moveaxis(edge, axis, 0)
        out[0] = out[-1] = True
        change = planes[:-1] != planes[1:]
        out[:-1] |= change
        out[1:] |= change
    return np.where(edge, data, 0)


def lock_labels(layer):
    layer.editable = False
    # napari may reevaluate editability after dimension changes.
    def protect(event):
        if layer.editable:
            layer.editable = False
    layer.events.editable.connect(protect)


class MaskAppearance:
    def __init__(self, viewer, state):
        self.viewer = viewer
        self.state = state
        self.edges = {}
        self.marks = {}
        self.maps = {}
        self.colormaps = {}

    def _remove(self, layer):
        if layer in self.viewer.layers:
            self.viewer.layers.remove(layer)

    def clear(self):
        for _, layer in [*self.edges.values(), *self.marks.values()]:
            self._remove(layer)
        self.edges.clear()
        self.marks.clear()
        self.maps.clear()
        self.colormaps.clear()

    def _overlay(self, source, data, title, colors, **transform):
        active = self.viewer.layers.selection.active
        data.setflags(write=False)
        layer = self.viewer.add_labels(
            data, name=title, colormap=colors, units=source.units, blending="translucent",
            visible=source.visible, opacity=source.opacity,
            metadata={INTERNAL_HIGHLIGHT_KEY: True}, **transform)
        lock_labels(layer)
        if active in self.viewer.layers:
            self.viewer.layers.selection.active = active
        return layer

    @staticmethod
    def _colors(role, index, labels, ids, alpha, accepted, *, outline=False):
        def shade(color):
            # Keep the classification hue on small objects made entirely of edge voxels.
            return tuple(.65 * v for v in color[:3]) + (1.,) if outline else color

        color = ROLE_COLORS[role]
        if index is None and ids is None:
            return CyclicLabelColormap(colors=[(0, 0, 0, 0), shade(color)])
        colors = {}
        for label in (labels if ids is None or alpha else ids):
            selected = ids is None or label in ids
            hue = color
            if index is not None:
                hue = COLORS[index.nuclei[label].auto_class]
            elif accepted is not None and selected:
                hue = (0., 1., 1., 1.) if label in accepted else (.745, .439, 1., 1.)
            colors[label] = (*shade(hue)[:3], 1. if selected else alpha)
        return DirectLabelColormap(color_dict={**colors, None: "transparent", 0: "transparent"})

    def _population(self, source, role, style, index, labels, ids, axes, alpha, accepted):
        key = source, index, style, ids, alpha, accepted
        changed = self.maps.get(role) != key
        if changed:
            colors = self._colors(role, index, labels, ids, alpha, accepted)
            source.colormap = {None: "transparent"} if style == 1 else colors
            self.maps[role] = key
            if style:
                self.colormaps[role] = (colors if style == 1 else
                                        self._colors(role, index, labels, ids, alpha, accepted, outline=True))
        edge_key = source, axes
        if role in self.edges and (not style or self.edges[role][0] != edge_key):
            self._remove(self.edges.pop(role)[1])
        if style:
            if role not in self.edges:
                edge = self._overlay(source, population_edges(source.data, axes), f"{role.title()} outlines",
                                     self.colormaps[role], scale=source.scale, translate=source.translate)
                self.edges[role] = edge_key, edge
            elif changed:
                self.edges[role][1].colormap = self.colormaps[role]
            self._sync(self.edges[role][1], source)

    def render(self, layers, styles, index, classified, marks, isolated=None, *,
               selected=None, background_alpha=0., accepted=None, highlight_opacities=None):
        axes = tuple(self.viewer.dims.displayed)
        scopes = selected or {}
        if isolated is not None:
            scopes = {role: frozenset(isolated.get(role, ())) for role in layers}
        for role, source in layers.items():
            ids = scopes.get(role)
            class_index = index if classified and role == "nuclear" else None
            labels = (index.nuclei if role == "nuclear" else index.objects) if index else ()
            self._population(source, role, styles[role].currentIndex(), class_index,
                             labels, ids, axes, background_alpha, accepted if role == "cytoplasmic" else None)
        if scopes and isolated is None:
            marks = {(role, label): kind for (role, label), kind in marks.items()
                     if role not in scopes or label in scopes[role] or (background_alpha and kind == "selected")}
        for item in set(self.marks) - marks.keys():
            self._remove(self.marks.pop(item)[1])
        for item, kind in marks.items():
            role, label = item
            source = layers[role]
            if not source.visible or source.opacity == 0:
                if item in self.marks:
                    self.marks[item][1].visible = False
                continue
            opacity = (highlight_opacities or HIGHLIGHT_OPACITIES)[kind] / 100
            key = source, axes, kind
            if item not in self.marks or self.marks[item][0] != key:
                if item in self.marks:
                    self._remove(self.marks.pop(item)[1])
                owner = source.metadata["source_revision"]
                props = self.state.sessions[owner.session_id].filtering_result.get("properties")
                bounds = measured_bounds(props, label, source.data.shape)
                padding = 2 if kind == "selected" else 1
                geom = bounded_highlight(source, label, bounds, padding=padding)
                counts = getattr(index.result.statistics, f"{role}_voxels")
                if bounds is not None and (geom is None or geom[0].sum() != counts[label]):
                    geom = bounded_highlight(source, label, padding=padding)
                if geom is None:
                    continue
                crop, affine = geom
                layer = self._overlay(source, highlight_ring(crop, axes, kind), f"{kind.title()} · {role} {label}",
                                      {None: "transparent", 1: EDGE_COLORS[kind]}, affine=affine)
                self.marks[item] = key, layer
            layer = self.marks[item][1]
            layer.visible = opacity > 0
            layer.opacity = opacity

    @staticmethod
    def _sync(layer, source):
        layer.visible = source.visible
        layer.opacity = source.opacity
