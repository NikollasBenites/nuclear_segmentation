"""Application-owned workflow navigation for the NuCytoSeg desktop shell."""
from __future__ import annotations

from dataclasses import dataclass

from qtpy.QtCore import QSize, Qt, Signal
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QStyle, QStyleOptionToolButton, QStylePainter, QToolButton, QVBoxLayout, QWidget,
)

from .automatic_matching import COLORS
from .collapsible_section import CollapsibleSection
from .design_system import BUTTON_ICON, set_role, status_tone
from .matching_appearance import EDGE_COLORS
from .ui_icons import icon
from .visual_components import Swatch


@dataclass(frozen=True)
class WorkflowDefinition:
    key: str
    label: str
    icon_name: str
    subpages: tuple[tuple[str, str], ...] = ()


WORKFLOWS = (
    WorkflowDefinition("project", "Project", "folder"),
    WorkflowDefinition("preprocessing", "Preprocessing", "sliders", (
        ("crop_roi", "Crop & ROI"),
        ("z_correction", "Z-Intensity Correction"),
        ("normalization", "Input Normalization"),
    )),
    WorkflowDefinition("segmentation", "Segmentation", "segment"),
    WorkflowDefinition("mask_review", "Mask Review", "review", (
        ("filtering", "Filtering"),
        ("roi_counting", "ROI & Counting"),
    )),
    WorkflowDefinition("proofreading", "Proofreading", "paint"),
    WorkflowDefinition("pair_selection", "Session Pair", "link"),
    WorkflowDefinition("matching", "Automatic Matching", "link"),
    WorkflowDefinition("association_review", "Association Review", "review"),
    WorkflowDefinition("quantification", "Quantification", "bars"),
    WorkflowDefinition("quality_control", "Quality Control", "quality"),
    WorkflowDefinition("export", "Export", "export", (
        ("scientific_results", "Project Export Workspace"),
        ("multichannel_images", "Image Preparation"),
    )),
)


ASSOCIATION_SETUP = "Association Setup"


def workflow_label(key, *, multi=False):
    if multi and key == "pair_selection":
        return ASSOCIATION_SETUP
    return next(workflow.label for workflow in WORKFLOWS if workflow.key == key)


class WorkflowButton(QToolButton):
    """Keep the two-line stage label legible at the supported minimum width."""

    compact_titles = {"Preprocessing": "Preprocess", "Segmentation": "Segment",
                      "Quantification": "Quantify", "Quality Control": "QC",
                      "Automatic Matching": "Matching", "Association Review": "Review",
                      "Mask Review": "Masks", "Proofreading": "Edit", "Session Pair": "Pair",
                      ASSOCIATION_SETUP: "Setup"}

    def paintEvent(self, event):
        title = self.accessibleName()
        compact = self.compact_titles.get(title)
        if compact is None or self.width() >= self.fontMetrics().horizontalAdvance(title) + 37:
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        _, separator, status = self.text().partition("\n")
        option.text = compact + separator + status
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)


class WorkflowNavigation(QWidget):
    """Viewer sidebar with a separately mounted workflow bar and context subpages."""

    workflow_changed = Signal(str)
    collapsed_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("workflowNavigation")
        self._collapsed = False
        self._buttons: dict[str, QToolButton] = {}
        self._submenus = {}
        self._subpage_buttons = {}
        self._selected_subpages = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.brand = QLabel("Viewer")
        self.brand.setObjectName("navigationBrand")
        layout.addWidget(self.brand)
        self.tools_scroll = QScrollArea()
        self.tools_scroll.setWidgetResizable(True)
        self.tools_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.tools_body = QWidget()
        self.tools = QVBoxLayout(self.tools_body)
        self.tools.setContentsMargins(0, 0, 0, 0)
        self.tools_scroll.setWidget(self.tools_body)
        layout.addWidget(self.tools_scroll, 1)

        self.stage_bar = QWidget()
        self.stage_bar.setObjectName("workflowStages")
        self.stage_bar.setAccessibleName("Scientific workflow")
        stages = QHBoxLayout(self.stage_bar)
        stages.setContentsMargins(6, 3, 6, 3)
        stages.setSpacing(3)
        self.subpages = QWidget()
        branches = QVBoxLayout(self.subpages)
        branches.setContentsMargins(4, 0, 4, 0)
        self._current = "project"
        self.group = QButtonGroup(self)
        for workflow in WORKFLOWS:
            button = WorkflowButton()
            button.setObjectName(f"workflow_{workflow.key}")
            title = workflow.label
            button.setAccessibleName(title)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIcon(icon(workflow.icon_name))
            button.setIconSize(QSize(BUTTON_ICON, BUTTON_ICON))
            button.setText(title.replace("&", "&&"))
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda checked=False, key=workflow.key: self.workflow_changed.emit(key))
            self.group.addButton(button)
            self._buttons[workflow.key] = button
            stages.addWidget(button)
            if workflow.subpages:
                submenu = QWidget()
                sublayout = QVBoxLayout(submenu)
                sublayout.setContentsMargins(0, 0, 0, 0)
                sublayout.setSpacing(2)
                group = QButtonGroup(submenu)
                buttons = {}
                for key, title in workflow.subpages:
                    child = QToolButton()
                    child.setObjectName("workflowSubpage")
                    child.setText(title.replace("&", "&&"))
                    child.setToolTip(title)
                    child.setAccessibleName(title)
                    child.setCheckable(True)
                    child.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                    child.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                    child.clicked.connect(lambda checked=False, key=key: self.set_subpage(key, emit=True))
                    group.addButton(child)
                    sublayout.addWidget(child)
                    buttons[key] = child
                first = workflow.subpages[0][0]
                self._submenus[workflow.key] = submenu
                self._subpage_buttons[workflow.key] = buttons
                self._selected_subpages[workflow.key] = first
                buttons[first].setChecked(True)
                branches.addWidget(submenu)
        self.legend = CollapsibleSection("association_legend", "Inspection legend")
        legend_layout = QVBoxLayout()
        self.legend.set_content_layout(legend_layout)
        entries = [(QColor.fromRgbF(*COLORS[name]), description, name, False)
                   for name, description in zip(COLORS, ("Green", "Yellow", "Red"), strict=True)]
        entries += [(QColor(EDGE_COLORS[kind]), description, title, True) for kind, description, title in (
            ("selected", "White outline", "Selected object"), ("accepted", "Cyan outline", "Accepted association"),
            ("candidate", "Violet outline", "Other overlapping candidate"))]
        for color, description, title, outline in entries:
            row = QHBoxLayout()
            row.addWidget(Swatch(color, outline))
            item = QLabel(title)
            item.setAccessibleName(f"{description} · {title}")
            item.setToolTip(item.accessibleName())
            item.setWordWrap(True)
            row.addWidget(item, 1)
            legend_layout.addLayout(row)
        self.legend_selection = QLabel()
        self.legend_selection.setWordWrap(True)
        legend_layout.addWidget(self.legend_selection)
        self._legend_context = None
        self.tools.addWidget(self.legend)
        self.legend.hide()


        self.setMinimumWidth(160)
        self.setMaximumWidth(480)
        self.set_workflow("project")

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    @property
    def current_workflow(self) -> str:
        return self._current

    @property
    def current_subpage(self) -> str | None:
        return self._selected_subpages.get(self.current_workflow)

    def subpage_selections(self):
        return tuple(self._selected_subpages.items())

    def restore_subpages(self, selections) -> None:
        for workflow, key in selections:
            if key in self._subpage_buttons.get(workflow, {}):
                self._selected_subpages[workflow] = key
                self._subpage_buttons[workflow][key].setChecked(True)

    def set_subpage(self, key: str, *, emit: bool = False) -> None:
        workflow = self.current_workflow
        button = self._subpage_buttons.get(workflow, {}).get(key)
        if button is None or button.isHidden():
            return
        if self.current_subpage == key:
            return
        self.restore_subpages(((workflow, key),))
        if emit:
            self.workflow_changed.emit(workflow)

    def _update_submenus(self) -> None:
        for key, submenu in self._submenus.items():
            submenu.setVisible(key == self.current_workflow)

    def set_legend(self, workflow, message):
        if workflow != self.current_workflow:
            return
        self._legend_context = workflow if message is not None else None
        text = message or ""
        prefix, separator, detail = text.rpartition(" · ")
        if separator and "_" in detail and detail.isupper():
            text = prefix + separator + detail.replace("_", " ").capitalize()
        self.legend_selection.setText(text)
        self.legend_selection.setVisible(bool(message))
        self.legend.setVisible(message is not None and not self.collapsed)

    def set_workflow(self, key: str, *, emit: bool = False) -> None:
        if key not in self._buttons:
            key = "project"
        if self._legend_context != key:
            self._legend_context = None
            self.legend.hide()
        self._current = key
        self._buttons[key].setChecked(True)
        self._update_submenus()
        if emit:
            self.workflow_changed.emit(key)

    def set_collapsed(self, collapsed: bool) -> None:
        collapsed = bool(collapsed)
        if collapsed == self._collapsed:
            return
        self._collapsed = collapsed
        self.legend.setVisible(not collapsed and self._legend_context == self.current_workflow)
        self.setVisible(not collapsed)
        self.collapsed_changed.emit(collapsed)

    def apply_presentation(self, presentation, *, multi=False):
        self._buttons["pair_selection"].setAccessibleName(workflow_label("pair_selection", multi=multi))
        for key, button in self._buttons.items():
            button.setVisible(key in presentation.stages)
        for workflow, buttons in self._subpage_buttons.items():
            allowed = [key for key in buttons if presentation.subpage_allowed(key)]
            for key, button in buttons.items():
                button.setVisible(key in allowed)
            if self._selected_subpages[workflow] not in allowed:
                self.restore_subpages(((workflow, allowed[0]),))

    def set_statuses(self, statuses):
        for key, button in self._buttons.items():
            title = button.accessibleName()
            status = statuses[key]
            button.setText(title.replace("&", "&&") + "\n" + status)
            button.setToolTip(f"{title} · {status}")
            button.setAccessibleDescription(status)
            set_role(button, "tone", status_tone(status))
