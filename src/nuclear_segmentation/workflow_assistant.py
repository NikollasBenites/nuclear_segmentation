"""Workflow guidance beside the embedded viewer."""

from dataclasses import dataclass

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .analysis_objectives import ASSOCIATION_ANALYSIS
from .workflow_navigation import workflow_label
from .workflow_recovery import RecoveryControls


@dataclass(frozen=True)
class Task:
    text: str
    status: str


def tasks_for(window, stage, values):
    state = window.project_state
    context = window.interface.presentation
    session = state.active_session
    pair = state.matching_pair
    if not state.dataset_ready:
        return (Task("Open a calibrated image or a native project.", values["project"]),)
    if context.association and state.multi.modality:
        text = ("Create or open an integrated association." if stage == "pair_selection" else
                "Inspect or calculate pairwise components and review integrated evidence.")
        return (Task(text, values[stage]),)
    if context.association and state.nuclear_pairs.modality:
        description = {"pair_selection": "Choose two measured nuclear sessions.",
                       "matching": "Run overlap matching on the selected calibrated populations.",
                       "association_review": "Inspect candidates and record a reference decision.",
                       "quantification": "Inspect separate reference and target denominators.",
                       "quality_control": "Inspect the distributions of intersecting candidate metrics.",
                       "export": "Export nuclear association evidence and measurements."}
        return (Task(description.get(stage, "Review the selected nuclear pair."), values[stage]),)
    if stage == "project":
        return (Task("Open an acquisition or checkpoint.", "Complete"),
                Task("Verify voxel calibration.", "Complete" if state.voxel_spacing_zyx_um else "Pending"),
                Task("Choose or create the session that owns this analysis.", "Complete"))
    if stage == "preprocessing":
        return (Task("Inspect the working image and shared crop.", "Optional"),
                Task("Review per-channel Z correction and session input normalization.", values[stage]))
    if stage == "segmentation":
        return (Task("Confirm the source channel.", "Complete" if state.active_channel_index is not None else "Pending"),
                Task("Review the Cellpose model and parameters.", "Optional"),
                Task(session.outdated_segmentation_status if values[stage] == "Outdated"
                     else "Run segmentation for this session.", values[stage]))
    if stage == "mask_review":
        measure = (window.filtering.working_status if values[stage] in {"Outdated", "Failed"}
                   else f"Calculate {session.scientific_role} measurements.")
        tasks = [Task(measure, values[stage]), Task("Inspect morphology and channel intensity filters.", "Optional")]
        if context.nuclear:
            tasks.append(Task("Review tissue boundaries, Z guards and accept the scientific ROI for density.",
                              "Complete" if state.scientific_roi_reviewed and state.filtering_is_current else "Pending"))
        return tuple(tasks)
    if stage == "proofreading":
        return (Task("Select a mask and inspect it in the viewer or Orthogonal Views.", values[stage]),
                Task("Use protected editing if geometry needs a correction.", "Optional"))
    if stage == "pair_selection":
        _, checks = pair.inspect()
        return tuple(Task(f"{role.title()} · {check.message}", "Complete" if check.input is not None else "Pending")
                     for role, check in checks.items())
    if stage in {"matching", "association_review"}:
        first = Task(str(pair.error) if pair.error else "Run automatic matching for the measured pair.", values["matching"])
        result = pair.current_result
        if result is None:
            review = "Inspect ambiguous outcomes and record decisions when matching is current."
        else:
            selected = pair.selected_pair_ids
            reviewed = sum(key[:2] == selected and key[2] in result.statistics.nuclear_voxels
                           and pair.review.status(result, key[2]) not in {"Requires Review", "Not Reviewed"}
                           for key in pair.review.records)
            review = f"{reviewed:,} of {len(result.nuclei):,} nuclei reviewed. Inspect outstanding outcomes as needed."
        return (first, Task(review, "Optional"))
    if stage == "quantification":
        if context.mode == ASSOCIATION_ANALYSIS:
            text = "Inspect automatic and reviewed outcomes for the selected pair."
        elif context.nuclear:
            text = ("Review current density and effective sampling volume." if values[stage] == "Complete"
                    else "Review the ROI and counting settings in Mask Review after measuring nuclei.")
        else:
            text = "Inspect retained object counts, volume and channel measurements."
        return (Task(text, values[stage]),)
    if stage == "quality_control":
        return (Task("Inspect distributions for the current scientific population.", values[stage]),)
    return (Task("Choose applicable scientific outputs or prepared images.", values["export"]),)


class WorkflowAssistant(QFrame):
    """An anchored sibling of the OpenGL canvas with its own bounded input area."""

    def __init__(self, settings, toggle_action, window, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setObjectName("projectSection")
        self.setAccessibleName("Workflow Assistant")
        self.setMaximumWidth(500)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
        self.collapsed = settings.value("assistant/collapsed", False, type=bool)
        self._rendered = None
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 3, 6, 4)
        root.setSpacing(2)
        header = QHBoxLayout()
        root.addLayout(header)
        self.collapse = QToolButton()
        self.collapse.clicked.connect(self.toggle_collapsed)
        header.addWidget(self.collapse)
        self.progress = QLabel()
        header.addWidget(self.progress, 1)
        close = QToolButton()
        close.setText("×")
        close.setAccessibleName("Hide Workflow Assistant")
        close.setToolTip(close.accessibleName())
        close.clicked.connect(lambda: toggle_action.setChecked(False))
        header.addWidget(close)
        self.details = QScrollArea()
        self.details.setWidgetResizable(True)
        self.details.setFrameShape(QFrame.Shape.NoFrame)
        self.details.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details.setFixedHeight(2 * self.fontMetrics().lineSpacing())
        text = QWidget()
        rows = QVBoxLayout(text)
        rows.setContentsMargins(3, 0, 3, 0)
        self.instructions = QLabel()
        self.instructions.setTextFormat(Qt.TextFormat.PlainText)
        self.instructions.setWordWrap(True)
        self.instructions.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        rows.addWidget(self.instructions)
        rows.addStretch(1)
        self.details.setWidget(text)
        root.addWidget(self.details)
        self.recovery_controls = RecoveryControls(window)
        root.addWidget(self.recovery_controls)
        toggle_action.toggled.connect(self.set_enabled)
        self.set_enabled(toggle_action.isChecked())
        self.update_collapse()

    def set_enabled(self, enabled):
        self.settings.setValue("assistant/enabled", enabled)
        self.setVisible(enabled)

    def toggle_collapsed(self):
        self.collapsed = not self.collapsed
        self.settings.setValue("assistant/collapsed", self.collapsed)
        self.update_collapse()

    def update_collapse(self):
        verb = "Expand" if self.collapsed else "Collapse"
        self.collapse.setText(("▸" if self.collapsed else "▾") + " Workflow Assistant")
        self.collapse.setAccessibleName(f"{verb} Workflow Assistant")
        self.collapse.setToolTip(self.collapse.accessibleName())
        self.details.setVisible(not self.collapsed)
        self.recovery_controls.setVisible(bool(self.recovery_controls.items) and not self.collapsed)

    def refresh(self, window, values, scope, items):
        if self.isHidden():
            return
        self.recovery_controls.bind(scope, items)
        self.recovery_controls.setVisible(bool(items) and not self.collapsed)
        context = window.interface.presentation
        state = window.project_state
        stage = window.navigation.current_workflow
        stage_title = workflow_label(stage, multi=context.association and state.multi.modality)
        owner = context.owner_text(state) if state.dataset_ready else ""
        tasks = tasks_for(window, stage, values)
        identity = context.title, owner, stage_title, tasks
        if identity == self._rendered:
            return
        self._rendered = identity
        required = [task for task in tasks if task.status not in {"Optional", "Not applicable"}]
        done = sum(task.status in {"Complete", "Available"} for task in required)
        progress = f"{done}/{len(required)}" if required else "Optional"
        self.progress.setText(progress)
        self.progress.setToolTip(f"{context.title} · {stage_title} · {progress}")
        heading = " · ".join(part for part in (context.title, owner, stage_title) if part)
        self.instructions.setText("\n".join([heading, *(f"{task.status} · {task.text}" for task in tasks)]))
        self.fit_details()
        self.details.verticalScrollBar().setValue(0)

    def fit_details(self):
        line = self.fontMetrics().lineSpacing()
        actual = self.instructions.heightForWidth(max(80, self.width() - 24))
        self.details.setFixedHeight(min(6 * line, max(2 * line, actual + 4)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.fit_details()
