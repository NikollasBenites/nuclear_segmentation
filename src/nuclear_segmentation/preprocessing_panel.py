"""Phase 2B.1 projection and non-destructive XY crop controls."""
from __future__ import annotations

from contextlib import ExitStack
from qtpy.QtCore import QSignalBlocker, Signal
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .visual_components import action
from .collapsible_section import CollapsibleSection
from .results_panel import ScientificResultsSection
from .numeric_controls import SyncedNumericControl
from .ui_layout import add_stacked_combo_row, fit_combo_text
from .z_correction_panel import ZCorrectionPanel


class PreprocessingPanel(QWidget):
    normalization_calculate_requested = Signal(object)
    normalization_apply_requested = Signal()
    normalization_reset_requested = Signal()
    normalization_settings_changed = Signal()
    normalization_effective_input_changed = Signal()
    normalization_roi_draw_requested = Signal()
    normalization_roi_edit_requested = Signal()
    normalization_roi_clear_requested = Signal()
    normalization_roi_visibility_requested = Signal(bool)
    normalization_roi_reuse_crop_requested = Signal()
    generate_requested = Signal(int, str)
    clear_projection_requested = Signal()
    draw_requested = Signal(str)
    edit_requested = Signal()
    clear_requested = Signal()
    preview_requested = Signal()
    confirm_requested = Signal()
    cancel_requested = Signal()
    reset_requested = Signal()

    def __init__(self, project_state, parent=None):
        super().__init__(parent)
        self.project_state = project_state
        self._normalization_input_channel = None
        self._normalization_source_override = None
        self._normalization_automatic_source = "working_original"
        self._normalization_effective_source = "working_original"
        self._normalization_advanced = True
        normalization_page = QWidget()
        layout = QVBoxLayout(normalization_page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)

        normalization = CollapsibleSection("normalization", "Normalization")
        normalization_form = QFormLayout()
        normalization_form.setContentsMargins(10, 8, 10, 10)
        normalization_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        normalization_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.normalization_form = normalization_form
        self.normalization_channel_combo = QComboBox()
        self.normalization_input_combo = QComboBox()
        self.normalization_mode_combo = QComboBox()
        self.normalization_mode_combo.addItem(
            "Cellpose default", "cellpose_default"
        )
        self.normalization_mode_combo.addItem(
            "Percentile based", "percentile"
        )
        self.normalization_mode_combo.addItem(
            "ROI-derived fixed limits", "roi_fixed"
        )
        self.normalization_mode_combo.addItem("Disabled normalization", "disabled")
        add_stacked_combo_row(normalization_form, "Source channel", self.normalization_channel_combo)
        self.normalization_input_label = add_stacked_combo_row(
            normalization_form, "Normalization preview input", self.normalization_input_combo
        )
        add_stacked_combo_row(normalization_form, "Mode", self.normalization_mode_combo)
        self.percentiles = {}
        for key, value in (("lower", 1.), ("upper", 99.)):
            control = SyncedNumericControl(0, 100, 3, label=f"{key.title()} percentile")
            control.editor.setSingleStep(1.)
            control.setValue(value)
            self.percentiles[key] = control
            normalization_form.addRow(control)
        self.normalization_lower = self.percentiles["lower"].editor
        self.normalization_upper = self.percentiles["upper"].editor
        self.normalization_norm3d = QCheckBox("Normalize across Z")
        self.normalization_norm3d.setChecked(True)
        normalization_form.addRow("norm3D", self.normalization_norm3d)
        norm3d_note = QLabel(
            "norm3D controls whether Cellpose computes normalization statistics "
            "across the image volume. The displayed preview uses the existing "
            "preview transform as a visual reference; it is not an exact replay "
            "of Cellpose's internal normalization."
        )
        norm3d_note.setWordWrap(True)
        normalization_form.addRow(norm3d_note)
        self.normalization_calculate_button = action("Calculate and Preview", "sliders")
        self.normalization_apply_button = action("Apply Normalization", "check", "primary")
        self.normalization_reset_button = QPushButton("Reset Normalization")
        self.normalization_apply_button.setEnabled(False)
        normalization_form.addRow(self.normalization_calculate_button)
        normalization_form.addRow(self.normalization_apply_button)
        normalization_form.addRow(self.normalization_reset_button)
        self.normalization_status = QLabel(
            "Load a project image to configure normalization."
        )
        self.normalization_status.setWordWrap(True)
        normalization_form.addRow(self.normalization_status)
        normalization.set_content_layout(normalization_form)
        layout.addWidget(normalization)

        roi_section = CollapsibleSection("normalization_roi", "Normalization Reference ROI")
        roi_layout = QGridLayout()
        roi_layout.setContentsMargins(10, 8, 10, 10)
        self.normalization_roi_draw_button = QPushButton("Draw Polygon ROI")
        self.normalization_roi_edit_button = action("Edit ROI", "paint", "inspection")
        self.normalization_roi_clear_button = QPushButton("Clear ROI")
        self.normalization_roi_visibility_button = QPushButton("Hide ROI Mask")
        self.normalization_roi_visibility_button.setCheckable(True)
        self.normalization_roi_visibility_button.setChecked(True)
        self.normalization_roi_reuse_crop_button = QPushButton("Use Crop Polygon")
        for index, button in enumerate(
            (
                self.normalization_roi_draw_button,
                self.normalization_roi_edit_button,
                self.normalization_roi_clear_button,
                self.normalization_roi_visibility_button,
            )
        ):
            roi_layout.addWidget(button, index // 2, index % 2)
        roi_layout.addWidget(self.normalization_roi_reuse_crop_button, 2, 0, 1, 2)
        self.normalization_roi_status = QLabel(
            "No normalization ROI. ROI-derived fixed limits require one polygon."
        )
        self.normalization_roi_status.setWordWrap(True)
        roi_layout.addWidget(self.normalization_roi_status, 3, 0, 1, 2)
        roi_section.set_content_layout(roi_layout)
        layout.addWidget(roi_section)

        self.normalization_results = ScientificResultsSection(
            "normalization_results", "Normalization Results"
        )
        layout.addWidget(self.normalization_results)
        layout.addStretch(1)

        self.z_correction_panel = ZCorrectionPanel(project_state)

        self.normalization_calculate_button.clicked.connect(
            self._request_normalization_calculation
        )
        self.normalization_apply_button.clicked.connect(
            self.normalization_apply_requested
        )
        self.normalization_reset_button.clicked.connect(
            self.normalization_reset_requested
        )
        self.normalization_roi_draw_button.clicked.connect(
            self.normalization_roi_draw_requested
        )
        self.normalization_roi_edit_button.clicked.connect(
            self.normalization_roi_edit_requested
        )
        self.normalization_roi_clear_button.clicked.connect(
            self.normalization_roi_clear_requested
        )
        self.normalization_roi_visibility_button.toggled.connect(
            self.normalization_roi_visibility_requested
        )
        self.normalization_roi_reuse_crop_button.clicked.connect(
            self.normalization_roi_reuse_crop_requested
        )
        self.normalization_channel_combo.currentIndexChanged.connect(
            self.refresh_normalization_inputs
        )
        self.normalization_input_combo.currentIndexChanged.connect(self._normalization_source_selected)
        for signal in (
            self.normalization_channel_combo.currentIndexChanged,
            self.normalization_mode_combo.currentIndexChanged,
            self.normalization_lower.valueChanged,
            self.normalization_upper.valueChanged,
            self.normalization_norm3d.toggled,
        ):
            signal.connect(self._normalization_setting_changed)

        crop_page = QWidget()
        layout = QVBoxLayout(crop_page)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)
        projection = CollapsibleSection("projection", "XY Projection")
        projection_form = QFormLayout()
        projection_form.setContentsMargins(10, 8, 10, 10)
        projection_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        projection_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.channel_combo = QComboBox()
        self.method_combo = QComboBox()
        self.method_combo.addItem("Maximum intensity", "maximum")
        self.method_combo.addItem("Mean intensity", "mean")
        fit_combo_text(self.channel_combo)
        fit_combo_text(self.method_combo)
        self.generate_button = action("Generate Projection", "image")
        self.clear_projection_button = QPushButton("Clear Projection")
        self.clear_projection_button.setEnabled(False)
        self.generate_button.clicked.connect(self._request_projection)
        self.clear_projection_button.clicked.connect(self.clear_projection_requested)
        projection_form.addRow("Source channel", self.channel_combo)
        projection_form.addRow("Method", self.method_combo)
        projection_form.addRow(self.generate_button)
        projection_form.addRow(self.clear_projection_button)
        projection.set_content_layout(projection_form)
        layout.addWidget(projection)

        selection = CollapsibleSection("crop_selection", "XY Crop Selection")
        selection_grid = QGridLayout()
        selection_grid.setContentsMargins(10, 8, 10, 10)
        self.polygon_button = QPushButton("Draw Polygon")
        self.rectangle_button = QPushButton("Draw Box")
        self.rectangle_button.setAccessibleName("Draw rectangular ROI")
        self.edit_button = QPushButton("Edit ROI")
        self.clear_button = QPushButton("Clear ROI")
        self.polygon_button.clicked.connect(lambda: self.draw_requested.emit("polygon"))
        self.rectangle_button.clicked.connect(lambda: self.draw_requested.emit("rectangle"))
        self.edit_button.clicked.connect(self.edit_requested)
        self.clear_button.clicked.connect(self.clear_requested)
        for index, button in enumerate(
            (self.polygon_button, self.rectangle_button, self.edit_button, self.clear_button)
        ):
            selection_grid.addWidget(button, index // 2, index % 2)
        selection.set_content_layout(selection_grid)
        layout.addWidget(selection)

        crop = CollapsibleSection("crop_preview", "Crop Preview")
        crop_layout = QVBoxLayout()
        crop_layout.setContentsMargins(10, 8, 10, 10)
        self.preview_button = QPushButton("Preview Crop")
        self.confirm_button = action("Apply Crop", "check", "primary")
        self.cancel_button = QPushButton("Cancel Preview")
        self.reset_button = QPushButton("Reset Crop")
        self.preview_button.clicked.connect(self.preview_requested)
        self.confirm_button.clicked.connect(self.confirm_requested)
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.reset_button.clicked.connect(self.reset_requested)
        for button in (
            self.preview_button,
            self.confirm_button,
            self.cancel_button,
            self.reset_button,
        ):
            crop_layout.addWidget(button)
        crop.set_content_layout(crop_layout)
        layout.addWidget(crop)

        self.status_label = QLabel("Load a project image to generate an XY projection.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.pages = {
            "crop_roi": crop_page,
            "z_correction": self.z_correction_panel,
            "normalization": normalization_page,
        }
        project_state.channels_changed.connect(self.set_channels)
        project_state.z_correction_changed.connect(self._z_correction_changed)
        self.set_channels(project_state.channels)

    def set_channels(self, channels) -> None:
        selected = self.channel_combo.currentData()
        normalization_selected = self.normalization_channel_combo.currentData()
        self.channel_combo.blockSignals(True)
        self.normalization_channel_combo.blockSignals(True)
        self.channel_combo.clear()
        self.normalization_channel_combo.clear()
        for channel in channels:
            self.channel_combo.addItem(f"{channel.index}: {channel.name}", channel.index)
            self.normalization_channel_combo.addItem(channel.name, channel.index)
        if selected is not None:
            index = self.channel_combo.findData(selected)
            if index >= 0:
                self.channel_combo.setCurrentIndex(index)
        if normalization_selected is None:
            normalization_selected = self.project_state.active_channel_index
        index = self.normalization_channel_combo.findData(normalization_selected)
        if index >= 0:
            self.normalization_channel_combo.setCurrentIndex(index)
        self.channel_combo.blockSignals(False)
        self.normalization_channel_combo.blockSignals(False)
        self.refresh_normalization_inputs()
        self.generate_button.setEnabled(bool(channels))
        self.normalization_calculate_button.setEnabled(bool(channels))
        if not channels:
            self.normalization_apply_button.setEnabled(False)
            self.normalization_status.setText(
                "Load a project image to configure normalization."
            )

    def normalization_options(self) -> dict:
        options = self.normalization_settings(include_override=False)
        options["input_source"] = self._normalization_effective_source
        if not 0 <= options["lower"] < options["upper"] <= 100:
            raise ValueError("Percentiles must satisfy 0 <= lower < upper <= 100.")
        if options["channel_index"] is None:
            raise ValueError("Select a normalization source channel.")
        return options

    def normalization_settings(self, *, include_override=True) -> dict:
        lower = float(self.normalization_lower.value())
        upper = float(self.normalization_upper.value())
        settings = {
            "channel_index": self.normalization_channel_combo.currentData(),
            "mode": str(self.normalization_mode_combo.currentData()),
            "lower": lower,
            "upper": upper,
            "norm3D": bool(self.normalization_norm3d.isChecked()),
            "input_source": str(self.normalization_input_combo.currentData()),
        }
        if include_override:
            settings["input_source_override"] = self._normalization_source_override
        return settings

    def restore_normalization_settings(self, options):
        with ExitStack() as signals:
            fields = (
                (self.normalization_channel_combo, "channel_index"),
                (self.normalization_mode_combo, "mode"),
            )
            for field in (*[field for field, _ in fields], self.normalization_lower,
                          self.normalization_upper, self.normalization_norm3d):
                signals.enter_context(QSignalBlocker(field))
            for field, key in fields:
                index = field.findData(options[key])
                if index >= 0:
                    field.setCurrentIndex(index)
            self._normalization_input_channel = self.normalization_channel_combo.currentData()
            self._normalization_source_override = options.get("input_source_override", options["input_source"])
            self.refresh_normalization_inputs(notify=False)
            self.percentiles["lower"].setValue(options["lower"])
            self.percentiles["upper"].setValue(options["upper"])
            self.normalization_norm3d.setChecked(options["norm3D"])

    def set_normalization_advanced(self, advanced: bool) -> None:
        self._normalization_advanced = advanced
        self.normalization_form.setRowVisible(self.normalization_input_label, advanced)
        self.normalization_form.setRowVisible(self.normalization_input_combo, advanced)
        self._update_normalization_effective_input()

    @property
    def normalization_advanced(self) -> bool:
        return self._normalization_advanced

    def refresh_normalization_inputs(self, *args, notify=True) -> None:
        channel_index = self.normalization_channel_combo.currentData()
        if channel_index != self._normalization_input_channel:
            self._normalization_input_channel = channel_index
            self._normalization_source_override = None
        state = self.project_state
        options = state.z_correction_options.get(channel_index)
        corrected = (
            channel_index in state.z_correction_applied and options is not None
            and state.z_correction_reports.get(channel_index, {}).get("options") == options
        )
        self._normalization_automatic_source = (
            "z_corrected" if corrected and channel_index == state.active_channel_index
            and options.get("segmentation", True) else "working_original"
        )
        combo = self.normalization_input_combo
        with QSignalBlocker(combo):
            combo.clear()
            combo.addItem("Original working image", "working_original")
            if channel_index is not None:
                label = ("Z-corrected image (applied)" if corrected
                         else "Z-corrected image (requires applied correction)")
                combo.addItem(label, "z_corrected")
            position = combo.findData(self._normalization_source_override)
            combo.setCurrentIndex(position if position >= 0 else combo.findData(self._normalization_automatic_source))
        self._update_normalization_effective_input(notify=notify)

    def _update_normalization_effective_input(self, *, notify=True) -> None:
        source = (self.normalization_input_combo.currentData() if self._normalization_advanced
                  else self._normalization_automatic_source)
        if source != self._normalization_effective_source:
            self._normalization_effective_source = source
            if notify:
                self.normalization_effective_input_changed.emit()

    def _normalization_source_selected(self, *args) -> None:
        self._normalization_source_override = self.normalization_input_combo.currentData()
        self._update_normalization_effective_input(notify=False)
        if self._normalization_advanced:
            self._normalization_setting_changed()

    def _z_correction_changed(self, *args) -> None:
        self.refresh_normalization_inputs()

    def reset_normalization_input(self) -> None:
        self._normalization_source_override = None
        self.refresh_normalization_inputs(notify=False)

    def _request_normalization_calculation(self) -> None:
        try:
            options = self.normalization_options()
        except ValueError as error:
            self.set_normalization_status(str(error), preview_ready=False)
            return
        self.normalization_calculate_requested.emit(options)

    def _normalization_setting_changed(self, *args) -> None:
        self.normalization_apply_button.setEnabled(False)
        if self.project_state.dataset_ready:
            self.normalization_status.setText(
                "Normalization settings changed. Recalculate the preview before applying."
            )
        self.normalization_settings_changed.emit()

    def set_normalization_status(self, message: str, *, preview_ready=False) -> None:
        self.normalization_status.setText(str(message).splitlines()[0])
        self.normalization_apply_button.setEnabled(bool(preview_ready))

    def set_normalization_results(self, message: str, metrics=()) -> None:
        self.normalization_results.set_results(message, metrics)

    def set_normalization_roi_status(self, message: str) -> None:
        self.normalization_roi_status.setText(str(message))

    def reset_normalization_controls(self) -> None:
        self.normalization_mode_combo.setCurrentIndex(
            self.normalization_mode_combo.findData("cellpose_default")
        )
        self.normalization_lower.setValue(1.0)
        self.normalization_upper.setValue(99.0)
        self.normalization_norm3d.setChecked(True)
        self.set_channels(self.project_state.channels)
        self.set_normalization_status(
            "Cellpose default normalization selected. Calculate a preview to inspect intensities.",
            preview_ready=False,
        )

    def _request_projection(self) -> None:
        if self.channel_combo.currentData() is not None:
            self.generate_requested.emit(
                int(self.channel_combo.currentData()), self.method_combo.currentData()
            )

    def set_status(self, message: str) -> None:
        self.status_label.setText(str(message))

    def dispose(self) -> None:
        self.project_state.channels_changed.disconnect(self.set_channels)
        self.project_state.z_correction_changed.disconnect(
            self._z_correction_changed
        )
        self.z_correction_panel.dispose()
