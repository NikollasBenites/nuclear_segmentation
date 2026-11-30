"""Read-only display geometry on the same planes used by the density denominator."""
from dataclasses import dataclass

import numpy as np

from .core import density_z_planes


COLORS = {"first": "#e78328", "last": "#aa75dd", "guard": "#d7a12d",
          "effective": "#17999f", "roi": "#818fd1", "retained": "#42cb78",
          "excluded": "#e16b99", "crosshair": "#ffffff"}
KEYS = ("first_tissue_z", "last_tissue_z", "z_guard_um", "z_guard_mode")


@dataclass
class SamplingGeometry:
    first: int
    last: int
    spacing: float
    tissue: np.ndarray
    effective: np.ndarray

    @classmethod
    def from_settings(cls, settings, nz, spacing):
        tissue, effective = density_z_planes(settings, nz, spacing)
        return cls(settings["first_tissue_z"], settings["last_tissue_z"], spacing, tissue, effective)

    def spans(self, mask):
        edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
        return (edges.reshape(-1, 2) - .5) * self.spacing

    def plane_description(self, z):
        labels = []
        if z == self.first:
            labels.append("first tissue plane")
        if z == self.last:
            labels.append("last tissue plane")
        labels.append("effective sampling" if self.effective[z] else
                      "guard region" if self.tissue[z] else "outside tissue")
        return " · ".join(labels)


def sampling_preview(window):
    state = window.project_state
    if not state.dataset_ready or state.active_session.scientific_role != "nuclear":
        return None, "Sampling requires a calibrated nuclear session"
    result = state.filtering_result
    if result is None:
        saved = state.active_session.filter_controls if state.geometry_pending else None
        settings = dict(saved or window.context_panel.segmentation_page.initial_sampling())
        if settings["last_tissue_z"] is None and not settings["first_tissue_z"]:
            return None, "Acquisition extent · set tissue boundaries to preview sampling"
        if settings["last_tissue_z"] is None:
            settings["last_tissue_z"] = state.working_dataset.standardized_shape[1] - 1
        status = "Geometry edited · measurements outdated" if saved else "Pending sampling settings"
    else:
        review = window.context_panel.mask_review_page
        settings = review.filter_settings() if review.filters_pending else result["settings"]
        if not state.filtering_is_current:
            status = "Outdated measurements"
        elif settings != result["settings"]:
            status = "Preview geometry · awaiting filtering"
        else:
            status = "Calculated sampling" if state.scientific_roi_reviewed else "Provisional ROI"
    try:
        geometry = SamplingGeometry.from_settings(settings, state.working_dataset.standardized_shape[1],
                                                   state.voxel_spacing_zyx_um[0])
    except (ValueError, KeyError):
        return None, "Invalid sampling geometry"
    return geometry, status


def annotate(axis, geometry, *, horizontal=False, tissue=True, guards=True, effective=True, pending=False):
    """Draw plane centres and sampling voxel edges above fluorescence and masks."""
    if geometry is None:
        return []
    line = axis.axhline if horizontal else axis.axvline
    span = axis.axhspan if horizontal else axis.axvspan
    artists = []
    if guards:
        for i, (start, end) in enumerate(geometry.spans(geometry.tissue & ~geometry.effective)):
            artists.append(span(start, end, facecolor=COLORS["guard"], alpha=.24, zorder=3,
                                label="Guard" if i == 0 else "_guard"))
    if effective:
        for start, end in geometry.spans(geometry.effective):
            for z, label in ((start, "Effective limits"), (end, "_effective")):
                artists.append(line(z, color=COLORS["effective"], lw=1.4, ls=":", zorder=5, label=label))
    if tissue:
        suffix = " (pending)" if pending else ""
        for plane, key, style in ((geometry.first, "first", "-"), (geometry.last, "last", "--")):
            artists.append(line(plane * geometry.spacing, color=COLORS[key], ls=style, lw=1.5,
                                zorder=6, label=f"{key.title()} tissue Z{suffix}"))
    return artists


def overview(axis, geometry, roi, shape, origin, spacing, *, tissue=True, guards=True, effective=True):
    """Calibrated outlines, guard slabs and bounded samples of the reviewed ROI."""
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    shape, origin, spacing = map(np.asarray, (shape, origin, spacing))
    low = (origin - .5) * spacing
    high = low + shape * spacing
    x = [low[2], high[2], high[2], low[2], low[2]]
    y = [low[1], low[1], high[1], high[1], low[1]]
    if roi is not None:
        steps = np.maximum(1, np.ceil(shape / 36).astype(int))
        sample = roi[tuple(slice(None, None, n) for n in steps)]
        coords = (np.argwhere(sample) * steps + origin) * spacing
        axis.scatter(*coords.T[::-1], s=2, alpha=.2, color=COLORS["roi"])
    if geometry:
        for start, end in geometry.spans(geometry.tissue & ~geometry.effective) if guards else ():
            faces = [[(x[i], y[i], start), (x[i+1], y[i+1], start),
                      (x[i+1], y[i+1], end), (x[i], y[i], end)] for i in range(4)]
            axis.add_collection3d(Poly3DCollection(faces, facecolors=COLORS["guard"], alpha=.15))
        planes = [(geometry.first * spacing[0], "first", "-"), (geometry.last * spacing[0], "last", "--")] if tissue else []
        if effective:
            planes.extend((z, "effective", ":") for bounds in geometry.spans(geometry.effective) for z in bounds)
        for z, key, style in planes:
            axis.plot(x, y, zs=z, color=COLORS[key], ls=style)
    axis.set(xlim=(low[2], high[2]), ylim=(low[1], high[1]), zlim=(low[0], high[0]),
             title="Sampling · subsampled ROI", xlabel="X (µm)", ylabel="Y (µm)", zlabel="Z (µm)")
    axis.set_box_aspect((high - low)[::-1])
