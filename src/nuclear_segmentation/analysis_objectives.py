"""Context rules for desktop presentation using project-owned session roles."""
from .display_names import association_label, participants, session_label

from dataclasses import dataclass

SESSION_ANALYSIS = "Session Analysis"
ASSOCIATION_ANALYSIS = "Association Analysis"
MODES = (SESSION_ANALYSIS, ASSOCIATION_ANALYSIS)

SESSION_STAGES = (
    "project", "preprocessing", "segmentation", "mask_review", "proofreading",
    "quantification", "quality_control", "export",
)
ASSOCIATION_STAGES = (
    "pair_selection", "matching", "association_review", "quantification",
    "quality_control", "export",
)


def saved_mode(settings):
    mode = settings.value("interface/context")
    if mode in MODES:
        return mode
    objective = settings.value("interface/objective")
    metric = settings.value("interface/density")
    if objective == "Nuclear–Cytoplasmic Matching" or (
        objective == "Density & Quantification"
        and metric in {"Matched nuclear density", "Cytoplasmic volume fraction"}
    ):
        return ASSOCIATION_ANALYSIS
    return SESSION_ANALYSIS


@dataclass(frozen=True)
class Presentation:
    mode: str
    role: str
    advanced: bool = True

    @property
    def association(self):
        return self.mode == ASSOCIATION_ANALYSIS

    @property
    def nuclear(self):
        return not self.association and self.role == "nuclear"

    @property
    def title(self):
        return ASSOCIATION_ANALYSIS if self.association else f"{self.role.title()} Analysis"

    @property
    def stages(self):
        return ASSOCIATION_STAGES if self.association else SESSION_STAGES

    def subpage_allowed(self, subpage):
        if subpage == "normalization":
            return self.advanced
        return subpage != "roi_counting" or self.nuclear

    def result_allowed(self, page):
        if page == "sampling":
            return self.nuclear
        if page == "measurements":
            return not self.association
        return True

    def owner_text(self, state):
        if not self.association:
            return session_label(state, state.active_session, channel=True)
        if state.multi.modality:
            record = state.multi.active
            return association_label(state, record) if record else "Choose a nuclear reference and target sessions"
        if state.nuclear_pairs.modality:
            record, owners = state.nuclear_pairs.active, state.nuclear_pairs.selected
        else:
            owners = state.matching_pair.selected_pair_ids
            record = state.multi.cytoplasmic.get(owners)
        return association_label(state, record) if record else participants(state, owners[0], owners[1:])
