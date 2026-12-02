"""Reusable dashboard, status, and navigation widgets."""
from qtpy.QtCore import QSize, Qt
from qtpy.QtGui import QColor, QPainter
from qtpy.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .design_system import SPACE, current_colors, set_role, status_tone
from .ui_icons import icon


def note(text=""):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def action(text, symbol, priority=None, *, tone=None):
    button = QPushButton(icon(symbol, tone=tone or ("on_accent" if priority == "primary" else None)), text)
    if priority:
        button.setProperty("priority", priority)
    return button


class StatusIndicator(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("statusIndicator")
        self.setWordWrap(True)

    def show_status(self, status, text=None):
        self.setText(text if text is not None else status)
        set_role(self, "tone", status_tone(status))


class Swatch(QWidget):
    def __init__(self, color, outline=False):
        super().__init__()
        self.color = QColor(color)
        self.outline = outline
        self.setFixedSize(14, 14)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(current_colors().viewer))
        if self.outline:
            painter.setPen(self.color)
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
        else:
            painter.fillRect(self.rect().adjusted(2, 2, -2, -2), self.color)


class MetricGrid(QWidget):
    """Wrap cards based on available width, including inside a scroll area."""

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(SPACE)
        self.cards = []
        self.columns = 0

    def set_metrics(self, metrics):
        for card in self.cards:
            self.grid.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for title, value, *options in metrics:
            callback = options[0] if options else None
            if callback:
                card = QPushButton()
                card.setCheckable(True)
                card.setProperty("interactive", True)
                card.setAccessibleName(f"{title}, {value}")
                card.setToolTip(f"Inspect {title} in the viewer")
                card.setCursor(Qt.CursorShape.PointingHandCursor)
                card.clicked.connect(callback)
            else:
                card = QWidget()
            card.setObjectName("metricCard")
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            layout = QVBoxLayout(card)
            layout.setContentsMargins(SPACE, 4, SPACE, 4)
            layout.setSpacing(1)
            caption = note(title)
            caption.setObjectName("metricCaption")
            content = note(value)
            compact_value = value[:1].isdigit() and len(value) <= 13 and all(char in "0123456789,.% ·" for char in value)
            content.setObjectName("metricValue" if compact_value else "sectionTitle")
            if callback:
                for label in (caption, content):
                    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            heading = QHBoxLayout()
            heading.setSpacing(4)
            if len(options) > 1 and options[1]:
                heading.addWidget(Swatch(options[1]))
            heading.addWidget(caption, 1)
            if callback:
                inspect = QLabel()
                inspect.setPixmap(icon("eye").pixmap(17, 17))
                inspect.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                heading.addWidget(inspect)
            layout.addLayout(heading)
            layout.addWidget(content)
            self.cards.append(card)
        self._reflow()
        self.setVisible(bool(metrics))

    def _column_count(self):
        return min(4, max(1, self.width() // 175))

    def _reflow(self):
        self.columns = self._column_count()
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // self.columns, index % self.columns)
        for column in range(4):
            self.grid.setColumnStretch(column, int(column < self.columns))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.columns != self._column_count():
            self._reflow()


class ProportionBar(QWidget):
    def __init__(self):
        super().__init__()
        self.pieces = ()
        self.setAccessibleName("Automatic classification proportions")

    def sizeHint(self):
        return QSize(100, 9)

    def set_pieces(self, pieces):
        self.pieces = tuple(pieces)
        self.setVisible(any(count for count, _ in self.pieces))
        self.update()

    def paintEvent(self, event):
        total = sum(count for count, _ in self.pieces)
        if not total:
            return
        painter = QPainter(self)
        cumulative = x = 0
        for count, color in self.pieces:
            cumulative += count
            right = round(self.width() * cumulative / total)
            painter.fillRect(x, 0, right - x, self.height(), QColor(color))
            x = right


def navigation_row(layout, noun):
    row = QHBoxLayout()
    row.setSpacing(SPACE)
    previous = action("Previous", "collapse")
    following = action("Next", "expand")
    for button, direction in ((previous, "Previous"), (following, "Next")):
        button.setAccessibleName(f"{direction} {noun}")
        button.setToolTip(button.accessibleName())
        row.addWidget(button)
    layout.addLayout(row)
    return previous, following
