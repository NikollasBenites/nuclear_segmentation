"""Responsive controls used by the project export workspace."""
from qtpy.QtCore import QSignalBlocker, QSize, Qt
from qtpy.QtWidgets import (QCheckBox, QGridLayout, QLabel, QPushButton, QSizePolicy, QStyle,
                            QStyleOptionButton, QVBoxLayout, QWidget)

from .design_system import set_role
from .ui_icons import icon
from .visual_components import note


class CategoryButton(QPushButton):
    def __init__(self, title, description, symbol):
        super().__init__()
        self.title = title
        self.setObjectName("exportCategory")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleDescription(description)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QGridLayout(self)
        layout.setContentsMargins(7, 4, 7, 4)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(0)
        glyph = QLabel()
        glyph.setPixmap(icon(symbol).pixmap(17, 17))
        heading = note(title)
        heading.setObjectName("exportCategoryTitle")
        self.count = QLabel()
        self.count.setObjectName("secondaryText")
        details = note(description)
        details.setObjectName("exportCategoryDescription")
        layout.addWidget(glyph, 0, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(heading, 0, 1)
        layout.addWidget(self.count, 0, 2, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(details, 1, 0, 1, 3)
        layout.setColumnStretch(1, 1)
        for widget in (glyph, heading, self.count, details):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.set_count(0)

    def set_count(self, count):
        self.count.setText(str(count))
        self.setAccessibleName(f"{self.title}, {count} selected")
        self.setToolTip(f"{count} outputs selected in {self.title}")

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def heightForWidth(self, width):
        return self.layout().totalHeightForWidth(width)


class OutputCheckBox(QCheckBox):
    """Use Qt's checkbox painting and keyboard behavior with a wrapping title."""

    def __init__(self):
        super().__init__()
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.title = QLabel(self)
        self.title.setObjectName("exportOutputTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_title(self, text):
        self.title.setText(text)
        self.setAccessibleName(text)
        self.updateGeometry()
        self._position_title()

    def indicator_space(self):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        return (self.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, option, self)
                + self.style().pixelMetric(QStyle.PixelMetric.PM_CheckBoxLabelSpacing, option, self) + 5)

    def sizeHint(self):
        return QSize(self.indicator_space() + self.title.sizeHint().width(), self.heightForWidth(self.width()))

    def minimumSizeHint(self):
        return QSize(self.indicator_space(), super().minimumSizeHint().height())

    def heightForWidth(self, width):
        text_height = self.title.heightForWidth(max(1, width - self.indicator_space() - 3))
        return max(super().sizeHint().height(), text_height + 6)

    def _position_title(self):
        offset = self.indicator_space()
        self.title.setGeometry(offset, 0, max(0, self.width() - offset - 3), self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_title()

    def hitButton(self, pos):
        return self.rect().contains(pos)


class OutputRow(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 5)
        layout.setSpacing(0)
        self.check = OutputCheckBox()
        self.description = note()
        self.description.setObjectName("secondaryText")
        layout.addWidget(self.check)
        layout.addWidget(self.description)

    def update_option(self, option, selected):
        count = option.metadata.get("object_count")
        title = option.title + (f" · {count:,} objects" if count is not None else "")
        status = ("Pending" if option.recovery and option.recovery != "outputs" else "Unavailable") if option.reason else "Ready"
        detail = f"{option.description}\n{status}" + (f" · {option.reason}" if option.reason else "")
        self.check.set_title(title)
        self.check.setAccessibleDescription(detail)
        self.check.setToolTip(option.name)
        with QSignalBlocker(self.check):
            self.check.setChecked(selected)
        self.check.setEnabled(status != "Unavailable" or selected)
        self.description.setText(detail)
        set_role(self.description, "tone", "warning" if option.reason else "neutral")
