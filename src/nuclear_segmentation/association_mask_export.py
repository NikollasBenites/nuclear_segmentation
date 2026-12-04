"""Exact-ID label TIFFs grouped by the decisions of a selected association pair."""

from collections import Counter
from dataclasses import asdict
import json
from shutil import rmtree

import numpy as np

from .association_review import STATES
from .export_profiles import _write_exact_tiff
from .nuclear_quantification import object_rows


def current_pair(state, nuclear):
    if nuclear:
        registry = state.nuclear_pairs
        pair = registry.active
        if registry.current(pair) and not registry.job:
            return pair
    else:
        context = state.matching_pair
        pair = state.multi.cytoplasmic.get(context.selected_pair_ids)
        if state.multi.cyt_current(pair) and context.current_result is pair.result:
            return pair
    return None


def classifications(nuclear, reviewed, side):
    if nuclear:
        if not reviewed:
            return ("Matched", "Ambiguous", "Conflict", "Unmatched")
        if side == "reference":
            return ("Matched", "Unmatched", "Rejected", "Unresolved", "Not reviewed", "Requires review")
        return ("Matched", "No reviewed link")
    classes = (*STATES, "Requires Review") if reviewed else ("MATCH", "AMBIGUOUS", "NO_MATCH")
    return (*classes, "No participation") if side == "target" else classes


def nuclear_groups(pair, reviewed):
    rows = object_rows(pair)
    groups = {}
    for side, population in rows.items():
        groups[side] = {name: set() for name in classifications(True, reviewed, side)}
        for row in population:
            name = row["classification"]
            if reviewed and side == "reference":
                name = row["review_status"]
            elif reviewed:
                name = "Matched" if row["reviewed_match"] else "No reviewed link"
            groups[side][name].add(row["label_id"])
    return groups


def cytoplasmic_groups(result, review, reviewed, sessions=None):
    classes = (*STATES, "Requires Review") if reviewed else ("MATCH", "AMBIGUOUS", "NO_MATCH")
    references = {name: set() for name in classes}
    participants = {name: set() for name in classes}
    reference_states_for_intersections = {}
    for row in result.nuclei:
        label = row.nuclear_id
        key = (*sessions, label) if sessions else (review.key(label) if reviewed else None)
        status = review.component_status(result, label, key) if reviewed else row.auto_class
        references[status].add(label)
        if status in ("MATCH", "Matched"):
            target = (review.records[key]["cytoplasmic_id"]
                      if reviewed else row.accepted_cytoplasmic_id)
            participants[status].add(target)
        else:
            reference_states_for_intersections[label] = status
    for label, target in result.statistics.intersections:
        if label in reference_states_for_intersections:
            participants[reference_states_for_intersections[label]].add(target)
    participants["No participation"] = set(result.statistics.cytoplasmic_voxels).difference(
        *participants.values()
    )
    return {"reference": references, "target": participants}


def capture(state, nuclear, reviewed, sides, *, pair=None):
    if pair is None:
        pair = current_pair(state, nuclear)
    registry = state.nuclear_pairs.records if nuclear else state.multi.cytoplasmic
    if (pair is None or registry.get(pair.sessions) is not pair or any(k not in state.sessions for k in pair.sessions)
            or not (state.nuclear_pairs.current(pair) if nuclear else state.multi.cyt_current(pair))):
        raise ValueError("Run current matching for the selected pair before exporting class masks.")
    if nuclear:
        grid, checks = state.nuclear_pairs.inspect(pair.sessions)
        inputs = [c.input for c in checks]
        groups = nuclear_groups(pair, reviewed)
    else:
        grid = state.matching_pair.grid()
        inputs = [state.multi.source(k, grid) for k in pair.sessions]
        groups = cytoplasmic_groups(pair.result, state.matching_pair.review, reviewed, pair.sessions)
    record = dict(association_id=pair.association_id, modality="nuclear_nuclear" if nuclear else "nuclear_cytoplasmic",
                  decisions="reviewed" if reviewed else "automatic", settings=asdict(pair.settings),
                  acquisition=asdict(grid), spacing_zyx_um=grid.spacing_zyx_um,
                  translation_zyx_um=grid.translation_zyx_um, sessions={})
    record["result_evidence"] = (dict(algorithm=pair.result["algorithm"], geometry_sha256=pair.result["geometry_sha256"],
                                      dependencies=pair.evidence) if nuclear else state.matching_pair.review.identity(pair.result))
    record["review_revision"] = len(pair.reviews) if nuclear else sum(
        (e["nuclear_session"], e["cytoplasmic_session"]) == pair.sessions for e in state.matching_pair.review.events)
    outputs = []
    for side, source in zip(("reference", "target"), inputs, strict=True):
        owner = state.sessions[source.owner.session_id]
        record["sessions"][side] = dict(id=owner.session_id, name=owner.display_name, role=owner.scientific_role,
                                        channel_index=source.source_channel_index, input_revision=source.owner.input_revision,
                                        geometry_revision=source.owner.geometry_revision,
                                        measurement_revision=source.measurement_revision)
        if side in sides:
            outputs.append((side, source.labels, groups[side]))
    if not nuclear:
        record["target_membership"] = (
            "Matched uses the accepted target. Other reference states include every intersecting target. "
            "A target may participate in multiple classes. No participation contains all remaining targets."
        )
    return record, outputs


def write_masks(destination, snapshot, *, classes=None, skip_empty=False):
    record, outputs = snapshot
    files = []
    skipped = []
    destination.mkdir()
    try:
        for side, labels, groups in outputs:
            frequency = Counter(label for ids in groups.values() for label in ids)
            for name, ids in groups.items():
                if classes is not None and (side, name) not in classes:
                    continue
                if skip_empty and not ids:
                    skipped.append(dict(side=side, classification=name, reason="Empty classification"))
                    continue
                slug = name.lower().replace(" ", "_")
                filename = f"{side}_{record['decisions']}_{slug}.tif"
                ordered = sorted(map(int, ids))
                dtype = np.uint16 if not ordered or ordered[-1] <= 65535 else labels.dtype
                pixels = np.zeros(labels.shape, dtype=dtype)
                selected = np.asarray(ordered, dtype=labels.dtype)
                if ordered:
                    for index, plane in enumerate(labels):
                        np.copyto(pixels[index], plane, where=np.isin(plane, selected), casting="unsafe")
                info = _write_exact_tiff(destination / filename, pixels, "ZYX", record)
                del pixels
                files.append(dict(info, side=side, classification=name, count=len(ordered), label_ids=ordered,
                                  shared_with_other_classes=[i for i in ordered if frequency[i] > 1]))
        with (destination / "association_class_masks.json").open("x", encoding="utf-8") as stream:
            json.dump(dict(record, files=files, skipped=skipped), stream, indent=2, allow_nan=False)
    except Exception:
        rmtree(destination)
        raise
    return destination
