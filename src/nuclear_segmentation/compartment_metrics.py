"""Descriptive compartment measurements on published scientific geometry."""
from copy import deepcopy
from dataclasses import asdict, dataclass
import json

import numpy as np
import pandas as pd


def inputs(state, *, occupancy=False):
    q = state.quantification_result or {}
    if (state.active_session.scientific_role != "nuclear" or not state.segmentation_is_current
            or not state.filtering_is_current or not state.quantification_is_current
            or not state.scientific_roi_reviewed or q.get("density_status") != "valid"
            or q.get("session_id") != state.active_session_id
            or q.get("geometry_revision") != state.active_session.geometry_revision
            or q["filter_settings"] != state.filtering_result["settings"]
            or q["retained_mask_ids"] != state.filtering_result["retained_ids"]):
        raise ValueError("Select the measured nuclear session and accept its counting ROI.")
    pair = None
    if occupancy:
        pair = state.matching_pair.capture()
        if pair is None or pair.nuclear.owner.session_id != state.active_session_id:
            raise ValueError("Select compatible measured nuclear and cytoplasmic sessions in Associations.")
    return q, pair


def volume_fraction(labels, roi, planes, spacing):
    if labels.shape != roi.shape or len(planes) != roi.shape[0]:
        raise ValueError("Sampling and cytoplasmic grids differ.")
    occupied = total = 0
    for z in np.flatnonzero(planes):
        total += int(np.count_nonzero(roi[z]))
        occupied += int(np.count_nonzero((labels[z] != 0) & roi[z]))
    if not total:
        raise ValueError("The effective sampling volume is empty.")
    voxel = float(np.prod(spacing))
    return dict(occupied_voxels=occupied, sampling_voxels=total, occupied_um3=occupied * voxel,
                effective_um3=total * voxel, volume_fraction=occupied / total)


def intensity_table(filtering):
    """Expose executed within-object intensities, retaining channel order and exact IDs."""
    definitions = filtering.get("intensity_definitions", ())
    if not definitions:
        raise ValueError("Recalculate measurements with at least one measured channel.")
    frame = filtering["properties"]
    ids = filtering["retained_ids"]
    if not frame.index.is_unique or not set(ids).issubset(frame.index):
        raise ValueError("Retained nuclear IDs and measured geometry disagree.")
    columns = ["nuclear_id", "channel_index", "channel", "measurement", "intensity_au"]
    if not len(ids):
        return pd.DataFrame(columns=columns)
    retained = frame.loc[list(ids)]
    tables = []
    for channel in definitions:
        column = channel["column"]
        if column not in retained:
            raise ValueError("The executed intensity column is unavailable.")
        tables.append(pd.DataFrame({
            "nuclear_id": retained.index.to_numpy(), "channel_index": channel["index"],
            "channel": channel["name"], "measurement": column, "intensity_au": retained[column].to_numpy(),
        }))
    return pd.concat(tables, ignore_index=True)


@dataclass(frozen=True)
class Measurement:
    status: str
    value: dict | None = None
    message: str = ""


def inspection_results(geometry, occupancy_error, filtering):
    if geometry is None:
        occupancy = Measurement("Unavailable", message=occupancy_error or "Select a measured pair to calculate occupancy.")
    else:
        try:
            occupancy = Measurement("Current", volume_fraction(*geometry))
        except ValueError as error:
            occupancy = Measurement("Unavailable", message=str(error))
    if isinstance(filtering, str):
        intensity = Measurement("Unavailable", message=filtering)
    else:
        try:
            table = intensity_table(filtering)
            channels = []
            for definition in filtering["intensity_definitions"]:
                subset = table.loc[table.channel_index == definition["index"], "intensity_au"]
                channels.append((definition, len(subset), int(np.count_nonzero(np.isfinite(subset.to_numpy(dtype=float))))))
            intensity = Measurement("Current", dict(nuclei=table.nuclear_id.nunique(), records=len(table), channels=channels))
        except ValueError as error:
            intensity = Measurement("Unavailable", message=str(error))
    return occupancy, intensity


def occupancy_overlay(labels, roi, planes, spacing):
    """Build a one-byte, bounding-box crop with the same numerator as volume_fraction."""
    if labels.shape != roi.shape or len(planes) != roi.shape[0]:
        raise ValueError("Sampling and cytoplasmic grids differ.")
    occupied_planes = []
    low = np.array(labels.shape[1:])
    high = np.zeros(2, dtype=int)
    for z in np.flatnonzero(planes):
        occupied = (labels[z] != 0) & roi[z]
        ys = np.flatnonzero(occupied.any(axis=1))
        if len(ys):
            xs = np.flatnonzero(occupied.any(axis=0))
            low = np.minimum(low, (ys[0], xs[0]))
            high = np.maximum(high, (ys[-1] + 1, xs[-1] + 1))
            occupied_planes.append(z)
    if not occupied_planes:
        return None
    first = occupied_planes[0]
    region = tuple(slice(start, stop) for start, stop in zip(low, high, strict=True))
    mask = np.zeros((occupied_planes[-1] - first + 1, *(high - low)), dtype=np.uint8)
    for z in occupied_planes:
        source = (z, *region)
        np.logical_and(labels[source], roi[source], out=mask[z - first])
    mask.setflags(write=False)
    return mask, (first, *low)


def inspection_inputs(state, *, occupancy=True):
    geometry, occupancy_error = None, None
    if occupancy:
        try:
            _, geometry, _ = capture(state, occupancy=True)
        except ValueError as error:
            occupancy_error = str(error)
    try:
        inputs(state)
        filtering = state.filtering_result
    except ValueError as error:
        filtering = str(error)
    return geometry, occupancy_error, filtering


def capture(state, *, occupancy=False, intensity=False):
    q, pair = inputs(state, occupancy=occupancy)
    provenance = dict(nuclear_session=state.active_session_id, geometry_revision=q["geometry_revision"],
                      measurement_revision=state.active_session.measurement_revision,
                      filter_settings=q["filter_settings"], roi_sha256=q["scientific_roi_sha256"],
                      counting_rule=q["counting_rule"], planes=q["effective_sampling_planes"],
                      spacing_zyx_um=q["voxel_spacing_zyx_um"], offset_yx=state.working_offset_yx,
                      acquisition=str(state.original_dataset.source_path),
                      measurement_input=deepcopy(state.filtering_result["measurement_provenance"]))
    geometry = None
    if occupancy:
        geometry = (pair.cytoplasmic.labels, state.scientific_roi, provenance["planes"], pair.grid.spacing_zyx_um)
        provenance.update(cytoplasmic_session=pair.cytoplasmic.owner.session_id,
                          cytoplasmic_geometry=asdict(pair.cytoplasmic.owner),
                          cytoplasmic_measurement_revision=pair.cytoplasmic.measurement_revision,
                          cytoplasmic_filters=state.sessions[pair.cytoplasmic.owner.session_id].filtering_result["settings"])
        # SessionRevision contains a UUID project identifier.
        provenance["cytoplasmic_geometry"]["project_id"] = str(pair.cytoplasmic.owner.project_id)
    if intensity:
        provenance["background_measurements"] = state.filtering_result["background_table"].to_dict("records")
        provenance["intensity_channels"] = deepcopy(state.filtering_result["intensity_definitions"])
    table = intensity_table(state.filtering_result) if intensity else None
    return provenance, geometry, table


def write(folder, snapshot):
    provenance, geometry, table = snapshot
    record = {"version": 1, "provenance": provenance}
    if geometry is not None:
        record["cytoplasmic_volume_fraction"] = volume_fraction(*geometry)
    if table is not None:
        table.to_csv(folder / "marker_intensities.csv", index=False)
        record["marker_intensity"] = dict(units="acquisition intensity units",
                                          population="complete masks of eligible nuclei",
                                          source="executed channel measurement columns")
    with (folder / "compartment_metrics.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)
