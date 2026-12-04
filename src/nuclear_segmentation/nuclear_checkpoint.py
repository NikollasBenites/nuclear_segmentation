"""Versioned nuclear association extension to native project checkpoints."""
from dataclasses import asdict
from uuid import UUID

from .nuclear_fluorescence_ratio import RatioConfiguration
from .association_management import name_value
from .nuclear_matching import ALGORITHM, NuclearSettings, match
from .manual_review import mask_signature
from .nuclear_pairs import REVIEW_ACTIONS, pack_reviews, unpack_reviews
from .nuclear_quantification import quantify


def snapshot(registry):
    records = []
    for pair in registry.records.values():
        valid = registry.current(pair)
        records.append(dict(association_type="nuclear_nuclear", id=pair.association_id,
                            custom_name=pair.custom_name, sessions=pair.sessions, settings=asdict(pair.settings), automatic=pair.result,
                            evidence=pair.evidence, reviews=pack_reviews(pair.reviews), error=pair.error, display=dict(pair.display),
                            ratio_configuration=asdict(pair.ratio_configuration) if pair.ratio_configuration else None,
                            current=valid, quantification=quantify(registry.state, pair) if valid else pair.last_summary))
    return dict(version=1, selected=registry.selected, modality=registry.modality, records=records)


def restore(registry, saved):
    if saved is None:
        return
    if saved.get("version") != 1:
        raise ValueError("Unsupported nuclear association checkpoint version.")
    seen = set()
    for record in saved["records"]:
        owners = tuple(record["sessions"])
        registry.select(*owners)
        pair = registry.active
        identity = record["id"]
        if (not pair or pair.association_id in seen or record["association_type"] != "nuclear_nuclear"
                or UUID(identity).hex != identity or identity in seen):
            raise ValueError("Invalid or duplicate nuclear association identity.")
        seen.add(identity)
        pair.association_id = identity
        pair.custom_name = name_value(record.get("custom_name", ""))
        pair.settings = NuclearSettings(**record["settings"])
        pair.result, pair.evidence = record["automatic"], record["evidence"]
        pair.reviews = unpack_reviews(record["reviews"])
        pair.error = record["error"]
        pair.display = dict(record["display"])
        if record.get("ratio_configuration") is not None:
            pair.ratio_configuration = RatioConfiguration(**record["ratio_configuration"])
        pair.last_summary = record["quantification"]
        if pair.result is None:
            if pair.reviews or pair.evidence is not None:
                raise ValueError("Missing nuclear association evidence.")
            continue
        registry.bind_buffers(pair)
        if pair.result.get("algorithm") != ALGORITHM:
            raise ValueError("Unsupported nuclear matching algorithm.")
        for evidence in [pair.evidence, *(event["evidence"] for event in pair.reviews)]:
            if tuple(s["session_id"] for s in evidence["sources"]) != owners or evidence["algorithm"] != ALGORITHM:
                raise ValueError("Nuclear association evidence belongs to another pair or algorithm.")
        for event in pair.reviews:
            ref, target = event["evidence"]["sources"]
            if (event["action"] not in REVIEW_ACTIONS or event["reference_id"] not in ref["retained_ids"]
                    or (event["action"] in ("Confirm", "Choose candidate") and event["target_id"] not in target["retained_ids"])
                    or (event["action"] not in ("Confirm", "Choose candidate") and event["target_id"] is not None)):
                raise ValueError("Invalid saved nuclear review.")
        grid, checks = registry.inspect(owners, verify=True)
        executed = NuclearSettings(**pair.evidence["settings"])
        inputs = tuple(c.input for c in checks)
        if not all(inputs) and registry.evidence(pair) == pair.evidence:
            raise ValueError("Nuclear association geometry failed retained mask validation.")
        if all(inputs) and registry.dependencies(grid, inputs, executed) == pair.evidence:
            expected = match(*(i.labels for i in inputs), grid.spacing_zyx_um, executed, origin=grid.translation_zyx_um)
            expected["geometry_sha256"] = tuple(mask_signature(i.labels) for i in inputs)
            if expected != pair.result:
                raise ValueError("Nuclear association evidence disagrees with saved geometry.")
            available = {(e["reference_id"], e["target_id"]) for e in expected["candidates"]}
            for event in pair.reviews:
                if event["evidence"] == pair.evidence:
                    label, target = event["reference_id"], event["target_id"]
                    if (event["automatic"] != expected["automatic"][label]
                            or event["geometry_sha256"] != expected["geometry_sha256"]
                            or (target is not None and (label, target) not in available)
                            or (event["action"] == "Confirm" and target != event["automatic"]["target_id"])):
                        raise ValueError("Reviewed decision disagrees with the saved automatic evidence.")
            if registry.current(pair) and record["current"]:
                current = quantify(registry.state, pair)
                saved_summary = dict(pair.last_summary)
                if current["reference_density"] is None:
                    # The existing native validator can mark a counting ROI outdated
                    # independently of the validity of both matching populations.
                    saved_summary["reference_density"] = None
                if current != saved_summary:
                    raise ValueError("Saved nuclear quantification disagrees with current scientific inputs.")
    selected = tuple(saved["selected"])
    if None not in selected and selected not in registry.records:
        raise ValueError("The selected nuclear association is missing from the checkpoint.")
    if type(saved["modality"]) is not bool:
        raise ValueError("Invalid nuclear association modality.")
    registry.select(*selected)
    registry.modality = saved["modality"]
    return registry.records, registry.selected, registry.modality

def install(registry, validated):
    """Transfer worker-validated sparse records and bind only live session buffers."""
    if validated is None:
        return
    registry.records, registry.selected, registry.modality = validated
    for pair in registry.records.values():
        if pair.result is not None:
            registry.bind_buffers(pair)
    registry.state.nuclear_association_changed.emit()
