"""Bridge desktop project data to the validated legacy scientific contracts."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .config import validate_config
from .core import reconstruct_mntb_roi, validate_channel_configuration
from .normalization import mask_digest
from .z_correction import prepare_volumes, validate_options

if TYPE_CHECKING:
    from .project_state import SessionRevision


class ZCorrectionInputError(ValueError):
    """Applied correction settings or provenance require review."""


@dataclass(frozen=True)
class ScientificInput:
    """Validated namespace ready for the existing inference boundary."""

    namespace: dict[str, Any]
    provenance: dict[str, Any]


@dataclass(frozen=True, eq=False)
class ScientificInputSnapshot:
    """Capture the job on the GUI thread, sharing only the existing pixel arrays."""

    owner: SessionRevision
    scientific_role: str
    channel_index: int
    normalization_report: dict | None
    image_czyx: np.ndarray
    crop_mask_yx: np.ndarray | None
    _config: dict[str, Any]
    _provenance: dict[str, Any]
    corrected_measurements: dict[str, np.ndarray] | None = None

    def config(self) -> dict[str, Any]:
        return deepcopy(self._config)

    def provenance(self) -> dict[str, Any]:
        return deepcopy(self._provenance)


def correction_route(options, route):
    """Parameters that change this channel's pixels for one consumer."""
    if options is None:
        return None
    options = validate_options(options)
    if options[route]:
        return {k: v for k, v in options.items() if k not in ("measurement", "segmentation")}
    return None


def same_input_except_z_corrections(first, second):
    """Compare the complete remaining provenance, including any grid or ownership fields."""
    route_fields = {"z_corrections", "measurement_z_gain_sha256"}
    # Older checkpoints did not record the inclusion-mask digest.
    if "crop_mask_sha256" not in first or "crop_mask_sha256" not in second:
        route_fields.add("crop_mask_sha256")
    return ({k: v for k, v in first.items() if k not in route_fields}
            == {k: v for k, v in second.items() if k not in route_fields})


def measurement_config(state, executed, *, session=None):
    """Keep the executed inference contract and bind current measurement inputs by index."""
    config = validate_config(executed)
    names = {c.index: c.name for c in state.channels}
    primary = config["SEGMENTATION_CHANNEL"]
    source = next((c["index"] for c in config["CHANNELS"] if c["name"] == primary), None)
    current = state.legacy_z_corrections()
    if (source is None or source != (state.active_channel_index if session is None else session.source_channel_index)
            or correction_route(config["Z_CORRECTIONS"].get(primary), "segmentation")
            != correction_route(current.get(names[source]), "segmentation")):
        raise ValueError("Segmentation input changed. Rerun segmentation before measuring.")
    for channel in config["CHANNELS"]:
        channel["name"] = names[channel["index"]]
    config["SEGMENTATION_CHANNEL"] = names[source]
    config["Z_CORRECTIONS"] = current
    config["PERINUCLEAR_MARKERS"] = state.legacy_perinuclear_markers(session)
    return config


def validate_scientific_input(project_state, config: dict[str, Any], *, completed_result=None) -> dict[str, Any]:
    """Validate desktop state without loading Cellpose or transforming pixels."""
    validated = validate_config(config)
    dataset = project_state.working_dataset
    original = project_state.original_dataset
    if dataset is None or original is None:
        raise ValueError("A current working dataset is required.")

    image = np.asarray(dataset.data_czyx)
    if image.ndim != 4 or any(int(size) <= 0 for size in image.shape):
        raise ValueError("The working dataset must be a nonempty CZYX array.")
    if tuple(image.shape) != tuple(dataset.standardized_shape):
        raise ValueError("Working data dimensions do not match project metadata.")
    if Path(dataset.source_path) != Path(original.source_path):
        raise ValueError("The working dataset does not belong to the current project.")

    channels = validated["CHANNELS"]
    validate_channel_configuration(channels, validated["SEGMENTATION_CHANNEL"])
    if validated["SEGMENTATION_CHANNEL"] != project_state.segmentation_channel:
        raise ValueError("The configured source channel does not match the active session.")
    indexes = [int(item["index"]) for item in channels]
    if len(set(indexes)) != len(indexes) or any(
        index < 0 or index >= image.shape[0] for index in indexes
    ):
        raise ValueError(
            "Channel indexes must be unique and available in the working CZYX data."
        )
    state_records = {int(item.index): item.name for item in project_state.channels}
    if state_records != {int(item["index"]): item["name"] for item in channels}:
        raise ValueError("The scientific channel configuration is outdated for this project.")

    spacing = tuple(float(value) for value in project_state.voxel_spacing_zyx_um or ())
    if len(spacing) != 3 or not all(np.isfinite(value) and value > 0 for value in spacing):
        raise ValueError("Voxel spacing must contain positive finite Z, Y and X values.")
    configured_spacing = validated["VOXEL_SPACING_OVERRIDE_UM"]
    if configured_spacing is None or not np.allclose(configured_spacing, spacing):
        raise ValueError("Scientific calibration is outdated for the working dataset.")

    crop = project_state.crop_provenance
    crop_mask = project_state.roi_mask_yx
    if crop is None:
        if crop_mask is not None or tuple(project_state.working_offset_yx) != (0, 0):
            raise ValueError("Uncropped project state contains stale crop geometry.")
    else:
        if tuple(crop.cropped_shape_czyx) != tuple(image.shape):
            raise ValueError("Crop provenance does not match the working dataset.")
        if crop_mask is None or np.asarray(crop_mask).shape != image.shape[-2:]:
            raise ValueError("Crop inclusion mask does not match the working XY grid.")
        if not np.asarray(crop_mask, dtype=bool).any():
            raise ValueError("Crop inclusion mask is empty.")

    applied = set(project_state.z_correction_applied)
    if not applied.issubset(project_state.z_correction_options):
        raise ZCorrectionInputError("Applied Z-correction settings are incomplete.")
    if not applied.issubset(project_state.z_correction_reports):
        raise ZCorrectionInputError("Applied Z-correction reports are missing or outdated.")
    for index in applied:
        report = project_state.z_correction_reports[index]
        channel = next(item for item in project_state.channels if item.index == index)
        expected_report = {
            "source_path": str(original.source_path),
            "series_index": int(original.series_index),
            "working_shape_czyx": list(dataset.standardized_shape),
            "voxel_spacing_zyx_um": list(spacing),
            "working_offset_yx": list(project_state.working_offset_yx),
        }
        if (not project_state.z_report_matches_channel(report, index, channel.name)
                or any(report.get(key) != value for key, value in expected_report.items())):
            raise ZCorrectionInputError("Applied Z-correction provenance is missing or outdated.")
        if validate_options(report.get("options", {})) != validate_options(
            project_state.z_correction_options[index]
        ):
            raise ZCorrectionInputError("Applied Z-correction settings do not match their report.")
    expected_z = project_state.legacy_z_corrections()
    if validated["Z_CORRECTIONS"] != {
        name: validate_options(options) for name, options in expected_z.items()
    }:
        raise ZCorrectionInputError("Scientific Z-correction configuration is outdated.")

    normalization = project_state.normalization_configuration or {}
    mode = normalization.get("mode", "cellpose_default")
    # Pending preview edits can block a new run while the executed masks and
    # their normalization record remain valid for measurement and resume.
    recorded = (completed_result or {}).get("normalization_provenance")
    uses_recorded = recorded is not None and recorded == normalization.get("provenance")
    if mode not in {"cellpose_default", "disabled"} and not (project_state.normalization_is_current or uses_recorded):
        raise ValueError("Cellpose normalization configuration is outdated.")
    report = normalization.get("provenance") or {}
    if mode in {"percentile", "roi_fixed"}:
        primary = project_state.segmentation_channel
        correction = validated["Z_CORRECTIONS"].get(primary, {})
        corrected = correction.get("segmentation", False)
        route = "z_corrected" if corrected else "working_original"
        if (report.get("channel_index") != project_state.active_channel_index
                or report.get("input_source") != route
                or (corrected and correction_route((report.get("z_correction_provenance") or {}).get("options"), "segmentation")
                    != correction_route(correction, "segmentation"))):
            raise ValueError(f"Apply a normalization preview for {primary} using {route}.")
    if mode == "legacy_recorded" and project_state.active_session_id != "nuclear":
        raise ValueError("Select normalization for this session before running Cellpose.")
    expected_normalize = deepcopy(normalization.get("cellpose_normalize", True))
    if validated["CELLPOSE_NORMALIZE"] != expected_normalize:
        raise ValueError("Scientific Cellpose normalization configuration is outdated.")
    return validated


def capture_scientific_input(project_state, config: dict[str, Any], *, completed_result=None, measurement=False) -> ScientificInputSnapshot:
    validated = validate_scientific_input(project_state, config, completed_result=completed_result)
    crop_mask = project_state.roi_mask_yx
    normalization = project_state.normalization_configuration or {}
    report = normalization.get("provenance") if normalization.get("mode") in {"percentile", "roi_fixed"} else None
    provenance = scientific_input_provenance(project_state, validated)
    executed = (completed_result or {}).get("input_provenance") or {}
    if "segmentation_channel" in executed:
        provenance["segmentation_channel"] = executed["segmentation_channel"]
    if measurement:
        provenance["measurement_z_gain_sha256"] = {
            index: project_state.measurement_z_gain_sha256(index)
            for index in project_state.active_session.measured_channels(project_state.channels)
        }
    return ScientificInputSnapshot(
        owner=project_state.session_revision(),
        scientific_role=project_state.active_session.scientific_role,
        channel_index=project_state.active_channel_index,
        normalization_report=deepcopy(report),
        image_czyx=np.asarray(project_state.working_dataset.data_czyx),
        crop_mask_yx=None if crop_mask is None else np.asarray(crop_mask, dtype=bool),
        corrected_measurements=project_state.corrected_measurement_volumes() if measurement else None,
        _config=validated,
        _provenance=provenance,
    )


def prepare_scientific_input(project_state, config: dict[str, Any]) -> ScientificInput:
    """Prepare legacy inputs from the current CZYX data; never execute Cellpose."""
    return prepare_captured_scientific_input(capture_scientific_input(project_state, config))


def prepare_captured_scientific_input(snapshot: ScientificInputSnapshot) -> ScientificInput:
    """Perform pixel work using the captured inputs, without reading project state."""
    validated = snapshot.config()
    provenance = snapshot.provenance()
    image = snapshot.image_czyx
    spacing = provenance["voxel_spacing_zyx_um"]
    channels = validated["CHANNELS"]
    volumes = {item["name"]: image[int(item["index"])] for item in channels}
    segmentation = volumes[validated["SEGMENTATION_CHANNEL"]]
    roi = None
    if snapshot.scientific_role == "nuclear":
        roi = reconstruct_mntb_roi(image, validated["MNTB_ROI_MODE"])
        if roi.shape != segmentation.shape or not roi.any():
            raise ValueError(
                "The provisional scientific ROI is empty or incompatible with the working grid."
            )

    xy_spacing = float(np.mean(spacing[1:]))
    namespace = dict(validated)
    namespace.update(
        image_czyx=image,
        channel_volumes=volumes,
        segmentation_volume=segmentation,
        VOXEL_SPACING_UM=spacing,
        Z_SPACING_UM=spacing[0],
        Y_SPACING_UM=spacing[1],
        X_SPACING_UM=spacing[2],
        XY_SPACING_UM=xy_spacing,
        ANISOTROPY=float(spacing[0] / xy_spacing),
        mntb_roi=roi,
        roi_source="inferred_" + validated["MNTB_ROI_MODE"] if roi is not None else None,
        crop_inclusion_mask_yx=snapshot.crop_mask_yx,
    )
    if snapshot.corrected_measurements is None:
        prepare_volumes(namespace)
    else:
        namespace["channel_volumes"].update(snapshot.corrected_measurements)
    return ScientificInput(namespace=namespace, provenance=provenance)


def scientific_input_provenance(project_state, validated):
    """Describe the existing grid and executed settings without preparing pixels."""
    dataset = project_state.working_dataset
    crop = project_state.crop_provenance
    return {
        "source_path": str(dataset.source_path),
        "source_series": int(dataset.series_index),
        "working_shape_czyx": tuple(dataset.standardized_shape),
        "voxel_spacing_zyx_um": tuple(float(value) for value in project_state.voxel_spacing_zyx_um),
        "working_offset_yx": tuple(int(value) for value in project_state.working_offset_yx),
        "crop_type": None if crop is None else crop.selection_type,
        **({"crop_mask_sha256": mask_digest(project_state.roi_mask_yx)} if crop else {}),
        "segmentation_channel": validated["SEGMENTATION_CHANNEL"],
        "z_corrections": deepcopy(validated["Z_CORRECTIONS"]),
        "cellpose_normalize": deepcopy(validated["CELLPOSE_NORMALIZE"]),
    }
