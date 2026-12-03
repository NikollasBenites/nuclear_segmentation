"""Integrated QC using observed patterns and source-specific measurement units."""

from collections import Counter, defaultdict

import numpy as np

from .nuclear_matching_plots import COLORS

from .matching_plots import draw_volume_histogram

RATES, COMBINATIONS, VOLUME, ECDF, INTENSITY, SCATTER, OVERLAPS, REVIEWS = PLOTS = (
    "Per-target outcomes",
    "Observed association combinations",
    "Reference nuclear volumes",
    "Reference volume ECDF",
    "Marker intensity distributions",
    "Paired reference-mask intensities",
    "Component candidate metrics",
    "Review completeness",
)


def pattern_label(pattern):
    return " / ".join(pattern)


def intensity_sources(result):
    return sorted({(i["session_id"], i["column"]) for i in result.intensity})


def paired_values(result, x, y, ids):
    lookup = defaultdict(dict)
    for i in result.intensity:
        if i["compartment"] == "reference" and i["label_id"] in ids and i["column"] in (x, y):
            lookup[i["label_id"]][i["column"]] = i
    return [
        (r[x]["value"], r[y]["value"])
        for r in lookup.values()
        if x in r
        and y in r
        and x != y
        and r[x]["processing"] == r[y]["processing"]
        and r[x]["verified_route"]
        and r[y]["verified_route"]
        and r[x]["z_gain_sha256"] == r[y]["z_gain_sha256"]
    ]


def draw(
    figure,
    result,
    kind,
    *,
    view="automatic",
    target=None,
    pattern=None,
    bins=25,
    relative=False,
    separate=False,
    intensity=None,
    other=None,
    metric="reference_fraction",
):
    figure.clear()
    ax = figure.subplots()
    target = target or result.targets[0]
    info = result.provenance["targets"]
    names = [info[t]["name"] for t in result.targets]
    patterns = result.patterns(view)
    if pattern is not None:
        patterns = {p: ids for p, ids in patterns.items() if p == tuple(pattern)}
    ids = {r for members in patterns.values() for r in members}
    n = len(ids)
    ax.set_title(f"{view.title()} · {n} retained reference nuclei")
    if kind in (RATES, REVIEWS):
        counts = [
            Counter(result.master[r][t]["reviewed" if kind == REVIEWS else view] for r in ids)
            for t in result.targets
        ]
        base = np.zeros(len(counts))
        for category in sorted({c for table in counts for c in table}):
            heights = np.array([table[category] / n if n else 0 for table in counts])
            color = COLORS.get(
                "Matched" if category == "Associated" else category,
                "#836ba8" if category == "Outdated" else "#999999",
            )
            ax.bar(range(len(names)), heights, bottom=base, label=category, color=color)
            base += heights
        ax.set_xticks(range(len(names)), names, rotation=20)
        ax.set(ylabel=f"Fraction of {n} reference nuclei", ylim=(0, 1.05))
    elif kind == COMBINATIONS:
        from matplotlib.lines import Line2D

        ordered = sorted(patterns, key=lambda p: (-len(patterns[p]), p))
        visible = ordered[:20]
        if visible:
            figure.clear()
            ax, matrix = figure.subplots(
                2, 1, sharex=True, gridspec_kw={"height_ratios": [2, max(1, min(len(names) / 3, 3))]}
            )
            counts = [len(patterns[p]) for p in visible]
            bars = ax.bar(range(len(visible)), counts)
            ax.bar_label(bars, fontsize="small")
            ax.set(
                ylabel="Reference nuclei",
                ylim=(0, max(counts) * 1.2),
                title=f"{view.title()} · {len(visible)}/{len(ordered)} observed patterns · {sum(counts)}/{n} references shown",
            )
            colors = COLORS | {"Associated": COLORS["Matched"], "Unavailable": "#acacac", "Outdated": "#9359a5"}
            states = set()
            for x, p in enumerate(visible):
                linked = [i for i, s in enumerate(p) if s == "Associated"]
                if len(linked) > 1:
                    matrix.plot([x, x], [min(linked), max(linked)], color=colors["Associated"], zorder=1)
                for i, s in enumerate(p):
                    states.add(s)
                    matrix.scatter(
                        x, i, color=colors.get(s, "#537fb1"), marker="o" if s == "Associated" else "x", zorder=2
                    )
            matrix.set_yticks(range(len(names)), names)
            matrix.set_xticks([])
            matrix.invert_yaxis()
            handles = [
                Line2D(
                    [],
                    [],
                    linestyle="",
                    marker="o" if s == "Associated" else "x",
                    color=colors.get(s, "#537fb1"),
                    label=s,
                )
                for s in sorted(states)
            ]
            matrix.legend(
                handles=handles,
                loc="upper center",
                bbox_to_anchor=(0.5, -0.05),
                ncols=min(4, len(handles)),
                fontsize="small",
            )
        else:
            ax.text(0.5, 0.5, "No observed patterns", ha="center", transform=ax.transAxes)
    elif kind in (VOLUME, ECDF, INTENSITY):
        groups = {}
        if kind == INTENSITY and intensity:
            session, column = intensity
            lookup = {
                i["label_id"]: i["value"]
                for i in result.intensity
                if (i["session_id"], i["column"]) == (session, column)
            }
            for p, members in patterns.items():
                labels = (
                    members
                    if session == result.reference
                    else [result.master[r][session][view + "_target"] for r in members]
                )
                groups[pattern_label(p)] = [lookup[k] for k in set(labels) if k in lookup]
            source = (
                result.provenance["reference_name"] if session == result.reference else info[session]["name"]
            )
            xlabel = f"{source} mask · {column} (a.u.)"
        else:
            xlabel = "Reference nuclear volume (µm³)"
            if kind != INTENSITY:
                groups = {
                    pattern_label(p): [
                        result.master[r]["volume_um3"]
                        for r in members
                        if result.master[r]["volume_um3"] is not None
                    ]
                    for p, members in patterns.items()
                }
        groups = {k: v for k, v in groups.items() if v}
        if kind == ECDF:
            for label, values in groups.items():
                x, counts = np.unique(values, return_counts=True)
                ax.step(
                    np.r_[x[0], x],
                    np.r_[0.0, counts.cumsum() / len(values)],
                    where="post",
                    label=f"{label} (n={len(values)})",
                )
            ax.set(xlabel=xlabel, ylabel="Within-group cumulative fraction")
        elif groups:
            draw_volume_histogram(ax, groups, bins=bins, relative=relative, separate=separate)
            for panel in figure.axes:
                panel.set(
                    xlabel=xlabel, ylabel="Within-group frequency" if relative else "Unique objects per bin"
                )
        if not groups:
            ax.text(
                0.5, 0.5, "No compatible measurements in this population", ha="center", transform=ax.transAxes
            )
    elif kind == SCATTER:
        x = intensity[1] if intensity and intensity[0] == result.reference else None
        pairs = paired_values(result, x, other, ids)
        processing = next(
            (
                i["processing"]
                for i in result.intensity
                if i["session_id"] == result.reference and i["column"] == x
            ),
            "",
        )
        if pairs:
            ax.scatter(*zip(*pairs))
        else:
            ax.text(
                0.5, 0.5, "Choose two compatible reference-mask channels", ha="center", transform=ax.transAxes
            )
        ax.set(
            xlabel=f"Reference mask · {x or '—'} (a.u.)",
            ylabel=f"Reference mask · {other or '—'} (a.u.)",
            title=f"Paired reference nuclei · n={len(pairs)} · {processing}",
        )
    else:
        values = [
            e[metric]
            for e in result.relationships
            if e["target_session_id"] == target
            and e["reference_id"] in ids
            and e.get("intersection_voxels", 0) > 0
            and metric in e
        ]
        ax.hist(values, bins=bins)
        ax.set(
            xlabel=f"{info[target]['name']} · "
            + ("Intersection / union (IoU)" if metric == "iou" else "Intersection / reference nuclear volume"),
            ylabel=f"Intersecting candidate pairs (n={len(values)})",
        )
    if ax.get_legend_handles_labels()[1]:
        ax.legend(fontsize="small")
    figure.suptitle(f"{kind} · {result.provenance['reference_name']} → {', '.join(names)}")
