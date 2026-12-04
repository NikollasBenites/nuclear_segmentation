"""Manage existing association records without changing scientific session ownership."""
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QMessageBox,
                            QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import association_management as management


class AssociationManager(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.shell, self.state = window, window.project_state
        self.project = self.state.session_revision().project_id
        self.setWindowTitle("Manage Associations")
        self.resize(740, 400)
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(("Association", "Participants", "Evidence", "Review events"))
        layout.addWidget(self.tree)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.actions = []
        for text, callback in (("Open", self.open_record), ("Rename…", self.rename_record),
                               ("Delete Association…", self.delete_record)):
            button = QPushButton(text)
            row.addWidget(button)
            button.clicked.connect(callback)
            self.actions.append(button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.tree.currentItemChanged.connect(self.enable)
        self.tree.itemDoubleClicked.connect(self.open_record)
        self.refresh()

    def refresh(self, selected=None):
        self.tree.clear()
        for modality, registry in management.registries(self.state):
            group = QTreeWidgetItem(self.tree, [modality])
            group.setExpanded(True)
            for record in registry.values():
                data = management.impact(self.state, record.association_id)
                item = QTreeWidgetItem(group, [data.name, data.sources, data.status,
                                               str(data.reviews) if modality != "Multi-marker" else "Via components"])
                item.setData(0, Qt.ItemDataRole.UserRole, data.identity)
                item.setToolTip(0, "Dependent integrated associations: " + (", ".join(n for _, n in data.dependents) or "None"))
                if data.identity == selected:
                    self.tree.setCurrentItem(item)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        self.enable()

    def identity(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def enable(self, *_):
        for button in self.actions:
            button.setEnabled(bool(self.identity()))

    def available(self):
        return (self.state.session_revision().project_id == self.project and self.shell._project_idle()
                and not self.shell._project_job and not self.shell.multi_panel.queue)

    def open_record(self, *_):
        identity = self.identity()
        if not identity or not self.available():
            return
        mode, _, record = management.find(self.state, identity)
        if mode == 2:
            self.state.multi.select(record.reference, record.targets)
        else:
            self.state.multi.open_component(*record.sessions)
        self.accept()
        self.shell.set_workflow("pair_selection")
        self.shell.association_modality.setCurrentIndex(mode)
        self.shell.set_workflow("pair_selection")
        if mode == 2:
            self.shell.multi_panel.setup.show_opened(record)

    def rename_record(self):
        if not self.available():
            return
        identity = self.identity()
        _, _, record = management.find(self.state, identity)
        name, ok = QInputDialog.getText(self, "Rename Association", "Display name (clear to restore the generated name)",
                                        text=management.impact(self.state, identity).name)
        if ok and self.available():
            try:
                management.rename(self.state, identity, name)
            except ValueError as error:
                QMessageBox.warning(self, "Rename Association", str(error))
            self.refresh(identity)

    def delete_record(self):
        if not self.available():
            return
        data = management.impact(self.state, self.identity())
        box = QMessageBox(self)
        box.setWindowTitle("Delete Association")
        box.setTextFormat(Qt.TextFormat.PlainText)
        details = [data.name, data.modality, data.sources, f"Evidence: {data.status} · {data.reviews} review events."]
        if data.dependents:
            details.append("Integrated associations that will lose this component: " + ", ".join(n for _, n in data.dependents))
        details.append("Delete this association’s evidence and review history? Participating sessions, source masks, "
                       "other associations and previously exported files will be kept.")
        box.setText("\n".join(details))
        confirm = box.addButton("Delete Association", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        if box.clickedButton() is not confirm or not self.available():
            return
        active = self.shell.recovery.selection()[2] == data.identity and self.shell.interface.presentation.association
        try:
            management.delete(self.state, data)
        except ValueError as error:
            QMessageBox.warning(self, "Delete Association", str(error))
            return
        recovery = self.shell.recovery
        if recovery.origin and recovery.origin.association == data.identity:
            recovery.origin = recovery.pending_selection = None
        if recovery.export_origin and recovery.export_origin[-1][-1] == data.identity:
            recovery.export_origin = None
        if active:
            self.shell.set_workflow("pair_selection")
        self.shell._refresh_progress()
        self.refresh()
