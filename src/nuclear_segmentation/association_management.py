"""Lifecycle operations on the project's three authoritative association registries."""
from dataclasses import dataclass

from .automatic_matching import MatchingSettings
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
        evidence = (id(record.result), id(getattr(record, "historical", None)), record.settings,
                    tuple(id(event) for event in events))
        dependents = tuple((r.association_id, association_label(state, r)) for r in state.multi.records.values()
                           if r.reference == reference and target in r.targets)
    return Impact(identity, registries(state)[mode][0], association_label(state, record),
                  participants(state, reference, targets), status, len(events), dependents, evidence)


class Removal:
    """Validate association removal and replay review history before changing any registry."""

    def __init__(self, state, confirmed, *, session_id=None):
        if state.restoring_project or state.nuclear_pairs.job or state.matching_pair.job:
            raise ValueError("Finish the active association operation first.")
        self.state = state
        self.session_id = session_id
        self.keys = [set(), set(), set()]
        self.removals = []
        for data in confirmed:
            if impact(state, data.identity) != data:
                raise ValueError("Association evidence or dependencies changed. Review the deletion again.")
            mode, key, _ = find(state, data.identity)
            self.keys[mode].add(key)
            self.removals.append((registries(state)[mode][1], key))
        context = state.matching_pair
        review_keys = set(self.keys[0])
        if session_id is not None:
            review_keys.update((e["nuclear_session"], e["cytoplasmic_session"]) for e in context.review.events
                               if session_id in (e["nuclear_session"], e["cytoplasmic_session"]))
        try:
            self.review = context.review.without_pairs(review_keys) if review_keys else None
        except (ValueError, KeyError, StopIteration) as error:
            raise ValueError("The surviving association review history could not be validated.") from error
        self.clear_matching = (context.selected_pair_ids in self.keys[0] or
                               session_id is not None and session_id in context.selected_pair_ids)
        self.clear_attempt = (context.last_attempt_pair in self.keys[0] or session_id is not None and
                              context.last_attempt_pair is not None and session_id in context.last_attempt_pair)
        self.clear_nuclear = (state.nuclear_pairs.selected in self.keys[1] or
                              session_id is not None and session_id in state.nuclear_pairs.selected)
        self.clear_integrated = state.multi.selected in self.keys[2]
        self.matching_settings = MatchingSettings() if self.clear_matching else None

    def apply(self):
        state = self.state
        context = state.matching_pair
        if self.review is not None:
            context.review.install_history(self.review)
        if self.clear_matching:
            context.discard_results()
            context._ids = dict.fromkeys(context._ids)
            context.executed_settings = None
            context.pending_settings = self.matching_settings
        if self.clear_attempt or self.clear_matching:
            context.last_attempt_pair = None
            context.attempted = False
        if self.clear_nuclear:
            state.nuclear_pairs.selected = (None, None)
        if self.clear_integrated:
            state.multi.selected = None
        if self.session_id is not None:
            context._verified.pop(self.session_id, None)
            state.nuclear_pairs._verified.pop(self.session_id, None)
        for registry, key in self.removals:
            del registry[key]

    def notify(self):
        state = self.state
        if self.review is not None or self.clear_matching:
            state.matching_selection_changed.emit()
            state.matching_result_changed.emit()
            state.association_review_changed.emit()
        if self.keys[1] or self.clear_nuclear:
            state.nuclear_association_changed.emit()
        if self.removals or self.clear_matching or self.clear_nuclear:
            state.multi_association_changed.emit()


def delete(state, confirmed):
    removal = Removal(state, (confirmed,))
    removal.apply()
    removal.notify()
