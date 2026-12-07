"""Portable sparse tables and figures for the captured integrated evidence."""

import csv
import json
from shutil import rmtree

from matplotlib.figure import Figure

from . import multi_plots


def write_package(destination, result, graph, options, *, figures=None, metadata=None, canonical_pairs=()):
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
            if metadata is None:
                (destination / (name + ".json")).write_text(
                    json.dumps(data, indent=2, allow_nan=False, default=lambda v: v.tolist()), encoding="utf8"
                )
            else:
                metadata[name] = data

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
            if sparse is None:
                continue
            info = result.provenance["targets"][target]
            identity = info["association_id"]
            if identity in canonical_pairs:
                save("pair_" + identity, dict(target_session_id=target, validity=info["validity"],
                                             evidence_source=canonical_pairs[identity]))
            else:
                save("pair_" + identity, dict(target_session_id=target, validity=info["validity"],
                     evidence=scientific_record(sparse) if hasattr(sparse, "statistics") else sparse))
        save(
            "provenance",
            result.provenance
            | dict(
                target_order=result.targets,
                selected_graph=graph,
                plot_options=options,
                review_interpretation="Only current explicit decisions produce reviewed associations.",
            ),
        )
        summaries = {view: result.summary(view) for view in ("automatic", "reviewed")}
        save("population_summaries", summaries)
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
        def save_figure(stem, figure):
            if figures is None:
                for suffix in ("png", "svg"):
                    figure.savefig(destination / f"{stem}.{suffix}", dpi=300)
            else:
                figures(stem, figure)

        draw_package_figure(result, graph, options, save_figure)
    except Exception:
        rmtree(destination)
        raise
    return destination


def draw_package_figure(result, graph, options, save_figure):
    figure = Figure(figsize=(9, 5), layout="constrained")
    multi_plots.draw(figure, result, graph, **options)
    stem = f"multi_marker_{result.identity}_{graph.lower().replace(' ', '_')}"
    save_figure(stem, figure)
