"""Persistent project export selection and preview in the NuCytoSeg context panel."""
from collections import Counter
from pathlib import Path

from qtpy.QtCore import QSignalBlocker, Qt, QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
                            QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QTreeWidget,
                            QTreeWidgetItem, QVBoxLayout, QWidget)

from .collapsible_section import CollapsibleSection
from .core import safe_filename
from .display_names import role_label
from .export_images_project import ImageSettings, channels
from .export_plan import CATEGORIES, PRESETS, capture, plan
from .export_sources import Inventory
from .visual_components import action, note

CHECKED = Qt.CheckState.Checked
USER = Qt.ItemDataRole.UserRole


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
        outer = QVBoxLayout(self)
        self.summary = note("Load a calibrated acquisition.")
        policy = self.summary.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        policy.setHeightForWidth(True)
        self.summary.setSizePolicy(policy)
        outer.addWidget(self.summary)
        form = export_form()
        outer.addLayout(form)
        self.category = combo((s, s) for s in CATEGORIES)
        self.preset = combo((s, s) for s in PRESETS)
        form.addRow("Category", self.category)
        form.addRow("Selection preset", self.preset)
        presets = QHBoxLayout()
        for label, save in (("Load profile…", False), ("Save profile…", True)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, save=save: self.profile_dialog(save))
            presets.addWidget(button)
        form.addRow(presets)
        self.source_filter = combo([("All project sources", None)])
        form.addRow("Source", self.source_filter)
        self.source_filter.currentIndexChanged.connect(self.show_options)

        self.list = QTreeWidget()
        self.list.setObjectName("exportOutputList")
        self.list.setHeaderHidden(True)
        self.list.setWordWrap(True)
        self.list.setMinimumHeight(190)
        outer.addWidget(self.list)
        self.detail = note("Select an output to inspect its source, format and requirements.")
        outer.addWidget(self.detail)
        self.all_classes = QPushButton("Select all classes")
        self.all_classes.clicked.connect(self.select_classes)
        self.skip_empty = QCheckBox("Skip empty classifications")
        outer.addWidget(self.all_classes)
        outer.addWidget(self.skip_empty)

        self.image_controls = CollapsibleSection("project_export_channels", "Fluorescence and exchange settings")
        image_form = export_form()
        self.representation = combo([("Original working", "original")])
        self.channel_list = QListWidget()
        self.channel_list.setObjectName("exportChannelList")
        self.channel_list.setMaximumHeight(135)
        self.channel_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.format = combo([("OME-TIFF / exact TIFF", "ome"), ("ImageJ TIFF", "imagej"), ("OME-Zarr pyramid", "zarr")])
        self.dtype = combo([("Native · exact intensity", "native"), ("Float32 · processed intensity", "float32"),
                            ("Uint16 · visualization rescaling", "uint16")])
        self.mask_version = combo([(s.title() + " masks", s) for s in ("retained", "edited", "raw")])
        image_form.addRow("Fluorescence source", self.representation)
        image_form.addRow("Channels in export order", self.channel_list)
        image_form.addRow(note("Check channels and drag rows to reorder. Each fluorescence source keeps its own order."))
        image_form.addRow("Image storage format", self.format)
        image_form.addRow("TIFF intensity", self.dtype)
        image_form.addRow(note("Native TIFF and OME-Zarr preserve values. Float32 retains the prepared scale. "
                               "Visualization uint16 maps zero to the whole-volume maximum independently for each channel. "
                               "Use exact intensities for ratios. syGlass always uses visualization uint16."))
        image_form.addRow("Exchange reference", self.mask_version)
        self.prepare = QPushButton("Prepare image channels…")
        image_form.addRow(self.prepare)
        self.image_controls.set_content_layout(image_form)
        outer.addWidget(self.image_controls)

        self.simple = QCheckBox("Simple export")
        outer.addWidget(self.simple)
        dest = export_form()
        self.parent_path = QLineEdit()
        self.package = QLineEdit()
        browse = QPushButton("Choose parent folder…")
        browse.clicked.connect(self.browse)
        dest.addRow(browse, self.parent_path)
        dest.addRow("Package name", self.package)
        self.forms = (form, image_form, dest)
        for field in (self.parent_path, self.package):
            field.textChanged.connect(field.setToolTip)
        outer.addLayout(dest)
        self.tree_box = CollapsibleSection("project_export_preview", "Preview files and requirements")
        box = QVBoxLayout()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(135)
        box.addWidget(self.tree)
        self.tree_box.set_content_layout(box)
        outer.addWidget(self.tree_box)
        self.remove = QPushButton("Remove unavailable outputs")
        self.ready = QPushButton("Export ready outputs only")
        self.export = action("Export selected outputs", "export", "primary")
        for button in (self.remove, self.ready, self.export):
            outer.addWidget(button)
        self.message = note()
        outer.addWidget(self.message)
        row = QGridLayout()
        self.open_folder = QPushButton("Open Export Folder")
        self.open_manifest = QPushButton("View Export Manifest")
        for i, button in enumerate((self.open_folder, self.open_manifest)):
            row.addWidget(button, i, 0)
            button.hide()
        outer.addLayout(row)
        self.list.itemChanged.connect(self.toggle)
        self.list.currentItemChanged.connect(self.describe)
        self.category.currentIndexChanged.connect(self.show_options)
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
        self.representation.currentIndexChanged.connect(self.refresh)
        self.channel_list.itemChanged.connect(self.change_order)
        self.channel_list.model().rowsMoved.connect(self.change_order)
        self.mask_version.currentIndexChanged.connect(self.refresh)
        for control in (self.format, self.dtype):
            control.currentIndexChanged.connect(self.set_format)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wrap = QFormLayout.RowWrapPolicy
        for form in getattr(self, "forms", ()):
            form.setRowWrapPolicy(wrap.WrapAllRows if self.width() < 460 else wrap.WrapLongRows)

    def profile_dialog(self, save):
        from .export_profiles import dialog
        dialog(self.window_ref, save)

    def set_format(self, *args):
        self.formats[self.representation.currentData()] = (self.format.currentData(), self.dtype.currentData())
        self.refresh()

    def clear_project(self):
        if self.inventory is not None:
            self.inventory.options.clear()
        self.preview = self.inventory = self.project = self.last_folder = None
        self.selected.clear()
        self.orders.clear()
        self.formats.clear()
        self.list.clear()
        self.tree.clear()
        self.open_folder.hide()
        self.open_manifest.hide()
        self.message.clear()
        self.summary.setText("Load a calibrated acquisition.")

    def bind(self, window):
        self.window_ref = window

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
            with QSignalBlocker(self.representation):
                self.representation.setCurrentIndex(0)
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
        source = self.representation.currentData() or "original"
        fmt, dtype = self.formats.get(source, ("ome", "native"))
        with QSignalBlocker(self.format), QSignalBlocker(self.dtype):
            self.format.setCurrentIndex(self.format.findData(fmt))
            self.dtype.setCurrentIndex(self.dtype.findData(dtype))
        self.dtype.setEnabled(fmt != "zarr")
        settings = ImageSettings(source=source, format="ome", pixel_type="native",
                                 mask_version=self.mask_version.currentData())
        if self.inventory is not None:
            self.inventory.options.clear()
        self.inventory = Inventory(state, w.image_preparation, settings, filtering=w.filtering, orders=self.orders, formats=self.formats, selected=self.selected)
        with QSignalBlocker(self.representation):
            self.representation.clear()
            for key in self.inventory.representations:
                o = self.inventory.options.get(("image", key, "image"))
                self.representation.addItem(o.owner if o else key, key)
            if self.representation.findData(source) < 0:
                self.representation.addItem("Unavailable · " + source, source)
            self.representation.setCurrentIndex(self.representation.findData(source))
        try:
            available = channels(state, w.image_preparation, source) if self.inventory.grid else {}
        except ValueError:
            available = {}
        with QSignalBlocker(self.channel_list):
            self.channel_list.clear()
            order = self.orders.get(source, list(available))
            names = {c.index: c.name for c in state.channels}
            for i in dict.fromkeys([*order, *available]):
                rec = available.get(i)
                label = rec[1].get("route_label", rec[1].get("route", source)) if rec else "Unavailable"
                item = QListWidgetItem(f"{i} · {names.get(i, 'Missing channel')} · {label}")
                item.setData(USER, i)
                item.setCheckState(CHECKED if i in order else Qt.CheckState.Unchecked)
                self.channel_list.addItem(item)
        self.show_options()

    def change_order(self, *args):
        source = self.representation.currentData()
        self.orders[source] = [item.data(USER) for i in range(self.channel_list.count())
                               if (item := self.channel_list.item(i)).checkState() == CHECKED]
        self.refresh()

    def show_options(self, *args):
        if self.inventory is None:
            return
        category = self.category.currentText()
        self.all_classes.setVisible(category == CATEGORIES[2])
        self.skip_empty.setVisible(category == CATEGORIES[2])
        self.image_controls.setVisible(category in (CATEGORIES[1], CATEGORIES[3]))
        keep = self.list.currentItem()
        key = keep.data(0, USER) if keep else None
        roots = {}
        previous_source = self.source_filter.currentData()
        choices = {o.key[:2]: o.owner for o in self.inventory.options.values() if o.category == category}
        duplicate = Counter(name.casefold() for name in choices.values())
        seen = Counter()
        labels = {}
        for source, label in sorted(choices.items()):
            seen[label.casefold()] += 1
            labels[source] = f"{label} ({seen[label.casefold()]})" if duplicate[label.casefold()] > 1 else label
        with QSignalBlocker(self.source_filter):
            self.source_filter.clear()
            self.source_filter.addItem("All project sources", None)
            for source, label in choices.items():
                self.source_filter.addItem(labels[source], source)
                self.source_filter.setItemData(self.source_filter.count() - 1, source[1], Qt.ItemDataRole.ToolTipRole)
                if source == previous_source:
                    self.source_filter.setCurrentIndex(self.source_filter.count() - 1)
        with QSignalBlocker(self.list):
            self.list.clear()
            for o in self.inventory.options.values():
                if o.category != category or self.source_filter.currentData() not in (None, o.key[:2]):
                    continue
                owner = o.key[:2]
                if owner not in roots:
                    role = (o.metadata.get("scientific_role") or o.metadata.get("modality") or
                            {"integrated": "Multi-marker", "image": "Fluorescence"}.get(owner[0], owner[0]))
                    roots[owner] = QTreeWidgetItem(self.list, [role_label(labels[owner], role.replace("_", "–"))])
                    roots[owner].setToolTip(0, "Source ID · " + owner[1])
                    roots[owner].setExpanded(True)
                count = o.metadata.get("object_count")
                text = o.title + (f" · {count:,} objects" if count is not None else "")
                item = QTreeWidgetItem(roots[owner], [text + (" · Pending" if o.reason else "")])
                item.setData(0, USER, o.key)
                item.setCheckState(0, CHECKED if o.key in self.selected else Qt.CheckState.Unchecked)
                item.setToolTip(0, o.description + "\n" + (o.reason or "Ready"))
                if o.key == key:
                    self.list.setCurrentItem(item)
        if self.list.currentItem() is None and roots:
            w = self.window_ref
            focus = ("session", w.project_state.active_session_id)
            if w.interface.presentation.association:
                mode, _, assoc = w.recovery.selection()
                focus = ("integrated" if mode == 2 else "association", assoc)
            self.list.setCurrentItem(roots.get(focus, next(iter(roots.values()))).child(0))
        self.describe()
        self.update_preview()

    def describe(self, *args):
        item = self.list.currentItem()
        o = self.inventory.options.get(item.data(0, USER)) if self.inventory and item else None
        if o:
            meta = o.metadata
            source = o.owner
            if o.key[0] == "session":
                source += " · " + ("geometry current" if meta["segmentation_current"] else "geometry pending")
                source += " · " + ("measured" if meta["measurements_current"] else "measurements pending")
                if meta["scientific_role"] == "nuclear":
                    source += " · " + ("ROI reviewed" if meta["roi_reviewed"] else "ROI unreviewed")
            self.detail.setText(f"{source}\n{o.description}\n{o.reason or 'Ready'} · {o.name}")
        else:
            self.detail.setText("Select an output to inspect its source and requirements.")

    def toggle(self, item, column):
        key = item.data(0, USER)
        if key:
            (self.selected.add if item.checkState(0) == CHECKED else self.selected.discard)(key)
            self.preset.setCurrentIndex(0)
            self.list.setCurrentItem(item)
            self.refresh()

    def select_classes(self):
        item = self.list.currentItem()
        if item:
            key = item.data(0, USER) or (item.child(0).data(0, USER) if item.childCount() else ())
            self.selected.update(k for k, o in self.inventory.options.items() if k[:2] == key[:2] and o.classification)
            self.preset.setCurrentIndex(0)
            self.show_options()

    def use_preset(self, *args):
        preset = self.preset.currentText()
        if preset == PRESETS[0]:
            return
        categories = {PRESETS[1]: CATEGORIES[:1], PRESETS[2]: CATEGORIES[3:], PRESETS[3]: CATEGORIES[1:2],
                      PRESETS[4]: CATEGORIES[2:3], PRESETS[5]: CATEGORIES}[preset]
        self.selected = {k for k, o in self.inventory.options.items() if not o.reason and o.category in categories
                         and k[-1] != "partial_results"
                         and not (k[-1] == "edited" and "identical" in o.description)
                         and (k[-1] != "tiff" or preset == PRESETS[5])}
        self.refresh()

    def remove_unavailable(self):
        self.selected.difference_update([i.option.key for i in self.preview.items if i.option.reason])
        self.preset.setCurrentIndex(0)
        self.show_options()

    def update_preview(self, *args):
        if self.inventory is None:
            return
        inv = self.inventory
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
        sources = {i.option.key[:2]: i.option.owner for i in self.preview.items}
        self.tree.clear()
        nodes = {}
        def node(path):
            if path not in nodes:
                parent = node(path.parent) if path.parent != Path(".") else self.tree
                nodes[path] = QTreeWidgetItem(parent, [path.name])
                nodes[path].setToolTip(0, path.as_posix())
            return nodes[path]
        paths = {Path("export_manifest.json")}
        dynamic = False
        volume_bytes = 0
        for item in self.preview.items:
            o = item.option
            if o.reason or item.omitted:
                QTreeWidgetItem(self.tree, [f"{o.owner} · {o.title} · {o.reason or item.omitted}"])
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
        node(Path("export_manifest.json"))
        self.tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.tree.expandToDepth(0)
        destination = Path(self.parent_path.text()) / self.package.text()
        count = f"at least {len(paths)}" if dynamic else str(len(paths))
        self.summary.setText(f"{len(self.selected)} outputs · {len(sources)} sources · {pending} pending"
                             f" · {count} planned files\n{destination.name}")
        breakdown = Counter(i.option.category for i in self.preview.items)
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
        rows = [row for _, items, _, _ in job.jobs for row in items]
        w.image_export._start(worker, {"project_export": True, "sources": len({tuple(r["source"]) for r in rows}),
                                     "outputs": len(rows), "skipped": len(job.skipped)})
        self.setEnabled(False)
        self.message.setText("Writing selected outputs…")
        return True

    def completed(self, path, details):
        self.last_folder = Path(path)
        message = (f"{details['sources']} sources · {details['outputs']} outputs completed · "
                   f"{details['skipped']} skipped\n{path}")
        self.message.setText(message)
        self.open_manifest.show()
        self.open_folder.show()
        self.window_ref.image_export.panel.set_results(message, scientific_folder=path)
