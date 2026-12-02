"""Compact collapsible, scrollable, copyable scientific results widget."""
from __future__ import annotations

from qtpy.QtWidgets import QApplication, QPlainTextEdit, QVBoxLayout

from .collapsible_section import CollapsibleSection
from .design_system import SECTION_SPACE, SPACE
from .visual_components import MetricGrid, action


class ScientificResultsSection(CollapsibleSection):
    def __init__(self, key: str, title: str, parent=None):
        super().__init__(key, title, parent)
        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(SPACE, SPACE, SPACE, SPACE)
        self.content_layout.setSpacing(SECTION_SPACE)
        self.metrics = MetricGrid()
        self.content_layout.addWidget(self.metrics)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setMinimumHeight(150)
        self.copy_button = action("Copy Results", "other")
        self.copy_button.clicked.connect(self.copy_results)
        self.content_layout.addWidget(self.text)
        self.content_layout.addWidget(self.copy_button)
        self.set_content_layout(self.content_layout)
        self.set_results("No results calculated.")

    def set_results(self, text: str, metrics=()) -> None:
        self.metrics.set_metrics(metrics)
        self.text.setPlainText(str(text))
        self.copy_button.setEnabled(bool(str(text).strip()))

    def copy_results(self) -> None:
        QApplication.clipboard().setText(self.text.toPlainText())

    def insert_widget(self, index: int, widget) -> None:
        """Insert application-owned results content into the collapsible body."""
        self.content_layout.insertWidget(index, widget)
