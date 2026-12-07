"""Portable sparse tables and figures for the captured integrated evidence."""

import csv
import json
from pathlib import Path
from shutil import rmtree

from matplotlib.figure import Figure

from . import multi_plots


def write_package(destination, result, graph, options, *, artifacts=None, component_sources=None):
    destination.mkdir()
    try:
        context = dict(association_id=result.identity, reference_session_id=result.reference)

        def table(name, rows, fields):
            with (destination / name).open("x", newline="", encoding="utf8") as stream:
                writer = csv.DictWriter(stream, fieldnames=[*context, *fields])
                writer.writeheader()
                for row in rows:
                    data = {
                        k: json.dumps(v) if isinstance(v, (dict, list, tuple)) else v for k, v in row.items()
                    }
                    writer.writerow(context | data)

        def save(name, data):
            if artifacts is not None:
                artifacts.metadata[Path(name).stem] = data
                return
            (destination / name).write_text(
                json.dumps(data, indent=2, allow_nan=False, default=lambda v: v.tolist()), encoding="utf8"
            )

        fields = (
            "automatic",
            "reviewed",
            "automatic_target",
            "reviewed_target",
            "automatic_class",
            "review_status",
            "reasons",
        )

        def wide():
            for label, row in result.master.items():
                yield dict(reference_id=label, reference_volume_um3=row["volume_um3"]) | {
                    f"{t}__{key}": row[t].get(key) for t in result.targets for key in fields
                }

        table(
            "master_reference_objects.csv",
            wide(),
            [
                "reference_id",
                "reference_volume_um3",
                *(f"{t}__{key}" for t in result.targets for key in fields),
            ],
        )
        edge_fields = [
            "reference_id",
            "target_session_id",
            "target_id",
            "pair_id",
            "role",
            "automatic_accepted",
            "reviewed_accepted",
            "intersection_voxels",
            "intersection_um3",
            "reference_fraction",
            "target_fraction",
            "iou",
            "dice",
            "distance_um",
            "volume_ratio",
            "candidate_status",
            "reasons",
        ]
        table("component_relationships.csv", result.relationships, edge_fields)
        table(
            "intensity_measurements.csv",
            result.intensity,
            [
                "session_id",
                "label_id",
                "compartment",
                "column",
                "channel",
                "channel_index",
                "units",
                "processing",
                "z_gain_sha256",
                "verified_route",
                "value",
            ],
        )
        from .association_checkpoint import scientific_record

        for target, sparse in result.evidence.items():
            if sparse is not None:
                info = result.provenance["targets"][target]
                identity = info["association_id"]
                source = (component_sources or {}).get(identity) if info["validity"] == "Current" else None
                component = dict(target_session_id=target, validity=info["validity"])
                if source:
                    component["canonical_association"] = identity
                    component["canonical_directory"] = source
                    if info["role"] == "nuclear":
                        supplied = {
                            "reference": ("voxels", "volume_um3", "centroid_zyx_um"),
                            "target": ("voxels", "volume_um3", "centroid_zyx_um"),
                            "automatic": ("classification", "target_id", "reasons", "candidate_count"),
                        }
                        from .nuclear_quantification import CANDIDATE_FIELDS
                        if (all(set(row) <= set(columns) for key, columns in supplied.items()
                                for row in sparse[key].values())
                                and all(set(row) <= set(CANDIDATE_FIELDS) for row in sparse["candidates"])):
                            component["evidence"] = {k: v for k, v in sparse.items()
                                                     if k not in (*supplied, "candidates")}
                            component["tables"] = {
                                "reference": ["nuclear_nuclear_reference_objects.csv", "label_id", *supplied["reference"]],
                                "target": ["nuclear_nuclear_target_objects.csv", "label_id", *supplied["target"]],
                                "automatic": ["nuclear_nuclear_reference_objects.csv", "label_id", *supplied["automatic"]],
                                "candidates": ["nuclear_nuclear_candidates.csv", *CANDIDATE_FIELDS],
                            }
                        else:
                            component["evidence"] = sparse
                    else:
                        record = scientific_record(sparse)
                        del record["rows"], record["intersections"]
                        from dataclasses import fields
                        from .automatic_matching import NuclearOverlap
                        component["evidence"] = record
                        component["tables"] = {
                            "rows": ["assignments.csv", *(f.name for f in fields(NuclearOverlap))],
                            "intersections": ["association_intersections.csv", "nuclear_id", "cytoplasmic_id",
                                              "intersection_voxels"],
                        }
                    if "reviews" in info:
                        info["review_history_source"] = identity
                        del info["reviews"]
                else:
                    component["evidence"] = scientific_record(sparse) if hasattr(sparse, "statistics") else sparse
                save("pair_" + identity + ".json", component)
        save(
            "provenance.json",
            result.provenance
            | dict(
                target_order=result.targets,
                selected_graph=graph,
                plot_options=options,
                review_interpretation="Only current explicit decisions produce reviewed associations.",
            ),
        )
        summaries = {view: result.summary(view) for view in ("automatic", "reviewed")}
        save("population_summaries.json", summaries)
        numbers = ["count", "denominator", "fraction", "eligible_density_per_mm3"]
        table(
            "observed_combinations.csv",
            (dict(view=view, **row) for view, summary in summaries.items() for row in summary["patterns"]),
            ["view", "states", "evaluable", *numbers],
        )
        table(
            "target_outcome_counts.csv",
            (
                dict(view=view, target_session_id=t, outcome=s, **row)
                for view, summary in summaries.items()
                for t, counts in summary["per_target"].items()
                for s, row in counts.items()
            ),
            ["view", "target_session_id", "outcome", *numbers],
        )
        figure = Figure(figsize=(9, 5), layout="constrained")
        multi_plots.draw(figure, result, graph, **options)
        stem = f"multi_marker_{result.identity}_{graph.lower().replace(' ', '_')}"
        if artifacts is None:
            for suffix in ("png", "svg"):
                figure.savefig(destination / f"{stem}.{suffix}", dpi=300)
        else:
            artifacts.figure(stem, graph, figure)
    except Exception:
        rmtree(destination)
        raise
    return destination
