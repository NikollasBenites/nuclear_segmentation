"""Nonmodal, calibrated fluorescence sections of the active working grid."""

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from qtpy.QtCore import QSignalBlocker, QTimer
from qtpy.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton,
                            QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from .design_system import THEMES, style_plot_type
from .counting_inspector import SECTIONS, section
from .geometry_edit import effective_masks
from .mask_selection import HIGHLIGHT_COLOR, HIGHLIGHT_OPACITY
from .runtime import validate_roi_geometry
from .sampling_scene import SamplingScene
from .sampling_geometry import COLORS, SamplingGeometry, annotate, overview, sampling_preview
from .ui_layout import fit_combo_text


HIGHLIGHT_RGBA = np.rint(np.array(to_rgba(HIGHLIGHT_COLOR, HIGHLIGHT_OPACITY)) * 255).astype(np.uint8)


class OrthogonalWorkspace(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.state = window.project_state
        self.review = window.context_panel.mask_review_page
        self.viewer = window.embedding.viewer
        self.selection = window.mask_selection
        self.scene = SamplingScene(window)
        self.grid = None
        self._disposed = False
        self._session = None
        self._positions = {}
        self._syncing = False
        self._last_point = ()
        self.views = {}
        self.options = {}
        self._images = {}
        self._annotations = {}
        self._geometry_key = None
        self._overview = None
        self._overview_key = None
        self.figure = Figure(layout="constrained")
        self._appearance = None
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.canvas.setMinimumHeight(75)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 2, 4, 2)
        root.setSpacing(2)
        bar = QHBoxLayout()
        root.addLayout(bar)
        self.source = QComboBox()
        fit_combo_text(self.source)
        self.source.setAccessibleName("Orthogonal fluorescence source")
        self.source.setMaximumWidth(450)
        bar.addWidget(self.source, 1)
        self.fields = []
        for name in "ZYX":
            field = QSpinBox()
            field.setPrefix(f"{name} ")
            field.setAccessibleName(f"Acquisition {name} voxel")
            field.setKeyboardTracking(False)
            field.valueChanged.connect(self._navigate)
            self.fields.append(field)
            bar.addWidget(field)
        bar.addStretch(1)
        self.options_button = QToolButton()
        self.options_button.setText("View")
        self.options_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.options_button)
        self.options_button.setMenu(self.menu)
        bar.addWidget(self.options_button)
        self.expand_action = self.menu.addAction("Expand results")
        self.expand_action.triggered.connect(self._toggle_height)
        self._height_before_expansion = None
        self._option("xy", "Show XY section", False)
        self._option("3d", "3D sampling overview", False)
        for key, title in (("tissue", "Tissue boundaries"), ("guard", "Guard regions"),
                           ("effective", "Effective limits"), ("roi", "Reviewed ROI"),
                           ("retained", "Retained masks"), ("excluded", "Excluded masks"),
                           ("crosshair", "Crosshairs")):
            self._option(key, title)
        self.menu.addSeparator()
        self.plane_indicator = self._option("indicator", "Sampling overlay in main viewer", False)
        self.plane_indicator.toggled.connect(window._update_z_status)
        self.menu.addSeparator()
        self.boundary_actions = []
        for key in ("first", "last"):
            action = self.menu.addAction(f"Set {key} tissue Z from crosshair")
            action.triggered.connect(lambda checked=False, k=key: self.assign(k))
            self.boundary_actions.append(action)
        self.detach_button = QPushButton("Detach")
        bar.addWidget(self.detach_button)
        self.nuclear_reference = QComboBox()
        self.nuclear_reference.setAccessibleName("Read-only nuclear sampling reference")
        self.nuclear_reference.setToolTip(self.nuclear_reference.accessibleName())
        fit_combo_text(self.nuclear_reference)
        self.nuclear_reference.currentIndexChanged.connect(self.schedule)
        root.addWidget(self.nuclear_reference)
        root.addWidget(self.canvas, 1)
        self.key_label = QLabel()
        self.key_label.setAccessibleName("Sampling legend")
        self.key_label.setText("━ First tissue   ┄ Last tissue   ▧ Guard   ··· Effective limits")
        bar.addWidget(self.key_label)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.draw)
        self.source.currentIndexChanged.connect(self.schedule)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.viewer.dims.events.current_step.connect(self._viewer_moved)
        self.viewer.dims.events.ndisplay.connect(self._scene_changed)
        self.viewer.dims.events.order.connect(self._scene_changed)
        self.viewer.mouse_drag_callbacks.append(self._main_pick)
        self.selection.selection_changed.connect(self.schedule)
        self.selection.review_appearance_changed.connect(self._appearance_changed)
        window.mask_display.changed.connect(self.schedule)
        for signal in (self.state.active_session_changed, self.state.changed, self.state.sessions_changed,
                       self.state.channels_changed, self.state.calibration_changed,
                       self.state.z_correction_changed, window.image_preparation.prepared_changed,
                       window.crop_workspace.working_dataset_changed):
            signal.connect(self.refresh_sources)
        for signal in (self.state.filtering_result_changed, self.state.quantification_result_changed,
                       self.state.scientific_roi_changed, self.state.segmentation_result_changed,
                       self.state.inactive_session_validity_changed,
                       self.review.filters_edited, self.review.sampling_edited):
            signal.connect(self.schedule)
        self.refresh_sources()

    def _toggle_height(self):
        splitter = self.window.vertical_splitter
        if self._height_before_expansion is None:
            self._height_before_expansion = splitter.sizes()
            total = sum(self._height_before_expansion)
            splitter.setSizes([total // 3, total - total // 3])
            self.expand_action.setText("Restore results height")
        else:
            splitter.setSizes(self._height_before_expansion)
            self._height_before_expansion = None
            self.expand_action.setText("Expand results")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timer"):
            self.schedule()

    def _option(self, key, title, checked=True):
        action = self.menu.addAction(title)
        action.setCheckable(True)
        action.setChecked(checked)
        action.toggled.connect(self.schedule)
        self.options[key] = action
        return action

    def refresh_sources(self, *_):
        if self._disposed:
            return
        state = self.state
        data = state.working_dataset
        selection = self.source.currentData()
        owner = (id(state.original_dataset), state.active_session.session_id)
        if owner != self._session or data is not self.grid:
            if self._session is not None:
                self._positions[self._session] = (tuple(f.value() for f in self.fields), selection)
            if self._session and owner[0] != self._session[0]:
                self._positions.clear()
            self._session = owner
            self.grid = data
            if data is not None:
                shape = data.standardized_shape[1:]
                origin = (0, *state.working_offset_yx)
                center = tuple(o + n // 2 for o, n in zip(origin, shape))
                coords, selection = self._positions.get(owner, (center, ("working", state.active_channel_index)))
                for field, n, o, pos in zip(self.fields, shape, origin, coords):
                    with QSignalBlocker(field):
                        field.setRange(o, o + n - 1)
                        field.setValue(pos)
                self._last_point = tuple(self.viewer.dims.point)
                self._viewer_moved()
        with QSignalBlocker(self.source):
            self.source.clear()
            if data is not None:
                prepared = self.window.image_preparation
                for channel in state.channels:
                    i = channel.index
                    self.source.addItem(f"Working · {channel.name}", ("working", i))
                    report = state.z_preview_report(i) or {}
                    if np.shape(report.get("gain")) == (data.standardized_shape[1],):
                        self.source.addItem(f"Z-corrected · {channel.name}", ("corrected", i))
                    if not prepared.outdated and i in prepared.prepared_channels:
                        self.source.addItem(f"Prepared · {channel.name}", ("prepared", i))
                selected = next((i for i in range(self.source.count()) if self.source.itemData(i) == selection), 0)
                self.source.setCurrentIndex(selected)
        selected = self.nuclear_reference.currentData()
        context = self.window.interface.presentation
        self.nuclear_reference.setVisible(data is not None and not context.association and not context.nuclear)
        for action in (*self.boundary_actions, self.plane_indicator):
            action.setVisible(context.nuclear)
        with QSignalBlocker(self.nuclear_reference):
            self.nuclear_reference.clear()
            self.nuclear_reference.addItem("No nuclear sampling reference", None)
            for session in state.sessions.values():
                if session.scientific_role == "nuclear":
                    self.nuclear_reference.addItem(f"Read-only reference · {session.display_name}", session.session_id)
            self.nuclear_reference.setCurrentIndex(max(0, self.nuclear_reference.findData(selected)))
        self.schedule()

    def _scene_changed(self, *_):
        geometry = (sampling_preview(self.window)[0]
                    if self.plane_indicator.isChecked() and self.window.interface.presentation.nuclear else None)
        self.scene.update(geometry)

    def _main_pick(self, viewer, event):
        if (not self.isVisible() or self.grid is None or viewer.dims.ndisplay != 2 or
                event.button != 1 or event.modifiers or
                getattr(viewer.layers.selection.active, "mode", "pan_zoom") != "pan_zoom"):
            return
        yield
        if event.type == "mouse_release":
            for field, value, dz in zip(self.fields, event.position[-3:], self.state.voxel_spacing_zyx_um):
                with QSignalBlocker(field):
                    field.setValue(round(value / dz))
            self.schedule()

    def _viewer_moved(self, event=None):
        dims = self.viewer.dims
        if self._syncing or self.grid is None or dims.ndim < 3:
            return
        spacing = self.state.voxel_spacing_zyx_um
        point = tuple(dims.point)
        changed = {i for i, (a, b) in enumerate(zip(point, self._last_point)) if a != b}
        self._last_point = point
        for axis in set(dims.not_displayed) | changed:
            index = axis - (dims.ndim - 3)
            if 0 <= index < 3:
                with QSignalBlocker(self.fields[index]):
                    self.fields[index].setValue(round(dims.point[axis] / spacing[index]))
        self.schedule()

    def _navigate(self, *_):
        if self.grid is None:
            return
        dims = self.viewer.dims
        self._syncing = True
        try:
            if dims.ndim >= 3:
                axes = tuple(range(dims.ndim - 3, dims.ndim))
                dims.set_point(axes, tuple(f.value() * d for f, d in zip(self.fields, self.state.voxel_spacing_zyx_um)))
        finally:
            self._last_point = tuple(dims.point)
            self._syncing = False
        self.schedule()

    def pick(self, event):
        axes = self.views.get(event.inaxes)
        if (axes is None or self.grid is None or event.xdata is None
                or event.ydata is None or event.button != 1):
            return
        voxel = [field.value() for field in self.fields]
        for axis, value in zip(axes, (event.ydata, event.xdata)):
            voxel[axis] = int(np.floor(value / self.state.voxel_spacing_zyx_um[axis] + .5))
            with QSignalBlocker(self.fields[axis]):
                self.fields[axis].setValue(voxel[axis])
        self._navigate()
        layer = self._review_layer()
        if layer is None:
            return
        local = np.asarray(voxel) - (0, *self.state.working_offset_yx)
        value = None
        if np.all(local >= 0) and np.all(local < layer.data.shape):
            labels, shown, _, _ = self._mask_pixels(layer, self._measurements(), tuple(local))
            if shown:
                value = labels
        self.selection.select_mask(layer, value)

    def _review_layer(self):
        state = self.state
        display = self.window.mask_display
        layer = self.selection.selected_layer
        stage = self.window.navigation.current_workflow
        if (stage in {"matching", "association_review"}
                or not self.selection.review_enabled or layer is None or layer.opacity <= 0
                or str(layer.mode) != "pan_zoom" or display.suspended or self.window.geometry_panel.busy
                or self.window._import_thread is not None
                or self.grid is None or self.grid is not state.working_dataset
                or not state.owns_mask_layer(layer)
                or not any(layer is display.layers.get(role) for role in ("raw", "edited", "filtered"))):
            return None
        spacing = state.voxel_spacing_zyx_um
        try:
            validate_roi_geometry(layer, spacing, self.grid.standardized_shape[1:],
                                  translate=np.asarray((0, *state.working_offset_yx)) * spacing)
        except ValueError:
            return None
        return layer

    def _measurements(self):
        state = self.state
        result = state.filtering_result
        if (result is not None and state.filtering_is_current and state.segmentation_is_current
                and (not self.review.filters_pending or self.review.filter_settings() == result["settings"])
                and tuple(result["raw_mask_shape"]) == self.grid.standardized_shape[1:]):
            return result

    def _mask_pixels(self, layer, result, key):
        """Apply identical visibility rules to a single voxel or a displayed plane."""
        measured = effective_masks(self.state.segmentation_result)[key] if result is not None else None
        if layer is None:
            labels = measured
            shown = labels != 0
        else:
            labels = layer.data[key]
            shown = (labels != 0) & (layer.colormap.map(labels)[..., 3] > 0)
        retained = excluded = False
        show_retained = self.options["retained"].isChecked()
        show_excluded = self.options["excluded"].isChecked()
        if result is not None:
            retained = (labels != 0) & (result["filtered_masks"][key] == labels)
            excluded = (labels != 0) & (measured == labels) & ~retained
            if not show_retained:
                shown &= ~retained
            if not show_excluded:
                shown &= ~excluded
        return labels, shown & (show_retained or show_excluded), retained, excluded

    def _appearance_changed(self):
        for axis in self.views:
            self._images.pop((axis, "overlay"), None)
        self.schedule()

    def sampling_overlay(self):
        state = self.state
        context = self.window.interface.presentation
        if context.nuclear:
            geometry, status = sampling_preview(self.window)
            roi = (state.scientific_roi if state.segmentation_is_current and state.scientific_roi_reviewed
                   and state.active_session.roi_grid_compatible else None)
            return geometry, status, roi
        owner = (state.matching_pair.session_id("nuclear") if context.association
                 else self.nuclear_reference.currentData())
        reference = state.sessions.get(owner)
        if reference is None:
            status = "Select the nuclear session in Session Pair" if context.association else "Cytoplasmic measurements"
            return None, status, None
        name = f"Read-only nuclear reference · {reference.display_name}"
        q = reference.quantification_result
        if not (reference.quantification_is_current and reference.scientific_roi_reviewed and q
                and reference.roi_grid_compatible and q["session_id"] == reference.session_id):
            return None, f"{name} · Reviewed geometry unavailable", None
        nz = self.grid.standardized_shape[1]
        geometry = SamplingGeometry.from_settings(q["filter_settings"], nz, state.voxel_spacing_zyx_um[0])
        return geometry, name, reference.scientific_roi

    def assign(self, key):
        if self.grid is not None and self.window.interface.presentation.nuclear:
            self.review.assign_boundary(key, self.fields[0].value())

    def schedule(self, *_):
        if self._disposed:
            return
        if hasattr(self, "plane_indicator"):
            self._scene_changed()
        if self.isVisible() and hasattr(self, "timer"):
            self.timer.start(0)

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule()

    def draw(self):
        data = self.grid
        choice = self.source.currentData()
        if not choice or data is None or self.state.voxel_spacing_zyx_um is None:
            self.figure.clear()
            self.views.clear()
            self.key_label.hide()
            self.status.setText("Open a calibrated fluorescence stack to inspect optical sections.")
            self.canvas.draw_idle()
            return
        kind, channel = choice
        state = self.state
        origin = np.array((0, *state.working_offset_yx))
        coords = np.array([f.value() for f in self.fields])
        pos = coords - origin
        spacing = np.asarray(state.voxel_spacing_zyx_um)
        volume = (self.window.image_preparation.prepared_channels[channel] if kind == "prepared"
                  else data.data_czyx[channel])
        shape = np.array(volume.shape)
        if np.any(pos < 0) or np.any(pos >= shape):
            return
        names = tuple(SECTIONS) if self.options["xy"].isChecked() else ("XZ", "YZ")
        cloud = self.options["3d"].isChecked()
        if tuple(self.views.values()) != tuple(SECTIONS[n] for n in names) or cloud != bool(self._overview):
            self.figure.clear()
            self._appearance = None
            self._images.clear()
            self._annotations.clear()
            self._geometry_key = self._overview_key = None
            columns = len(names) + int(cloud)
            self._overview = self.figure.add_subplot(1, columns, columns, projection="3d") if cloud else None
            self.views = {self.figure.add_subplot(1, columns, i): SECTIONS[name]
                          for i, name in enumerate(names, 1)}
        for (axis, axes), name in zip(self.views.items(), names):
            v, h = axes
            extent = tuple(value for a in (h, v) for value in
                           ((origin[a] - .5) * spacing[a], (origin[a] + shape[a] - .5) * spacing[a]))
            fixed = next(a for a in range(3) if a not in axes)
            source_key = (id(data), choice, pos[fixed], id(state.z_preview_report(channel)),
                          id(self.window.image_preparation.prepared_channels.get(channel)))
            # Reset the view limits only when the calibrated grid changes.
            grid_key = (id(data), extent)
            if self._images.get(axis) != source_key:
                pixels = section(volume, axes, pos)
                if kind == "corrected":
                    gain = np.asarray(state.z_preview_report(channel)["gain"], dtype=np.float32)
                    pixels = pixels.astype(np.float32) * (gain[:, None] if v == 0 else gain[pos[0]])
                if not axis.images:
                    axis.imshow(pixels, origin="lower", interpolation="nearest", extent=extent, cmap="gray")
                    axis.axhline(0, color=COLORS["crosshair"], lw=.8, ls=":", zorder=4)
                    axis.axvline(0, color=COLORS["crosshair"], lw=.8, ls=":", zorder=4)
                    axis.set(title=name, xlabel=f"{'ZYX'[h]} (µm)", ylabel=f"{'ZYX'[v]} (µm)")
                else:
                    image = axis.images[0]
                    image.set_data(pixels)
                    image.set_extent(extent)
                    image.autoscale()
                layer = None
                if kind == "working":
                    layer = next((item for item in self.viewer.layers if item.metadata.get("nucytoseg_imported")
                                  and item.metadata.get("channel_index") == channel), None)
                elif kind == "corrected":
                    layer = self.window.z_correction.preview_layers.get(channel)
                else:
                    layer = self.window.image_preparation.preview_layers.get(channel)
                if layer is not None:
                    axis.images[0].set_clim(*layer.contrast_limits)
                self._images[axis] = source_key
            axis.lines[0].set_ydata([coords[v] * spacing[v]] * 2)
            axis.lines[1].set_xdata([coords[h] * spacing[h]] * 2)
            if self._images.get((axis, "grid")) != grid_key:
                axis.set_xlim(extent[:2])
                axis.set_ylim(extent[2:])
                self._images[axis, "grid"] = grid_key
        self.update_overlays(pos, spacing, origin, shape)
        self._style_sections(names)
        self.canvas.draw_idle()

    def _style_sections(self, names):
        theme = self.window.theme_combo.currentText()
        colors = THEMES.get(theme, THEMES["Dark"])
        width, height = self.canvas.width(), max(1, self.canvas.height())
        compact = height < 180
        appearance = (theme, width, height, bool(self._overview))
        if self._appearance == appearance:
            return
        self._appearance = appearance
        self.figure.set_facecolor(colors.surface)
        for (axis, axes), name in zip(self.views.items(), names):
            v, h = axes
            axis.set(xlabel="" if compact else f"{'ZYX'[h]} (µm)",
                     ylabel="" if compact else f"{'ZYX'[v]} (µm)",
                     title=f"{name} · µm" if compact else name)
        for axis in self.figure.axes:
            axis.set_facecolor(colors.field)
            axis.tick_params(colors=colors.muted)
            axis.xaxis.label.set_color(colors.text)
            axis.yaxis.label.set_color(colors.text)
            axis.title.set_color(colors.text)
            if hasattr(axis, "zaxis"):
                axis.zaxis.label.set_color(colors.text)
                for scale in (axis.xaxis, axis.yaxis, axis.zaxis):
                    scale.pane.set_facecolor(colors.raised)
            for spine in axis.spines.values():
                spine.set_color(colors.line)
        style_plot_type(self.figure)

    def update_overlays(self, pos, spacing, origin, shape):
        state = self.state
        geometry, status, roi = self.sampling_overlay()
        self.key_label.setVisible(geometry is not None and self.width() >= 800)
        visible = {key: action.isChecked() for key, action in self.options.items()}
        result = None if self.window.interface.presentation.association else self._measurements()
        layer = self._review_layer()
        selected = self.selection.label_for_layer(layer)
        if roi is not None and roi.shape != tuple(shape):
            roi = None
        geo_key = (None if geometry is None else (geometry.first, geometry.last, geometry.spacing,
                   geometry.effective.tobytes()), visible["tissue"], visible["guard"], visible["effective"])
        for axis, axes in self.views.items():
            for line in axis.lines[:2]:
                line.set_visible(visible["crosshair"])
            if axes[0] == 0 and geo_key != self._geometry_key:
                for artist in self._annotations.get(axis, ()):
                    artist.remove()
                self._annotations[axis] = annotate(axis, geometry, horizontal=True, tissue=visible["tissue"],
                                                   guards=visible["guard"], effective=visible["effective"])
            fixed = next(a for a in range(3) if a not in axes)
            overlay_key = (state.active_session_id, state.active_session.geometry_revision,
                           id(result), id(roi), self.selection.review_enabled, id(layer),
                           id(layer.data) if layer is not None else None, selected,
                           pos[fixed], visible["roi"], visible["excluded"], visible["retained"],
                           tuple(origin), tuple(shape))
            if self._images.get((axis, "overlay")) != overlay_key:
                size = tuple(shape[list(axes)])
                rgba = np.zeros((*size, 4), dtype=np.uint8)
                if roi is not None and visible["roi"]:
                    rgba[section(roi, axes, pos)] = (129, 143, 209, 65)
                if layer is not None or (result is not None and not self.selection.review_enabled):
                    key = tuple(pos[a] if a == fixed else slice(None) for a in range(3))
                    labels, shown, retained, excluded = self._mask_pixels(layer, result, key)
                    rgba[shown] = (135, 160, 190, 125)
                    if result is not None:
                        rgba[shown & retained] = (66, 203, 120, 130)
                        rgba[shown & excluded] = (225, 107, 153, 125)
                        rows, cols = np.ogrid[:size[0], :size[1]]
                        rgba[shown & excluded & ((rows + cols) % 4 == 0), 3] = 40
                    if selected is not None:
                        rgba[shown & (labels == selected)] = HIGHLIGHT_RGBA
                extent = axis.images[0].get_extent()
                if len(axis.images) == 1:
                    axis.imshow(rgba, extent=extent, origin="lower", interpolation="nearest", zorder=2)
                else:
                    axis.images[1].set_data(rgba)
                    axis.images[1].set_extent(extent)
                self._images[axis, "overlay"] = overlay_key
        self._geometry_key = geo_key
        overview_key = (geo_key, id(roi), visible["roi"], tuple(origin), tuple(shape), tuple(spacing))
        if self._overview and self._overview_key != overview_key:
            self._appearance = None
            self._overview.clear()
            overview(self._overview, geometry, roi if visible["roi"] else None, shape, origin, spacing,
                     tissue=visible["tissue"], guards=visible["guard"], effective=visible["effective"])
            self._overview_key = overview_key
        physical = (pos + origin) * spacing
        details = [status, "Z/Y/X (µm) " + " / ".join(f"{x:g}" for x in physical)]
        if geometry:
            details.append(geometry.plane_description(pos[0]))
            if not geometry.effective.any():
                details.append("Empty effective volume")
        if layer is not None or (result is not None and not self.selection.review_enabled):
            label, shown, retained, excluded = self._mask_pixels(layer, result, tuple(pos))
            if shown:
                classification = " · retained" if retained else " · excluded" if excluded else ""
                details.append(f"ID {int(label)}{classification}")
        if result is not None:
            q = state.quantification_result
            if state.quantification_is_current and q:
                if q["density_status"] == "valid":
                    details.append(f"{q['retained_nuclei_per_mm3']:g} nuclei/mm³")
                elif q["density_status"] == "empty sampling volume":
                    details.append("Density unavailable · empty sampling volume")
        elif self.window.filtering.busy:
            details.append("Calculating measurements…")
        elif state.filtering_result is None:
            details.append("Measurements unavailable")
        self.status.setText("   |   ".join(details))
        if geometry:
            self.status.setToolTip(f"Solid orange: first Z {geometry.first}. Dashed violet: last Z {geometry.last}. "
                                   "Amber bands: guard. Dotted teal: effective voxel edges. "
                                   "Green: retained. Striped pink: excluded.")
        else:
            self.status.setToolTip(status)

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        self.scene.close()
        self.viewer.mouse_drag_callbacks.remove(self._main_pick)
        self.viewer.dims.events.ndisplay.disconnect(self._scene_changed)
        self.viewer.dims.events.order.disconnect(self._scene_changed)
        self.viewer.dims.events.current_step.disconnect(self._viewer_moved)
