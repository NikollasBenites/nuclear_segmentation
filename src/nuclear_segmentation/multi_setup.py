"""Provisional configuration and stored Multi-marker association selection."""

from dataclasses import dataclass

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import (
    QButtonGroup, QGroupBox, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QInputDialog, QMessageBox, QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .association_management import name_value, rename
from .display_names import association_label, participants, session_details, session_label
from .matching_pair import MATCHING_ROLES
from .nuclear_explorer import choices, combo
from .visual_components import StatusIndicator, action, note
from .workflow_recovery import reveal


ITEM_ID = Qt.ItemDataRole.UserRole
EMPTY_INVENTORY = (
    "No integrated associations have been created yet. Existing pairwise associations can be reused "
    "when creating a new Multi-marker analysis."
)


@dataclass(frozen=True)
class ComponentReadiness:
    title: str
    status: str
    tone: str
    details: str
    incompatible: bool


def component_readiness(state, reference, target, reference_name, target_name):
    pair, validity = state.multi.component(reference, target)
    owner, marker = state.sessions[reference], state.sessions[target]
    modality = f"Nuclear–{marker.scientific_role.title()}"
    title = f"{reference_name} → {target_name}\n{modality}"
    if validity == "Current":
        return ComponentReadiness(title, "Existing current association", "Current",
                                  "The current pairwise result can be reused without matching.", False)

    checks = state.multi.input_checks(reference, target)
    incompatible = (marker.scientific_role == "nuclear" and marker.source_channel_index is not None
                    and marker.source_channel_index == owner.source_channel_index)
    requirements = [f"{name} · {check.message}"
                    for (_, check), name in zip(checks, (reference_name, target_name), strict=True)
                    if check.input is None]
    if incompatible and all(check.recovery != "pair" for _, check in checks):
        requirements.append("Choose a nuclear target from a different source channel.")
    if validity == "Outdated":
        evidence = "An outdated pairwise result is stored."
    elif pair:
        evidence = "A pairwise configuration is stored. Matching evidence is missing."
    else:
        evidence = "No ordered pairwise association is stored."
    if requirements:
        matching = ("Change the reference or target before creating this configuration." if incompatible
                    else "Matching is required after resolving the input requirements.")
        details = "\n".join((evidence, matching, *requirements))
        return ComponentReadiness(title, "Unavailable or incompatible inputs", "Requires attention",
                                  details, incompatible)
    status = "Existing outdated association" if validity == "Outdated" else "Missing association evidence"
    return ComponentReadiness(title, status, validity, f"{evidence} Matching is required.", False)


class AssociationSetup(QWidget):
    def __init__(self, panel):
        super().__init__(panel)
        self.setObjectName("multiAssociationSetup")
        self.panel, self.state = panel, panel.state
        self.project = None
        self.reference_rows = self.target_rows = self.saved_rows = self.preview_rows = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(note("Multi-marker combines independent pairwise associations around one common "
                              "nuclear reference. Current pairwise results can be reused in a new integrated analysis."))
        self.new_mode = QRadioButton("New Association")
        self.open_mode = QRadioButton("Open Existing Association")
        modes = QButtonGroup(self)
        for control in (self.new_mode, self.open_mode):
            modes.addButton(control)
            layout.addWidget(control)
        self.new_page = QWidget()
        layout.addWidget(self.new_page)
        new = QVBoxLayout(self.new_page)
        new.setContentsMargins(0, 0, 0, 0)
        self.ref = combo([])
        label = QLabel("Common nuclear reference")
        label.setBuddy(self.ref)
        self.ref.setAccessibleName(label.text())
        new.addWidget(label)
        new.addWidget(self.ref)
        self.reference_details = note()
        new.addWidget(self.reference_details)
        self.targets = self.add_list(new, "Target sessions")
        self.targets.setObjectName("multiTargetList")
        self.no_targets = note("No other eligible target sessions are available.")
        new.addWidget(self.no_targets)
        new.addWidget(QLabel("Generated association name"))
        self.generated = note()
        new.addWidget(self.generated)
        self.custom_name = QLineEdit()
        label = QLabel("Custom name (optional)")
        label.setBuddy(self.custom_name)
        self.custom_name.setAccessibleName(label.text())
        new.addWidget(label)
        new.addWidget(self.custom_name)
        heading = QLabel("Component readiness")
        heading.setObjectName("sectionTitle")
        new.addWidget(heading)
        self.preview = QVBoxLayout()
        new.addLayout(self.preview)
        self.create_message = note()
        new.addWidget(self.create_message)
        self.create = self.add_action(new, "Create Integrated Association", None, self.confirm, "primary")
        self.cancel = self.add_action(new, "Cancel Configuration", "close", self.cancel_configuration)

        self.open_page = QWidget()
        layout.addWidget(self.open_page)
        existing = QVBoxLayout(self.open_page)
        existing.setContentsMargins(0, 0, 0, 0)
        self.saved = self.add_list(existing, "Integrated associations")
        self.empty = note(EMPTY_INVENTORY)
        existing.addWidget(self.empty)
        self.saved_details = note()
        existing.addWidget(self.saved_details)
        self.open = self.add_action(existing, "Open", "folder", self.select_saved, "primary")
        self.rename = self.add_action(existing, "Rename…", "paint", self.rename_saved)
        self.use_configuration = self.add_action(existing, "Use as New Configuration", "plus", self.copy_configuration)
        self.next = self.add_action(existing, "Go to Automatic Matching", None, self.continue_to_analysis)

        self.manage = self.add_action(layout, "Manage Associations…", "link", panel.window.manage_associations)
        self.new_mode.toggled.connect(self.refresh_mode)
        self.ref.currentIndexChanged.connect(self.refresh_targets)
        self.targets.itemChanged.connect(self.target_checked)
        self.saved.currentItemChanged.connect(self.refresh_saved_details)
        self.custom_name.textEdited.connect(self.refresh_preview)

    @staticmethod
    def add_list(layout, name):
        label = QLabel(name)
        field = QListWidget()
        label.setBuddy(field)
        field.setAccessibleName(name)
        field.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(label)
        layout.addWidget(field)
        return field

    @staticmethod
    def add_action(layout, title, icon, callback, priority=None):
        button = action(title, icon, priority) if icon else QPushButton(title)
        if priority and not icon:
            button.setProperty("priority", priority)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        layout.addWidget(button)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def items(field):
        return (field.item(i) for i in range(field.count()))

    @staticmethod
    def fit_list(field, lines):
        shown = min(4, max(1, field.count()))
        field.setFixedHeight(shown * (lines * field.fontMetrics().lineSpacing() + 8) + 2 * field.frameWidth())

    def enter(self):
        self.project = self.state.session_revision().project_id
        with QSignalBlocker(self.saved):
            self.saved.setCurrentRow(-1)
        self.clear_draft()
        if self.state.multi.records:
            self.open_mode.setChecked(True)
        else:
            self.new_mode.setChecked(True)
        self.refresh()

    def refresh(self):
        if self.project != self.state.session_revision().project_id:
            self.enter()
            return
        self.refresh_mode()

    def refresh_mode(self, *_):
        new = self.new_mode.isChecked()
        self.new_page.setVisible(new)
        self.open_page.setVisible(not new)
        if new:
            self.refresh_references()
        else:
            self.refresh_inventory()

    def refresh_references(self):
        rows = tuple((self.panel.label(k), k) for k, session in self.state.sessions.items()
                     if session.scientific_role == "nuclear")
        if rows != self.reference_rows:
            selected = self.ref.currentData()
            self.reference_rows = rows
            choices(self.ref, rows, selected or self.state.active_session_id)
        self.ref.setEnabled(bool(rows))
        self.refresh_targets()

    def checked_targets(self):
        return tuple(item.data(ITEM_ID) for item in self.items(self.targets)
                     if item.checkState() == Qt.CheckState.Checked)

    def refresh_targets(self, *_):
        reference = self.ref.currentData()
        owner = self.state.sessions.get(reference)
        self.reference_details.setText(session_details(self.state, owner) if owner else "Create a nuclear session to use as the reference.")
        rows = tuple((k, f"{session_label(self.state, session)}\n{session_details(self.state, session)}")
                     for k, session in self.state.sessions.items()
                     if k != reference and session.scientific_role in MATCHING_ROLES)
        if rows != self.target_rows:
            checked = set(self.checked_targets())
            self.target_rows = rows
            with QSignalBlocker(self.targets):
                self.targets.clear()
                for key, title in rows:
                    item = QListWidgetItem(title, self.targets)
                    item.setData(ITEM_ID, key)
                    item.setToolTip(title)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if key in checked else Qt.CheckState.Unchecked)
            self.fit_list(self.targets, lines=2)
        self.targets.setEnabled(bool(owner and rows))
        self.no_targets.setVisible(not rows)
        self.refresh_preview()

    def target_checked(self, item):
        self.targets.setCurrentItem(item)
        self.refresh_preview()

    def configuration(self):
        reference, targets = self.ref.currentData(), self.checked_targets()
        existing = self.state.multi.records.get((reference, tuple(sorted(targets))))
        return reference, targets, existing

    def refresh_preview(self, *_):
        reference, targets, existing = self.configuration()
        rows = tuple(component_readiness(self.state, reference, key, self.panel.label(reference), self.panel.label(key))
                     for key in targets) if reference else ()
        if self.preview_rows != rows:
            self.preview_rows = rows
            while self.preview.count():
                previous = self.preview.takeAt(0).widget()
                previous.hide()
                previous.deleteLater()
            for item in rows:
                card = QGroupBox()
                content = QVBoxLayout(card)
                content.addWidget(note(item.title))
                status = StatusIndicator()
                status.show_status(item.tone, item.status)
                content.addWidget(status)
                content.addWidget(note(item.details))
                self.preview.addWidget(card)
        self.generated.setText(participants(self.state, reference, targets) if rows else "Choose one or more targets.")
        self.custom_name.setEnabled(existing is None)
        self.create.setText("Open Equivalent Association" if existing else "Create Integrated Association")
        self.create.setEnabled(bool(rows) and (existing is not None or not any(row.incompatible for row in rows)))
        self.create_message.setText(
            f"{association_label(self.state, existing)} already uses this reference and these targets."
            if existing else ""
        )
        self.create_message.setVisible(bool(existing))

    def clear_draft(self):
        with QSignalBlocker(self.ref), QSignalBlocker(self.targets):
            self.ref.clear()
            self.targets.clear()
        self.reference_rows = self.target_rows = ()
        self.custom_name.clear()

    def cancel_configuration(self):
        self.clear_draft()
        self.open_mode.setChecked(True)
        reveal(self.open_mode)

    def available(self):
        return (self.panel.stage == "pair_selection" and not self.state.restoring_project
                and self.project == self.state.session_revision().project_id and not self.panel.queue
                and not self.panel.window._project_job and self.panel.window._project_idle())

    def confirm(self):
        if not self.available():
            return
        self.refresh_preview()
        if not self.create.isEnabled():
            return
        reference, targets, existing = self.configuration()
        try:
            selection = self.state.multi.select(reference, targets, custom_name="" if existing else self.custom_name.text())
        except ValueError as error:
            self.create_message.setText(str(error))
            self.create_message.show()
            return
        self.clear_draft()
        self.show_opened(selection)
        reveal(self.next)

    def refresh_inventory(self):
        rows = tuple((record.association_id, association_label(self.state, record))
                     for record in self.state.multi.records.values())
        current = self.saved_identity()
        if rows != self.saved_rows:
            self.saved_rows = rows
            with QSignalBlocker(self.saved):
                self.saved.clear()
                for identity, title in rows:
                    item = QListWidgetItem(title, self.saved)
                    item.setData(ITEM_ID, identity)
                    item.setToolTip(title)
            self.fit_list(self.saved, lines=1)
        if self.saved.currentItem() is None:
            active = self.state.multi.active
            self.highlight(current or (active.association_id if active else None))
        self.empty.setVisible(not rows)
        self.saved.setVisible(bool(rows))
        self.saved_details.setVisible(bool(rows))
        self.refresh_saved_details()

    def highlight(self, identity):
        row = next((i for i, item in enumerate(self.items(self.saved)) if item.data(ITEM_ID) == identity), 0)
        with QSignalBlocker(self.saved):
            self.saved.setCurrentRow(row)

    def saved_identity(self):
        item = self.saved.currentItem()
        return item.data(ITEM_ID) if item else None

    def saved_record(self):
        identity = self.saved_identity()
        return next((r for r in self.state.multi.records.values() if r.association_id == identity), None)

    def refresh_saved_details(self, *_):
        record = self.saved_record()
        for button in (self.open, self.rename, self.use_configuration):
            button.setVisible(record is not None)
        opened = record is not None and record is self.state.multi.active
        self.next.setVisible(opened)
        if record is None:
            self.saved_details.clear()
            return
        parts = [self.state.multi.component(record.reference, key) for key in record.targets]
        current = sum(status == "Current" for _, status in parts)
        count = len(parts)
        status = "Current" if current == count else "Incomplete"
        cytoplasmic_owners = {(record.reference, key) for key, (pair, _) in zip(record.targets, parts, strict=True)
                             if pair and self.state.sessions[key].scientific_role == "cytoplasmic"}
        reviews = sum(len(pair.reviews) for pair, _ in parts if pair and hasattr(pair, "reviews"))
        reviews += sum((e["nuclear_session"], e["cytoplasmic_session"]) in cytoplasmic_owners
                       for e in self.state.matching_pair.review.events)
        self.saved_details.setText(
            f"{association_label(self.state, record)}{' · Open' if opened else ''}\n"
            f"Reference · {self.panel.label(record.reference)}\n"
            f"Targets · {', '.join(map(self.panel.label, record.targets))}\n"
            f"{count} {'component' if count == 1 else 'components'} · {status} ({current} current)\n"
            f"Review evidence · {reviews} recorded {'event' if reviews == 1 else 'events'}"
        )
        self.next.setText("View Integrated Results" if current == count else "Go to Automatic Matching")

    def show_opened(self, record):
        self.open_mode.setChecked(True)
        self.refresh_inventory()
        self.highlight(record.association_id)
        self.refresh_saved_details()

    def select_saved(self):
        record = self.saved_record()
        if record is not None and self.available():
            self.state.multi.select(record.reference, record.targets)
            self.show_opened(record)
            reveal(self.next)

    def rename_saved(self):
        record = self.saved_record()
        if record is None or not self.available():
            return
        name, ok = QInputDialog.getText(self, "Rename Association", "Display name (clear to restore the generated name)",
                                        text=association_label(self.state, record))
        if ok and self.available() and self.saved_record() is record:
            try:
                rename(self.state, record.association_id, name)
            except ValueError as error:
                QMessageBox.warning(self, "Rename Association", str(error))
            self.refresh_inventory()

    def copy_configuration(self):
        record = self.saved_record()
        if record is None or not self.available():
            return
        self.new_mode.setChecked(True)
        self.ref.setCurrentIndex(self.ref.findData(record.reference))
        with QSignalBlocker(self.targets):
            for item in self.items(self.targets):
                item.setCheckState(Qt.CheckState.Checked if item.data(ITEM_ID) in record.targets
                                   else Qt.CheckState.Unchecked)
        self.custom_name.clear()
        self.refresh_preview()
        reveal(self.ref)

    def continue_to_analysis(self):
        record = self.saved_record()
        if record is None or record is not self.state.multi.active or not self.available():
            return
        if all(self.state.multi.component(record.reference, target)[1] == "Current" for target in record.targets):
            self.panel.generate_result()
        else:
            self.panel.window.set_workflow("matching")
