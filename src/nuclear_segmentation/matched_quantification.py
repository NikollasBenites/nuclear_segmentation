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
from .nuclear_quantification import eligible_counting_record


def current_inputs(state):
    pair = state.matching_pair
    if state.active_session_id != pair.session_id("nuclear"):
        raise ValueError("Select the nuclear session used for Matching.")
    result = pair.current_result if pair.attempted else None
    if result is None:
        raise ValueError("Run current automatic matching for the measured pair.")
    return _counting_inputs(state.active_session, result)


def _counting_inputs(owner, result):
    q = eligible_counting_record(owner, result.statistics.nuclear_voxels)
    if q is None or len(result.nuclei) != q["retained_nuclei_in_roi"]:
        raise ValueError(
            "Review the nuclear ROI and obtain current quantification with positive volume for these retained nuclei."
        )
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
                              if row.accepted_cytoplasmic_id is not None)
    automatic, reviewed = automatic_links.total(), reviewed_links.total()
    explicit = sum(counts[s] for s in STATES if s != "Not Reviewed")

    def density(count):
        return count / volume if volume is not None else None

    return dict(
        eligible_nuclei=n,
        effective_sampling_mm3=volume,
        automatic_counts=dict(result.class_counts),
        automatic_no_match_reasons=dict(result.no_match_reason_counts),
        manual_counts={s: counts[s] for s in (*STATES, "Requires Review")},
        automatic_matched_fraction=automatic / n if n else None,
        reviewed_matched_fraction=reviewed / n if n else None,
        automatic_matched_nuclei=automatic,
        reviewed_matched_nuclei=reviewed,
        automatic_matched_nuclei_per_mm3=density(automatic),
        reviewed_matched_nuclei_per_mm3=density(reviewed),
        automatic_matched_cytoplasmic_objects=len(automatic_links),
        reviewed_matched_cytoplasmic_objects=len(reviewed_links),
        automatic_matched_cytoplasmic_objects_per_mm3=density(len(automatic_links)),
        reviewed_matched_cytoplasmic_objects_per_mm3=density(len(reviewed_links)),
        explicit_reviewed_nuclei=explicit,
        retained_cytoplasmic_objects=len(result.associations),
        automatic_multiple_objects=result.multiple_objects,
        reviewed_multiple_objects=sum(count > 1 for count in reviewed_links.values()),
    )


def review_status(reviewed, eligible):
    if eligible == 0:
        return "No eligible reference nuclei"
    if reviewed == 0:
        return "Absent"
    return "Complete" if reviewed == eligible else "Partial"


def summary(state):
    result, q = current_inputs(state)
    return metrics(
        result, reviewed_outcomes(result, state.matching_pair.review), q["roi_effective_volume_mm3"]
    )


def export_snapshot(state, record=None, *, allow_unavailable_counting=False, canonical_measurement_sessions=()):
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
            if not allow_unavailable_counting:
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
    populations = (
        ("nuclear", result.statistics.nuclear_voxels),
        ("cytoplasmic", result.statistics.cytoplasmic_voxels),
    )
    for role, ids in populations:
        if sources[role] in canonical_measurement_sessions:
            continue
        session = state.sessions[sources[role]]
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



AUTOMATIC_COLUMNS = [f.name for f in fields(NuclearOverlap)] + [
    "accepted_cytoplasmic_id", "minimum_total_overlap_fraction"
]
REVIEW_COLUMNS = (
    "nuclear_id", "automatic_class", "automatic_reason", "automatic_target", "automatic_multiple",
    "review_status", "final_target", "reviewed_multiple", "final_intersection_voxels",
    "final_fraction_of_nucleus", "comment", "decision_timestamp", "decision_origin",
)


def write_package(destination, snapshot, *, compact=False):
    result, records, tables, provenance, totals = snapshot

    def table(name, columns, rows):
        with (destination / name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)

    automatic = (dict(asdict(row), accepted_cytoplasmic_id=row.accepted_cytoplasmic_id,
                      minimum_total_overlap_fraction=result.settings.minimum_total_overlap_fraction)
                 for row in result.nuclei)
    if compact:
        decisions = {r["nuclear_id"]: r for r in records}
        columns = [*AUTOMATIC_COLUMNS, *(c for c in REVIEW_COLUMNS if c != "nuclear_id")]
        table("assignments.csv", columns, (r | decisions[r["nuclear_id"]] for r in automatic))
    else:
        table("automatic_associations.csv", AUTOMATIC_COLUMNS, automatic)
        table("final_associations.csv", REVIEW_COLUMNS, records)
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
    if not compact:
        with (destination / "matched_quantification.json").open("x", encoding="utf-8") as stream:
            json.dump(dict(summary=totals, provenance=provenance), stream, indent=2, allow_nan=False)
