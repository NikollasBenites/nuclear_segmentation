"""Population-specific nuclear association outcomes and auditable scientific exports."""
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import json
from math import isfinite
from shutil import rmtree

import numpy as np

from .nuclear_pairs import SIDES, latest_reviews, pack_reviews

CANDIDATE_FIELDS = ("reference_id", "target_id", "intersection_voxels", "intersection_um3",
                    "reference_fraction", "target_fraction", "iou", "dice", "distance_um", "volume_ratio", "candidate_status", "reasons")


def review_status(event, pair):
    if not event:
        return "Not reviewed"
    if event["evidence"] != pair.evidence or event["geometry_sha256"] != pair.result["geometry_sha256"]:
        return "Requires review"
    return {"Confirm": "Matched", "Choose candidate": "Matched", "Reject": "Rejected",
            "Mark unmatched": "Unmatched", "Unresolved": "Unresolved"}[event["action"]]


def object_rows(pair):
    result = pair.result
    reviews = latest_reviews(pair)
    target_states = defaultdict(set)
    accepted = set()
    for edge in result["candidates"]:
        if not edge["reasons"]:
            target_states[edge["target_id"]].add(result["automatic"][edge["reference_id"]]["classification"])
    rows = {side: [] for side in SIDES}
    for label, auto in result["automatic"].items():
        event = reviews.get(label)
        status = review_status(event, pair)
        final = event["target_id"] if status == "Matched" else None
        if final is not None:
            accepted.add(final)
        rows["reference"].append(dict(label_id=label, **result["reference"][label], **auto,
                                      review_status=status, reviewed_target_id=final,
                                      comment=event["comment"] if event else ""))
    for label, obj in result["target"].items():
        statuses = target_states[label]
        status = next((s for s in ("Matched", "Conflict", "Ambiguous") if s in statuses), "Unmatched")
        rows["target"].append(dict(label_id=label, **obj, classification=status, reviewed_match=label in accepted))
    return rows


def _distribution(values):
    if not values:
        return {"count": 0}
    lo, q1, median, q3, hi = np.percentile(values, [0, 25, 50, 75, 100])
    return dict(count=len(values), minimum=float(lo), q1=float(q1), median=float(median), q3=float(q3), maximum=float(hi))


def quantify(state, pair, rows=None):
    rows = rows or object_rows(pair)
    summary = {}
    for side in SIDES:
        population = rows[side]
        counts = Counter(r["classification"] for r in population)
        reviewed = sum((r["review_status"] == "Matched" if side == "reference" else r["reviewed_match"])
                       for r in population)
        size = len(population)
        summary[side] = dict(denominator=f"All retained {side} nuclei", total=size,
                             automatic_counts={k: counts[k] for k in ("Matched", "Ambiguous", "Conflict", "Unmatched")},
                             automatic_fraction=counts["Matched"]/size if size else None,
                             reviewed_matched=reviewed, reviewed_fraction=reviewed/size if size else None,
                             volume_um3=_distribution([r["volume_um3"] for r in population]))
        owner = state.sessions[pair.sessions[SIDES.index(side)]]
        properties = owner.filtering_result.get("properties")
        intensities = {}
        if properties is not None:
            measured = properties.reindex(list(pair.result[side]))
            for column in measured.columns:
                if str(column).startswith(("mean_intensity_", "background_corrected_mean_")):
                    values = measured[column].dropna()
                    intensities[str(column)] = _distribution(values[np.isfinite(values)].tolist())
        summary[side]["intensity_distributions"] = intensities
    summary["review_counts_reference"] = dict(Counter(r["review_status"] for r in rows["reference"]))
    summary["all_intersecting_candidates"] = {
        key: _distribution([edge[key] for edge in pair.result["candidates"]])
        for key in ("iou", "dice", "distance_um", "reference_fraction", "target_fraction", "intersection_um3")
    }
    q = eligible_counting_record(state.sessions[pair.sessions[0]], pair.result["reference"])
    summary["reference_density"] = None
    if q is not None:
        volume = q["roi_effective_volume_mm3"]
        ref = summary["reference"]
        summary["reference_density"] = dict(effective_volume_mm3=volume, counting_rule=q["counting_rule"],
                                             roi_sha256=q["scientific_roi_sha256"],
                                             effective_sampling_planes=list(map(bool, q["effective_sampling_planes"])),
                                             automatic_per_mm3=reference_density(ref["automatic_counts"]["Matched"], q),
                                             reviewed_per_mm3=reference_density(ref["reviewed_matched"], q))
    return summary


def reference_density(count, verified_record):
    return count / verified_record["roi_effective_volume_mm3"]


def eligible_counting_record(owner, reference_ids):
    q = owner.quantification_result or {}
    f = owner.filtering_result or {}
    volume = q.get("roi_effective_volume_mm3")
    if (owner.quantification_is_current and owner.scientific_roi_reviewed and q.get("density_status") == "valid"
            and q.get("scientific_roi_provenance") == owner.scientific_roi_provenance
            and q.get("session_id") == owner.session_id and q.get("geometry_revision") == owner.geometry_revision
            and set(q.get("retained_mask_ids", ())) == set(reference_ids)
            and q.get("retained_nuclei_in_roi") == len(reference_ids)
            and q.get("filter_settings") == f.get("settings") and q.get("source_identity") == f.get("measurement_provenance")
            and volume is not None and isfinite(volume) and volume > 0):
        return q
    return None


def export_snapshot(state, pair, *, canonical_measurement_sessions=()):
    if not state.nuclear_pairs.current(pair):
        raise ValueError("Run current nuclear matching before exporting.")
    from .nuclear_fluorescence_ratio import export_capture
    from .nuclear_matching_plots import OVERVIEW, PLOTS, default_options
    rows = object_rows(pair)
    kind = pair.display.get("qc_graph", OVERVIEW)
    if kind not in PLOTS:
        kind = pair.display.get("qc_matching_graph", OVERVIEW)
    provenance = dict(association_type="nuclear_nuclear", association_id=pair.association_id,
                      algorithm=pair.result["algorithm"], dependencies=pair.evidence,
                      source_sha256=state.original_dataset.source_sha256, retained_geometry_sha256=dict(zip(SIDES, pair.result["geometry_sha256"], strict=True)),
                      validity="Current at capture",
                      matching_parameters=asdict(pair.settings), sessions={},
                      graph=kind, graph_options={key: pair.display.get("qc_options", {}).get(kind, {}).get(key, value)
                                     for key, value in default_options(kind).items()})
    tables = {}
    for side, owner_id in zip(SIDES, pair.sessions, strict=True):
        session = state.sessions[owner_id]
        f = session.filtering_result
        provenance["sessions"][side] = dict(id=owner_id, name=session.display_name, scientific_role=session.scientific_role,
                                            channel_index=session.source_channel_index,
                                            channel_name=state.channels[session.source_channel_index].name,
                                            filter_settings=f["settings"], segmentation_input=f["input_segmentation_provenance"],
                                            measurement_input=f["measurement_provenance"])
        props = f.get("properties")
        if props is not None and owner_id not in canonical_measurement_sessions:
            tables[side] = props.loc[list(pair.result[side])].copy()
    ratio = export_capture(state, pair)
    return provenance, rows, list(pair.result["candidates"]), pack_reviews(pair.reviews), quantify(state, pair, rows), tables, ratio


def write_package(destination, snapshot, *, figures=None, metadata=None):
    provenance, rows, candidates, history, summary, tables, ratio = snapshot
    destination.mkdir()
    try:
        def save_json(name, value):
            with (destination / name).open("x", encoding="utf-8") as stream:
                json.dump(value, stream, indent=2, allow_nan=False, default=lambda x: x.tolist())

        identifiers = dict(association_type=provenance["association_type"], association_id=provenance["association_id"],
                           reference_session_id=provenance["sessions"]["reference"]["id"],
                           target_session_id=provenance["sessions"]["target"]["id"])

        def table(name, columns, values):
            with (destination / name).open("x", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=[*identifiers, *columns])
                writer.writeheader()
                writer.writerows(identifiers | row for row in values)

        if metadata is None:
            save_json("nuclear_nuclear_provenance.json", provenance)
            save_json("nuclear_nuclear_quantification.json", summary)
            save_json("nuclear_nuclear_review_history.json", history)
        else:
            metadata.update(provenance=provenance, quantification=summary, review_history=history)

        def save_figure(stem, figure, *, svg=True):
            if figures is None:
                figure.savefig(destination / (stem + ".png"), dpi=300 if svg else None)
                if svg:
                    figure.savefig(destination / (stem + ".svg"))
            else:
                figures(stem, figure)
        table("nuclear_nuclear_candidates.csv", CANDIDATE_FIELDS, candidates)
        for side in SIDES:
            fields = ["label_id", "voxels", "volume_um3", "centroid_zyx_um", "classification"]
            fields += (["target_id", "reasons", "candidate_count", "review_status", "reviewed_target_id", "comment"]
                       if side == "reference" else ["reviewed_match"])
            table(f"nuclear_nuclear_{side}_objects.csv", fields, rows[side])
            if side in tables:
                frame = tables[side].assign(**identifiers)
                frame.to_csv(destination / f"nuclear_nuclear_{side}_measurements.csv", index_label="label_id")
        from .nuclear_matching_plots import NuclearMatchingPlotData

        data = NuclearMatchingPlotData(rows, candidates, provenance["matching_parameters"])
        kind = provenance["graph"]
        fields, observations = data.graph_table(kind, **provenance["graph_options"])
        table("nuclear_nuclear_graph_observations.csv", fields, observations)
        if ratio:
            from .nuclear_fluorescence_ratio import FIELDS
            ratio_metadata, observations = ratio
            if metadata is None:
                save_json("nuclear_nuclear_fluorescence_ratio_summary.json", ratio_metadata)
            else:
                metadata["fluorescence_ratio_summary"] = ratio_metadata
            with (destination / "nuclear_nuclear_fluorescence_ratios.csv").open("x", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                for records in observations.values():
                    writer.writerows(records)
        draw_package_figures(snapshot, save_figure, data=data)
    except Exception:
        rmtree(destination)
        raise
    return destination


def draw_package_figures(snapshot, save_figure, *, data=None):
    from matplotlib.figure import Figure
    from .core import safe_filename
    from .nuclear_matching_plots import NuclearMatchingPlotData
    from .nuclear_ratio_plots import DISTRIBUTION, PLOTS as RATIO_PLOTS, draw

    provenance, rows, candidates, _, _, _, ratio = snapshot
    figure = Figure(figsize=(8, 3.5), layout="constrained")
    data = data or NuclearMatchingPlotData(rows, candidates, provenance["matching_parameters"])
    kind = provenance["graph"]
    title = "Nuclear–Nuclear · " + " → ".join(provenance["sessions"][side]["name"] for side in SIDES)
    data.draw(figure, kind, title=title, **provenance["graph_options"])
    names = [safe_filename(provenance["sessions"][side]["name"])[:40] for side in SIDES]
    stem = "_".join(("nuclear_nuclear", *names, "_".join(kind.lower().split())))
    save_figure(stem, figure)
    plot_candidates(figure, candidates)
    save_figure("nuclear_nuclear_candidate_qc", figure, svg=False)
    if ratio:
        metadata, observations = ratio
        for view, records in observations.items():
            for plot in RATIO_PLOTS:
                options = metadata["plot_preferences"].get(plot, {})
                draw(figure, plot, records, metadata["ratio_definition"], view, metadata["measurement_provenance"],
                     bins=options.get("bins", 25) if plot == DISTRIBUTION else 25,
                     identity=options.get("identity", False), unavailable=metadata["unavailable_reason"])
                stem = "nuclear_nuclear_" + view.lower() + "_" + "_".join(plot.lower().split())
                save_figure(stem, figure)


def plot_candidates(figure, candidates, *, vertical=False):
    figure.clear()
    axes = figure.subplots(2, 1) if vertical else figure.subplots(1, 2)
    for axis, field, title in zip(axes, ("iou", "distance_um"),
                                 ("Intersection over union", "Centroid distance (µm)"), strict=True):
        axis.hist([e[field] for e in candidates], color="#3677ac")
        axis.set(xlabel=title, ylabel="Candidate pairs")
