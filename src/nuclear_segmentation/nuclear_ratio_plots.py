"""Matplotlib projections of accepted nuclear fluorescence ratio observations."""
import numpy as np
from matplotlib.ticker import MaxNLocator

DISTRIBUTION, ECDF, COMPONENTS, IOU, DISTANCE = PLOTS = (
    "Fluorescence ratio distribution", "Fluorescence ratio ECDF", "Numerator versus denominator",
    "Fluorescence ratio versus IoU", "Fluorescence ratio versus centroid distance",
)


def draw(figure, kind, rows, name, view, measurements, *, bins=25, identity=False, unavailable=""):
    figure.clear()
    ax = figure.subplots()
    ax.set_title(f"{name}\n{view}")
    valid = [row for row in rows if row["ratio"] is not None]
    picks = {}
    if kind == DISTRIBUTION:
        ax.set(xlabel="Fluorescence ratio", ylabel="Observations")
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        if valid:
            values = [row["ratio"] for row in valid]
            low, high = min(values), max(values)
            if low == high:
                spread = max(.05, high * .05)
                low, high = max(0.0, low - spread), min(np.finfo(float).max, high + spread)
            edges = np.unique(np.linspace(low, high, bins + 1))
            _, _, bars = ax.hist(values, bins=edges, color="#3677ac")
            if ax.get_xlim()[0] < 0:
                ax.set_xlim(left=0)
            bin_ids = np.minimum(np.searchsorted(edges, values, side="right") - 1, len(bars) - 1)
            groups = [[] for _ in bars]
            for index, row in zip(bin_ids, valid, strict=True):
                groups[index].append(row)
            for bar, group in zip(bars, groups, strict=True):
                if group:
                    bar.set_picker(True)
                    picks[bar] = group
            ax.axvline(np.percentile(values, 50), color="#bd5c45", linewidth=1.5, label="Median")
            ax.legend()
        shown = len(valid)
    elif kind == ECDF:
        ax.set(xlabel="Fluorescence ratio", ylabel="Cumulative fraction", ylim=(0, 1.04))
        if valid:
            values, counts = np.unique([row["ratio"] for row in valid], return_counts=True)
            cumulative = np.cumsum(counts) / len(valid)
            ax.step(np.r_[values[0], values], np.r_[0, cumulative], where="post", color="#3677ac")
            points = ax.scatter(values, cumulative, color="#3677ac", picker=True)
            groups = {value: [] for value in values}
            for row in valid:
                groups[row["ratio"]].append(row)
            picks[points] = list(groups.values())
        shown = len(valid)
    else:
        if kind == COMPONENTS:
            def label(component):
                source = measurements[component]
                side = source["mask_source"].title()
                channel = (rows[0][component + "_channel_name"] if rows
                           else source.get("published_channel_name", f"Channel {source['channel_index']}"))
                return f"{channel}\n{side} mask · Intensity (a.u.)"

            x, y = "denominator_intensity", "numerator_intensity"
            ax.set(xlabel=label("denominator"), ylabel=label("numerator"))
            drawable = [row for row in rows if row[x] is not None and row[y] is not None]
        else:
            x, y = ("iou" if kind == IOU else "distance_um"), "ratio"
            ax.set(xlabel="IoU" if kind == IOU else "Centroid distance (µm)", ylabel="Fluorescence ratio")
            drawable = [row for row in valid if row[x] is not None and np.isfinite(row[x])]
        if drawable:
            xs, ys = ([row[field] for row in drawable] for field in (x, y))
            points = ax.scatter(xs, ys, color="#3677ac", picker=True)
            picks[points] = [[row] for row in drawable]
            if kind == COMPONENTS and identity and not unavailable:
                low, high = min(min(xs), min(ys)), max(max(xs), max(ys))
                ax.plot([low, high], [low, high], "--", color="#788696", label="Equal intensities")
                ax.legend()
        shown = len(drawable)
    message = unavailable or ("No observations for this plot" if not shown else "")
    if message:
        ax.text(.5, .55, message, ha="center", va="center", wrap=True, transform=ax.transAxes)
    ax.text(.99, .02, f"Valid ratios: {len(valid):,} · Shown: {shown:,} · Omitted: {len(rows) - shown:,}",
            ha="right", va="bottom", transform=ax.transAxes)
    return picks
