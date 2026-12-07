"""Persistent project export selection and preview in the NuCytoSeg context panel."""
from collections import Counter
from pathlib import Path

from qtpy.QtCore import QSignalBlocker, Qt, QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
                            QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy,
                            QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .collapsible_section import CollapsibleSection
from .core import safe_filename
from .display_names import participants, role_label
from .export_controls import CategoryButton, OutputRow
from .export_images_project import ImageSettings, channels
from .export_plan import CATEGORIES, COMPACT, PRESETS, capture, plan
from .export_sources import Inventory
from .visual_components import action, note

CHECKED = Qt.CheckState.Checked
USER = Qt.ItemDataRole.UserRole
RESULTS, IMAGES, MASKS, EXCHANGE = CATEGORIES
CATEGORY_INFO = (
    ("bars", "Export object measurements, density estimates, association results, quality control figures and scientific reports."),
    ("image", "Export original, normalized, Z-corrected or prepared multichannel fluorescence volumes."),
    ("segment", "Export segmentation geometry, retained populations, association classifications and scientific ROI masks."),
    ("export", "Prepare compatible fluorescence and label packages for external visualization and proofreading."),
)
MASK_GROUPS = ("Segmentation Sessions", "Association Classifications", "Scientific ROI and Sampling Masks")
SAMPLING = {"roi", "counting_roi", "counted", "guard"}


def section_title(text):
    label = note(text)
    label.setObjectName("exportSectionTitle")
    return label


def source_list(name):
    field = QListWidget()
    field.setAccessibleName(name)
    field.setWordWrap(True)
    field.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    field.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustToContents)
    field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return field


def size_source_list(field, rows):
    height = sum(max(23, field.sizeHintForRow(i)) for i in range(min(field.count(), rows)))
    field.setFixedHeight(height + 2 * field.frameWidth() + 3)


def combo(items):
    field = QComboBox()
    for text, data in items:
        field.addItem(text, data)
    field.setMinimumContentsLength(12)
    field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    field.currentTextChanged.connect(field.setToolTip)
    field.setToolTip(field.currentText())
    return field


def export_form():
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    return form


class ProjectExportPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.window_ref = None
        self.selected = set()
        self.orders = {}
        self.formats = {}
        self.inventory = self.preview = self.project = self.last_folder = None
        self.category = RESULTS
        self.source_choices = {}
        self.output_rows = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setObjectName("contextViewport")
        body = QWidget()
        self.scroll.setWidget(body)
        root.addWidget(self.scroll, 1)
        outer = QVBoxLayout(body)
        self.summary = note("Load a calibrated acquisition.")
        outer.addWidget(self.summary)
        form = export_form()
        self.preset = combo((s, s) for s in PRESETS)
        form.addRow("Selection preset", self.preset)
        outer.addLayout(form)
        outer.addWidget(note("Choose a preset, then adjust its output selections."))
        presets = QHBoxLayout()
        self.load_profile = QPushButton("Load Profile…")
        self.save_profile = QPushButton("Save Profile…")
        self.load_profile.clicked.connect(lambda: self.profile_dialog(False))
        self.save_profile.clicked.connect(lambda: self.profile_dialog(True))
        for button in (self.load_profile, self.save_profile):
            presets.addWidget(button)
        outer.addLayout(presets)

        self.category_buttons = {}
        self.categories = QButtonGroup(self)
        self.category_grid = QGridLayout()
        self.category_columns = 1
        for category, (symbol, description) in zip(CATEGORIES, CATEGORY_INFO, strict=True):
            button = CategoryButton(category, description, symbol)
            button.clicked.connect(lambda checked, category=category: self.set_category(category))
            self.category_buttons[category] = button
            self.categories.addButton(button)
            self.category_grid.addWidget(button, len(self.category_buttons) - 1, 0)
        outer.addLayout(self.category_grid)
        self.category_buttons[self.category].setChecked(True)

        self.mask_groups = source_list("Mask source group")
        self.mask_groups.addItems(MASK_GROUPS)
        self.mask_groups.setCurrentRow(0)
        self.mask_groups.setVisible(False)
        self.mask_groups.currentRowChanged.connect(self.show_options)
        outer.addWidget(self.mask_groups)
        self.label_identity = note("Label volumes keep integer object IDs, background zero, population membership, "
                                   "working grid, calibration and physical origin. Exact TIFF and available OME-Zarr "
                                   "outputs are listed below. The legacy scientific TIFF package requires uint16 IDs.")
        outer.addWidget(self.label_identity)

        self.image_controls = QWidget()
        image_form = export_form()
        image_form.setContentsMargins(0, 0, 0, 0)
        self.image_controls.setLayout(image_form)
        self.image_source = combo([("Original working", "original")])
        self.representation = combo([("Original working", "original")])
        self.channel_list = QListWidget()
        self.channel_list.setObjectName("exportChannelList")
        self.channel_list.setAccessibleName("Channels in export order")
        self.channel_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.channel_list.setMaximumHeight(125)
        self.channel_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.format = combo([("OME-TIFF / exact TIFF", "ome"), ("ImageJ TIFF", "imagej"), ("OME-Zarr pyramid", "zarr")])
        self.dtype = combo([("Native · exact intensity", "native"), ("Float32 · processed intensity", "float32"),
                            ("Uint16 · visualization rescaling", "uint16")])
        self.mask_version = combo([(s.title() + " masks", s) for s in ("retained", "edited", "raw")])
        image_form.addRow(section_title("Fluorescence settings"))
        image_form.addRow("Image representation", self.image_source)
        image_form.addRow("Exchange fluorescence", self.representation)
        self.image_details = note()
        image_form.addRow(self.image_details)
        image_form.addRow("Channels in export order", self.channel_list)
        reorder = QHBoxLayout()
        for text, step in (("Move Up", -1), ("Move Down", 1)):
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, step=step: self.move_channel(step))
            reorder.addWidget(button)
        image_form.addRow(reorder)
        image_form.addRow("Image format", self.format)
        image_form.addRow("TIFF intensity", self.dtype)
        self.intensity_help = note("Native TIFF and OME-Zarr preserve values. Float32 keeps the processed intensity scale. "
                                   "Visualization Uint16 rescales each channel from zero to its volume maximum. "
                                   "Use native values for quantitative intensity comparisons.")
        image_form.addRow(self.intensity_help)
        self.prepare = QPushButton("Prepare Image Channels…")
        image_form.addRow(self.prepare)
        outer.addWidget(self.image_controls)

        self.exchange_heading = section_title("3D Proofreading TIFF Exchange")
        self.exchange_help = note("Export calibrated fluorescence images and integer segmentation masks for external 3D "
                                  "visualization and proofreading. The package contains visualization Uint16 fluorescence, "
                                  "a Uint16 reference mask on the same calibrated grid, and a manifest. Tools → "
                                  "Compare Returned Mask reports differences. Committed geometry is edited "
                                  "through the NuCytoSeg proofreading workflow.")
        outer.addWidget(self.exchange_heading)
        outer.addWidget(self.exchange_help)
        self.source_heading = section_title("Export source")
        outer.addWidget(self.source_heading)
        self.sources = source_list("Project export sources")
        outer.addWidget(self.sources)
        self.source_details = note()
        outer.addWidget(self.source_details)
        dest = export_form()
        masks = export_form()
        masks.addRow("Exchange mask version", self.mask_version)
        self.evidence = combo([("Automatic and Reviewed", None), ("Automatic", "automatic"), ("Reviewed", "reviewed")])
        self.population = combo([("Both populations", None), ("Reference population", "reference"),
                                 ("Target population", "target")])
        masks.addRow("Evidence", self.evidence)
        masks.addRow("Population", self.population)
        self.skip_empty = QCheckBox("Skip empty classifications")
        masks.addRow(self.skip_empty)
        outer.addLayout(masks)
        self.association_help = note()
        outer.addWidget(self.association_help)

        self.outputs_heading = section_title("Available and pending outputs")
        outer.addWidget(self.outputs_heading)
        bulk = QHBoxLayout()
        self.select_ready = QPushButton("Select Ready")
        self.clear_group = QPushButton("Clear Shown")
        self.select_ready.setToolTip("Select ready outputs shown for this source and these filters.")
        self.clear_group.setToolTip("Clear only outputs shown for this source and these filters.")
        bulk.addWidget(self.select_ready)
        bulk.addWidget(self.clear_group)
        outer.addLayout(bulk)
        self.output_box = QVBoxLayout()
        outer.addLayout(self.output_box)
        self.empty_outputs = note()
        outer.addWidget(self.empty_outputs)

        outer.addWidget(section_title("Destination"))
        self.parent_path = QLineEdit()
        self.package = QLineEdit()
        browse = QPushButton("Choose Parent Folder…")
        browse.clicked.connect(self.browse)
        dest.addRow("Parent folder", self.parent_path)
        dest.addRow(browse)
        dest.addRow("Package name", self.package)
        self.simple = QCheckBox("Simple export")
        self.simple.setToolTip("Use the package root for standalone files. Clear for organized scientific folders.")
        dest.addRow(self.simple)
        self.forms = (form, image_form, masks, dest)
        for field in (self.parent_path, self.package):
            field.textChanged.connect(field.setToolTip)
        outer.addLayout(dest)

        self.tree_box = CollapsibleSection("project_export_preview", "Preview Files and Requirements", expanded=False)
        box = QVBoxLayout()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(135)
        box.addWidget(self.tree)
        self.tree_box.set_content_layout(box)
        outer.addWidget(self.tree_box)
        self.remove = QPushButton("Remove Unavailable Outputs")
        self.ready = QPushButton("Export Ready Outputs Only")
        self.export = action("Export Selected Outputs", "export", "primary")
        for button in (self.remove, self.ready):
            outer.addWidget(button)
        self.message = note()
        root.addWidget(self.message)
        self.open_folder = QPushButton("Open Export Folder")
        self.open_manifest = QPushButton("View Export Manifest")
        for button in (self.open_folder, self.open_manifest):
            outer.addWidget(button)
            button.hide()
        outer.addStretch(1)
        root.addWidget(self.export)
        self.preset.activated.connect(self.use_preset)
        self.skip_empty.toggled.connect(self.update_preview)
        self.simple.toggled.connect(self.update_preview)
        self.package.textChanged.connect(self.update_preview)
        self.parent_path.textChanged.connect(self.update_preview)
        self.remove.clicked.connect(self.remove_unavailable)
        self.ready.clicked.connect(lambda: self.execute(True))
        self.export.clicked.connect(lambda: self.execute(False))
        self.open_folder.clicked.connect(lambda: self.open_result(False))
        self.open_manifest.clicked.connect(lambda: self.open_result(True))
        self.prepare.clicked.connect(self.open_preparation)
        self.image_source.currentIndexChanged.connect(self.refresh)
        self.representation.currentIndexChanged.connect(self.refresh)
        self.channel_list.itemChanged.connect(self.change_order)
        self.channel_list.model().rowsMoved.connect(self.change_order)
        self.mask_version.currentIndexChanged.connect(self.refresh)
        self.sources.currentItemChanged.connect(self.select_source)
        self.evidence.currentIndexChanged.connect(self.show_options)
        self.population.currentIndexChanged.connect(self.show_options)
        self.select_ready.clicked.connect(lambda: self.bulk_select(True))
        self.clear_group.clicked.connect(lambda: self.bulk_select(False))
        for control in (self.format, self.dtype):
            control.currentIndexChanged.connect(self.set_format)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wrap = QFormLayout.RowWrapPolicy
        for form in getattr(self, "forms", ()):
            form.setRowWrapPolicy(wrap.WrapAllRows if self.width() < 460 else wrap.WrapLongRows)
        columns = 2 if self.width() >= 440 else 1
        if columns != self.category_columns:
            self.category_columns = columns
            for i, button in enumerate(self.category_buttons.values()):
                self.category_grid.removeWidget(button)
                self.category_grid.addWidget(button, i // columns, i % columns)
            self.category_grid.setColumnStretch(0, 1)
            self.category_grid.setColumnStretch(1, int(columns == 2))

    def profile_dialog(self, save):
        from .export_profiles import dialog
        dialog(self.window_ref, save)

    def set_format(self, *args):
        self.formats[self.image_source.currentData()] = (self.format.currentData(), self.dtype.currentData())
        self.refresh()

    def clear_project(self):
        if self.inventory is not None:
            self.inventory.options.clear()
        self.preview = self.inventory = self.project = self.last_folder = None
        self.selected.clear()
        self.orders.clear()
        self.formats.clear()
        self.source_choices.clear()
        self.sources.clear()
        self.set_output_rows(())
        for button in self.category_buttons.values():
            button.set_count(0)
        self.tree.clear()
        self.open_folder.hide()
        self.open_manifest.hide()
        self.message.clear()
        self.summary.setText("Load a calibrated acquisition.")

    def bind(self, window):
        self.window_ref = window

    def session_removed(self, confirmed):
        self.selected.difference_update(confirmed.exports)
        source = "normalized/" + confirmed.identity
        self.orders.pop(source, None)
        self.formats.pop(source, None)
        if confirmed.exports:
            self.update_custom_preset()
        self.refresh()
        if confirmed.exports:
            self.message.setText(f"Removed {len(confirmed.exports)} export selections tied to “{confirmed.name}”.")

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Select export parent", self.parent_path.text())
        if folder:
            self.parent_path.setText(folder)

    def open_result(self, manifest):
        if self.last_folder:
            path = self.last_folder / "export_manifest.json" if manifest else self.last_folder
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_preparation(self):
        self.window_ref.navigation.set_subpage("multichannel_images", emit=True)

    def refresh(self, *args):
        if self.window_ref is None:
            return
        w = self.window_ref
        state = w.project_state
        project = state.session_revision().project_id
        if self.project != project:
            self.selected.clear()
            self.orders.clear()
            self.formats.clear()
            self.inventory = self.preview = self.last_folder = None
            self.source_choices.clear()
            for control in (self.image_source, self.representation):
                with QSignalBlocker(control):
                    control.setCurrentIndex(control.findData("original"))
            with QSignalBlocker(self.mask_version):
                self.mask_version.setCurrentIndex(0)
            self.skip_empty.setChecked(False)
            self.simple.setChecked(False)
            self.project = project
            self.open_folder.hide()
            self.open_manifest.hide()
            self.message.clear()
            self.preset.setCurrentIndex(0)
            if state.original_dataset:
                self.package.setText(safe_filename(state.original_dataset.source_path.stem, 45) + "_Export")
                self.parent_path.setText(str(state.original_dataset.source_path.parent))
        image = self.image_source.currentData() or "original"
        exchange = self.representation.currentData() or "original"
        source = exchange if self.category == EXCHANGE else image
        fmt, dtype = self.formats.get(image, ("ome", "native"))
        with QSignalBlocker(self.format), QSignalBlocker(self.dtype):
            self.format.setCurrentIndex(self.format.findData(fmt))
            self.dtype.setCurrentIndex(self.dtype.findData(dtype))
        self.dtype.setEnabled(fmt != "zarr")
        settings = ImageSettings(source=exchange, format="ome", pixel_type="native",
                                 mask_version=self.mask_version.currentData())
        if self.inventory is not None:
            self.inventory.options.clear()
        self.inventory = Inventory(state, w.image_preparation, settings, filtering=w.filtering, orders=self.orders, formats=self.formats, selected=self.selected)
        self.fill_representations(self.image_source, image)
        self.fill_representations(self.representation, exchange)
        try:
            available = channels(state, w.image_preparation, source) if self.inventory.grid else {}
        except ValueError:
            # The inventory already carries the specific validation message.
            available = {}
        order = self.orders.get(source, list(available))
        channel = self.channel_list.currentItem()
        current_index = channel.data(USER) if channel else None
        names = {c.index: c.name for c in state.channels}
        with QSignalBlocker(self.channel_list):
            self.channel_list.clear()
            for i in dict.fromkeys([*order, *available]):
                rec = available.get(i)
                label = rec[1].get("route_label", rec[1].get("route", source)) if rec else "Unavailable"
                item = QListWidgetItem(f"{i} · {names.get(i, 'Missing channel')} · {label}")
                item.setToolTip(item.text())
                item.setData(USER, i)
                item.setCheckState(CHECKED if i in order else Qt.CheckState.Unchecked)
                self.channel_list.addItem(item)
                if i == current_index:
                    self.channel_list.setCurrentItem(item)
        option = self.inventory.options.get(("image", source, "image"))
        if option:
            readiness = ("Channels available on the working grid" if available
                         else option.reason or "No current channels")
            if self.category == IMAGES:
                readiness = option.reason or "Ready with the selected channels"
            self.image_details.setText(f"{option.description}\n{readiness}")
        else:
            self.image_details.setText("This fluorescence source is unavailable.")
        self.show_options()

    def fill_representations(self, field, current):
        with QSignalBlocker(field):
            field.clear()
            for key in self.inventory.representations:
                option = self.inventory.options.get(("image", key, "image"))
                field.addItem(option.owner if option else key.title(), key)
                if option:
                    field.setItemData(field.count() - 1, option.description, Qt.ItemDataRole.ToolTipRole)
            if field.findData(current) < 0:
                field.addItem("Unavailable fluorescence source", current)
            field.setCurrentIndex(field.findData(current))
            field.setToolTip(field.currentText())

    def change_order(self, *args):
        field = self.representation if self.category == EXCHANGE else self.image_source
        self.orders[field.currentData()] = [item.data(USER) for i in range(self.channel_list.count())
                                            if (item := self.channel_list.item(i)).checkState() == CHECKED]
        self.refresh()

    def move_channel(self, step):
        row = self.channel_list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.channel_list.count():
            return
        with QSignalBlocker(self.channel_list):
            item = self.channel_list.takeItem(row)
            self.channel_list.insertItem(target, item)
            self.channel_list.setCurrentItem(item)
        self.change_order()

    def set_category(self, category, source=None, output=None):
        if not isinstance(category, str):
            category = CATEGORIES[category]
        self.category = category
        self.category_buttons[category].setChecked(True)
        if source is not None:
            if category == IMAGES:
                with QSignalBlocker(self.image_source):
                    self.image_source.setCurrentIndex(self.image_source.findData(source[1]))
            if category == MASKS:
                group = 1 if source[0] != "session" else 2 if output in SAMPLING else 0
                with QSignalBlocker(self.mask_groups):
                    self.mask_groups.setCurrentRow(group)
            self.source_choices[self.source_scope()] = source
        self.refresh()

    def source_scope(self):
        return self.category, self.mask_groups.currentRow() if self.category == MASKS else None

    def current_options(self):
        if self.preset.currentText() == COMPACT:
            from .compact_export import options
            return options(self.inventory, self.selected)
        return self.inventory.options

    def category_options(self):
        options = [o for o in self.current_options().values() if o.category == self.category]
        if self.category != MASKS:
            return options
        group = self.mask_groups.currentRow()
        return [o for o in options if (
            1 if o.key[0] != "session" else 2 if o.key[2] in SAMPLING else 0) == group]

    def select_source(self, current, previous):
        if current:
            self.source_choices[self.source_scope()] = current.data(USER)
            self.show_options()

    def show_options(self, *args):
        if self.inventory is None:
            return
        category = self.category
        image, exchange, masks = category == IMAGES, category == EXCHANGE, category == MASKS
        self.mask_groups.setVisible(masks)
        if masks:
            size_source_list(self.mask_groups, len(MASK_GROUPS))
        self.label_identity.setVisible(masks)
        self.image_controls.setVisible(image or exchange)
        image_form = self.image_controls.layout()
        for field, visible in ((self.image_source, image), (self.representation, exchange),
                               (self.format, image), (self.dtype, image), (self.intensity_help, image)):
            image_form.setRowVisible(field, visible)
        self.exchange_heading.setVisible(exchange)
        self.exchange_help.setVisible(exchange)
        self.source_heading.setVisible(not image)
        self.sources.setVisible(not image)
        self.source_details.setVisible(not image)
        self.source_heading.setText("Segmentation Session" if exchange else "Export Source")
        options = self.category_options()
        owner = self.build_sources(options) if not image else ("image", self.image_source.currentData())
        options = [o for o in options if o.key[:2] == owner]
        association = bool(owner and masks and owner[0] in ("association", "integrated"))
        pair = association and owner[0] == "association"
        settings_form = self.forms[2]
        for field, visible in ((self.mask_version, exchange), (self.evidence, association),
                               (self.population, pair), (self.skip_empty, pair)):
            settings_form.setRowVisible(field, visible)
        self.association_help.setVisible(association)
        if association:
            decision = self.evidence.currentData()
            side = self.population.currentData() if pair else None
            options = [o for o in options if (decision is None or o.metadata.get("decisions") == decision)
                       and (side is None or o.metadata.get("side") == side)]
            association_options = [o for o in self.inventory.options.values() if o.key[:2] == owner and o.category == RESULTS]
            meta = association_options[0].metadata if association_options else {}
            if meta.get("modality") == "Nuclear_Cytoplasmic":
                text = ("Whole cytoplasmic objects may occur in multiple classes. Target classes follow target-side "
                        "membership in the chosen evidence.")
            elif not pair:
                text = ("Patterns contain unique reference objects for each observed, ordered combination. "
                        "Current component evidence is required.")
            else:
                text = "Output classes follow the selected evidence and population of this ordered pair."
            self.association_help.setText(text)
        self.set_output_rows(options)
        self.update_preview()

    def build_sources(self, options):
        owners = {}
        for option in options:
            owners.setdefault(option.key[:2], option)
        if self.category == MASKS and self.mask_groups.currentRow() == 1:
            for option in self.inventory.options.values():
                if option.key[0] == "integrated" and option.key[2] == "results":
                    owners.setdefault(option.key[:2], option)
        scope = self.source_scope()
        source = self.source_choices.get(scope)
        if source not in owners:
            source = next(iter(owners), None)
        existing = tuple((self.sources.item(i).data(USER), self.sources.item(i).text())
                         for i in range(self.sources.count()))
        labels = []
        seen = Counter()
        for key, option in owners.items():
            meta = option.metadata
            role = meta.get("scientific_role") or meta.get("modality") or "Multi-marker"
            label = role_label(option.owner, role.replace("_", "–").title() if key[0] == "session" else role.replace("_", "–"))
            seen[label.casefold()] += 1
            labels.append((key, label + (f" ({seen[label.casefold()]})" if seen[label.casefold()] > 1 else "")))
        with QSignalBlocker(self.sources):
            if tuple(labels) != existing:
                self.sources.clear()
                for key, label in labels:
                    item = QListWidgetItem(label)
                    item.setData(USER, key)
                    item.setToolTip(label)
                    self.sources.addItem(item)
            if source is not None:
                self.sources.setCurrentRow(list(owners).index(source))
        size_source_list(self.sources, 4)
        self.sources.setVisible(bool(owners))
        self.source_details.setText(self.describe_source(owners[source]) if source is not None else "")
        return source

    def describe_source(self, option):
        state = self.window_ref.project_state
        meta = option.metadata
        if option.key[0] == "session":
            session = state.sessions[option.key[1]]
            channel = next((c.name for c in state.channels if c.index == session.source_channel_index), "Unassigned")
            geometry = "Geometry current" if session.segmentation_is_current else "Geometry pending"
            measurements = "Measurements current" if session.filtering_is_current else "Measurements pending"
            retained = f" · {len(session.filtering_result['retained_ids']):,} retained" if session.filtering_is_current else ""
            return f"Channel {channel} · {geometry} · {measurements}{retained}"
        sessions = [m["session_id"] for m in meta.get("sessions", ())]
        current = (all(c["status"] == "Current" for c in meta["components"]) if "components" in meta
                   else meta.get("evidence_current"))
        text = participants(state, sessions[0], sessions[1:]) if sessions else option.owner
        return f"{text}\n{'Evidence current' if current else 'Evidence pending'}"

    def set_output_rows(self, options):
        keys = tuple(o.key for o in options)
        if keys != tuple(self.output_rows):
            for row in self.output_rows.values():
                self.output_box.removeWidget(row)
                row.hide()
                row.deleteLater()
            self.output_rows = {}
            for key in keys:
                row = OutputRow()
                row.check.toggled.connect(lambda checked, key=key: self.toggle(key, checked))
                self.output_box.addWidget(row)
                self.output_rows[key] = row
        for option in options:
            self.output_rows[option.key].update_option(option, option.key in self.selected)
        self.select_ready.setEnabled(any(not o.reason for o in options))
        self.clear_group.setEnabled(bool(self.selected.intersection(keys)))
        self.empty_outputs.setText("No outputs are listed for this source and configuration.")
        self.empty_outputs.setVisible(not keys)

    def update_custom_preset(self):
        if self.preset.currentText() != COMPACT:
            self.preset.setCurrentIndex(0)

    def toggle(self, key, checked):
        (self.selected.add if checked else self.selected.discard)(key)
        self.update_custom_preset()
        self.refresh()

    def bulk_select(self, select):
        if select:
            options = self.current_options()
            self.selected.update(key for key in self.output_rows if not options[key].reason)
        else:
            self.selected.difference_update(self.output_rows)
        self.update_custom_preset()
        self.refresh()

    def use_preset(self, *args):
        preset = self.preset.currentText()
        if preset == PRESETS[0] or self.inventory is None:
            self.refresh()
            return
        if preset == COMPACT:
            from .compact_export import preset_keys
            self.selected = preset_keys(self.inventory)
            self.refresh()
            return
        categories = {PRESETS[1]: CATEGORIES[:1], PRESETS[2]: CATEGORIES[3:], PRESETS[3]: CATEGORIES[1:2],
                      PRESETS[4]: CATEGORIES[2:3], PRESETS[5]: CATEGORIES}[preset]
        self.selected = {k for k, o in self.inventory.options.items() if not o.reason and o.category in categories
                         and k[-1] != "partial_results"
                         and not (k[-1] == "edited" and "identical" in o.description)
                         and (k[-1] != "tiff" or preset == PRESETS[5])}
        self.refresh()

    def remove_unavailable(self):
        self.selected.difference_update(i.option.key for i in self.preview.items if i.option.reason)
        self.update_custom_preset()
        self.refresh()

    def update_preview(self, *args):
        if self.inventory is None:
            return
        inv = self.inventory
        compact = self.preset.currentText() == COMPACT
        self.simple.setEnabled(not compact)
        self.simple.setToolTip("Compact Scientific Export uses its own folder layout." if compact else "")
        try:
            self.preview = plan(inv.options, self.selected, inv.project, inv.record, simple=self.simple.isChecked(),
                                preset=self.preset.currentText(), skip_empty=self.skip_empty.isChecked())
        except ValueError as error:
            self.preview = None
            self.tree.clear()
            self.summary.setText(str(error))
            self.export.setEnabled(False)
            self.ready.setEnabled(False)
            self.remove.hide()
            return
        pending = sum(bool(i.option.reason) for i in self.preview.items)
        selections = [i for i in self.preview.items if i.option.key[0] != "project"]
        sources = {i.option.key[:2]: i.option.owner for i in selections}
        self.tree.clear()
        nodes = {}
        def node(path):
            if path not in nodes:
                parent = node(path.parent) if path.parent != Path(".") else self.tree
                nodes[path] = QTreeWidgetItem(parent, [path.name])
                nodes[path].setToolTip(0, path.as_posix())
            return nodes[path]
        paths = set()
        dynamic = False
        volume_bytes = 0
        for item in self.preview.items:
            o = item.option
            if o.reason or item.omitted:
                entry = QTreeWidgetItem(self.tree, [f"{o.owner} · {o.title} · {o.reason or item.omitted}"])
                if o.key not in inv.options:
                    entry.setToolTip(0, "Unavailable source identity · " + " / ".join(o.key))
                continue
            entry = node(item.path)
            meta = o.metadata
            facts = [o.owner, o.title, item.path.as_posix()]
            if meta.get("dtype") and meta.get("shape"):
                from math import prod
                import numpy as np
                facts.append(f"{meta.get('axes', '')} {meta['shape']} · {meta['dtype']}")
                volume_bytes += prod(meta["shape"]) * np.dtype(meta["dtype"]).itemsize
            if meta.get("channel_names"):
                facts.append("Channel order · " + ", ".join(meta["channel_names"]))
            if meta.get("object_count") is not None:
                facts.append(f"{meta['object_count']} objects")
            entry.setToolTip(0, "\n".join(facts))
            if o.bundle and not o.files:
                QTreeWidgetItem(entry, ["Writer-generated package · file count determined at export"])
                dynamic = True
            if not o.bundle:
                paths.add(item.path)
            for member in o.files:
                path = (item.path if o.bundle else item.path.parent) / member
                node(path)
                paths.add(path)
            if o.classification:
                path = item.path.parent / "association_class_masks.json"
                node(path)
                paths.add(path)
        if self.preview.items:
            manifest = Path("export_manifest.json")
            paths.add(manifest)
            node(manifest)
        self.tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.tree.expandToDepth(0)
        destination = Path(self.parent_path.text()) / self.package.text()
        count = f"at least {len(paths)}" if dynamic else str(len(paths))
        self.summary.setText(f"{len(self.selected)} outputs · {len(sources)} sources · {pending} pending"
                             f" · {count} planned files\n{destination.name}")
        breakdown = Counter(i.option.category for i in selections)
        for category, button in self.category_buttons.items():
            button.set_count(breakdown[category])
        self.summary.setToolTip("\n".join([str(destination), *(f"{c}: {breakdown[c]} outputs"
                                for c in CATEGORIES if breakdown[c]), f"Known volume bytes: {volume_bytes:,}"]))
        busy = self.window_ref.image_export.busy if self.window_ref else False
        self.export.setEnabled(bool(self.selected) and not pending and not busy)
        self.ready.setVisible(bool(pending))
        self.ready.setEnabled(any(not i.option.reason and not i.omitted for i in self.preview.items) and not busy)
        self.remove.setVisible(bool(pending))
        if self.window_ref and hasattr(self.window_ref, "recovery"):
            recovery = self.window_ref.recovery
            if self.window_ref.navigation.current_workflow == "export":
                self.window_ref.recovery_notice.bind(recovery.scope(), self.requirements())

    def requirements(self):
        from .workflow_recovery import Requirement
        if not self.preview:
            return ()
        if not self.preview.items:
            return (Requirement("outputs", "Select project sources and outputs."),)
        items = []
        for item in self.preview.items:
            o = item.option
            if o.reason and o.recovery:
                owner = o.recovery_owner or (o.key[1] if o.key[0] == "session" else o.metadata.get("session_id"))
                action = o.recovery
                if owner and owner in self.window_ref.project_state.sessions and action in ("measure", "count", "roi"):
                    session = self.window_ref.project_state.sessions[owner]
                    issue = self.window_ref.recovery.measurement(session)
                    if issue is None and action in ("count", "roi"):
                        issue = self.window_ref.recovery.density(session)
                    action = issue.action if issue else action
                items.append(Requirement(action, o.owner + " · " + o.reason, owner, o.key[:2]))
        return tuple(dict.fromkeys(items))

    def execute(self, ready_only):
        w = self.window_ref
        if not w._project_idle() or w._project_job or w.multi_panel.queue or not self.preview:
            return False
        try:
            if not self.parent_path.text().strip() or not self.package.text().strip():
                raise ValueError("Choose the parent folder and enter a package name.")
            from .stages.export import _export_folder_error
            error = _export_folder_error(Path(self.parent_path.text()), self.package.text())
            if error:
                raise ValueError(error)
            job = capture(self.preview, Path(self.parent_path.text()) / self.package.text(), ready_only=ready_only)
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.refresh()
            self.message.setText(str(error))
            return False
        from .image_export_workspace import ImageExportWorker
        worker = ImageExportWorker(lambda: job.write(worker.progress.emit))
        worker.progress.connect(self.message.setText)
        rows = [row for _, items, _, _ in job.jobs for row in items if row["source"][0] != "project"]
        w.image_export._start(worker, {"project_export": True, "sources": len({tuple(r["source"]) for r in rows}),
                                     "outputs": len(rows), "skipped": len(job.skipped)})
        self.setEnabled(False)
        self.message.setText("Writing selected outputs…")
        return True

    def completed(self, path, details):
        self.last_folder = Path(path)
        message = (f"{details['sources']} sources · {details['outputs']} outputs completed · "
                   f"{details['skipped']} skipped · {self.last_folder.name}")
        self.message.setText(message)
        self.message.setToolTip(str(path))
        self.open_manifest.show()
        self.open_folder.show()
        self.window_ref.image_export.panel.set_results(f"{message}\n{path}", scientific_folder=path)
