"""Project-owned ordered nuclear pairs, immutable job captures and review history."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from threading import Event
from typing import TYPE_CHECKING
from uuid import uuid4
from weakref import ref

from .geometry_edit import effective_masks
from .manual_review import mask_signature
from .matching_pair import InputCheck, check_population, matching_grid, validate_retained_labels
from .normalization import mask_digest
from .nuclear_matching import ALGORITHM, NuclearSettings, match

if TYPE_CHECKING:
    from .nuclear_fluorescence_ratio import RatioConfiguration, RatioResult

SIDES = ("reference", "target")
REVIEW_ACTIONS = ("Confirm", "Reject", "Choose candidate", "Mark unmatched", "Unresolved")


@dataclass(eq=False)
class NuclearPair:
    sessions: tuple
    association_id: str = field(default_factory=lambda: uuid4().hex)
    settings: NuclearSettings = field(default_factory=NuclearSettings)
    buffers: tuple = field(default=(), repr=False)
    error: str | None = None
    result: dict | None = None
    evidence: dict | None = None
    last_summary: dict | None = None
    reviews: list = field(default_factory=list)
    display: dict = field(default_factory=dict)
    ratio_configuration: RatioConfiguration | None = None
    custom_name: str = ""
    ratio_cache: tuple[tuple, RatioResult] | None = field(default=None, repr=False)


@dataclass(eq=False)
class NuclearJob:
    pair: NuclearPair
    inputs: tuple
    committed: tuple
    buffers: tuple
    grid: object
    settings: NuclearSettings
    evidence: dict
    cancel: Event = field(default_factory=Event)

    def calculate(self, progress):
        for raw, source in zip(self.committed, self.inputs, strict=True):
            validate_retained_labels(raw, source.labels, source.retained_ids, self.grid.shape_zyx, self.cancel.is_set)
        result = match(*(item.labels for item in self.inputs), self.grid.spacing_zyx_um, self.settings,
                       origin=self.grid.translation_zyx_um, progress=progress, cancelled=self.cancel.is_set)
        result["geometry_sha256"] = tuple(mask_signature(i.labels) for i in self.inputs)
        return result


class NuclearPairs:
    def __init__(self, state):
        self.state = state
        self.records = {}
        self.selected = (None, None)
        self._verified = {}
        self.job = None
        self.modality = False

    @property
    def active(self):
        return self.records.get(self.selected)

    @property
    def error(self):
        return self.active.error if self.active else None

    def select(self, reference, target):
        owners = reference, target
        for owner in owners:
            if owner is not None and (owner not in self.state.sessions
                                      or self.state.sessions[owner].scientific_role != "nuclear"):
                raise ValueError("Select a nuclear segmentation session from this project.")
        if reference is not None and reference == target:
            raise ValueError("Reference and target must be distinct nuclear sessions.")
        self.selected = owners
        if None not in owners and owners not in self.records:
            self.records[owners] = NuclearPair(owners)
        self.state.nuclear_association_changed.emit()

    def inspect(self, owners, *, verify=False):
        grid = matching_grid(self.state)
        cache = self._verified if verify else None
        checks = [check_population(self.state, owner, "nuclear", grid, cache) for owner in owners]
        if grid and self.state.crop_provenance:
            crop_hash = mask_digest(self.state.roi_mask_yx)
            for i, owner in enumerate(owners):
                if checks[i].input is not None:
                    provenance = self.state.sessions[owner].segmentation_result["input_provenance"]
                    if provenance.get("crop_mask_sha256") != crop_hash:
                        checks[i] = InputCheck("Crop inclusion mask differs from this session's segmentation grid.", recovery="segmentation_inputs")
        if all(c.input for c in checks) and checks[0].input.source_channel_index == checks[1].input.source_channel_index:
            checks[1] = InputCheck("Select a nuclear session segmented on a different source channel.", recovery="pair")
        return grid, tuple(checks)

    def dependencies(self, grid, inputs, settings):
        # Native open verifies the original bytes and rebases source_path for a relocated image.
        acquisition = asdict(grid)
        acquisition.pop("source_sha256")
        acquisition["crop_mask_sha256"] = self.state.sessions[inputs[0].owner.session_id].segmentation_result[
            "input_provenance"].get("crop_mask_sha256")
        sources = tuple(dict(session_id=i.owner.session_id, input_revision=i.owner.input_revision,
                             geometry_revision=i.owner.geometry_revision, measurement_revision=i.measurement_revision,
                             channel_index=i.source_channel_index, retained_ids=i.retained_ids) for i in inputs)
        return dict(grid=acquisition, sources=sources, settings=asdict(settings), algorithm=ALGORITHM)

    def evidence(self, pair):
        grid, checks = self.inspect(pair.sessions)
        if all(c.input is not None for c in checks):
            return self.dependencies(grid, tuple(c.input for c in checks), pair.settings)

    def buffers(self, pair):
        arrays = []
        for key in pair.sessions:
            session = self.state.sessions[key]
            if session.segmentation_result is None or session.filtering_result is None:
                return ()
            arrays.extend((effective_masks(session.segmentation_result), session.filtering_result["filtered_masks"]))
        return tuple(arrays)

    def same_buffers(self, pair, captured):
        arrays = self.buffers(pair)
        return bool(captured) and len(arrays) == len(captured) and all(
            reference() is array for reference, array in zip(captured, arrays, strict=True))

    def bind_buffers(self, pair):
        pair.buffers = tuple(ref(a) for a in self.buffers(pair))

    def current(self, pair):
        return (self.state.nuclear_pairs is self and pair is not None and self.records.get(pair.sessions) is pair
                and pair.result is not None and pair.evidence == self.evidence(pair)
                and self.same_buffers(pair, pair.buffers))

    def affected_descriptions(self, sessions):
        for pair in self.records.values():
            if any(key in sessions for key in pair.sessions) and self.current(pair):
                names = [self.state.sessions[key].display_name for key in pair.sessions]
                yield f"{' → '.join(names)} · nuclear association and quantification"

    def configure(self, settings):
        pair = self.active
        if pair and pair.settings != settings:
            pair.settings = settings
            if self.job and self.job.pair is pair:
                self.job.cancel.set()
            self.state.nuclear_association_changed.emit()

    def begin(self):
        pair = self.active
        if pair is None or self.job:
            raise ValueError("Select an available pair of nuclear sessions.")
        grid, checks = self.inspect(pair.sessions)
        for side, check in zip(SIDES, checks, strict=True):
            if check.input is None:
                raise ValueError(f"{side.title()} session · {check.message}")
        inputs = tuple(c.input for c in checks)
        committed = tuple(effective_masks(self.state.sessions[k].segmentation_result) for k in pair.sessions)
        buffers = tuple(ref(a) for a in self.buffers(pair))
        self.job = NuclearJob(pair, inputs, committed, buffers, grid, pair.settings,
                              self.dependencies(grid, inputs, pair.settings))
        pair.error = None
        return self.job

    def finish(self, job, result=None, error=None):
        if self.job is not job:
            return False
        self.job = None
        if self.state.nuclear_pairs is not self:
            return False
        if (job.cancel.is_set() or self.evidence(job.pair) != job.evidence
                or not self.same_buffers(job.pair, job.buffers)):
            job.pair.error = ("Calculation cancelled." if job.cancel.is_set() else
                              "Source revisions changed during matching. Run again when measurements are current.")
            self.state.nuclear_association_changed.emit()
            return False
        job.pair.error = error
        if result is not None:
            from .nuclear_quantification import quantify
            if job.pair.evidence:
                for side, previous, current in zip(SIDES, job.pair.evidence["sources"], job.evidence["sources"], strict=True):
                    if previous["geometry_revision"] != current["geometry_revision"]:
                        job.pair.display[side + "_id"] = None
            job.pair.result, job.pair.evidence, job.pair.buffers = result, job.evidence, job.buffers
            job.pair.last_summary = quantify(self.state, job.pair)
        self.state.nuclear_association_changed.emit()
        return result is not None

    def decide(self, reference, action, target=None, comment=""):
        pair = self.active
        if not self.current(pair) or reference not in pair.result["automatic"] or action not in REVIEW_ACTIONS:
            raise ValueError("Select a reference nucleus from a current automatic result.")
        auto = pair.result["automatic"][reference]
        if action == "Confirm":
            target = auto["target_id"]
            if target is None:
                raise ValueError("Only an automatic match can be confirmed.")
        elif action == "Choose candidate":
            if not any(e["reference_id"] == reference and e["target_id"] == target for e in pair.result["candidates"]):
                raise ValueError("Select an overlapping candidate belonging to this reference.")
        else:
            target = None
        if action == "Reject" and auto["target_id"] is None:
            raise ValueError("Only an automatic match can be rejected.")
        if target is not None and pair.settings.one_to_one:
            if any(r != reference and e["evidence"] == pair.evidence and e["target_id"] == target
                   for r, e in latest_reviews(pair).items()):
                raise ValueError("Another reviewed reference already uses this target.")
        pair.reviews.append(dict(reference_id=reference, target_id=target, action=action, comment=str(comment),
                                 timestamp=datetime.now(timezone.utc).isoformat(), automatic=dict(auto),
                                 geometry_sha256=pair.result["geometry_sha256"], evidence=pair.evidence))
        from .nuclear_quantification import quantify
        pair.last_summary = quantify(self.state, pair)
        self.state.nuclear_association_changed.emit()


def latest_reviews(pair):
    return {event["reference_id"]: event for event in pair.reviews}


def pack_reviews(events):
    """Store the retained populations once per reviewed calculation."""
    evidence, records, indexes = [], [], {}
    for event in events:
        source = event["evidence"]
        key = id(source)
        if key not in indexes:
            indexes[key] = len(evidence)
            evidence.append(source)
        record = {k: v for k, v in event.items() if k != "evidence"}
        records.append(dict(record, evidence_index=indexes[key]))
    return dict(evidence=evidence, decisions=records)


def unpack_reviews(history):
    events = []
    for record in history["decisions"]:
        index = record["evidence_index"]
        if type(index) is not int or not 0 <= index < len(history["evidence"]):
            raise ValueError("Invalid review evidence index.")
        event = {k: v for k, v in record.items() if k != "evidence_index"}
        events.append(dict(event, evidence=history["evidence"][index]))
    return events
