"""Read-only orthogonal views on the measured nuclear grid."""
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout

from .geometry_edit import effective_masks

# Vertical and horizontal array dimensions for each displayed section.
SECTIONS = {"XY": (1, 2), "XZ": (0, 2), "YZ": (0, 1)}


def section(array, axes, position):
    key = tuple(slice(None) if axis in axes else position[axis] for axis in range(3))
    return array[key]


class CountingInspector(QDialog):
    def __init__(self, state, parent=None):
        super().__init__(parent)
        q = state.quantification_result
        if not state.quantification_is_current or not q or state.active_session.scientific_role != "nuclear":
            raise ValueError("Review and accept the nuclear ROI and calculate current quantification.")
        if q["density_status"] != "valid":
            raise ValueError("A reviewed ROI with positive effective sampling volume is required.")
        self.setWindowTitle("Orthogonal counting volume")
        self.resize(940, 640)
        self.q = q
        self.roi = state.scientific_roi
        self.labels = effective_masks(state.segmentation_result)
        self.filtered = state.filtering_result["filtered_masks"]
        self.table = state.filtering_result["properties"]
        channel = state.active_session.source_channel_index
        if channel is None:
            channel = state.active_channel_index
        if channel is None:
            raise ValueError("The measured image channel is unavailable.")
        self.image = state.working_dataset.data_czyx[channel]
        self.spacing = np.asarray(q["voxel_spacing_zyx_um"])
        self.offset = np.array((0, *state.working_offset_yx))
        self.planes = np.asarray(q["effective_sampling_planes"], dtype=bool)
        root = QVBoxLayout(self)
        tools = QHBoxLayout()
        root.addLayout(tools)
        self.fields = []
        for name, length, offset in zip("ZYX", self.roi.shape, self.offset):
            field = QSpinBox()
            field.setAccessibleName(f"Acquisition {name} voxel")
            field.setPrefix(f"{name} ")
            field.setRange(int(offset), int(offset + length - 1))
            field.setValue(int(offset + length // 2))
            field.valueChanged.connect(self.draw)
            tools.addWidget(field)
            self.fields.append(field)
        self.cloud = QCheckBox("3D sampling overview")
        tools.addWidget(self.cloud)
        self.figure = Figure(layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        root.addWidget(self.canvas, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        root.addWidget(self.info)
        self.cloud.toggled.connect(self.draw)
        self.canvas.mpl_connect("button_press_event", self.pick)
        self.draw()
        # A nested event loop may deliver a worker completion or invalidate the ROI.
        for signal in (state.active_session_changed, state.segmentation_result_changed,
                       state.filtering_result_changed, state.scientific_roi_changed,
                       state.calibration_changed, state.quantification_result_changed):
            signal.connect(self.reject)

    def pick(self, event):
        axes = self.views.get(event.inaxes)
        if axes is None or event.xdata is None or event.ydata is None:
            return
        for axis, value in zip(axes, (event.ydata, event.xdata)):
            with QSignalBlocker(self.fields[axis]):
                self.fields[axis].setValue(int(np.floor(value / self.spacing[axis] + .5)))
        self.draw()

    def draw(self, *_):
        physical = np.array([field.value() for field in self.fields]) * self.spacing
        pos = tuple(field.value() - offset for field, offset in zip(self.fields, self.offset))
        self.figure.clear()
        self.views = {}
        for index, (name, axes) in enumerate(SECTIONS.items(), 1):
            axis = self.figure.add_subplot(2, 2, index)
            self.views[axis] = axes
            v, h = axes
            extent = []
            for a in (h, v):
                start = (self.offset[a] - .5) * self.spacing[a]
                extent.extend([start, start + self.roi.shape[a] * self.spacing[a]])
            options = dict(origin="lower", extent=extent, interpolation="nearest")
            axis.imshow(section(self.image, axes, pos), cmap="gray", **options)
            roi = section(self.roi, axes, pos)
            labels = section(self.labels, axes, pos)
            keep = section(self.filtered, axes, pos) != 0
            effective = self.planes[:, None] if v == 0 else self.planes[pos[0]]
            tissue = ((np.arange(len(self.planes)) >= self.q["first_tissue_z"]) &
                      (np.arange(len(self.planes)) <= self.q["last_tissue_z"]))
            tissue = tissue[:, None] if v == 0 else tissue[pos[0]]
            overlay = np.zeros((*roi.shape, 4), dtype=np.uint8)
            overlay[roi] = (140, 140, 210, 70)
            overlay[roi & tissue & ~effective] = (255, 175, 0, 130)
            overlay[roi & effective] = (0, 170, 245, 95)
            overlay[labels != 0] = (235, 80, 140, 180)
            overlay[keep] = (65, 235, 95, 180)
            axis.imshow(overlay, **options)
            if v == 0:
                for z in (self.q["first_tissue_z"] - .5, self.q["last_tissue_z"] + .5):
                    axis.axhline(z * self.spacing[0], color="orange", lw=1)
            axis.axhline(physical[v], color="white", lw=.7)
            axis.axvline(physical[h], color="white", lw=.7)
            axis.set(title=name, xlabel=f"{'ZYX'[h]} (µm)", ylabel=f"{'ZYX'[v]} (µm)")
        if self.cloud.isChecked():
            ax = self.figure.add_subplot(224, projection="3d")
            steps = np.maximum(1, np.ceil(np.array(self.roi.shape) / 36).astype(int))
            sampled = self.roi[tuple(slice(None, None, step) for step in steps)]
            coords = np.transpose(np.nonzero(sampled & self.planes[::steps[0], None, None]))
            xyz = ((coords * steps + self.offset) * self.spacing).T[::-1]
            ax.scatter(*xyz, s=2, alpha=.25)
            lengths = np.array(self.roi.shape) * self.spacing
            starts = (self.offset - .5) * self.spacing
            for setter, a in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), (2, 1, 0)):
                setter(starts[a], starts[a] + lengths[a])
            ax.set_box_aspect(lengths[::-1])
            ax.set(title="Sampled ROI overview", xlabel="X (µm)", ylabel="Y (µm)", zlabel="Z (µm)")
        obj = int(self.labels[pos])
        detail = "Background"
        if obj:
            row = self.table.loc[obj]
            detail = (f"ID {obj} · included" if self.filtered[pos] else
                      f"ID {obj} · excluded · {row.get('automatic_failure_reasons', '')} {row.get('manual_reason', '')}")
        q = self.q
        self.info.setText(
            f"{detail}   |   Z/Y/X (µm) {' / '.join(f'{n:g}' for n in physical)}\n"
            f"Green included · pink excluded · blue effective ROI · amber guard · violet remaining ROI\n"
            f"{q['counting_rule']}. {q['eligible_sampling_planes']} effective planes "
            f"({self.planes.sum() * self.spacing[0]:g} µm), {q['roi_effective_volume_um3']:g} µm³, "
            f"{q['retained_masks']} eligible nuclei, {q['retained_nuclei_per_mm3']:g} nuclei/mm³.")
        self.canvas.draw_idle()
