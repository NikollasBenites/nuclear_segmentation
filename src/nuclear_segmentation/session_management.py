"""Deletion impact and coordinated removal of session-owned project records."""
from dataclasses import dataclass

from . import association_management
from .project_state import SessionRevision
from .syglass_files import EXCHANGE_KEY, exchange_key


def restriction(state, identity):
    if identity not in state.sessions:
        return "This segmentation session is no longer in the project."
    if len(state.sessions) == 1:
        return "The project needs an active session. Create a new session before deleting a removable session."
    if identity == "nuclear":
        return "The original nuclear session is required by native project compatibility and cannot be deleted."
    return ""


def owned_export_keys(selected, identity, associations, exchange_source):
    association_ids = {item.identity for item in associations}
    normalized = "normalized/" + identity
    return tuple(sorted(key for key in selected if (
        key[:2] == ("session", identity)
        or key[:2] == ("image", normalized)
        or key[0] in ("association", "integrated") and key[1] in association_ids
        or key[0] == "session" and exchange_key(key[2]) == EXCHANGE_KEY and exchange_source == normalized
    )))


@dataclass(frozen=True)
class Impact:
    owner: SessionRevision
    name: str
    role: str
    channel: str
    active: str
    data: tuple
    associations: tuple
    missing_components: tuple
    reviews: int
    exports: tuple
    evidence: tuple

    @property
    def identity(self):
        return self.owner.session_id


def impact(state, identity, selected=(), exchange_source=None):
    if identity not in state.sessions:
        raise ValueError(restriction(state, identity))
    owner = state.sessions[identity]
    associations = []
    for _, registry in association_management.registries(state):
        for record in registry.values():
            participants = record.sessions if hasattr(record, "sessions") else (record.reference, *record.targets)
            if identity in participants:
                associations.append(association_management.impact(state, record.association_id))
    removed = {item.identity for item in associations}
    indirect = {dependent for item in associations for dependent in item.dependents if dependent[0] not in removed}
    events = tuple(id(event) for event in state.matching_pair.review.events
                   if identity in (event["nuclear_session"], event["cytoplasmic_session"]))
    channel = next((f"{c.index} · {c.name}" for c in state.channels if c.index == owner.source_channel_index), "Unassigned")
    segmentation = owner.segmentation_result or {}
    filtering = owner.filtering_result or {}
    count = filtering.get("retained_ids")
    populations = ("Retained and excluded populations" if count is None else
                   f"Retained and excluded populations ({len(count):,} retained)")
    data = tuple(text for present, text in (
        (segmentation.get("masks") is not None, "Original segmentation masks"),
        (segmentation.get("edited_masks") is not None, "Committed geometry edits"),
        (count is not None, populations),
        (filtering.get("properties") is not None, "Object measurements and filter settings"),
        (owner.scientific_roi is not None, "Reviewed scientific ROI" if owner.scientific_roi_reviewed else "Provisional scientific ROI"),
        (owner.quantification_result is not None, "Sampling and counting results"),
        (owner.normalization_configuration is not None or owner.normalized_volume is not None, "Session-specific normalization"),
    ) if present)
    evidence = (id(owner), owner.measurement_revision, owner.pending_geometry_revision,
                owner.segmentation_is_current, owner.filtering_is_current, owner.quantification_is_current,
                owner.scientific_roi_reviewed, owner.normalization_is_current, len(segmentation.get("edit_history", ())),
                id(owner.segmentation_result), id(owner.filtering_result), id(owner.quantification_result),
                id(owner.scientific_roi), id(owner.normalized_volume), id(owner.normalization_configuration), events)
    reviews = len(events) + sum(a.reviews for a in associations if a.modality == "Nuclear–Nuclear")
    return Impact(state.session_revision(identity), owner.display_name, owner.scientific_role, channel,
                  state.active_session_id, data, tuple(associations), tuple(sorted(indirect)), reviews,
                  owned_export_keys(selected, identity, associations, exchange_source), evidence)


def delete(state, confirmed, *, replacement=None, selected=(), exchange_source=None):
    """Apply the confirmed cascade on the project thread while its workers are idle."""
    problem = restriction(state, confirmed.identity)
    if problem:
        raise ValueError(problem)
    if impact(state, confirmed.identity, selected, exchange_source) != confirmed:
        raise ValueError("Session evidence or dependencies changed. Review the deletion again.")
    if confirmed.identity == confirmed.active:
        if replacement not in state.sessions or replacement == confirmed.identity:
            raise ValueError("Choose an available replacement session before deletion.")
    elif replacement is not None:
        raise ValueError("Only an active session needs a replacement.")
    removal = association_management.Removal(state, confirmed.associations, session_id=confirmed.identity)
    state._remove_session(confirmed, replacement, removal)
