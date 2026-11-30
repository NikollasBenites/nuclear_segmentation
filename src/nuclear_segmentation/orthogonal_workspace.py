"""Nonmodal, calibrated fluorescence sections of the active working grid."""
from contextlib import ExitStack

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from qtpy.QtCore import Qt, QSignalBlocker, QTimer
from qtpy.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QMenu, QPushButton,
                            QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from .counting_inspector import SECTIONS, section
from .geometry_edit import effective_masks
from .ui_layout import fit_combo_text


class OrthogonalWorkspace(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.state = window.project_state
        self.review = window.context_panel.mask_review_page
        self.viewer = window.embedding.viewer
        self.grid = None
        self._session = None
        self._positions = {}
        self._syncing = False
        self.views = {}
        self.options = {}
        self.figure = Figure(layout="constrained")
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
        self.options_button = QToolButton()
        self.options_button.setText("View")
        self.options_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.options_button)
        self.options_button.setMenu(self.menu)
        bar.addWidget(self.options_button)
        self._option("xy", "Show XY section", False)
        self.menu.addSeparator()
        for key in ("first", "last"):
            action = self.menu.addAction(f"Set {key} tissue Z from crosshair")
            action.triggered.connect(lambda checked=False, k=key: self.assign(k))
        self.detach_button = QPushButton("Detach")
        bar.addWidget(self.detach_button)
        root.addWidget(self.canvas, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.draw)
        self.source.currentIndexChanged.connect(self.schedule)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.viewer.dims.events.current_step.connect(self._viewer_moved)
        for signal in (self.state.active_session_changed, self.state.changed,
                       self.state.channels_changed, self.state.calibration_changed,
                       self.state.z_correction_changed, window.image_preparation.prepared_changed,
                       window.crop_workspace.working_dataset_changed):
            signal.connect(self.refresh_sources)
        for signal in (self.state.filtering_result_changed, self.state.quantification_result_changed,
                       self.state.scientific_roi_changed, self.state.segmentation_result_changed,
                       self.review.filters_edited, self.review.sampling_edited):
            signal.connect(self.schedule)
        self.refresh_sources()

    def _option(self, key, title, checked=True):
        action = self.menu.addAction(title)
        action.setCheckable(True)
        action.setChecked(checked)
        action.toggled.connect(self.schedule)
        self.options[key] = action
        return action

    def refresh_sources(self, *_):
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
                self._viewer_moved()
        with QSignalBlocker(self.source):
            self.source.clear()
            if data is not None:
                prepared = self.window.image_preparation
                for channel in state.channels:
                    i = channel.index
                    self.source.addItem(f"Working · {channel.name}", ("working", i))
                    report = state.z_correction_reports.get(i, {})
                    if np.shape(report.get("gain")) == (data.standardized_shape[1],):
                        self.source.addItem(f"Z-corrected · {channel.name}", ("corrected", i))
                    if not prepared.outdated and i in prepared.prepared_channels:
                        self.source.addItem(f"Prepared · {channel.name}", ("prepared", i))
                self.source.setCurrentIndex(max(0, self.source.findData(selection)))
        self.schedule()

    def _viewer_moved(self, event=None):
        dims = self.viewer.dims
        if self._syncing or self.grid is None or dims.ndim < 3:
            return
        spacing = self.state.voxel_spacing_zyx_um
        for axis in dims.not_displayed:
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
            self._syncing = False
        self.schedule()

    def pick(self, event):
        axes = self.views.get(event.inaxes)
        if axes is None or event.xdata is None or event.ydata is None or event.button != 1:
            return
        for axis, value in zip(axes, (event.ydata, event.xdata)):
            with QSignalBlocker(self.fields[axis]):
                self.fields[axis].setValue(int(np.floor(value / self.state.voxel_spacing_zyx_um[axis] + .5)))
        self._navigate()

    def assign(self, key):
        if self.grid is not None and self.state.active_session.scientific_role == "nuclear":
            self.review.assign_boundary(key, self.fields[0].value())

    def schedule(self, *_):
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
        if tuple(self.views.values()) != tuple(SECTIONS[n] for n in names):
            self.figure.clear()
            self.views = {self.figure.add_subplot(1, len(names), i): SECTIONS[name]
                          for i, name in enumerate(names, 1)}
        for (axis, axes), name in zip(self.views.items(), names):
            v, h = axes
            extent = tuple(value for a in (h, v) for value in
                           ((origin[a] - .5) * spacing[a], (origin[a] + shape[a] - .5) * spacing[a]))
            pixels = section(volume, axes, pos)
            if kind == "corrected":
                gain = np.asarray(state.z_correction_reports[channel]["gain"], dtype=np.float32)
                pixels = pixels.astype(np.float32) * (gain[:, None] if v == 0 else gain[pos[0]])
            if not axis.images:
                axis.imshow(pixels, origin="lower", interpolation="nearest", extent=extent, cmap="gray")
                axis.axhline(0, color="white", lw=.8, ls=":")
                axis.axvline(0, color="white", lw=.8, ls=":")
                axis.set(title=name, xlabel=f"{'ZYX'[h]} (µm)", ylabel=f"{'ZYX'[v]} (µm)")
            else:
                image = axis.images[0]
                image.set_data(pixels)
                image.set_extent(extent)
                image.autoscale()
            axis.lines[0].set_ydata([coords[v] * spacing[v]] * 2)
            axis.lines[1].set_xdata([coords[h] * spacing[h]] * 2)
            axis.set_xlim(extent[:2])
            axis.set_ylim(extent[2:])
        self.update_overlays(pos, spacing, origin, shape)
        self.canvas.draw_idle()

    def update_overlays(self, pos, spacing, origin, shape):
        physical = (pos + origin) * spacing
        self.status.setText("Z / Y / X (µm)   " + " / ".join(f"{x:g}" for x in physical))

    def dispose(self):
        self.timer.stop()
        self.viewer.dims.events.current_step.disconnect(self._viewer_moved)
