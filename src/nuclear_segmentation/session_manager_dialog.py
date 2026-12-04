"""Inspect, open, rename and explicitly remove project segmentation sessions."""
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                            QMessageBox, QPlainTextEdit, QPushButton, QTreeWidget,
                            QTreeWidgetItem, QVBoxLayout)

from . import session_management as management
from .analysis_objectives import SESSION_ANALYSIS
from .display_names import role_label, session_label
from .visual_components import action, note

USER = Qt.ItemDataRole.UserRole


class ConfirmSessionDeletion(QDialog):
    def __init__(self, parent, state, impact, outputs):
        super().__init__(parent)
        self.setWindowTitle("Delete Segmentation Session")
        self.resize(595, 385)
        layout = QVBoxLayout(self)
        layout.addWidget(note(f'Delete segmentation session “{impact.name}”? This permanently removes its project-owned scientific results.'))
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName("Session deletion impact")
        lines = [f"{impact.role.title()} · Channel {impact.channel}", "", "Session-owned data"]
        lines.extend(f"• {text}" for text in impact.data or ("No published scientific results",))
        if impact.associations:
            lines.extend(("", "Dependent associations to delete"))
            for item in impact.associations:
                reviews = f" · {item.reviews} review events" if item.reviews else ""
                lines.append(f"• {item.name} · {item.modality}{reviews}")
        if impact.missing_components:
            lines.extend(("", "Integrated associations that will need component evidence"))
            lines.extend(f"• {name}" for _, name in impact.missing_components)
        if impact.reviews:
            lines.extend(("", f"Association review events to remove · {impact.reviews}"))
        if impact.exports:
            lines.extend(("", f"Export selections to remove · {len(impact.exports)}"))
            for key in impact.exports:
                option = outputs.get(key)
                lines.append(f"• {option.owner} · {option.title}" if option else f"• Previously selected {key[2]}")
        details.setPlainText("\n".join(lines))
        layout.addWidget(details, 1)
        layout.addWidget(note("The original fluorescence acquisition, other segmentation sessions and previously exported files will be kept."))
        self.replacement = None
        if impact.identity == impact.active:
            form = QFormLayout()
            self.replacement = QComboBox()
            self.replacement.addItem("Choose a remaining session", None)
            for owner in state.sessions.values():
                if owner.session_id != impact.identity:
                    label = role_label(session_label(state, owner, channel=True), owner.scientific_role)
                    self.replacement.addItem(label, owner.session_id)
            form.addRow("Activate after deletion", self.replacement)
            layout.addLayout(form)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        button = action("Delete Session and Dependent Associations" if impact.associations else "Delete Session",
                        "close", "destructive")
        button.setAutoDefault(False)
        actions.addButton(button, QDialogButtonBox.ButtonRole.DestructiveRole)
        button.clicked.connect(self.accept)
        actions.rejected.connect(self.reject)
        cancel = actions.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setDefault(True)
        cancel.setFocus()
        if self.replacement is not None:
            button.setEnabled(False)
            self.replacement.currentIndexChanged.connect(lambda: button.setEnabled(self.replacement.currentData() is not None))
        layout.addWidget(actions)


class SessionManager(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.shell, self.state = window, window.project_state
        self.project = self.state.session_revision().project_id
        self.setWindowTitle("Manage Segmentation Sessions")
        self.resize(940, 420)
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(("Session", "Role", "Channel", "Geometry", "Measurements",
                                   "Retained", "ROI", "Associations"))
        self.tree.headerItem().setToolTip(2, "Acquisition channel used by the segmentation session")
        self.tree.headerItem().setToolTip(6, "Scientific ROI review status")
        self.tree.headerItem().setToolTip(7, "Stored associations that depend on the session")
        layout.addWidget(self.tree)
        self.info = note()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.open_button = QPushButton("Open Session")
        self.rename_button = QPushButton("Rename Session…")
        self.delete_button = action("Delete Session…", "close", "destructive")
        self.new_button = QPushButton("New Session…")
        for button, callback in ((self.open_button, self.open_session), (self.rename_button, self.rename_session),
                                 (self.delete_button, self.delete_session), (self.new_button, self.new_session)):
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.tree.currentItemChanged.connect(self.update_actions)
        self.tree.itemDoubleClicked.connect(self.open_session)
        self.state.sessions_changed.connect(self.refresh)
        self.state.active_session_changed.connect(self.refresh)
        self.refresh(self.state.active_session_id)

    def identity(self):
        item = self.tree.currentItem()
        return item.data(0, USER) if item else None

    def refresh(self, selected=None):
        selected = selected or self.identity() or self.state.active_session_id
        self.tree.clear()
        for identity, session in self.state.sessions.items():
            impact = management.impact(self.state, identity)
            geometry = ("Current" if session.segmentation_is_current else "Outdated"
                        if session.segmentation_result is not None else "Pending")
            measured = ("Current" if session.filtering_is_current else "Outdated"
                        if session.filtering_result is not None else "Pending")
            retained = (session.filtering_result or {}).get("retained_ids")
            roi = ("Reviewed" if session.scientific_roi_reviewed else "Provisional"
                   if session.scientific_roi is not None else "Pending") if session.scientific_role == "nuclear" else "—"
            name = session_label(self.state, session)
            if identity == self.state.active_session_id:
                name += " · Active"
            item = QTreeWidgetItem(self.tree, [name, session.scientific_role.title(), impact.channel, geometry, measured,
                                              f"{len(retained):,}" if retained is not None else "—", roi,
                                              str(len(impact.associations))])
            item.setData(0, USER, identity)
            item.setToolTip(0, name)
            if identity in (selected, self.state.active_session_id) and (
                    identity == selected or self.tree.currentItem() is None):
                self.tree.setCurrentItem(item)
        for column in range(self.tree.columnCount()):
            self.tree.resizeColumnToContents(column)
        self.update_actions()

    def update_actions(self, *_):
        identity = self.identity()
        reason = management.restriction(self.state, identity) if identity else "Select a segmentation session."
        self.info.setText(reason)
        self.delete_button.setEnabled(not reason)
        self.delete_button.setToolTip(reason or "Review the impact before deleting this session.")
        self.open_button.setEnabled(bool(identity))
        self.rename_button.setEnabled(bool(identity))

    def available(self):
        return self.state.session_revision().project_id == self.project and self.shell._session_management_ready()

    def open_session(self, *_):
        identity = self.identity()
        if identity and self.available():
            self.shell._select_session(identity)
            if self.state.active_session_id == identity:
                self.shell.set_analysis_mode(SESSION_ANALYSIS)
                self.accept()

    def new_session(self):
        if self.available():
            self.shell.context_panel.project_page.new_session_button.click()

    def rename_session(self):
        if self.identity() and self.available():
            self.shell.context_panel.project_page.rename_session(self.identity())

    def delete_session(self):
        identity = self.identity()
        if not identity or management.restriction(self.state, identity) or not self.available():
            return
        try:
            confirmed = self.shell.session_deletion_impact(identity)
            inventory = self.shell.context_panel.export_page.workspace.inventory
            dialog = ConfirmSessionDeletion(self, self.state, confirmed, inventory.options if inventory else {})
            if dialog.exec() != QDialog.DialogCode.Accepted or not self.available():
                return
            replacement = dialog.replacement.currentData() if dialog.replacement is not None else None
            self.shell.delete_segmentation_session(confirmed, replacement)
        except ValueError as error:
            QMessageBox.warning(self, "Delete Segmentation Session", str(error))
