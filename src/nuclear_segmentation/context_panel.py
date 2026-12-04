"""Workflow context pages for the independent NuCytoSeg interface."""
from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLabel, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from .visual_components import action
from .workflow_navigation import WORKFLOWS, workflow_label
from .project_panel import ProjectPanel
from .preprocessing_panel import PreprocessingPanel
from .image_export_panel import ImageExportPanel
from .segmentation_panel import SegmentationPanel
from .mask_review_panel import MaskReviewPanel
from .matching_panel import MatchingPanel
from .quantification_panel import QuantificationPanel
from .live_plots import ProjectLivePlots


CONTEXT_TITLES = {
    "preprocessing": "Preprocessing Parameters",
    "segmentation": "Segmentation Parameters",
    "quantification": "Quantification Results",
    "export": "Project Export",
}


class ContextPanel(QWidget):
    """Display the selected workflow and subpage using persistent widgets."""

    def __init__(self, project_state, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("contextPanel")
        self._compact_width = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 10)
        self.heading = QLabel()
        self.heading.setObjectName("contextHeading")
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.stack = QStackedWidget()
        self._indexes = {}
        self._subpage_stacks = {}
        self.matching_page = MatchingPanel()
        for workflow in WORKFLOWS:
            key = workflow.key
            if key == "project":
                self.project_page = ProjectPanel(project_state)
                page = self._scroll(self.project_page)
            elif key == "preprocessing":
                self.preprocessing_page = PreprocessingPanel(project_state)
                page = self.preprocessing_page
            elif key == "segmentation":
                self.segmentation_page = SegmentationPanel(project_state)
                page = self._scroll(self.segmentation_page)
            elif key == "mask_review":
                self.mask_review_page = MaskReviewPanel(project_state)
                page = self.mask_review_page
            elif key == "proofreading":
                page = self._scroll(self.mask_review_page.proofreading_page, horizontal=True)
            elif key == "quantification":
                self.quantification_page = QuantificationPanel(project_state)
                page = self._scroll(self.quantification_page)
            elif key == "quality_control":
                self.quality_control_page = ProjectLivePlots(project_state)
                page = QWidget()
                controls = QVBoxLayout(page)
                self.show_graphs_button = action("Show Graphs", "bars")
                controls.addWidget(self.show_graphs_button)
                controls.addStretch(1)
            elif key == "export":
                self.export_page = ImageExportPanel(project_state=project_state)
                page = self.export_page
            elif key == "pair_selection":
                self.pair_page = QWidget()
                pair_layout = QVBoxLayout(self.pair_page)
                for section in ("nuclear", "cytoplasmic", "compatibility"):
                    pair_layout.addWidget(self.matching_page.sections[section])
                self.manage_sessions = QPushButton("Manage Project Sessions")
                pair_layout.addWidget(self.manage_sessions)
                self.manage_associations = QPushButton("Manage Associations…")
                pair_layout.addWidget(self.manage_associations)
                pair_layout.addStretch(1)
                page = self._scroll(self.pair_page)
            elif key == "matching":
                page = self._scroll(self.matching_page)
            elif key == "association_review":
                self.association_page = QWidget()
                QVBoxLayout(self.association_page).addStretch(1)
                page = self._scroll(self.association_page)

            if workflow.subpages:
                pages = QStackedWidget(page)
                group_layout = QVBoxLayout(page)
                group_layout.setContentsMargins(0, 0, 0, 0)
                group_layout.addWidget(pages)
                for subpage, _ in workflow.subpages:
                    widget = page.pages[subpage]
                    pages.addWidget(widget if key == "export" and subpage == "scientific_results"
                                    else self._scroll(widget, horizontal=True))
                self._subpage_stacks[key] = pages
            self._indexes[key] = self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        self.set_workflow("project")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = event.size().width() < 390
        if compact != self._compact_width:
            self._compact_width = compact
            margin = 3 if compact else 14
            self.layout().setContentsMargins(margin, 8, margin, 10)

    @staticmethod
    def _scroll(widget, *, horizontal=False):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.viewport().setObjectName("contextViewport")
        if not horizontal:
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(widget)
        widget.setAutoFillBackground(False)
        return area

    def set_workflow(self, key: str, subpage: str | None = None, *, multi=False) -> None:
        if key not in self._indexes:
            key = "project"
        workflow = next(item for item in WORKFLOWS if item.key == key)
        self.workflow_label = workflow_label(key, multi=multi)
        self.workflow_title = CONTEXT_TITLES.get(key, self.workflow_label)
        self.stack.setCurrentIndex(self._indexes[key])
        if workflow.subpages:
            titles = dict(workflow.subpages)
            if subpage not in titles:
                subpage = next(iter(titles))
            self.heading.setVisible((key, subpage) != ("export", "scientific_results"))
            self._subpage_stacks[key].setCurrentIndex(list(titles).index(subpage))
            heading = (
                "Segmentation Input Normalization" if subpage == "normalization"
                else titles[subpage]
            )
            self.heading.setText(heading)
        else:
            self.heading.hide()
            self.heading.setText(self.workflow_label)
