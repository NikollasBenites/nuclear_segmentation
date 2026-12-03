"""Version-one integrated selections and sparse cytoplasmic component checkpoints."""

from dataclasses import asdict, replace
from uuid import UUID

from . import association_checkpoint as checkpoint
from .multi_association import CytoplasmicEvidence
from .matching_pair import MATCHING_ROLES


def snapshot(state):
    multi, current = state.multi, state.matching_pair
    if not (multi.records or multi.modality or any(k != current.selected_pair_ids for k in multi.cytoplasmic)):
        return None
    records = []
    for key, pair in multi.cytoplasmic.items():
        shared = key == current.selected_pair_ids and current._result is pair.result and pair.result is not None
        sparse = None
        if not shared:
            sparse = dict(
                version=2,
                sessions=key,
                pending=checkpoint.thresholds(pair.settings),
                automatic=checkpoint.scientific_record(pair.result) if pair.result else pair.historical,
                history=[],
                interrupted=pair.interrupted,
            )
        records.append(
            dict(
                id=pair.association_id,
                sessions=key,
                primary=shared,
                record=sparse,
                current=multi.cyt_current(pair),
                same_buffers=multi.same_buffers(pair),
            )
        )
    selections = []
    for selection in multi.records.values():
        links = {}
        for target in selection.targets:
            key = selection.reference, target
            registry = (
                state.nuclear_pairs.records
                if state.sessions[target].scientific_role == "nuclear"
                else multi.cytoplasmic
            )
            links[target] = registry[key].association_id
        selections.append(asdict(selection) | {"component_ids": links})
    return dict(
        version=1,
        selected=multi.active.association_id if multi.active else None,
        modality=multi.modality,
        selections=selections,
        cytoplasmic=records,
    )


def prepare(saved, sessions, path, digest):
    if saved:
        for entry in saved["cytoplasmic"]:
            entry["record"] = checkpoint.prepare(entry["record"], sessions, path, digest)


def validate(state, saved, primary):
    if saved is None:
        return
    if saved["version"] != 1 or type(saved["modality"]) is not bool:
        raise ValueError("Unsupported multi-marker checkpoint.")
    seen = set()

    def identity(value):
        if UUID(value).hex != value or value in seen:
            raise ValueError("Invalid or duplicate multi-marker identity.")
        seen.add(value)

    output = []
    for entry in saved["cytoplasmic"]:
        key = tuple(entry["sessions"])
        identity(entry["id"])
        if (
            len(key) != 2
            or key in state.multi.cytoplasmic
            or any(
                state.sessions[k].scientific_role != role for k, role in zip(key, MATCHING_ROLES, strict=True)
            )
        ):
            raise ValueError("Invalid component session identities.")
        pair = state.multi.cytoplasmic[key] = CytoplasmicEvidence(key, entry["id"])
        if entry["primary"]:
            if entry["record"] is not None or primary is None or tuple(primary[0]) != key:
                raise ValueError("Missing primary cytoplasmic evidence.")
            validated = primary
        else:
            record = entry["record"]
            if tuple(record["sessions"]) != key or record["history"]:
                raise ValueError("Invalid archived component ownership.")
            checkpoint.verify_geometry(record, state)
            validated = checkpoint.validate(state, record)
        _, pair.settings, historical, result, _, pair.interrupted = validated
        if historical and tuple(s["session"] for s in historical["dependencies"]["sources"]) != key:
            raise ValueError("Component evidence refers to other sessions.")
        if (
            type(entry["current"]) is not bool
            or type(entry["same_buffers"]) is not bool
            or (entry["current"] and not entry["same_buffers"])
        ):
            raise ValueError("Invalid cytoplasmic evidence validity.")
        pair.result = result if entry["same_buffers"] else None
        pair.historical = historical if pair.result is None else None
        output.append((pair, entry["primary"]))
    selected = None
    for item in saved["selections"]:
        identity(item["association_id"])
        if set(item["component_ids"]) != set(item["targets"]):
            raise ValueError("Missing integrated component dependencies.")
        for target in item["targets"]:
            key = item["reference"], target
            registry = (
                state.nuclear_pairs.records
                if state.sessions[target].scientific_role == "nuclear"
                else state.multi.cytoplasmic
            )
            if key not in registry or registry[key].association_id != item["component_ids"][target]:
                raise ValueError("Integrated dependency refers to an unknown association.")
        selection = state.multi.select(item["reference"], item["targets"])
        if selection.association_id in seen:
            raise ValueError("Duplicate integrated session selection.")
        selection.association_id = item["association_id"]
        selection.display = dict(item["display"])
        if selection.association_id == saved["selected"]:
            selected = state.multi.selected
    if saved["selected"] is not None and selected is None:
        raise ValueError("Missing selected integrated association.")
    return state.multi.records, selected, saved["modality"], output


def install(state, validated):
    multi = state.multi
    primary = state.matching_pair
    if validated:
        multi.records, multi.selected, multi.modality, components = validated
        for pair, shared in components:
            multi.cytoplasmic[pair.sessions] = pair
            if pair.result is None:
                continue
            # SessionRevision.project_id is process-local. Rebind only that identity;
            # keep the worker-validated geometry, IDs and measurement revisions.
            if shared and primary._result is not None:
                pair.result = primary._result
                pair.buffers = multi.buffer_refs(pair.sessions)
                continue
            grid, *owners = pair.result.statistics.population_identity
            identity = (
                grid,
                *(
                    (replace(owner, project_id=state.session_revision().project_id), channel, ids)
                    for owner, channel, ids in owners
                ),
            )
            pair.result = replace(
                pair.result, statistics=replace(pair.result.statistics, population_identity=identity)
            )
            pair.buffers = multi.buffer_refs(pair.sessions)
    if primary._result is not None and (not validated or primary.selected_pair_ids not in multi.cytoplasmic):
        key = primary.selected_pair_ids
        record = multi.cytoplasmic.setdefault(key, CytoplasmicEvidence(key))
        record.settings, record.result = primary.pending_settings, primary._result
        record.buffers = multi.buffer_refs(key)
    state.multi_association_changed.emit()
