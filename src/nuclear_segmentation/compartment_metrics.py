"""Descriptive compartment measurements on published scientific geometry."""
from copy import deepcopy
from dataclasses import asdict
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


def inspection_text(geometry, occupancy_error, filtering):
    if geometry is None:
        occupancy = occupancy_error
    else:
        try:
            result = volume_fraction(*geometry)
            occupancy = (f"{result['occupied_voxels']} / {result['sampling_voxels']} voxels "
                         f"= {result['volume_fraction']:.6g}")
        except ValueError as error:
            occupancy = str(error)
    if isinstance(filtering, str):
        intensity = filtering
    else:
        try:
            count = len(intensity_table(filtering))
            intensity = (f"{count} eligible object/channel measurements. Inspect the executed "
                         "channel columns in Measurements or export Marker intensities.")
        except ValueError as error:
            intensity = str(error)
    marker = f"Marker intensity · {intensity}"
    return f"Cytoplasmic volume fraction · {occupancy}\n\n{marker}" if occupancy is not None else marker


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
