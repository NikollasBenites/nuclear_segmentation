"""Lifecycle operations on the project's three authoritative association registries."""
from dataclasses import dataclass

from .display_names import association_label, participants


def registries(state):
    return ("Nuclear–Cytoplasmic", state.multi.cytoplasmic), ("Nuclear–Nuclear", state.nuclear_pairs.records), ("Multi-marker", state.multi.records)


def find(state, identity):
    for mode, (_, registry) in enumerate(registries(state)):
        for key, record in registry.items():
            if record.association_id == identity:
                return mode, key, record
    raise ValueError("This association is no longer in the project.")


def name_value(value):
    if not isinstance(value, str) or len(value.strip()) > 80 or any(not c.isprintable() for c in value):
        raise ValueError("Use a single-line association name of up to 80 characters.")
    return value.strip()


def rename(state, identity, name):
    mode, _, record = find(state, identity)
    name = name_value(name)
    if name != record.custom_name:
        record.custom_name = name
        (state.nuclear_association_changed if mode == 1 else state.multi_association_changed).emit()


@dataclass(frozen=True)
class Impact:
    identity: str
    modality: str
    name: str
    sources: str
    status: str
    reviews: int
    dependents: tuple
    evidence: tuple


def impact(state, identity):
    mode, key, record = find(state, identity)
    if mode == 2:
        reference, targets = record.reference, record.targets
        parts = [state.multi.component(reference, t) for t in targets]
        status = "Current" if all(s == "Current" for _, s in parts) else "Incomplete"
        events = ()
        evidence = tuple((p.association_id if p else None, id(p.result) if p else None, s) for p, s in parts)
        dependents = ()
    else:
        reference, target = key
        targets = (target,)
        _, status = state.multi.component(reference, target)
        events = (record.reviews if mode == 1 else [e for e in state.matching_pair.review.events
                  if (e["nuclear_session"], e["cytoplasmic_session"]) == key])
        evidence = (id(record.result), record.settings, len(events))
        dependents = tuple((r.association_id, association_label(state, r)) for r in state.multi.records.values()
                           if r.reference == reference and target in r.targets)
    return Impact(identity, registries(state)[mode][0], association_label(state, record),
                  participants(state, reference, targets), status, len(events), dependents, evidence)


def delete(state, confirmed):
    if state.restoring_project or state.nuclear_pairs.job or state.matching_pair.job:
        raise ValueError("Finish the active association operation first.")
    if impact(state, confirmed.identity) != confirmed:
        raise ValueError("Association evidence or dependencies changed. Review the deletion again.")
    mode, key, record = find(state, confirmed.identity)
    if mode == 0:
        context = state.matching_pair
        context.review.remove_pair(key)
        if context.selected_pair_ids == key:
            context.discard_results()
            context._ids = dict.fromkeys(context._ids)
            context._verified.clear()
            context.executed_settings = None
            from .automatic_matching import MatchingSettings
            context.pending_settings = MatchingSettings()
        if context.last_attempt_pair == key:
            context.last_attempt_pair = None
            context.attempted = False
    elif mode == 1 and state.nuclear_pairs.active is record:
        state.nuclear_pairs.selected = (None, None)
    elif mode == 2 and state.multi.active is record:
        state.multi.selected = None
    del registries(state)[mode][1][key]
    if mode == 0:
        state.matching_selection_changed.emit()
        state.matching_result_changed.emit()
        state.association_review_changed.emit()
    elif mode == 1:
        state.nuclear_association_changed.emit()
    state.multi_association_changed.emit()
