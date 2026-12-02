"""Resolve ambiguous TIFF metadata before replacing the active project."""
from __future__ import annotations

import json
import math
from dataclasses import asdict

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from .collapsible_section import CollapsibleSection
from .design_system import SPACE
from .tiff_metadata import resolve_axis_calibration
from .visual_components import StatusIndicator, note


class MetadataResolutionDialog(QDialog):
    def __init__(self, inspection, parent=None):
        super().__init__(parent)
        self.inspection = inspection
        self.setWindowTitle("Resolve TIFF Metadata")
        screen = self.screen().availableGeometry()
        self.resize(min(750, int(screen.width() * 0.9)), min(700, int(screen.height() * 0.9)))
        self.import_options = None

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        stack = QVBoxLayout(content)
        stack.setSpacing(SPACE)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        info = QFormLayout()
        self._add_section(stack, "image", "Image Information", info)
        for title, value in (
            ("File", inspection.source_path.name),
            ("Format", inspection.source_format),
            ("Series", f"{inspection.index}: {inspection.name}"),
            ("Detected axes", inspection.reported_axes),
            ("Dimensions", " × ".join(map(str, inspection.reported_shape))),
            ("Pixel type", inspection.dtype),
        ):
            info.addRow(title, note(value))
        self.channel_count = note()
        self.z_planes = note()
        info.addRow("Channels", self.channel_count)
        info.addRow("Z planes", self.z_planes)
        self.axes_override = QLineEdit()
        self.axes_override.setPlaceholderText("Use detected axes")
        self.axes_override.setAccessibleName("Axes interpretation")
        info.addRow("Axes interpretation", self.axes_override)
        info.addRow("", note("Use C for channels, Z for depth, and T for time. Enter the full axis order when confirmation is required."))
        self.time_index = QSpinBox()
        self.time_index.setAccessibleName("Time index")
        self.time_label = QLabel("Time index")
        info.addRow(self.time_label, self.time_index)

        grid = QGridLayout()
        self._add_section(stack, "calibration", "Spatial Calibration", grid)
        for column, heading in enumerate(("Axis", "Spacing (µm)", "Metadata source", "Status")):
            grid.addWidget(note(heading), 0, column)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 2)
        grid.setColumnStretch(3, 1)
        self.spacing_fields = {}
        self.source_choices = {}
        self.source_labels = {}
        self.status_labels = {}
        for row, axis in enumerate(inspection.calibration, 1):
            key = axis.axis
            grid.addWidget(QLabel(key), row, 0)
            field = QLineEdit()
            field.setAccessibleName(f"{key} spacing in micrometers")
            field.setPlaceholderText("Enter spacing")
            grid.addWidget(field, row, 1)
            self.spacing_fields[key] = field
            source_layout = QVBoxLayout()
            self.source_labels[key] = note()
            source_layout.addWidget(self.source_labels[key])
            choices = QComboBox()
            choices.setAccessibleName(f"{key} metadata source")
            choices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            choices.setMinimumContentsLength(12)
            choices.addItem("Choose metadata value", None)
            for index, candidate in enumerate(axis.candidates):
                if candidate.spacing_um is not None:
                    choices.addItem(f"{candidate.spacing_um:.12g} µm · {candidate.source}", index)
            choices.setVisible(choices.count() > 2 or (choices.count() == 2 and axis.status != "detected"))
            choices.currentIndexChanged.connect(lambda _, a=key: self._choose_source(a))
            source_layout.addWidget(choices)
            grid.addLayout(source_layout, row, 2)
            self.source_choices[key] = choices
            indicator = StatusIndicator()
            grid.addWidget(indicator, row, 3)
            self.status_labels[key] = indicator
            field.textChanged.connect(lambda _, a=key: self._edit_spacing(a))

        derived = QVBoxLayout()
        self._add_section(stack, "derived", "Derived Calibration", derived)
        self.derived = note()
        derived.addWidget(self.derived)
        diagnostics = QVBoxLayout()
        self._add_section(stack, "diagnostics", "Metadata Diagnostics", diagnostics)
        self.diagnostics = note()
        diagnostics.addWidget(self.diagnostics)

        advanced = QVBoxLayout()
        self.advanced = self._add_section(stack, "advanced", "Advanced Metadata Inspection", advanced, expanded=False)
        self.advanced.expanded_changed.connect(self._refresh_report)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.report.setMinimumHeight(150)
        advanced.addWidget(self.report)
        stack.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.continue_button = buttons.addButton("Continue Import", QDialogButtonBox.ButtonRole.AcceptRole)
        self.continue_button.setProperty("priority", "primary")
        self.continue_button.setDefault(True)
        reset = buttons.addButton("Reset to Detected Values", QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(self.reset)
        buttons.accepted.connect(self._continue)
        buttons.rejected.connect(self.reject)
        copy = QPushButton("Copy Metadata Report")
        copy.clicked.connect(self._copy_report)
        layout.addWidget(copy, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(buttons)

        self.axes_override.textChanged.connect(self._update)
        self.time_index.valueChanged.connect(self._update)
        self.reset()
        if self._axes_error():
            self.axes_override.setFocus()
        else:
            for axis in inspection.calibration:
                if axis.status != "detected":
                    self.spacing_fields[axis.axis].setFocus()
                    break

    @staticmethod
    def _add_section(stack, key, title, layout, *, expanded=True):
        section = CollapsibleSection(key, title, expanded=expanded)
        layout.setContentsMargins(SPACE, SPACE, SPACE, SPACE)
        section.set_content_layout(layout)
        stack.addWidget(section)
        return section

    def reset(self):
        self._manual = set()
        with QSignalBlocker(self.axes_override), QSignalBlocker(self.time_index):
            self.axes_override.clear()
            self.time_index.setValue(0)
        for axis in self.inspection.calibration:
            key = axis.axis
            field, choices = self.spacing_fields[key], self.source_choices[key]
            with QSignalBlocker(field), QSignalBlocker(choices):
                field.setText(str(axis.preferred.spacing_um) if axis.preferred else "")
                choices.setCurrentIndex(0)
        self._update()

    def _edit_spacing(self, axis):
        self._manual.add(axis)
        choices = self.source_choices[axis]
        with QSignalBlocker(choices):
            choices.setCurrentIndex(0)
        self._update()

    def _choose_source(self, axis):
        self._manual.discard(axis)
        calibration = next(item for item in self.inspection.calibration if item.axis == axis)
        index = self.source_choices[axis].currentData()
        candidate = calibration.preferred if index is None else calibration.candidates[index]
        field = self.spacing_fields[axis]
        with QSignalBlocker(field):
            field.setText(str(candidate.spacing_um) if candidate else "")
        self._update()

    def _axes_error(self):
        try:
            self.inspection.resolved_shape(self.axes_override.text().strip().upper() or None, self.time_index.value())
        except ValueError as error:
            return str(error)
        return ""

    def _update(self):
        axes = self.axes_override.text().strip().upper() or None
        detected = axes or self.inspection.reported_axes
        max_time = self.inspection.axis_size("T", detected) - 1 if len(detected) == len(self.inspection.shape) else 0
        with QSignalBlocker(self.time_index):
            self.time_index.setMaximum(max_time)
        self.time_label.setVisible(max_time > 0)
        self.time_index.setVisible(max_time > 0)

        error = self._axes_error()
        diagnostics = list(self.inspection.axes_diagnostics)
        if error and (axes or not diagnostics):
            diagnostics.append(error)
        shape = None if error else self.inspection.resolved_shape(axes, self.time_index.value())
        self.channel_count.setText(str(shape[0]) if shape else "Requires axis interpretation")
        self.z_planes.setText(str(shape[1]) if shape else "Requires axis interpretation")

        overrides, choices, records = {}, {}, {}
        for axis in self.inspection.calibration:
            key = axis.axis
            field = self.spacing_fields[key]
            choice = self.source_choices[key].currentData()
            candidate = axis.preferred if choice is None else axis.candidates[choice]
            source, status = (candidate.source if candidate else "Unavailable"), axis.status.capitalize()
            diagnostics.extend(axis.diagnostics)
            options = {}
            if key in self._manual:
                overrides[key] = options["override"] = field.text()
                source, status = "Manual override", "Manual"
            if choice is not None:
                choices[key] = options["choice"] = choice
                status = "Selected"
            try:
                records[key] = resolve_axis_calibration(axis, **options)
            except ValueError as error:
                if key in self._manual:
                    status = "Invalid"
                    diagnostics.append(str(error))
            self.source_labels[key].setText(source)
            self.status_labels[key].show_status(
                "Available" if key in records else "Requires attention", status,
            )
        spacing = tuple(records[key]["spacing_um"] for key in "ZYX") if len(records) == 3 else None
        self.derived.setText(self._derived_text(spacing, shape))
        diagnostics.extend(self.inspection.warnings)
        self.diagnostics.setText("\n".join(f"• {message}" for message in diagnostics))
        self._report_data = {
            "file": str(self.inspection.source_path), "format": self.inspection.source_format,
            "series_index": self.inspection.index, "series_name": self.inspection.name,
            "reported_axes": self.inspection.reported_axes,
            "reported_shape": self.inspection.reported_shape, "dtype": self.inspection.dtype,
            "resolved_axes": (axes or self.inspection.reported_axes) if shape else None,
            "time_index": self.time_index.value(), "sources_inspected": self.inspection.sources,
            "decisions": records, "diagnostics": diagnostics,
            "channels": self.inspection.channels, "acquisition": self.inspection.acquisition,
        }
        self._refresh_report()
        self.import_options = ({
            "axes_override": axes, "time_index": self.time_index.value(),
            "calibration_overrides": overrides, "calibration_choices": choices,
        } if shape and spacing else None)
        self.continue_button.setEnabled(self.import_options is not None)

    def _report_text(self):
        return json.dumps(
            {**self._report_data, "calibration": [asdict(axis) for axis in self.inspection.calibration]},
            ensure_ascii=False, indent=2, allow_nan=False,
        )

    def _refresh_report(self, *_):
        if self.advanced.expanded:
            self.report.setPlainText(self._report_text())

    def _copy_report(self):
        QApplication.clipboard().setText(self._report_text())

    @staticmethod
    def _derived_text(spacing, shape):
        if spacing is None:
            return "Resolve Z, Y and X spacing to see derived calibration."
        z, y, x = spacing
        values = [(math.prod(spacing), "Voxel volume", "µm³"),
                  (z / (y / 2 + x / 2) if y / 2 + x / 2 else math.inf, "Z/XY anisotropy", "")]
        lines = [f"{name}  {value:.6g} {unit}".rstrip() for value, name, unit in values if math.isfinite(value) and value > 0]
        if shape:
            extent = [length * step for length, step in zip(shape[-3:], spacing)]
            if all(math.isfinite(value) for value in extent):
                lines.append("Physical dimensions (Z × Y × X)  " + " × ".join(f"{value:.6g}" for value in extent) + " µm")
        return "\n".join(lines)

    def _continue(self):
        if self.import_options is not None:
            self.accept()
