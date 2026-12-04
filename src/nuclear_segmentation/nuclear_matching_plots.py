"""Read-only graph projections of a published nuclear pair. All IDs are session-local."""
from collections import Counter, defaultdict
from functools import cached_property

import numpy as np
from matplotlib.ticker import MaxNLocator

from .matching_plots import draw_volume_histogram
from .nuclear_matching import CLASSES

OVERVIEW, PROPORTIONS, HISTOGRAM, ECDF, LINKS, BEST, DECISION, VOLUMES, OVERLAP, DISTANCE, METRIC = PLOTS = (
    "Candidate IoU and distance", "Classification proportions", "Nuclear volume distributions",
    "Nuclear volume ECDF", "Relationships per nucleus", "Best and second-best IoU",
    "Classification decision space", "Accepted nuclear volumes", "Reciprocal overlap",
    "IoU versus centroid distance", "Candidate metric distribution",
)
METRICS = dict(iou="Intersection over union", dice="Dice coefficient",
               reference_fraction="Intersection / reference volume", target_fraction="Intersection / target volume",
               distance_um="Centroid distance (µm)", volume_ratio="Reference / target volume",
               intersection_um3="Intersection volume (µm³)", volume_similarity="Smaller / larger nuclear volume")
POOLS = ("All intersecting", "Initially qualifying", "Plausible", "Accepted", "Rejected")
REVIEW = ("Matched", "Unmatched", "Rejected", "Unresolved", "Requires review", "Not reviewed")
COLORS = dict(zip((*CLASSES, *REVIEW[2:], "No reviewed link", "Assigned", "Plausible", "Manually accepted"),
                  ("#218566", "#788696", "#d4921e", "#b95065", "#af5353", "#b88126", "#975eb0", "#81909b",
                   "#81909b", "#218566", "#d4921e", "#386fc1"), strict=True))


def edge_metric(edge, metric):
    if metric == "volume_similarity":
        ratio = edge["volume_ratio"]
        return min(ratio, 1 / ratio)
    return edge[metric]


def default_options(kind):
    return dict(side="target" if kind == LINKS else "reference", view="Automatic", metric="iou", bins=25,
                pool="Accepted" if kind == LINKS else "Initially qualifying" if kind in (BEST, DECISION) else "All intersecting",
                relative=False, separate=False, hidden=[])


class NuclearMatchingPlotData:
    def __init__(self, rows, candidates, settings):
        self.rows = rows
        self.candidates = candidates
        self.settings = settings

    @cached_property
    def accepted(self):
        return {view: {(r["label_id"], r[field]) for r in self.rows["reference"] if r[field] is not None}
                for view, field in (("Automatic", "target_id"), ("Reviewed", "reviewed_target_id"))}

    def edges(self, pool, view):
        if pool == "Initially qualifying":
            return [e for e in self.candidates if all(r == "outside_ambiguity_gap" for r in e["reasons"])]
        if pool == "Plausible":
            return [e for e in self.candidates if not e["reasons"]]
        if pool == "Rejected":
            return [e for e in self.candidates if e["reasons"]]
        if pool == "Accepted":
            accepted = self.accepted[view]
            return [e for e in self.candidates if (e["reference_id"], e["target_id"]) in accepted]
        return self.candidates

    def groups(self, side, view):
        names = CLASSES if view == "Automatic" else REVIEW if side == "reference" else ("Matched", "No reviewed link")
        groups = {name: [] for name in names}
        for row in self.rows[side]:
            if view == "Automatic":
                name = row["classification"]
            elif side == "reference":
                name = row["review_status"]
            else:
                name = "Matched" if row["reviewed_match"] else "No reviewed link"
            groups[name].append(row)
        return groups

    def ranked(self, pool="Initially qualifying", view="Automatic"):
        scores = defaultdict(list)
        for edge in self.edges(pool, view):
            scores[edge["reference_id"]].append(edge["iou"])
        pairs = {}
        for r in self.rows["reference"]:
            best = sorted(scores[r["label_id"]], reverse=True)[:2]
            pairs[r["label_id"]] = tuple((best + [None, None])[:2])
        return pairs

    def multiplicities(self, side, pool, view):
        counts = Counter(e[side + "_id"] for e in self.edges(pool, view))
        return [counts[row["label_id"]] for row in self.rows[side]]

    def graph_table(self, kind, *, side="reference", view="Automatic", pool=None, metric="iou",
                    hidden=(), **display):
        """Exact observations used to draw the selected graph, including missing ranks."""
        pool = pool or ("Initially qualifying" if kind in (BEST, DECISION) else
                        "Accepted" if kind == LINKS else "All intersecting")
        if kind in (PROPORTIONS, HISTOGRAM, ECDF):
            fields = ("population", "label_id", "group", "volume_um3")
            rows = (dict(population=s, label_id=r["label_id"], group=name, volume_um3=r["volume_um3"])
                    for s in (("reference", "target") if side == "both" else (side,))
                    for name, members in self.groups(s, view).items()
                    if kind == PROPORTIONS or name not in hidden for r in members)
        elif kind in (BEST, DECISION):
            fields = ("reference_id", "automatic_class", "best_iou", "second_best_iou")
            ranked = self.ranked("Initially qualifying" if kind == DECISION else pool, view)
            rows = (dict(reference_id=r["label_id"], automatic_class=r["classification"],
                         best_iou=ranked[r["label_id"]][0], second_best_iou=ranked[r["label_id"]][1])
                    for r in self.rows["reference"])
        elif kind == LINKS:
            fields = ("population", "label_id", "relationships")
            rows = (dict(population=side, label_id=r["label_id"], relationships=n)
                    for r, n in zip(self.rows[side], self.multiplicities(side, pool, view), strict=True))
        elif kind == VOLUMES:
            fields = ("reference_id", "target_id", "reference_volume_um3", "target_volume_um3")
            volumes = {s: {r["label_id"]: r["volume_um3"] for r in rows} for s, rows in self.rows.items()}
            rows = (dict(reference_id=r, target_id=t, reference_volume_um3=volumes["reference"][r],
                         target_volume_um3=volumes["target"][t]) for r,t in sorted(self.accepted[view]))
        else:
            fields = ("reference_id", "target_id", "candidate_status", "reviewed_accepted", *METRICS)
            rows = ({k: edge_metric(e, k) for k in fields if k != "reviewed_accepted"} |
                    {"reviewed_accepted": (e["reference_id"], e["target_id"]) in self.accepted["Reviewed"]}
                    for e in self.edges("All intersecting" if kind == OVERVIEW else pool, view))
        return fields, rows

    def draw(self, figure, kind, *, side="reference", view="Automatic", pool=None, metric="iou",
             bins=25, relative=False, separate=False, hidden=(), title=""):
        figure.clear()
        axes = figure.subplots(1, 2) if kind == OVERVIEW or (kind == PROPORTIONS and side == "both") else [figure.subplots()]
        ax = axes[0]
        settings = self.settings
        pool = pool or ("Initially qualifying" if kind in (BEST, DECISION) else "Accepted" if kind == LINKS else "All intersecting")
        if kind == OVERVIEW:
            for panel, field in zip(axes, ("iou", "distance_um"), strict=True):
                panel.hist([e[field] for e in self.candidates], bins=bins)
                panel.set(xlabel=METRICS[field], ylabel="Intersecting candidate pairs")
        elif kind == PROPORTIONS:
            for panel, population in zip(axes, ("reference", "target") if side == "both" else (side,), strict=True):
                groups = self.groups(population, view)
                total = len(self.rows[population])
                names = list(groups)
                counts = [len(groups[k]) for k in names]
                bars = panel.bar(names, [n / total if total else 0 for n in counts], color=[COLORS[k] for k in names])
                labels = [f"{n}\n{n/total:.1%}" if total else "0\n—" for n in counts]
                panel.bar_label(bars, labels, fontsize="small", padding=2)
                panel.tick_params(axis="x", labelrotation=25)
                panel.set(ylabel=f"Fraction of all {total} retained {population} nuclei", ylim=(0, 1.25), title=view)
        elif kind in (HISTOGRAM, ECDF):
            groups = {name: [r["volume_um3"] for r in rows] for name, rows in self.groups(side, view).items()
                      if rows and name not in hidden}
            ax.set_title(f"{view} · {side} nuclei")
            if not groups:
                ax.text(.5, .5, "No nuclei in visible groups", transform=ax.transAxes, ha="center")
            elif kind == HISTOGRAM:
                draw_volume_histogram(ax, groups, bins=bins, relative=relative, separate=separate, colors=COLORS)
            else:
                for name, values in groups.items():
                    x, counts = np.unique(values, return_counts=True)
                    ax.step(np.r_[x[0], x], np.r_[0., counts.cumsum()/len(values)], where="post",
                            marker=".", label=f"{name} (n={len(values)})", color=COLORS[name])
                ax.set(xlabel="Nuclear volume (µm³)", ylabel="Cumulative within-group fraction", ylim=(0, 1.05))
        elif kind == LINKS:
            distribution = Counter(self.multiplicities(side, pool, view))
            ax.bar(list(distribution), list(distribution.values()))
            other = "references" if side == "target" else "targets"
            ax.set(xlabel=f"{pool} {other} per retained {side}", ylabel=f"{side.title()} nuclei (count)", title=view)
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        elif kind in (BEST, DECISION):
            ranked = self.ranked("Initially qualifying" if kind == DECISION else pool, view)
            missing = [sum(v[i] is None for v in ranked.values()) for i in (0, 1)]
            ax.set_title(f"{len(ranked)} references · missing best {missing[0]}, second {missing[1]}")
            threshold = settings["min_iou"]
            ax.axvline(threshold, ls=":", color="steelblue", label=f"Minimum IoU {threshold:g}")
            if kind == BEST:
                for i, name in enumerate(("Best", "Second")):
                    values = [v[i] for v in ranked.values() if v[i] is not None]
                    ax.hist(values, bins=np.linspace(0, 1, bins+1), histtype="step", label=f"{name} (n={len(values)})")
                ax.set(xlabel=f"{pool} candidate IoU", ylabel="Reference nuclei per bin")
            else:
                gap = settings["ambiguity_gap"]
                ax.plot([threshold, 1], [threshold, 1], ls=":", color="gray", label="Equal IoU")
                start = threshold + gap
                if start <= 1:
                    ax.plot([start, 1], [threshold, 1-gap], ls="--", color="orange", label=f"Gap {gap:g}")
                ax.axhline(threshold, ls=":", color="steelblue")
                for name, rows in self.groups("reference", "Automatic").items():
                    points = [ranked[r["label_id"]] for r in rows if ranked[r["label_id"]][1] is not None]
                    ax.scatter(*zip(*points) if points else ([], []), color=COLORS[name],
                               label=f"{name} ({len(points)}/{len(rows)} plotted)")
                ax.set(xlabel="Best qualifying IoU", ylabel="Second-best qualifying IoU",
                       xlim=(-.03, 1.03), ylim=(-.03, 1.03))
                ax.set_title(ax.get_title() + f" · gap {gap:g}")
        elif kind == VOLUMES:
            volumes = {s: {r["label_id"]: r["volume_um3"] for r in rows} for s, rows in self.rows.items()}
            pairs = self.accepted[view]
            x = [volumes["reference"][r] for r, t in sorted(pairs)]
            y = [volumes["target"][t] for r, t in sorted(pairs)]
            bound = 1.05 * max(max(x, default=1), max(y, default=1))
            ax.scatter(x, y)
            ax.plot([0, bound], [0, bound], ls=":", color="gray", label="Identity")
            ax.set(xlabel="Reference volume (µm³)", ylabel="Target volume (µm³)", aspect="equal",
                   xlim=(0, bound), ylim=(0, bound), title=f"{view} accepted pairs (n={len(pairs)})")
        else:
            edges = self.edges(pool, view)
            ax.set_title(f"{pool} candidate pairs (n={len(edges)})")
            if kind == METRIC:
                ax.hist([edge_metric(e, metric) for e in edges], bins=bins)
                ax.set(xlabel=METRICS[metric], ylabel="Candidate pairs per bin")
            else:
                x, y = ("reference_fraction", "target_fraction") if kind == OVERLAP else ("distance_um", "iou")
                groups = defaultdict(list)
                for e in edges:
                    status = e["candidate_status"]
                    if view == "Reviewed" and (e["reference_id"], e["target_id"]) in self.accepted[view]:
                        status = "Manually accepted"
                    groups[status].append(e)
                for name, group in groups.items():
                    ax.scatter([e[x] for e in group], [e[y] for e in group], color=COLORS[name],
                               label=f"{name} (n={len(group)})")
                ax.set(xlabel=METRICS[x], ylabel=METRICS[y])
                horizontal = settings["min_target"] if kind == OVERLAP else settings["min_iou"]
                vertical = settings["min_reference"] if kind == OVERLAP else settings["max_distance_um"]
                ax.axhline(horizontal, ls=":", color="steelblue", label=f"Minimum {METRICS[y]} {horizontal:g}")
                if vertical is not None:
                    ax.axvline(vertical, ls="--", color="orange", label=f"{METRICS[x]} limit {vertical:g}")
        for panel in figure.axes:
            panel.grid(alpha=.2)
            if panel.get_legend_handles_labels()[1] and not panel.get_legend():
                panel.legend(fontsize="small")
        figure.suptitle(f"{title}\n{kind}" if title else kind)
