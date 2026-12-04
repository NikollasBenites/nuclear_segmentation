"""Shared presentation for association results and display-only population selection."""
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QComboBox, QGridLayout, QLayout, QSizePolicy, QVBoxLayout, QWidget

from .collapsible_section import CollapsibleSection
from .nuclear_matching_plots import COLORS
from .visual_components import ProportionBar, Swatch, action, note


def interpretation_selector():
    selector = QComboBox()
    selector.setAccessibleName("Association result interpretation")
    selector.addItems(("Automatic", "Reviewed"))
    return selector


def association_color(name):
    return COLORS.get({
        "MATCH": "Matched", "AMBIGUOUS": "Ambiguous", "NO_MATCH": "Unmatched",
        "No match": "Unmatched", "Requires Review": "Requires review",
    }.get(name, name), COLORS["Not reviewed"])


def proportion_text(count, total):
    return f"{count:,} · {count / total:.1%}" if total else f"{count:,} · —"


def heading(text):
    label = note(text)
    label.setObjectName("sectionTitle")
    return label


def details_section(key, title):
    section = CollapsibleSection(key, title, expanded=False)
    layout = QVBoxLayout()
    section.set_content_layout(layout)
    return section, layout


class OutcomeTable(QWidget):
    """Render applicable cells as keyboard-accessible display filters."""
    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(7)
        self.grid.setVerticalSpacing(3)
        self.grid.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.buttons = {}

    def set_outcomes(self, columns, rows, *, population_names=None):
        """Each cell contains a count and selection callback, or None."""
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        self.buttons = {}
        self.grid.addWidget(heading("Classification"), 0, 0, 1, 2)
        for col, (name, total) in enumerate(columns, 2):
            self.grid.setColumnStretch(col, 1)
            label = (population_names or {}).get(name, name)
            self.grid.addWidget(heading(label), 0, col)
            bar = ProportionBar()
            bar.setAccessibleName(f"{name} classification proportions")
            bar.setFixedHeight(8)
            bar.set_pieces((cells[col - 2][0], color) for _, color, cells in rows if cells[col - 2] is not None)
            self.grid.addWidget(bar, 1, col)
        for row, (title, color, cells) in enumerate(rows, 2):
            self.grid.addWidget(Swatch(color), row, 0)
            classification = note(title)
            classification.setObjectName("associationOutcomeLabel")
            self.grid.addWidget(classification, row, 1)
            for col, cell in enumerate(cells, 2):
                if cell is None:
                    empty = note("—")
                    empty.setObjectName("associationOutcomeLabel")
                    self.grid.addWidget(empty, row, col)
                    continue
                count, callback = cell
                name, total = columns[col - 2]
                button = action(proportion_text(count, total), "eye")
                button.setObjectName("associationOutcomeButton")
                label = (population_names or {}).get(name, name)
                button.setAccessibleName(f"{label} {title}, {button.text()}")
                button.setToolTip(f"Inspect {name.lower()} · {title.lower()}")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setCheckable(True)
                button.clicked.connect(callback)
                self.buttons[name, title] = button
                self.grid.addWidget(button, row, col)

    def select(self, name=None, classification=None):
        for key, button in self.buttons.items():
            button.setChecked(key == (name, classification))


class DashboardActions(QWidget):
    """Wrap navigation actions while keeping their labels visible."""
    def __init__(self, entries):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.buttons = []
        for title, symbol, callback in entries:
            button = action(title, symbol)
            button.clicked.connect(callback)
            self.buttons.append(button)
        self._reflow(1)

    def _reflow(self, columns):
        self.columns = columns
        for index, button in enumerate(self.buttons):
            self.grid.addWidget(button, index // columns, index % columns)
        for index in range(len(self.buttons)):
            self.grid.setColumnStretch(index, int(index < columns))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.buttons:
            width = max(button.sizeHint().width() for button in self.buttons) + 8
            columns = min(len(self.buttons), max(1, self.width() // width))
            if columns != self.columns:
                self._reflow(columns)
