"""Context rules for desktop presentation. Session roles come from project records."""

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
        return subpage != "roi_counting" or self.nuclear

    def result_allowed(self, page):
        if page == "sampling":
            return self.nuclear
        if page == "measurements":
            return not self.association
        return True

    def owner_text(self, state):
        channels = {channel.index: channel.name for channel in state.channels}
        def describe(session):
            source = channels.get(session.source_channel_index, "Source unavailable")
            return f"{session.display_name} · {source}"
        if self.association:
            if state.multi.modality:
                selection = state.multi.active
                if selection:
                    return " → ".join((describe(state.sessions[selection.reference]),
                                       ", ".join(describe(state.sessions[t]) for t in selection.targets)))
                return "Choose a nuclear reference and target sessions"
            if state.nuclear_pairs.modality:
                return " + ".join(describe(state.sessions[key]) if key else f"Select {side} session"
                                  for key, side in zip(state.nuclear_pairs.selected, ("reference", "target"), strict=True))
            pair = state.matching_pair
            selected = []
            for role in ("nuclear", "cytoplasmic"):
                session = state.sessions.get(pair.session_id(role))
                selected.append(describe(session) if session else f"Select {role} session")
            return " + ".join(selected)
        return describe(state.active_session)
