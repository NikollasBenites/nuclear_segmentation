"""Stage-specific controls for the ordered targets of an integrated association."""
from functools import partial

from qtpy.QtWidgets import QFormLayout, QGridLayout, QGroupBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .nuclear_explorer import choices, combo
from .visual_components import note


class ComponentRows(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.key = None
        self.conditions = {}

    def rebuild(self, selection, summary):
        panel = self.panel
        stage = panel.stage
        targets = selection.targets if selection else ()
        width = panel.window.multi_page.viewport().width() if hasattr(panel.window, "multi_page") else 320
        columns = 1 if width < 440 else 2
        conditions = tuple(sorted(panel.criteria.items()))
        names = tuple(panel.label(k) for k in (selection.reference, *targets)) if selection else ()
        details = tuple(panel.component_message(selection.reference, t) for t in targets)
        key = (stage, columns, selection.association_id if selection else None, names, details, panel.key,
               conditions, panel.view.currentText(), bool(panel.queue), bool(panel.result))
        if self.key == key:
            return
        self.key = key
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.conditions.clear()
        if stage not in ("pair_selection", "matching", "association_review"):
            return
        for target, detail in zip(targets, details, strict=True):
            label = panel.label(target)
            box = QGroupBox(label)
            self.rows.addWidget(box)
            layout = QFormLayout(box)
            layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            role = panel.state.sessions[target].scientific_role
            _, validity = panel.state.multi.component(selection.reference, target)
            text = f"{panel.label(selection.reference)} → {label} · Nuclear–{role.title()} · {validity}"
            if stage == "matching" and summary:
                group = summary["per_target"][target].get("Associated")
                if group:
                    text += f" · {group['count']}/{group['denominator']} associated"
            status = note(text)
            layout.addRow(status)
            if stage == "pair_selection":
                continue
            if stage == "association_review" and summary:
                field = self.conditions[target] = combo([])
                choices(field, [("Any", None), *((s, s) for s in summary["per_target"][target])],
                        panel.criteria.get(target))
                field.currentIndexChanged.connect(partial(self.condition_changed, target, field))
                layout.addRow("Display condition", field)
            actions = QGridLayout()
            reason = ""
            if stage == "matching":
                reason = panel.state.multi.readiness(selection.reference, target) if validity != "Current" else ""
                layout.addRow(note(detail))
                buttons = [("Settings", partial(panel.open_pair, "matching", target=target)),
                           ("Run Matching", partial(panel.start, only=target)),
                           ("Inspect Results", partial(panel.open_pair, "association_review", target=target))]
                if reason:
                    buttons.append(("Resolve Requirements", partial(panel.resolve, target)))
            else:
                buttons = [(f"Review {label} relationship", partial(panel.open_pair, "association_review", target=target))]
            for i, (title, callback) in enumerate(buttons):
                button = QPushButton(title)
                button.setAccessibleName(title)
                button.setToolTip(title)
                button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                if stage == "association_review" and button.sizeHint().width() > width - 60:
                    button.setText("Review relationship")
                actions.addWidget(button, i // columns, i % columns)
                button.setEnabled(not panel.queue and (title != "Run Matching" or not reason))
                button.clicked.connect(callback)
            layout.addRow(actions)

    def condition_changed(self, target, field, *_):
        self.panel.set_condition(target, field.currentData())
