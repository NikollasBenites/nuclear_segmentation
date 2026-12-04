"""Common-reference selections and revision-aware access to independent pair engines."""

from dataclasses import dataclass, field, replace
from uuid import uuid4
from weakref import ref

from .association_management import name_value
from .automatic_matching import MatchingSettings
from .geometry_edit import effective_masks
from .matching_pair import MATCHING_ROLES, InputCheck, MatchingPairSnapshot, check_population, matching_grid
from .normalization import mask_digest


@dataclass
class IntegratedSelection:
    reference: str
    targets: tuple
    association_id: str = field(default_factory=lambda: uuid4().hex)
    display: dict = field(default_factory=dict)
    custom_name: str = ""


@dataclass
class CytoplasmicEvidence:
    sessions: tuple
    association_id: str = field(default_factory=lambda: uuid4().hex)
    settings: MatchingSettings | None = field(default_factory=MatchingSettings)
    result: object = None
    historical: dict | None = None
    buffers: tuple = ()
    interrupted: bool = False
    custom_name: str = ""


class MultiAssociations:
    def __init__(self, state):
        self.state = state
        self.records = {}
        self.cytoplasmic = {}
        self.selected = None
        self.modality = False

    @property
    def active(self):
        return self.records.get(self.selected)

    def select(self, reference, targets, *, custom_name=""):
        targets = tuple(targets)
        sessions = self.state.sessions
        if reference not in sessions or sessions[reference].scientific_role != "nuclear":
            raise ValueError("Choose a nuclear reference from this project.")
        if not targets or reference in targets or len(set(targets)) != len(targets):
            raise ValueError("Choose at least one distinct target, excluding the reference.")
        if any(t not in sessions or sessions[t].scientific_role not in MATCHING_ROLES for t in targets):
            raise ValueError("Unknown target session or scientific role.")
        key = (reference, tuple(sorted(targets)))
        if key in self.records:
            self.selected = key
            self.state.multi_association_changed.emit()
            return self.active
        custom_name = name_value(custom_name)
        for target in targets:
            owners = reference, target
            if sessions[target].scientific_role == "nuclear":
                from .nuclear_pairs import NuclearPair

                if owners not in self.state.nuclear_pairs.records:
                    self.state.nuclear_pairs.records[owners] = NuclearPair(owners)
            else:
                if owners not in self.cytoplasmic:
                    context = self.state.matching_pair
                    settings = (
                        context.pending_settings if owners == context.selected_pair_ids else MatchingSettings()
                    )
                    self.cytoplasmic[owners] = CytoplasmicEvidence(owners, settings=settings)
        self.records[key] = IntegratedSelection(reference, targets, custom_name=custom_name)
        self.selected = key
        self.state.multi_association_changed.emit()
        return self.active

    def source(self, session_id, grid=None):
        session = self.state.sessions[session_id]
        check = check_population(
            self.state, session_id, session.scientific_role, grid or matching_grid(self.state), None
        )
        if check.input and self.state.crop_provenance:
            actual = session.segmentation_result["input_provenance"].get("crop_mask_sha256")
            if actual != mask_digest(self.state.roi_mask_yx):
                return None
        return check.input

    def remember(self, job, result):
        key = tuple(i.owner.session_id for i in (job.snapshot.nuclear, job.snapshot.cytoplasmic))
        record = self.cytoplasmic.get(key)
        if record is None:
            record = self.cytoplasmic[key] = CytoplasmicEvidence(key)
        record.result, record.historical = result, None
        record.settings = job.settings
        record.interrupted = False
        record.buffers = self.buffer_refs(key)

    def buffer_refs(self, key):
        return tuple(
            ref(a)
            for k in key
            for a in (
                effective_masks(self.state.sessions[k].segmentation_result),
                self.state.sessions[k].filtering_result["filtered_masks"],
            )
        )

    def same_buffers(self, record):
        if not record.buffers or any(
            self.state.sessions[k].filtering_result is None
            or self.state.sessions[k].segmentation_result is None
            for k in record.sessions
        ):
            return False
        return all(
            old() is now() for old, now in zip(record.buffers, self.buffer_refs(record.sessions), strict=True)
        )

    def cyt_current(self, record, sources=None):
        context = self.state.matching_pair
        if record and context.selected_pair_ids == record.sessions and context.job is not None:
            return False
        if record is None or self.cytoplasmic.get(record.sessions) is not record or record.result is None or record.interrupted:
            return False
        result = record.result
        grid = matching_grid(self.state)
        sources = sources or tuple(self.source(k, grid) for k in record.sessions)
        if not grid or not all(sources) or result.settings != record.settings:
            return False
        snap = MatchingPairSnapshot(grid, *sources)
        observed, *population = result.statistics.population_identity
        # Native Save can add a verified digest to the same acquisition.
        if observed.source_sha256 is None and grid.source_path == observed.source_path:
            observed = replace(observed, source_sha256=grid.source_sha256)
        return (
            observed == grid
            and tuple(population) == snap.population_identity[1:]
            and result.measurement_revisions == snap.measurement_revisions
            and self.same_buffers(record)
        )

    def input_checks(self, reference, target):
        owners = reference, target
        if self.state.sessions[target].scientific_role == "nuclear":
            _, checks = self.state.nuclear_pairs.inspect(owners)
        else:
            grid = matching_grid(self.state)
            checks = [
                check_population(self.state, owner, role, grid, None)
                for owner, role in zip(owners, MATCHING_ROLES, strict=True)
            ]
            if all(c.input is not None for c in checks):
                for i, owner in enumerate(owners):
                    if not self.source(owner, grid):
                        checks[i] = InputCheck("Crop inclusion geometry differs from the measured session.",
                                               recovery="segmentation_inputs")
                pair = self.cytoplasmic.get(owners)
                if all(c.input for c in checks) and pair is not None and pair.settings is None:
                    checks[1] = InputCheck("Enter valid thresholds in component matching.", recovery="component_settings")
        return tuple(zip(owners, checks, strict=True))

    def readiness(self, reference, target):
        return next((c.message for _, c in self.input_checks(reference, target) if c.input is None), "")

    def component(self, reference, target, sources=None):
        key = (reference, target)
        if self.state.sessions[target].scientific_role == "nuclear":
            registry = self.state.nuclear_pairs
            pair = registry.records.get(key)
            current = registry.current(pair)
        else:
            pair = self.cytoplasmic.get(key)
            current = self.cyt_current(pair, sources)
        return pair, (
            "Current"
            if current
            else "Outdated"
            if pair and (pair.result is not None or getattr(pair, "historical", None) is not None)
            else "Unavailable"
        )

    def open_component(self, reference, target):
        """Select authoritative pair controls. Restore only compatible sparse cytoplasmic results."""
        if self.state.sessions[target].scientific_role == "nuclear":
            self.state.nuclear_pairs.select(reference, target)
            return 1
        context = self.state.matching_pair
        key = reference, target
        record = self.cytoplasmic.get(key)
        if context.selected_pair_ids != key:
            for role, owner in zip(MATCHING_ROLES, key, strict=True):
                context.select(role, owner)
        if record is None:
            record = self.cytoplasmic[key] = CytoplasmicEvidence(key)
            self.state.multi_association_changed.emit()
        context.set_settings(record.settings)
        if self.cyt_current(record):
            snap = context.capture()
            result = record.result
            if result.statistics.population_identity != snap.population_identity:
                result = replace(
                    result,
                    statistics=replace(result.statistics, population_identity=snap.population_identity),
                )
            record.result = context._result = result
            context.executed_settings = result.settings
            context.historical_result = context.error = None
            context.attempted = True
            context.last_attempt_pair = key
            self.state.matching_result_changed.emit()
        elif context._result is not None:
            from .association_checkpoint import scientific_record
            context.historical_result = scientific_record(context._result)
            context._result = None
            self.state.matching_result_changed.emit()
        return 0
