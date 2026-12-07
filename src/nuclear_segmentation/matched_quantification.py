"""Nuclear association measures on the established eligible nuclear population."""

from collections import Counter
from copy import deepcopy
import csv
from dataclasses import asdict, fields
from datetime import datetime, timezone
import json
from math import isfinite

from .association_review import STATES, reviewed_outcomes
from .automatic_matching import NuclearOverlap


def current_inputs(state):
    pair = state.matching_pair
    if state.active_session_id != pair.session_id("nuclear"):
        raise ValueError("Select the nuclear session used for Matching.")
    result = pair.current_result if pair.attempted else None
    if result is None:
        raise ValueError("Run current automatic matching for the measured pair.")
    return _counting_inputs(state.active_session, result)


def _counting_inputs(owner, result):
    q = owner.quantification_result
    if (
        not owner.quantification_is_current
        or not owner.scientific_roi_reviewed
        or not q
        or q.get("density_status") != "valid"
        or q.get("scientific_roi_provenance") != owner.scientific_roi_provenance
        or q.get("session_id") != owner.session_id
        or q.get("geometry_revision") != owner.geometry_revision
        or set(q.get("retained_mask_ids", ())) != result.statistics.nuclear_voxels.keys()
        or q.get("retained_nuclei_in_roi") != len(result.nuclei)
        or q.get("filter_settings") != owner.filtering_result["settings"]
        or q.get("source_identity") != owner.filtering_result["measurement_provenance"]
    ):
        raise ValueError(
            "Review the nuclear ROI and obtain current quantification for these retained nuclei."
        )
    volume = q.get("roi_effective_volume_mm3")
    if volume is None or not isfinite(volume) or volume <= 0:
        raise ValueError("A positive calibrated effective sampling volume is required.")
    return result, q


def metrics(result, outcomes, volume):
    if volume is not None and (not isfinite(volume) or volume <= 0):
        raise ValueError("Invalid effective sampling volume.")
    n = len(result.nuclei)
    counts, reviewed_links = Counter(), Counter()
    for _, status, target in outcomes:
        counts[status] += 1
        if status == "Matched" and target is not None:
            reviewed_links[target] += 1
    automatic_links = Counter(row.accepted_cytoplasmic_id for row in result.nuclei
                              if row.auto_class == "MATCH" and row.accepted_cytoplasmic_id is not None)
    automatic, reviewed = sum(automatic_links.values()), sum(reviewed_links.values())
    reviewed_count = sum(counts[status] for status in ("Matched", "Unmatched", "Uncertain"))
    return dict(
        eligible_nuclei=n,
        effective_sampling_mm3=volume,
        automatic_counts=dict(result.class_counts),
        automatic_no_match_reasons=dict(result.no_match_reason_counts),
        manual_counts={s: counts[s] for s in (*STATES, "Requires Review")},
        automatic_matched_nuclei=automatic,
        reviewed_matched_nuclei=reviewed,
        automatic_matched_cytoplasmic_masks=len(automatic_links),
        reviewed_matched_cytoplasmic_masks=len(reviewed_links),
        automatic_matched_fraction=automatic / n if n else None,
        reviewed_matched_fraction=reviewed / n if n else None,
        automatic_matched_nuclei_per_mm3=automatic / volume if volume else None,
        reviewed_matched_nuclei_per_mm3=reviewed / volume if volume else None,
        automatic_matched_cytoplasmic_masks_per_mm3=len(automatic_links) / volume if volume else None,
        reviewed_matched_cytoplasmic_masks_per_mm3=len(reviewed_links) / volume if volume else None,
        current_explicit_reviews=reviewed_count,
        retained_cytoplasmic_objects=len(result.associations),
        automatic_multiple_objects=result.multiple_objects,
        reviewed_multiple_objects=sum(count > 1 for count in reviewed_links.values()),
    )


def summary(state):
    result, q = current_inputs(state)
    return metrics(
        result, reviewed_outcomes(result, state.matching_pair.review), q["roi_effective_volume_mm3"]
    )


def export_snapshot(state, record=None, *, require_counting=True, canonical_measurements=()):
    if record is None:
        result, q = current_inputs(state)
        owners = state.matching_pair.selected_pair_ids
    else:
        if not state.multi.cyt_current(record):
            raise ValueError("Run current automatic matching for the selected association.")
        owners = record.sessions
        result = record.result
        try:
            _, q = _counting_inputs(state.sessions[owners[0]], result)
        except ValueError:
            if require_counting:
                raise
            q = {}
    sources = dict(zip(("nuclear", "cytoplasmic"), owners, strict=True))
    pair = state.matching_pair
    review = pair.review
    outcomes = list(reviewed_outcomes(result, review, owners))
    counts = Counter(target for _, status, target in outcomes if status == "Matched")
    records = []
    for row, status, target in outcomes:
        event = review.records.get((*owners, row.nuclear_id))
        auto = row.accepted_cytoplasmic_id
        overlap = result.statistics.intersections.get((row.nuclear_id, target), 0)
        records.append(
            dict(
                nuclear_id=row.nuclear_id,
                automatic_class=row.auto_class,
                automatic_reason=row.classification_reason,
                automatic_target=auto,
                automatic_multiple=bool(auto is not None and result.associations[auto].multiple),
                review_status=status,
                review_decision=event["status"] if event else None,
                reviewed_requested_target=event["cytoplasmic_id"] if event else None,
                final_target=target,
                reviewed_multiple=bool(target and counts[target] > 1),
                final_intersection_voxels=overlap if target is not None else None,
                final_fraction_of_nucleus=overlap / result.statistics.nuclear_voxels[row.nuclear_id]
                if target is not None
                else None,
                comment=event["comment"] if event else None,
                decision_timestamp=event["timestamp"] if event else None,
                decision_origin="manual" if event else None,
            )
        )
    tables = {}
    for role, ids in (
        ("nuclear", result.statistics.nuclear_voxels),
        ("cytoplasmic", result.statistics.cytoplasmic_voxels),
    ):
        session = state.sessions[sources[role]]
        if sources[role] in canonical_measurements:
            continue
        props = session.filtering_result["properties"]
        if not props.index.is_unique or not set(ids).issubset(props.index):
            raise ValueError(f"Retained {role} IDs are missing from the measurement table.")
        tables[role] = props.loc[[int(label) in ids for label in props.index]].copy()
    key = owners
    # Undo events refer to indices in the complete project history. Retain those
    # indices when exporting just this pair so that each undo stays traceable.
    history = [
        dict(event, event_index=index)
        for index, event in enumerate(review.events)
        if (event["nuclear_session"], event["cytoplasmic_session"]) == key
    ]
    provenance = dict(
        captured_utc=datetime.now(timezone.utc).isoformat(),
        validity="Current at export capture",
        dependencies=review.identity(result),
        acquisition_path=str(state.original_dataset.source_path),
        settings=asdict(result.settings),
        executed_measurement_revisions=result.measurement_revisions,
        current_measurement_revisions=tuple(state.sessions[k].measurement_revision for k in owners),
        source_sessions=sources,
        voxel_volume_um3=result.statistics.voxel_volume_um3,
        source_filter_settings={
            role: deepcopy(state.sessions[sources[role]].filtering_result["settings"])
            for role in ("nuclear", "cytoplasmic")
        },
        eligible_counting_model="Retained nuclear IDs published by nuclear Quantification.",
        counting_rule=q.get("counting_rule"),
        roi_sha256=q.get("scientific_roi_sha256"),
        effective_sampling_planes=list(map(bool, q.get("effective_sampling_planes", ()))),
        final_policy="Only current explicit Matched decisions supply final target IDs.",
        review_history=history,
        interpretation="Missing association does not establish absence of marker expression.",
    )
    return result, records, tables, provenance, metrics(result, outcomes, q.get("roi_effective_volume_mm3"))


def write_package(destination, snapshot, *, compact=False):
    result, records, tables, provenance, totals = snapshot

    def table(name, columns, rows):
        with (destination / name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)

    automatic_columns = [f.name for f in fields(NuclearOverlap)] + [
        "accepted_cytoplasmic_id", "minimum_total_overlap_fraction",
    ]
    def automatic(row):
        return dict(asdict(row), accepted_cytoplasmic_id=row.accepted_cytoplasmic_id,
                    minimum_total_overlap_fraction=result.settings.minimum_total_overlap_fraction)

    final_columns = (
        "nuclear_id", "automatic_class", "automatic_reason", "automatic_target", "automatic_multiple",
        "review_status", "final_target", "reviewed_multiple", "final_intersection_voxels",
        "final_fraction_of_nucleus", "comment", "decision_timestamp", "decision_origin",
    )
    if compact:
        reviewed = {row["nuclear_id"]: row for row in records}
        table("assignments.csv", list(dict.fromkeys([*automatic_columns, *final_columns,
                                                    "review_decision", "reviewed_requested_target"])),
              (automatic(row) | reviewed[row.nuclear_id] for row in result.nuclei))
    else:
        table("automatic_associations.csv", automatic_columns, map(automatic, result.nuclei))
        table("final_associations.csv", final_columns, ({k: row[k] for k in final_columns} for row in records))
    table(
        "association_intersections.csv",
        ("nuclear_id", "cytoplasmic_id", "intersection_voxels"),
        (
            dict(nuclear_id=n, cytoplasmic_id=c, intersection_voxels=v)
            for (n, c), v in result.statistics.intersections.items()
        ),
    )
    for role, props in tables.items():
        props.to_csv(destination / f"{role}_association_measurements.csv", index_label=f"{role}_id")
    if compact:
        return
    with (destination / "matched_quantification.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(summary=totals, provenance=provenance), stream, indent=2, allow_nan=False)
