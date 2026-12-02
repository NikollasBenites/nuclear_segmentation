"""Structured inspection of published compartment measurements."""
from napari.utils.colormaps import AVAILABLE_COLORMAPS
from qtpy.QtCore import Qt
from qtpy.QtGui import QColor
from qtpy.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from .compartment_metrics import Measurement
from .design_system import current_colors
from .visual_components import MetricGrid, ProportionBar, StatusIndicator, Swatch, action, note


class CompartmentDashboard(QWidget):
    def __init__(self, window, show_measurements):
        super().__init__()
        self.window = window
        self._last = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.summary = StatusIndicator()
        layout.addWidget(self.summary)

        self.occupancy = QWidget()
        volume = QVBoxLayout(self.occupancy)
        volume.setContentsMargins(0, 0, 0, 0)
        self._heading(volume, "Cytoplasmic volume fraction")
        self.volume_status = StatusIndicator()
        self.volume_values = MetricGrid()
        self.volume_bar = ProportionBar()
        self.volume_bar.setAccessibleName("Occupied and remaining effective sampling volume")
        self.volume_definition = note("Retained cytoplasmic mask voxels within the accepted nuclear sampling ROI and eligible Z planes, including guard-zone restrictions.")
        self.volume_legend = QWidget()
        legend = QHBoxLayout(self.volume_legend)
        legend.setContentsMargins(0, 0, 0, 0)
        self.occupied_swatch = Swatch(current_colors().accent)
        self.remaining_swatch = Swatch(current_colors().interactive_border)
        for swatch, caption in ((self.occupied_swatch, "Occupied by retained cytoplasmic masks"),
                                (self.remaining_swatch, "Remaining effective sampling volume")):
            legend.addWidget(swatch)
            legend.addWidget(note(caption))
        legend.addStretch(1)
        self.inspect = action("Inspect Cytoplasmic Occupancy", "eye", "inspection")
        self.inspect.clicked.connect(window._inspect_occupancy)
        for widget in (self.volume_status, self.volume_definition, self.volume_values, self.volume_bar, self.volume_legend):
            volume.addWidget(widget)
        volume.addWidget(self.inspect, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.occupancy)

        self._heading(layout, "Marker Intensity Measurements")
        self.intensity_status = StatusIndicator()
        self.intensity_values = MetricGrid()
        self.units = note("Acquisition intensity units (a.u.). Column names identify the executed within-mask measurements.")
        layout.addWidget(self.intensity_status)
        layout.addWidget(self.intensity_values)
        layout.addWidget(self.units)
        self.channels = QWidget()
        self.channel_grid = QGridLayout(self.channels)
        self.channel_grid.setContentsMargins(0, 0, 0, 0)
        self.channel_grid.setColumnStretch(1, 1)
        layout.addWidget(self.channels)
        actions = QHBoxLayout()
        self.view = action("View Measurements", "bars")
        self.view.clicked.connect(show_measurements)
        self.export = action("Export Intensities", "export")
        self.export.clicked.connect(window._export_marker_intensities)
        actions.addWidget(self.view)
        actions.addWidget(self.export)
        actions.addStretch(1)
        layout.addLayout(actions)

    @staticmethod
    def _heading(layout, title):
        label = note(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)

    def refresh(self, *, association):
        window = self.window
        key = window.compartment_readout_key()
        saved = window._compartment_readout
        job = window._project_job or {}
        self.occupancy.setVisible(association)
        self.inspect.setText("Restore previous display" if window._occupancy_layer is not None else "Inspect Cytoplasmic Occupancy")
        results = []
        for index in range(2):
            if job.get("kind") == "metrics" and job.get("identity", (None, None))[index] == key[index]:
                result = Measurement("Running")
            elif saved is None or saved[0][index] is None:
                result = Measurement("Not calculated")
            elif saved[0][index] != key[index]:
                result = Measurement("Outdated", message="Calculate measurements for the current sources and sampling settings.")
            else:
                result = saved[1][index]
            results.append(result)
        volume, intensity = results
        statuses = {volume.status, intensity.status} if association else {intensity.status}
        overall = "Partial" if "Current" in statuses and len(statuses) > 1 else (
            next(status for status in ("Running", "Failed", "Outdated", "Unavailable", "Current", "Not calculated") if status in statuses))
        self.summary.show_status(overall, f"Compartment measurements · {overall}")
        self.inspect.setEnabled(volume.status == "Current" and job.get("kind") != "occupancy")
        self.view.setEnabled(intensity.status == "Current")
        self.export.setEnabled(intensity.status == "Current")
        self.volume_status.show_status(volume.status, " · ".join(filter(None, (volume.status, volume.message))))
        self.intensity_status.show_status(intensity.status, " · ".join(filter(None, (intensity.status, intensity.message))))
        theme = current_colors()
        channels = tuple((channel.index, channel.colormap) for channel in window.project_state.channels)
        data = volume, intensity, theme, channels
        if data == self._last:
            return
        self._last = data
        self._show_volume(volume.value, theme)
        self._show_intensity(intensity.value, dict(channels))

    def _show_volume(self, value, theme):
        metrics = ()
        pieces = ()
        if value is not None:
            occupied, total = value["occupied_voxels"], value["sampling_voxels"]
            metrics = (("Occupancy", f"{value['volume_fraction']:.2%}"),
                       ("Occupied voxels", f"{occupied:,}"), ("Effective sampling voxels", f"{total:,}"),
                       ("Occupied volume", f"{value['occupied_um3']:,.6g} µm³"),
                       ("Effective sampling volume", f"{value['effective_um3']:,.6g} µm³"))
            pieces = ((occupied, theme.accent), (total - occupied, theme.interactive_border))
        self.volume_values.set_metrics(metrics)
        self.volume_bar.set_pieces(pieces)
        self.occupied_swatch.color = QColor(theme.accent)
        self.remaining_swatch.color = QColor(theme.interactive_border)
        self.volume_legend.setVisible(bool(pieces))

    def _show_intensity(self, value, colormaps):
        while self.channel_grid.count():
            self.channel_grid.takeAt(0).widget().deleteLater()
        self.units.setVisible(value is not None)
        self.channels.setVisible(value is not None)
        if value is None:
            self.intensity_values.set_metrics(())
            return
        self.intensity_values.set_metrics((("Eligible nuclei represented", f"{value['nuclei']:,}"),
                                           ("Measured channels", f"{len(value['channels']):,}"),
                                           ("Object/channel records", f"{value['records']:,}")))
        for row, (definition, count, finite) in enumerate(value["channels"]):
            cmap = AVAILABLE_COLORMAPS.get(colormaps.get(definition["index"], "gray"), AVAILABLE_COLORMAPS["gray"])
            swatch = Swatch(QColor.fromRgbF(*map(float, cmap.map([.85])[0])))
            self.channel_grid.addWidget(swatch, row, 0)
            self.channel_grid.addWidget(note(f"{definition['name']} · {definition['column']}"), row, 1)
            self.channel_grid.addWidget(note(f"{count:,} records · {finite:,} finite"), row, 2)
