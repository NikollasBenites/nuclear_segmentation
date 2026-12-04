"""Application-owned controls for scientific results and prepared images."""
from __future__ import annotations

from qtpy.QtCore import QEvent, QLineF, QRect, QRectF, QSize, Qt, QUrl, Signal
from qtpy.QtGui import QColor, QDesktopServices, QPainter, QPen
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from .visual_components import action
from .collapsible_section import CollapsibleSection
from .image_preparation_panel import ImagePreparationPanel
from .results_panel import ScientificResultsSection
from .ui_layout import fit_combo_text
from .stages.export import SCIENTIFIC_OUTPUTS


class _ExportChannelDelegate(QStyledItemDelegate):
    """Draw and operate one high-contrast checkbox per export channel."""

    _indicator_size = 18
    _indicator_margin = 6

    def _indicator_rect(self, rect: QRect) -> QRect:
        return QRect(
            rect.left() + self._indicator_margin,
            rect.top() + (rect.height() - self._indicator_size) // 2,
            self._indicator_size,
            self._indicator_size,
        )

    def paint(self, painter: QPainter, option, index) -> None:
        item_option = QStyleOptionViewItem(option)
        self.initStyleOption(item_option, index)
        item_option.features &= ~QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        item_option.rect = item_option.rect.adjusted(
            self._indicator_size + 2 * self._indicator_margin, 0, 0, 0
        )
        super().paint(painter, item_option, index)
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        box = QRectF(self._indicator_rect(option.rect)).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        border = QColor("#63d9d0" if checked else "#b8c8d6")
        painter.setPen(QPen(border, 2.0))
        painter.setBrush(QColor("#2aa6b5") if checked else QColor("#08141e"))
        painter.drawRoundedRect(box, 3.0, 3.0)
        if checked:
            painter.setPen(
                QPen(
                    QColor("#06131c"),
                    2.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawLine(QLineF(
                box.left() + box.width() * 0.22,
                box.top() + box.height() * 0.53,
                box.left() + box.width() * 0.43,
                box.top() + box.height() * 0.74,
            ))
            painter.drawLine(QLineF(
                box.left() + box.width() * 0.43,
                box.top() + box.height() * 0.74,
                box.left() + box.width() * 0.80,
                box.top() + box.height() * 0.27,
            ))
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        if not (index.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            return False
        toggle = (
            event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and self._indicator_rect(option.rect).contains(event.position().toPoint())
        ) or (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Select)
        )
        if not toggle:
            return False
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        return model.setData(
            index,
            Qt.CheckState.Unchecked.value if checked else Qt.CheckState.Checked.value,
            Qt.ItemDataRole.CheckStateRole,
        )

    def sizeHint(self, option, index) -> QSize:
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), self._indicator_size + 8))
        return size


def choose_class_mask_options(parent, reference, target, nuclear):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Export masks by association class")
    form = QFormLayout(dialog)
    view = QComboBox()
    view.addItems(("Automatic", "Reviewed"))
    population = QComboBox()
    population.addItem("Both sessions", ("reference", "target"))
    population.addItem(f"Reference · {reference}", ("reference",))
    population.addItem(f"Target · {target}", ("target",))
    form.addRow("Reference", QLabel(reference))
    form.addRow("Target", QLabel(target))
    form.addRow("Decisions", view)
    form.addRow("Export masks for", population)
    description = "One calibrated 3D TIFF per class, with the original object IDs."
    if not nuclear:
        description += (" Cytoplasmic masks show participation in nuclear classes. "
                        "A shared target can appear in more than one file.")
    note = QLabel(description)
    note.setWordWrap(True)
    form.addRow(note)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return view.currentText() == "Reviewed", tuple(population.currentData())
    return None


class ImageExportPanel(QWidget):
    export_requested = Signal(object, str, str)
    scientific_options_changed = Signal()

    def __init__(self, parent=None, *, project_state=None):
        super().__init__(parent)
        self._busy = False
        self._applicable_scientific_outputs = None
        self.pair_context = False
        scientific_page = QWidget()
        outer = QVBoxLayout(scientific_page)
        outer.setContentsMargins(0, 8, 0, 0)
        self.context_message = QLabel()
        self.context_message.setWordWrap(True)
        outer.addWidget(self.context_message)
        self.activate_nuclear = QPushButton("Activate pair’s nuclear session")
        outer.addWidget(self.activate_nuclear)
        self.export_object_table = action("Export Cytoplasmic Measurements…", "export", "primary")
        outer.addWidget(self.export_object_table)
        self.export_class_masks = action("Export masks by association class…", "export", "primary")
        self.export_class_masks.hide()
        outer.addWidget(self.export_class_masks)
        options = CollapsibleSection("scientific_export_options", "Scientific Export Options")
        outputs = QVBoxLayout()
        outputs.setContentsMargins(10, 8, 10, 10)
        self.scientific_options = {}
        for key, name in SCIENTIFIC_OUTPUTS.items():
            checkbox = QCheckBox(name)
            checkbox.setChecked(True)
            checkbox.toggled.connect(self.scientific_options_changed)
            self.scientific_options[key] = checkbox
            outputs.addWidget(checkbox)
        bulk = QGridLayout()
        for column, (title, checked) in enumerate((("Select All", True), ("Clear Optional", False))):
            button = QPushButton(title)
            button.clicked.connect(lambda _, value=checked: self._check_scientific_options(value))
            bulk.addWidget(button, 0, column)
        outputs.addLayout(bulk)
        self.matched = QCheckBox("Matched quantification")
        self.matched.setToolTip("Include automatic and reviewed associations, linked measurements and matched nuclear densities.")
        self.matched.toggled.connect(self.scientific_options_changed)
        outputs.addWidget(self.matched)
        assets = CollapsibleSection("scientific_export_assets", "Additional Export Outputs")
        additional = QVBoxLayout()
        assets.set_content_layout(additional)
        outputs.addWidget(assets)
        from .export_profiles import ASSETS
        self.asset_options = {}
        for key, name in ASSETS.items():
            field = QCheckBox(name)
            self.asset_options[key] = field
            field.toggled.connect(self.scientific_options_changed)
            additional.addWidget(field)
        self.compartment_options = {}
        for key, text in (("occupancy", "Cytoplasmic volume fraction"), ("intensity", "Marker intensities")):
            field = QCheckBox(text)
            self.compartment_options[key] = field
            field.toggled.connect(self.scientific_options_changed)
            additional.addWidget(field)
        provenance = QLabel("Every export includes scientific provenance JSON.")
        provenance.setWordWrap(True)
        outputs.addWidget(provenance)
        options.set_content_layout(outputs)
        self.scientific_options_section = options
        outer.addWidget(options)
        self.scientific_button = action("Export Scientific Results", "export", "primary")
        self.scientific_button.setEnabled(False)
        outer.addWidget(self.scientific_button)
        self.scientific_progress = QProgressBar()
        self.scientific_progress.setRange(0, 0)
        self.scientific_progress.setTextVisible(False)
        self.scientific_progress.hide()
        outer.addWidget(self.scientific_progress)
        self.scientific_status = QLabel()
        self.scientific_status.setTextFormat(Qt.TextFormat.PlainText)
        self.scientific_status.setWordWrap(True)
        self.scientific_status.hide()
        outer.addWidget(self.scientific_status)
        self.open_export_folder = QPushButton("Open Export Folder")
        self.open_export_folder.hide()
        self.open_export_folder.clicked.connect(self._open_scientific_folder)
        outer.addWidget(self.open_export_folder)
        self._scientific_folder = None
        self.scientific_results = ScientificResultsSection("scientific_results_history", "Export Results")
        self.scientific_results.set_results("No scientific export completed.")
        outer.addWidget(self.scientific_results)
        outer.addStretch(1)

        image_page = QWidget()
        outer = QVBoxLayout(image_page)
        outer.setContentsMargins(0, 8, 0, 0)
        self.image_preparation_panel = None
        if project_state is not None:
            self.image_preparation_panel = ImagePreparationPanel(project_state)
            outer.addWidget(self.image_preparation_panel)
        section = CollapsibleSection("multichannel_tiff_export", "Step 2 — Export Prepared Images")
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 8, 10, 10)
        note = QLabel(
            "Export current prepared channels in the order below. Display contrast, "
            "gamma, opacity, and colormaps are never applied to TIFF pixels. "
            "Checkboxes control export; row highlighting is only for reordering."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.channels = QListWidget()
        self.channels.setObjectName("exportChannelList")
        self.channels.setItemDelegate(_ExportChannelDelegate(self.channels))
        self.channels.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.channels.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.channels.setMinimumHeight(150)
        layout.addWidget(self.channels)
        self.selection_counter = QLabel("0 of 0 channels selected")
        self.selection_counter.setObjectName("exportSelectionCounter")
        self.selection_counter.setToolTip(
            "Checked channels will be exported; the highlighted row is only used for ordering."
        )
        layout.addWidget(self.selection_counter)
        channel_actions = QGridLayout()
        self.select_all_button = QPushButton("Select All")
        self.clear_selection_button = QPushButton("Clear Selection")
        self.move_up_button = QPushButton("Move Up")
        self.move_down_button = QPushButton("Move Down")
        for position, button in enumerate(
            (
                self.select_all_button,
                self.clear_selection_button,
                self.move_up_button,
                self.move_down_button,
            )
        ):
            channel_actions.addWidget(button, position // 2, position % 2)
        layout.addLayout(channel_actions)
        self.format_combo = QComboBox()
        self.format_combo.addItem("OME-TIFF", "ome")
        self.format_combo.addItem("ImageJ TIFF", "imagej")
        self.pixel_type_combo = QComboBox()
        self.pixel_type_combo.addItem("Uint16 — SyGlass/proofreading", "uint16")
        self.pixel_type_combo.addItem("Float32 — prepared intensity scale", "float32")
        fit_combo_text(self.format_combo)
        fit_combo_text(self.pixel_type_combo)
        layout.addWidget(QLabel("Output format"))
        layout.addWidget(self.format_combo)
        layout.addWidget(QLabel("Pixel type"))
        layout.addWidget(self.pixel_type_combo)
        self.export_button = action("Export TIFF…", "export", "primary")
        self.export_button.setEnabled(False)
        layout.addWidget(self.export_button)
        self.status = QLabel("Generate prepared channel previews before exporting.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        section.set_content_layout(layout)
        outer.addWidget(section)
        self.results = ScientificResultsSection("image_export_results", "Export Results")
        self.results.set_results("No export completed.")
        outer.addWidget(self.results)
        outer.addStretch(1)
        self.pages = {
            "scientific_results": scientific_page,
            "multichannel_images": image_page,
        }
        if project_state is not None:
            from .project_export_panel import ProjectExportPanel
            self.workspace = ProjectExportPanel()
            # Retain legacy controls for API/profile clients. Desktop navigation owns the workspace.
            scientific_page.setParent(self)
            scientific_page.hide()
            self.pages["scientific_results"] = self.workspace
            section.hide()
            self.results.hide()
            self.return_to_workspace = QPushButton("Return to Project Export")
            outer.insertWidget(1, self.return_to_workspace)
        if project_state is None:
            # Standalone export controls do not have workflow navigation.
            standalone = QVBoxLayout(self)
            for page in self.pages.values():
                standalone.addWidget(page)

        self.select_all_button.clicked.connect(lambda: self._set_all_checked(True))
        self.clear_selection_button.clicked.connect(lambda: self._set_all_checked(False))
        self.move_up_button.clicked.connect(lambda: self._move_current(-1))
        self.move_down_button.clicked.connect(lambda: self._move_current(1))
        self.export_button.clicked.connect(self._request_export)
        self.channels.itemChanged.connect(self._update_selection_state)

    def set_prepared_channels(self, channels, provenance) -> None:
        previous_order = [
            int(self.channels.item(row).data(Qt.ItemDataRole.UserRole))
            for row in range(self.channels.count())
        ]
        checked = {
            int(self.channels.item(row).data(Qt.ItemDataRole.UserRole)): (
                self.channels.item(row).checkState() == Qt.CheckState.Checked
            )
            for row in range(self.channels.count())
        }
        by_index = {channel.index: channel for channel in channels}
        available = set(provenance)
        order = [index for index in previous_order if index in available]
        order.extend(index for index in provenance if index not in order)
        self.channels.blockSignals(True)
        self.channels.clear()
        for index in order:
            channel = by_index.get(index)
            report = provenance[index]
            name = report.get("channel_name", channel.name if channel else str(index))
            item = QListWidgetItem(f"{name} — {report['route_label']}")
            item.setData(Qt.ItemDataRole.UserRole, int(index))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            item.setCheckState(
                Qt.CheckState.Checked if checked.get(index, True) else Qt.CheckState.Unchecked
            )
            self.channels.addItem(item)
        self.channels.blockSignals(False)
        available_now = bool(order)
        self.status.setText(
            "Prepared channels ready. Drag rows or use Move Up/Down to set output order."
            if available_now
            else "Generate prepared channel previews before exporting."
        )
        self._update_selection_state()

    def selected_channel_order(self) -> list[int]:
        return [
            int(item.data(Qt.ItemDataRole.UserRole))
            for row in range(self.channels.count())
            if (item := self.channels.item(row)).checkState() == Qt.CheckState.Checked
        ]

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.channels.count()):
            self.channels.item(row).setCheckState(state)
        self._update_selection_state()

    def _move_current(self, offset: int) -> None:
        row = self.channels.currentRow()
        target = row + int(offset)
        if row < 0 or target < 0 or target >= self.channels.count():
            return
        item = self.channels.takeItem(row)
        self.channels.insertItem(target, item)
        self.channels.setCurrentRow(target)

    def _request_export(self) -> None:
        order = self.selected_channel_order()
        if not order:
            self.status.setText("Select at least one prepared channel to export.")
            return
        self.export_requested.emit(
            order,
            str(self.format_combo.currentData()),
            str(self.pixel_type_combo.currentData()),
        )

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.format_combo.setEnabled(not busy)
        self.pixel_type_combo.setEnabled(not busy)
        self.channels.setEnabled(not busy)
        if self.image_preparation_panel is not None:
            self.image_preparation_panel.setEnabled(not busy)
        self._update_selection_state()

    def apply_presentation(self, presentation, state):
        cyto = not presentation.nuclear and not presentation.association
        fields = self.scientific_options | self.compartment_options | self.asset_options | {"matched": self.matched}
        pair_only = {"matched", "occupancy", "cytoplasmic_labels"}
        self.pair_context = presentation.association
        self.export_class_masks.setVisible(self.pair_context)
        self._applicable_scientific_outputs = ({key for key in fields if key not in pair_only}
                                               if presentation.nuclear else set(fields) if presentation.association else set())
        for key, field in fields.items():
            field.setVisible(key in self._applicable_scientific_outputs)
        pair_nuclear = state.matching_pair.session_id("nuclear")
        wrong_owner = presentation.association and state.active_session_id != pair_nuclear
        self.activate_nuclear.setVisible(wrong_owner and pair_nuclear is not None)
        self.context_message.setVisible(cyto or wrong_owner)
        self.context_message.setText(
            "Export the current row-level measurements and their provenance. Prepared fluorescence is available under Multichannel Images."
            if cyto else "Select and activate the pair’s measured nuclear session to export its scientific results."
        )
        self.export_object_table.setVisible(cyto)
        self.export_object_table.setEnabled(state.filtering_is_current and not self.scientific_progress.isVisible())
        self.scientific_options_section.setVisible(not cyto)
        self.scientific_button.setVisible(not cyto)

    def selected_scientific_outputs(self):
        fields = self.scientific_options | self.compartment_options | self.asset_options | {"matched": self.matched}
        allowed = self._applicable_scientific_outputs
        return tuple(key for key, field in fields.items() if field.isChecked() and (allowed is None or key in allowed))

    def _check_scientific_options(self, checked: bool) -> None:
        for field in self.scientific_options.values():
            field.setChecked(checked)
        allowed = self._applicable_scientific_outputs
        if allowed is None or "matched" in allowed:
            self.matched.setChecked(checked and self.matched.isEnabled())
        if not checked:
            for key, field in (self.compartment_options | self.asset_options).items():
                if allowed is None or key in allowed:
                    field.setChecked(False)

    def set_scientific_busy(self, busy: bool) -> None:
        self.scientific_options_section.content.setEnabled(not busy)
        self.scientific_progress.setVisible(busy)
        self.scientific_button.setText("Exporting Scientific Results…" if busy else "Export Scientific Results")

    def _open_scientific_folder(self) -> None:
        if self._scientific_folder is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._scientific_folder)))

    def _update_selection_state(self, item=None) -> None:
        checked = 0
        total = self.channels.count()
        signals_were_blocked = self.channels.signalsBlocked()
        self.channels.blockSignals(True)
        for row in range(total):
            current = self.channels.item(row)
            included = current.checkState() == Qt.CheckState.Checked
            checked += int(included)
            current.setToolTip(
                "Included in TIFF export" if included else "Excluded from TIFF export"
            )
        self.channels.blockSignals(signals_were_blocked)
        self.selection_counter.setText(f"{checked} of {total} channels selected")
        self.export_button.setEnabled(not self._busy and checked > 0)

    def set_status(self, message: str) -> None:
        self.status.setText(str(message).splitlines()[0])

    def set_results(self, text: str, *, scientific_folder=None, metrics=()) -> None:
        if scientific_folder is not None:
            self.scientific_results.set_results(f"Scientific Results\nStatus: Completed\n{text}", metrics)
            self._scientific_folder = scientific_folder
            self.open_export_folder.show()
        else:
            self.results.set_results(f"Multichannel TIFF\nStatus: Completed\n{text}", metrics)

    def clear_scientific_history(self) -> None:
        self.scientific_results.set_results("No scientific export completed.")
        self._scientific_folder = None
        self.open_export_folder.hide()
        self.scientific_status.clear()
        self.scientific_status.hide()

    def reset(self) -> None:
        self.channels.clear()
        self._busy = False
        self.format_combo.setCurrentIndex(0)
        self.pixel_type_combo.setCurrentIndex(0)
        self.export_button.setEnabled(False)
        self.status.setText("Generate prepared channel previews before exporting.")
        self.results.set_results("No export completed.")
        self._check_scientific_options(True)
        for field in (self.compartment_options | self.asset_options).values():
            field.setChecked(False)
        self.clear_scientific_history()
        if hasattr(self, "workspace"):
            self.workspace.clear_project()
        self._update_selection_state()
