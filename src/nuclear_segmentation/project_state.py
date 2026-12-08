"""Desktop project state, separate from workspace and analysis persistence."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from hashlib import sha256
import logging
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from uuid import UUID, uuid4

import numpy as np
from qtpy.QtCore import QObject, Signal

from .nuclear_pairs import NuclearPairs
from .multi_association import MultiAssociations
from .matching_pair import MATCHING_LAYER, MatchingPairContext


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelDescriptor:
    index: int
    original_name: str
    name: str
    role: str = "measurement"
    colormap: str = "gray"
    visible: bool = True


@dataclass(frozen=True)
class ImportedDataset:
    source_path: Path
    source_format: str
    series_index: int
    series_identifier: str
    series_name: str
    reported_axes: str
    reported_shape: tuple[int, ...]
    standardized_shape: tuple[int, int, int, int]
    dtype: str
    data_czyx: np.ndarray
    voxel_spacing_zyx_um: tuple[float, float, float]
    calibration_source: str
    channels: tuple[ChannelDescriptor, ...]
    time_index: int = 0
    acquisition_metadata: dict[str, Any] = field(default_factory=dict)
    source_sha256: str | None = None
    axes_override: str | None = None

    @property
    def source_filename(self) -> str:
        return self.source_path.name


@dataclass(frozen=True)
class CropProvenance:
    original_shape_czyx: tuple[int, int, int, int]
    cropped_shape_czyx: tuple[int, int, int, int]
    bounding_box_y0_y1_x0_x1: tuple[int, int, int, int]
    selection_vertices_yx: tuple[tuple[float, float], ...]
    voxel_spacing_zyx_um: tuple[float, float, float]
    spatial_offset_yx_um: tuple[float, float]
    selection_type: str
    cropped_vertices_yx: tuple[tuple[float, float], ...]
    original_vertices_yx_um: tuple[tuple[float, float], ...]
    roi_mask_shape_yx: tuple[int, int]
    roi_pixel_count: int
    roi_area_um2: float

def _crop_physical_geometry(spacing, bounds, vertices, pixel_count):
    _, y_step, x_step = spacing
    y0, _, x0, _ = bounds
    return {
        "voxel_spacing_zyx_um": spacing,
        "spatial_offset_yx_um": (y0 * y_step, x0 * x_step),
        "original_vertices_yx_um": tuple((y * y_step, x * x_step) for y, x in vertices),
        "roi_area_um2": pixel_count * y_step * x_step,
    }


@dataclass
class SegmentationSession:
    """Scientific records and editable controls for one segmentation."""

    _session_id: str = field(default="nuclear", repr=False)
    display_name: str = "Nuclear"
    scientific_role: str = "nuclear"
    configured_channel_index: int | None = None
    segmentation_settings: dict[str, Any] | None = None
    normalization_settings: dict[str, Any] | None = None
    normalization_configuration: dict[str, Any] | None = None
    normalized_volume: tuple | None = field(default=None, repr=False, compare=False)
    normalization_is_current: bool = False
    filter_controls: dict[str, Any] | None = None
    intensity_controls: dict | None = None
    display_state: dict = field(default_factory=dict)
    roi_grid_compatible: bool = True
    legacy_import: dict[str, Any] | None = None
    input_revision: int = 0
    geometry_revision: int = 0
    pending_geometry_revision: int | None = None
    measurement_error: str | None = None
    measurement_revision: int = 0
    segmentation_result: dict[str, Any] | None = None
    segmentation_is_current: bool = False
    filtering_result: dict[str, Any] | None = None
    filtering_is_current: bool = False
    perinuclear_markers: list[dict[str, Any]] = field(default_factory=list)
    scientific_roi: np.ndarray | None = None
    scientific_roi_reviewed: bool = False
    scientific_roi_provenance: dict[str, Any] | None = None
    quantification_result: dict[str, Any] | None = None
    quantification_is_current: bool = False

    segmentation_invalidation_reason: str | None = None
    measurement_invalidation_reason: str | None = None

    @property
    def outdated_segmentation_status(self):
        reason = self.segmentation_invalidation_reason or "saved inputs require validation"
        action = "Rerun segmentation."
        if (self.segmentation_result or {}).get("edit_history"):
            action = "Save a project copy to keep the edit history before rerunning segmentation."
        return f"Segmentation outdated — {reason}. {action}"

    def measured_channels(self, channels):
        config = (self.segmentation_result or {}).get("scientific_config") or {}
        records = config.get("CHANNELS")
        measured = ({c.index for c in channels} if records is None else
                    {c["index"] for c in records if c.get("measure", True)})
        if self.scientific_role == "nuclear":
            measured.update(m["channel_index"] for m in self.perinuclear_markers if m["enabled"])
        return measured

    @property
    def session_id(self) -> str:
        return self._session_id

    def executed_source_channel(self, indexes):
        result = self.segmentation_result or {}
        config = result.get("scientific_config") or {}
        provenance = result.get("input_provenance") or {}
        primary = config.get("SEGMENTATION_CHANNEL")
        candidates = [item["index"] for item in config.get("CHANNELS", ())
                      if item.get("name") == primary and type(item.get("index")) is int]
        if (primary is not None and len(candidates) == 1 and candidates[0] in indexes
                and provenance.get("segmentation_channel") == primary
                and result.get("segmentation_channel", primary) == primary):
            return candidates[0]
        return None

    @property
    def source_channel_index(self) -> int | None:
        return self.configured_channel_index


@dataclass(frozen=True)
class SessionRevision:
    project_id: UUID
    session_id: str
    input_revision: int
    geometry_revision: int


@dataclass(frozen=True)
class MaskIdentity:
    project_id: UUID
    session_id: str
    geometry_revision: int
    label_id: int


def _session_property(name):
    """Route existing workspace fields to the explicitly active session."""
    return property(
        lambda state: getattr(state.active_session, name),
        lambda state, value: setattr(state.active_session, name, value),
    )


class ProjectState(QObject):
    """Own the shared image grid and independent analysis sessions."""

    sessions_changed = Signal()
    session_removed = Signal(object)
    inactive_session_validity_changed = Signal(str)
    matching_selection_changed = Signal()
    nuclear_association_changed = Signal()
    multi_association_changed = Signal()
    matching_result_changed = Signal()
    association_review_changed = Signal()
    active_session_about_to_change = Signal()
    active_session_changed = Signal()
    changed = Signal(object)
    import_status_changed = Signal(str)
    channels_changed = Signal(object)
    scientific_channels_changed = Signal()
    calibration_changed = Signal(object, str)
    normalization_changed = Signal(object, bool)
    normalization_roi_changed = Signal(object)
    z_correction_changed = Signal(object)
    segmentation_result_changed = Signal(object, bool)
    filtering_result_changed = Signal(object, bool)
    perinuclear_markers_changed = Signal(object)
    geometry_committed = Signal()
    scientific_roi_changed = Signal(object, bool)
    quantification_result_changed = Signal(object, bool)

    normalization_configuration = _session_property("normalization_configuration")
    normalization_is_current = _session_property("normalization_is_current")
    legacy_import = _session_property("legacy_import")
    segmentation_is_current = _session_property("segmentation_is_current")
    filtering_result = _session_property("filtering_result")
    filtering_is_current = _session_property("filtering_is_current")
    perinuclear_markers = _session_property("perinuclear_markers")
    scientific_roi = _session_property("scientific_roi")
    scientific_roi_reviewed = _session_property("scientific_roi_reviewed")
    scientific_roi_provenance = _session_property("scientific_roi_provenance")
    quantification_result = _session_property("quantification_result")
    quantification_is_current = _session_property("quantification_is_current")

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._project_id = uuid4()
        self._reset_sessions()
        self.dataset: ImportedDataset | None = None
        self.original_dataset: ImportedDataset | None = None
        self.working_dataset: ImportedDataset | None = None
        self.crop_provenance: CropProvenance | None = None
        self.roi_mask_yx: np.ndarray | None = None
        self.working_offset_yx = (0, 0)
        self.analysis_mode = "segment"
        self.import_status = "No image loaded"
        self.voxel_spacing_zyx_um = None
        self.calibration_source = None
        self.channels: list[ChannelDescriptor] = []
        self.segmentation_channel_index: int | None = None
        self.normalization_preview: dict[str, Any] | None = None
        self.normalization_roi_mask_yx: np.ndarray | None = None
        self.normalization_roi_vertices_yx: tuple[tuple[float, float], ...] = ()
        self.normalization_roi_provenance: dict[str, Any] | None = None
        self._measurement_volumes = {}
        self._z_preview_volumes = {}
        self.z_correction_options: dict[int, dict[str, Any]] = {}
        self.z_correction_reports: dict[int, dict[str, Any]] = {}
        self.z_correction_applied: set[int] = set()
        self.z_correction_pending: dict[int, dict[str, Any]] = {}
        self.restoring_project = False
        for signal in (self.sessions_changed, self.channels_changed, self.segmentation_result_changed,
                       self.filtering_result_changed, self.inactive_session_validity_changed,
                       self.calibration_changed):
            signal.connect(self._matching_inputs_changed)

    def _matching_inputs_changed(self, *args):
        self.matching_pair.reconcile()

    def _replace_matching_pair(self):
        previous = getattr(self, "matching_pair", None)
        if previous is not None:
            previous.discard_results()
        self.matching_pair = MatchingPairContext(self)
        self.nuclear_pairs = NuclearPairs(self)
        self.multi = MultiAssociations(self)

    def _reset_sessions(self) -> None:
        self._sessions = {"nuclear": SegmentationSession()}
        self._active_session_id = "nuclear"
        self._replace_matching_pair()

    @property
    def sessions(self) -> Mapping[str, SegmentationSession]:
        return MappingProxyType(self._sessions)

    @property
    def active_session_id(self) -> str:
        return self._active_session_id

    @property
    def active_session(self) -> SegmentationSession:
        return self._sessions[self.active_session_id]

    @property
    def nuclear_session(self) -> SegmentationSession:
        return self._sessions["nuclear"]

    def restore_sessions(
        self, sessions: Mapping[str, SegmentationSession], active_session_id: str
    ) -> None:
        self._sessions = dict(sessions)
        self._active_session_id = active_session_id
        self._replace_matching_pair()
        self.sessions_changed.emit()

    @staticmethod
    def _session_name(name) -> str:
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError("Enter a session name of 1 to 80 characters.")
        return name.strip()

    def create_session(
        self, name: str, *, scientific_role: str = "nuclear", channel_index: int | None = None
    ) -> SegmentationSession:
        if not self.dataset_ready:
            raise ValueError("Load an image before creating a segmentation session.")
        if scientific_role not in {"nuclear", "cytoplasmic"}:
            raise ValueError("Unsupported scientific session role.")
        if channel_index is None:
            channel_index = self.segmentation_channel_index
        if type(channel_index) is not int or channel_index not in {channel.index for channel in self.channels}:
            raise ValueError("Select a source channel from the project image.")
        session = SegmentationSession(uuid4().hex, self._session_name(name),
                                      scientific_role, channel_index)
        session.display_state["channels"] = {c.index: c.visible for c in self.channels}
        self._sessions[session.session_id] = session
        self.sessions_changed.emit()
        return session

    def set_session_source_channel(self, session_id: str, index: int) -> None:
        if type(index) is not int or index not in {channel.index for channel in self.channels}:
            raise ValueError("Select a source channel from the project image.")
        session = self._sessions[session_id]
        previous = session.configured_channel_index
        if previous == index:
            return
        session.configured_channel_index = index
        session.normalization_is_current = False
        names = {channel.index: channel.name for channel in self.channels}
        self._invalidate_session(
            session, f"segmentation source channel changed from {names.get(previous, 'unresolved')} to {names[index]}",
            masks=True, operation="change session source channel",
        )
        if session is self.active_session:
            self.scientific_channels_changed.emit()
        self.sessions_changed.emit()

    def rename_session(self, session_id: str, name: str) -> None:
        session = self._sessions[session_id]
        name = self._session_name(name)
        if name != session.display_name:
            session.display_name = name
            self.sessions_changed.emit()

    def select_session(self, session_id: str) -> None:
        if session_id not in self._sessions:
            raise ValueError("Unknown segmentation session.")
        if session_id != self.active_session_id:
            self._change_active_session(session_id)

    def _change_active_session(self, session_id, before_publish=None):
        self.active_session_about_to_change.emit()
        self._active_session_id = session_id
        if before_publish is not None:
            before_publish()
        self.active_session_changed.emit()

    def _remove_session(self, confirmed, replacement, associations):
        def apply():
            associations.apply()
            del self._sessions[confirmed.identity]

        if replacement is None:
            apply()
        else:
            self._change_active_session(replacement, before_publish=apply)
        self.session_removed.emit(confirmed)
        associations.notify()
        self.sessions_changed.emit()

    def mask_identity(self, label_id: int) -> MaskIdentity:
        session = self.active_session
        return MaskIdentity(self._project_id, session.session_id, session.geometry_revision, int(label_id))

    def mask_layer_metadata(self) -> dict[str, Any]:
        session = self.active_session
        return {
            "project_id": self._project_id.hex,
            "session_id": session.session_id,
            "geometry_revision": session.geometry_revision,
            "mask_type": session.scientific_role,
        }

    def owns_mask_layer(self, layer) -> bool:
        metadata = getattr(layer, "metadata", {}) or {}
        return not metadata.get(MATCHING_LAYER) and all(
            metadata.get(key) == value for key, value in self.mask_layer_metadata().items()
        )

    def session_revision(self, session_id: str | None = None) -> SessionRevision:
        session = self.active_session if session_id is None else self._sessions[session_id]
        return SessionRevision(
            self._project_id, session.session_id,
            session.input_revision, session.geometry_revision,
        )

    @property
    def segmentation_result(self) -> dict[str, Any] | None:
        return self.active_session.segmentation_result

    @segmentation_result.setter
    def segmentation_result(self, value: dict[str, Any] | None) -> None:
        session = self.active_session
        if session.segmentation_result is not value:
            session.geometry_revision += 1
        session.segmentation_result = value

    @property
    def geometry_pending(self):
        session = self.active_session
        return (self.segmentation_is_current and self.segmentation_result is not None
                and session.pending_geometry_revision == session.geometry_revision)

    @property
    def provisional_ids(self):
        if (self.segmentation_is_current and not self.filtering_is_current
                and self.active_session.measurement_invalidation_reason and self.filtering_result
                and self.filtering_result.get("geometry_revision") == self.active_session.geometry_revision
                and not self.filtering_result.get("incompatible_settings")):
            return self.filtering_result["retained_ids"]
        if self.geometry_pending and not self.filtering_is_current:
            history = self.segmentation_result.get("edit_history", ())
            if history:
                return history[-1].get("reviewed_ids")
        return None

    @property
    def proofreading_ids(self):
        if self.filtering_is_current:
            return self.filtering_result["retained_ids"]
        return self.provisional_ids

    @property
    def dataset_ready(self) -> bool:
        return self.dataset is not None

    def set_import_status(self, status: str) -> None:
        self.import_status = str(status)
        self.import_status_changed.emit(self.import_status)

    def set_dataset(self, dataset: ImportedDataset) -> None:
        self.invalidate_z_corrections(grid_changed=True, emit=False)
        self._project_id = uuid4()
        self.clear_segmentation_result()
        self._reset_sessions()
        self.dataset = dataset
        self.original_dataset = dataset
        self.working_dataset = dataset
        self.crop_provenance = None
        self.roi_mask_yx = None
        self.working_offset_yx = (0, 0)
        self.voxel_spacing_zyx_um = dataset.voxel_spacing_zyx_um
        self.calibration_source = dataset.calibration_source
        self.channels = list(dataset.channels)
        from .config import defaults

        channel_indexes = {channel.name: int(channel.index) for channel in self.channels}
        self.perinuclear_markers = [
            {
                "channel_index": channel_indexes[item["name"]],
                "enabled": bool(item.get("enabled", True)),
                "ring_inner_um": float(item.get("ring_inner_um", 0.5)),
                "ring_outer_um": float(item.get("ring_outer_um", 3.0)),
                "pixel_threshold": item.get("pixel_threshold"),
                "initial_min_positive_fraction": float(
                    item.get("initial_min_positive_fraction", 0.0)
                ),
            }
            for item in defaults()["PERINUCLEAR_MARKERS"]
            if item["name"] in channel_indexes
        ]
        self.segmentation_channel_index = next(
            (
                channel.index
                for channel in self.channels
                if channel.role == "segmentation"
            ),
            self.channels[0].index if self.channels else None,
        )
        self.nuclear_session.configured_channel_index = self.segmentation_channel_index
        self.reset_normalization(emit=False)
        self.clear_normalization_roi(emit=False)
        self.reset_all_z_corrections(emit=False)
        self.set_import_status("Dataset ready")
        self.sessions_changed.emit()
        self.changed.emit(dataset)
        self.channels_changed.emit(tuple(self.channels))
        self.perinuclear_markers_changed.emit(
            tuple(dict(item) for item in self.perinuclear_markers)
        )

    def crop_unchanged(self, bounding_box, roi_mask_yx, selection_type) -> bool:
        crop = self.crop_provenance
        if (crop is None or crop.bounding_box_y0_y1_x0_x1 != tuple(bounding_box)
                or crop.selection_type != selection_type):
            return False
        if roi_mask_yx is None:
            return bool(self.roi_mask_yx.all())
        return np.array_equal(self.roi_mask_yx, roi_mask_yx)

    def shared_spatial_impact(self) -> list[str]:
        impact = []
        for session in self.sessions.values():
            results = [label for value, label in (
                (session.segmentation_is_current, "segmentation"),
                (session.filtering_is_current, "measurements and filtering"),
                (session.quantification_is_current, "density"),
                (session.normalization_is_current, "applied normalization"),
            ) if value]
            if results:
                impact.append(f"{session.display_name}: {', '.join(results)}")
        matching = self.matching_pair.current_result
        if matching is not None:
            names = [self.sessions[self.matching_pair.session_id(role)].display_name
                     for role in ("nuclear", "cytoplasmic")]
            impact.append(f"{' and '.join(names)}: matching and matched quantification")
        impact.extend(self.nuclear_pairs.affected_descriptions(self.sessions))
        if self.z_correction_applied:
            names = [c.name for c in self.channels if c.index in self.z_correction_applied]
            impact.append(f"Applied Z correction: {', '.join(names)}")
        return impact

    def apply_crop(
        self,
        bounding_box,
        selection_vertices,
        roi_mask_yx=None,
        selection_type="rectangle",
    ) -> ImportedDataset:
        from .projection_crop import crop_czyx, masked_crop_czyx

        if self.original_dataset is None:
            raise ValueError("Load a dataset before applying a crop.")
        bounds = tuple(int(value) for value in bounding_box)
        if self.crop_unchanged(bounds, roi_mask_yx, selection_type):
            return self.working_dataset
        y0, y1, x0, x1 = bounds
        rectangular = crop_czyx(self.original_dataset.data_czyx, (y0, y1, x0, x1))
        if roi_mask_yx is None:
            roi_mask = np.ones(rectangular.shape[-2:], dtype=bool)
            cropped = rectangular
        else:
            roi_mask = np.asarray(roi_mask_yx, dtype=bool)
            cropped = masked_crop_czyx(
                self.original_dataset.data_czyx,
                (y0, y1, x0, x1),
                roi_mask,
            )
        spacing = tuple(self.voxel_spacing_zyx_um)
        vertices = tuple(
            (float(vertex[0]), float(vertex[1])) for vertex in selection_vertices
        )
        cropped_vertices = tuple((y - y0, x - x0) for y, x in vertices)
        pixel_count = int(np.count_nonzero(roi_mask))
        provenance = CropProvenance(
            original_shape_czyx=self.original_dataset.standardized_shape,
            cropped_shape_czyx=tuple(int(value) for value in cropped.shape),
            bounding_box_y0_y1_x0_x1=(y0, y1, x0, x1),
            selection_vertices_yx=vertices,
            selection_type=str(selection_type),
            cropped_vertices_yx=cropped_vertices,
            roi_mask_shape_yx=tuple(int(value) for value in roi_mask.shape),
            roi_pixel_count=pixel_count,
            **_crop_physical_geometry(spacing, bounds, vertices, pixel_count),
        )
        metadata = dict(self.original_dataset.acquisition_metadata)
        metadata["crop"] = {
            "bounding_box_y0_y1_x0_x1": list(provenance.bounding_box_y0_y1_x0_x1),
            "selection_vertices_yx": [list(vertex) for vertex in provenance.selection_vertices_yx],
            "original_shape_czyx": list(provenance.original_shape_czyx),
            "cropped_shape_czyx": list(provenance.cropped_shape_czyx),
            "spatial_offset_yx_um": list(provenance.spatial_offset_yx_um),
            "selection_type": provenance.selection_type,
            "cropped_vertices_yx": [list(vertex) for vertex in cropped_vertices],
            "original_vertices_yx_um": [list(vertex) for vertex in provenance.original_vertices_yx_um],
            "roi_mask_shape_yx": list(provenance.roi_mask_shape_yx),
            "roi_pixel_count": provenance.roi_pixel_count,
            "roi_area_um2": provenance.roi_area_um2,
        }
        self.working_dataset = replace(
            self.original_dataset,
            data_czyx=cropped,
            standardized_shape=provenance.cropped_shape_czyx,
            voxel_spacing_zyx_um=spacing,
            calibration_source=str(self.calibration_source),
            acquisition_metadata=metadata,
        )
        self.dataset = self.working_dataset
        self.working_offset_yx = (y0, x0)
        self.crop_provenance = provenance
        self.roi_mask_yx = np.array(roi_mask, copy=True)
        self.invalidate_segmentation(reason="working crop changed", operation="apply shared working crop")
        self.invalidate_normalization()
        self.invalidate_z_corrections(grid_changed=True)
        return self.working_dataset

    def reset_crop(self) -> ImportedDataset:
        if self.original_dataset is None:
            raise ValueError("No original dataset is available.")
        if self.crop_provenance is None:
            return self.working_dataset
        self.working_dataset = self.original_dataset
        if (self.original_dataset.voxel_spacing_zyx_um != self.voxel_spacing_zyx_um
                or self.original_dataset.calibration_source != self.calibration_source):
            self.working_dataset = replace(
                self.original_dataset, voxel_spacing_zyx_um=self.voxel_spacing_zyx_um,
                calibration_source=self.calibration_source,
            )
        self.dataset = self.working_dataset
        self.crop_provenance = None
        self.roi_mask_yx = None
        self.working_offset_yx = (0, 0)
        self.invalidate_segmentation(reason="working crop changed", operation="reset shared working crop")
        self.invalidate_normalization()
        self.invalidate_z_corrections(grid_changed=True)
        return self.working_dataset

    def set_normalization_preview(self, report: dict[str, Any]) -> None:
        self.normalization_preview = dict(report)
        self.normalization_is_current = False
        self.normalization_changed.emit(self.normalization_preview, False)

    def apply_normalization(self, configuration: dict[str, Any]) -> None:
        changed = self.normalization_configuration != configuration
        self.normalization_configuration = dict(configuration)
        self.normalization_is_current = True
        if changed:
            self.invalidate_segmentation(active_only=True, reason="applied normalization changed")
        self.normalization_changed.emit(self.normalization_configuration, True)

    def invalidate_normalization(self, *, active_only=False) -> None:
        if not active_only:
            for session in self.sessions.values():
                session.normalization_is_current = False
                session.normalized_volume = None
        self.active_session.normalized_volume = None
        if self.normalization_preview is None and self.normalization_configuration is None:
            return
        self.normalization_preview = None
        self.normalization_is_current = False
        self.normalization_changed.emit(self.normalization_configuration, False)

    def reset_normalization(self, *, emit: bool = True) -> None:
        self.active_session.normalized_volume = None
        previous = self.normalization_configuration
        self.normalization_configuration = {
            "mode": "cellpose_default",
            "cellpose_normalize": True,
        }
        self.normalization_preview = None
        self.normalization_is_current = False
        if previous != self.normalization_configuration:
            self.invalidate_segmentation(active_only=True, reason="normalization reset")
        if emit:
            self.normalization_changed.emit(self.normalization_configuration, False)

    def set_normalization_roi(
        self, mask_yx, vertices_yx, provenance: dict[str, Any]
    ) -> None:
        if self.original_dataset is None:
            raise ValueError("Load a dataset before defining a normalization ROI.")
        mask = np.asarray(mask_yx, dtype=bool)
        expected = self.original_dataset.data_czyx.shape[-2:]
        if mask.shape != expected or not mask.any():
            raise ValueError(
                f"Normalization ROI mask must be nonempty with shape {expected}."
            )
        self.normalization_roi_mask_yx = np.array(mask, copy=True)
        self.normalization_roi_vertices_yx = tuple(
            (float(y), float(x)) for y, x in vertices_yx
        )
        self.normalization_roi_provenance = dict(provenance)
        self.invalidate_normalization(active_only=True)
        self.normalization_roi_changed.emit(self.normalization_roi_provenance)

    def clear_normalization_roi(self, *, emit: bool = True) -> None:
        self.normalization_roi_mask_yx = None
        self.normalization_roi_vertices_yx = ()
        self.normalization_roi_provenance = None
        self.invalidate_normalization(active_only=True)
        if emit:
            self.normalization_roi_changed.emit(None)

    def set_z_correction_preview(
        self, channel_index: int, options: dict[str, Any], report: dict[str, Any], *, pixels=None
    ) -> None:
        index = int(channel_index)
        preview = dict(report, options=dict(options))
        if index in self.z_correction_applied:
            self.z_correction_pending[index] = preview
        else:
            self.z_correction_options[index] = dict(options)
            self.z_correction_reports[index] = preview
        self._z_preview_volumes.pop(index, None)
        if pixels is not None:
            pixels.setflags(write=False)
            self._z_preview_volumes[index] = pixels
        self.z_correction_changed.emit(index)

    def discard_z_correction_previews(self, indexes):
        for index in indexes:
            self._z_preview_volumes.pop(index, None)
            self.z_correction_pending.pop(index, None)
            if index not in self.z_correction_applied:
                self.z_correction_reports.pop(index, None)
                self.z_correction_options.pop(index, None)
        self.z_correction_changed.emit(None)

    def z_preview_report(self, index):
        return self.z_correction_pending.get(index, self.z_correction_reports.get(index))

    def measurement_z_gain_sha256(self, index):
        if index in self.z_correction_applied and self.z_correction_options[index]["measurement"]:
            gains = np.asarray(self.z_correction_reports[index]["gain"], dtype="<f4")
            return sha256(gains.tobytes()).hexdigest()
        return None

    def published_z_volumes(self):
        """Return applied fluorescence on the working grid, including restored corrections."""
        return {channel.index: self.published_z_volume(channel) for channel in self.channels
                if channel.index in self.z_correction_applied}

    def published_z_volume(self, channel):
        """Reuse applied pixels or reconstruct them from the saved gain profile."""
        index = channel.index
        if index not in self._measurement_volumes:
            source = self.working_dataset.data_czyx[index]
            gains = np.asarray(self.z_correction_reports[index].get("gain"), dtype=np.float32)
            if gains.shape != (len(source),) or not np.isfinite(gains).all() or (gains <= 0).any():
                raise ValueError(f"Missing or invalid saved Z gains for {channel.name}.")
            pixels = source.astype(np.float32, copy=True)
            pixels *= gains[:, None, None]
            if not np.isfinite(pixels).all():
                raise ValueError(f"Invalid corrected intensities for {channel.name}.")
            pixels.setflags(write=False)
            self._measurement_volumes[index] = pixels
        return self._measurement_volumes[index]

    def corrected_measurement_volumes(self):
        """Reuse applied scientific pixels. Older checkpoints can carry just the plane gains."""
        return {channel.name: self.published_z_volume(channel) for channel in self.channels
                if channel.index in self.z_correction_applied and self.z_correction_options[channel.index]["measurement"]}

    def apply_z_corrections(self, channel_indexes) -> None:
        indexes = {int(index) for index in channel_indexes}
        if not indexes or not indexes.issubset(self.z_correction_reports):
            raise ValueError("Calculate current Z-correction previews before applying.")
        previous = self._applied_routes()
        for index in indexes:
            replacement = self.z_correction_pending.pop(index, None)
            if replacement is not None:
                self.z_correction_reports[index] = replacement
                self.z_correction_options[index] = dict(replacement["options"])
                self._measurement_volumes.pop(index, None)
            pixels = self._z_preview_volumes.pop(index, None)
            if pixels is not None:
                self._measurement_volumes[index] = pixels
        self.z_correction_applied.update(indexes)
        self._invalidate_changed_routes(previous, "apply Z correction")
        self.z_correction_changed.emit(tuple(sorted(indexes)))

    def reset_z_corrections(self, channel_indexes, *, emit: bool = True) -> None:
        previous = self._applied_routes()
        for index in tuple(int(value) for value in channel_indexes):
            self._measurement_volumes.pop(index, None)
            self.z_correction_options.pop(index, None)
            self.z_correction_reports.pop(index, None)
            self.z_correction_pending.pop(index, None)
            self._z_preview_volumes.pop(index, None)
            self.z_correction_applied.discard(index)
        self._invalidate_changed_routes(previous, "reset selected Z corrections")
        if emit:
            self.z_correction_changed.emit(None)

    def reset_all_z_corrections(self, *, emit: bool = True) -> None:
        previous = self._applied_routes()
        self.z_correction_options = {}
        self._measurement_volumes.clear()
        self._z_preview_volumes.clear()
        self.z_correction_reports = {}
        self.z_correction_pending.clear()
        self.z_correction_applied = set()
        self._invalidate_changed_routes(previous, "reset all Z corrections")
        if emit:
            self.z_correction_changed.emit(None)

    def invalidate_z_corrections(self, *, grid_changed=False, emit=True) -> None:
        if not self.z_correction_reports and not self.z_correction_applied:
            return
        previous = {} if grid_changed else self._applied_routes()
        self._measurement_volumes.clear()
        self._z_preview_volumes.clear()
        self.z_correction_reports = {}
        self.z_correction_pending.clear()
        self.z_correction_applied = set()
        if not grid_changed:
            self._invalidate_changed_routes(previous, "invalidate Z corrections")
        if emit:
            self.z_correction_changed.emit(None)

    @staticmethod
    def z_report_matches_channel(report, index, name):
        return (report.get("channel_index", index) == index
                and report.get("current_channel_name", report.get("channel_name_at_calculation")) == name)

    @staticmethod
    def _correction_routes(options, report):
        from .scientific_input import correction_route

        segmentation = correction_route(options, "segmentation")
        measurement = correction_route(options, "measurement")
        # Segmentation recomputes from its configured options. Measurements
        # reuse the applied float32 gains, including gains saved by older versions.
        gains = () if measurement is None else tuple(np.asarray(report.get("gain", ()), dtype=np.float32).reshape(-1))
        return segmentation, (measurement, gains) if measurement is not None else None

    def _applied_routes(self):
        default = {"segmentation": True, "measurement": True}
        return {i: self._correction_routes(self.z_correction_options.get(i, default),
                                           self.z_correction_reports.get(i, {}))
                for i in self.z_correction_applied}

    def _changed_correction_consumers(self, previous, current):
        changed = [
            {i for i in previous.keys() | current.keys()
             if previous.get(i, (None, None))[route] != current.get(i, (None, None))[route]}
            for route in (0, 1)
        ]
        if not any(changed):
            return
        for session in self.sessions.values():
            primary = session.configured_channel_index
            if primary in changed[0]:
                yield session, True, [primary]
            else:
                affected = sorted(changed[1] & session.measured_channels(self.channels))
                if affected:
                    yield session, False, affected

    def z_correction_impact(self, indexes, *, reset):
        previous = self._applied_routes()
        proposed = dict(previous)
        for index in indexes:
            if reset:
                proposed.pop(index, None)
            else:
                preview = self.z_preview_report(index)
                if preview is not None:
                    proposed[index] = self._correction_routes(preview["options"], preview)
        impact = []
        affected = set()
        for session, masks, _ in self._changed_correction_consumers(previous, proposed):
            results = []
            if masks and session.segmentation_is_current:
                results.append("segmentation")
            if session.filtering_is_current:
                results.append("measurements and filtering")
            if session.quantification_is_current:
                results.append("density")
            if results:
                affected.add(session.session_id)
                impact.append(f"{session.display_name}: {', '.join(results)}")
        pair = self.matching_pair
        if pair.current_result is not None and any(
            pair.session_id(role) in affected for role in ("nuclear", "cytoplasmic")
        ):
            impact.append("Selected nuclear–cytoplasmic pair: matching and matched quantification")
        impact.extend(self.nuclear_pairs.affected_descriptions(affected))
        return impact

    def _invalidate_changed_routes(self, previous, operation):
        names = {c.index: c.name for c in self.channels}
        for session, masks, indexes in self._changed_correction_consumers(previous, self._applied_routes()):
            channels = ", ".join(names[i] for i in indexes)
            if masks:
                session.normalization_is_current = False
                reason = f"{channels} segmentation correction changed"
            else:
                reason = f"{channels} measurement correction changed"
            self._invalidate_session(session, f"{reason} ({operation})", masks=masks, operation=operation)

    def legacy_z_corrections(self) -> dict[str, dict[str, Any]]:
        """Resolve stable channel indexes to the legacy name-keyed contract."""
        records = {}
        for index in sorted(self.z_correction_applied):
            channel = next((item for item in self.channels if item.index == index), None)
            if channel is not None and index in self.z_correction_options:
                records[channel.name] = dict(self.z_correction_options[index])
        return records

    def clear_project(self) -> None:
        self.invalidate_z_corrections(grid_changed=True, emit=False)
        self._project_id = uuid4()
        self.clear_segmentation_result(emit=False)
        self._reset_sessions()
        self.dataset = None
        self.original_dataset = None
        self.working_dataset = None
        self.crop_provenance = None
        self.roi_mask_yx = None
        self.working_offset_yx = (0, 0)
        self.voxel_spacing_zyx_um = None
        self.calibration_source = None
        self.channels = []
        self.segmentation_channel_index = None
        self.normalization_configuration = None
        self.normalization_preview = None
        self.normalization_is_current = False
        self.normalization_roi_mask_yx = None
        self.normalization_roi_vertices_yx = ()
        self.normalization_roi_provenance = None
        self.reset_all_z_corrections(emit=False)
        self.set_import_status("No image loaded")
        self.channels_changed.emit(())
        self.perinuclear_markers_changed.emit(())
        self.scientific_roi_changed.emit(None, False)
        self.quantification_result_changed.emit(None, False)
        self.normalization_changed.emit(None, False)
        self.normalization_roi_changed.emit(None)
        self.z_correction_changed.emit(None)
        self.segmentation_result_changed.emit(None, False)
        self.sessions_changed.emit()
        self.changed.emit(None)

    @staticmethod
    def validated_spacing(spacing):
        values = tuple(float(value) for value in spacing)
        if len(values) != 3 or not all(
            np.isfinite(value) and value > 0 for value in values
        ):
            raise ValueError("Calibration must contain positive finite Z/Y/X values.")
        return values

    def set_calibration(self, spacing, source: str = "manual override") -> None:
        values = self.validated_spacing(spacing)
        changed = self.voxel_spacing_zyx_um != values
        self.voxel_spacing_zyx_um = values
        self.calibration_source = str(source)
        if self.working_dataset is not None and (
            self.working_dataset.voxel_spacing_zyx_um != values
            or self.working_dataset.calibration_source != self.calibration_source
        ):
            metadata = self.working_dataset.acquisition_metadata
            if changed and self.crop_provenance is not None:
                previous = self.crop_provenance
                crop = replace(previous, **_crop_physical_geometry(
                    values, previous.bounding_box_y0_y1_x0_x1, previous.selection_vertices_yx,
                    previous.roi_pixel_count,
                ))
                self.crop_provenance = crop
                metadata = dict(metadata, crop=dict(
                    metadata["crop"], spatial_offset_yx_um=list(crop.spatial_offset_yx_um),
                    original_vertices_yx_um=[list(vertex) for vertex in crop.original_vertices_yx_um],
                    roi_area_um2=crop.roi_area_um2,
                ))
            self.working_dataset = replace(
                self.working_dataset, voxel_spacing_zyx_um=values,
                calibration_source=self.calibration_source, acquisition_metadata=metadata,
            )
            self.dataset = self.working_dataset
        if changed:
            self.invalidate_segmentation(reason="voxel calibration changed", operation="apply shared voxel calibration")
            self.invalidate_z_corrections(grid_changed=True)
            self.invalidate_normalization()
            self.calibration_changed.emit(values, self.calibration_source)

    def update_channel(self, index: int, **changes) -> None:
        position = next(
            (i for i, channel in enumerate(self.channels) if channel.index == index),
            None,
        )
        if position is None:
            raise ValueError(f"Unknown channel index: {index}")
        current = self.channels[position]
        if "name" in changes:
            from .core import safe_key

            name = str(changes["name"]).strip()
            if not name:
                raise ValueError("Channel names cannot be empty.")
            if any(
                channel.index != index and channel.name.casefold() == name.casefold()
                for channel in self.channels
            ):
                raise ValueError(f"Channel name {name!r} is already in use.")
            key = safe_key(name).casefold()
            if any(
                channel.index != index
                and safe_key(channel.name).casefold() == key
                for channel in self.channels
            ):
                raise ValueError(
                    "Channel names must remain unique after conversion to "
                    "analysis-safe names."
                )
            changes["name"] = name
        if "role" in changes:
            role = str(changes["role"])
            if role not in {"segmentation", "measurement", "reference"}:
                raise ValueError(f"Unsupported channel role: {role}")
            if role == "segmentation":
                for i, channel in enumerate(self.channels):
                    if channel.index != index and channel.role == "segmentation":
                        self.channels[i] = replace(channel, role="measurement")
                self.segmentation_channel_index = index
            elif self.segmentation_channel_index == index:
                raise ValueError(
                    "Assign another segmentation channel before changing this role."
                )
        if "colormap" in changes and not str(changes["colormap"]).strip():
            raise ValueError("A channel colormap is required.")
        updated = replace(current, **changes)
        self.channels[position] = updated
        if current.name != updated.name:
            # Published measurement columns keep their acquisition-time labels.
            # Scientific ownership and measurement routes are indexed by channel.
            for reports in (self.z_correction_reports, self.z_correction_pending):
                report = reports.get(index)
                if report and self.z_report_matches_channel(report, index, current.name):
                    reports[index] = dict(report, current_channel_name=updated.name)
        self.channels_changed.emit(tuple(self.channels))

    def set_segmentation_result(self, result: dict[str, Any]) -> None:
        masks = np.asarray(result.get("masks"))
        if masks.ndim != 3 or not masks.size or masks.dtype.kind not in "ui" or masks.min() < 0:
            raise ValueError("Segmentation results require a ZYX array of nonnegative integer labels.")
        empty = not masks.any()
        if (result.get("object_count", 1) == 0) != empty or (empty and result.get("maximum_label_id", 0) != 0):
            raise ValueError("The raw labels do not match the segmentation record.")
        masks.setflags(write=False)
        stored = dict(result)
        stored["masks"] = masks
        self.active_session.pending_geometry_revision = None
        self.active_session.measurement_error = None
        self.clear_filtering_result()
        self.clear_scientific_roi()
        self.segmentation_result = stored
        self.active_session.segmentation_invalidation_reason = None
        self.segmentation_is_current = True
        self.segmentation_result_changed.emit(stored, True)

    def invalidate_segmentation(self, *, active_only=False, reason="segmentation input changed", operation=None) -> None:
        sessions = (self.active_session,) if active_only else self.sessions.values()
        for session in sessions:
            self._invalidate_session(session, reason, masks=True, operation=operation)

    def _invalidate_session(self, session, reason, *, masks, operation=None):
        old_input, old_measurement = session.input_revision, session.measurement_revision
        if masks:
            session.input_revision += 1
            session.segmentation_is_current = False
            if session.segmentation_result is not None:
                session.segmentation_invalidation_reason = reason
        elif session.segmentation_result is not None and reason is not None:
            session.measurement_invalidation_reason = reason
        session.measurement_revision += 1
        session.measurement_error = None
        session.filtering_is_current = False
        session.quantification_is_current = False
        logger.info("Invalidation operation=%s initiating_session=%s session=%s scope=%s input=%d->%d "
                    "geometry=%d->%d measurement=%d->%d results=%s dependency=%s recovery=%s",
                    operation or reason, self.active_session_id, session.session_id,
                    "segmentation" if masks else "measurements", old_input, session.input_revision,
                    session.geometry_revision, session.geometry_revision, old_measurement, session.measurement_revision,
                    "segmentation, measurements, filtering, density" if masks else "measurements, filtering, density",
                    reason or "measurement settings changed",
                    "rerun segmentation and downstream results" if masks else "recalculate measurements")
        if session is self.active_session and session.segmentation_result is not None:
            self.filtering_result_changed.emit(session.filtering_result, False)
            if masks:
                self.scientific_roi_changed.emit(None, False)
                self.segmentation_result_changed.emit(session.segmentation_result, False)
            self.quantification_result_changed.emit(session.quantification_result, False)
        elif session is not self.active_session:
            self.inactive_session_validity_changed.emit(session.session_id)

    def clear_segmentation_result(self, *, emit: bool = True) -> None:
        self.active_session.pending_geometry_revision = None
        self.active_session.measurement_error = None
        self.clear_filtering_result(emit=emit)
        self.clear_scientific_roi(emit=emit)
        self.segmentation_result = None
        self.segmentation_is_current = False
        if emit:
            self.segmentation_result_changed.emit(None, False)

    def set_filtering_result(self, result: dict[str, Any], *, current: bool = True) -> None:
        self.clear_quantification_result()
        stored = dict(result)
        filtered = np.asarray(stored["filtered_masks"])
        filtered.setflags(write=False)
        stored["filtered_masks"] = filtered
        self.active_session.measurement_revision += 1
        display = self.active_session.display_state
        if current:
            self.active_session.measurement_invalidation_reason = None
            first_working_layer = self.filtering_result is None and self.provisional_ids is None
            mode = display.get("mode")
            if mode in ("before", "edited") or (first_working_layer and mode in (None, "raw")):
                display["mode"] = "filtered"
            self.active_session.measurement_error = None
            self.active_session.pending_geometry_revision = None
        self.filtering_result = stored
        self.filtering_is_current = current
        self.filtering_result_changed.emit(stored, current)

    def invalidate_filtering(self, reason=None) -> None:
        self._invalidate_session(self.active_session, reason, masks=False, operation="invalidate measurements")

    def clear_filtering_result(self, *, emit: bool = True) -> None:
        self.active_session.measurement_revision += 1
        self.clear_quantification_result(emit=emit)
        self.active_session.measurement_invalidation_reason = None
        self.filtering_result = None
        self.filtering_is_current = False
        if emit:
            self.filtering_result_changed.emit(None, False)

    def set_quantification_result(self, result: dict[str, Any]) -> None:
        self.quantification_result = dict(result)
        self.quantification_is_current = True
        self.quantification_result_changed.emit(self.quantification_result, True)

    def invalidate_quantification(self, reason="sampling or filtering changed") -> None:
        if self.quantification_result is None or not self.quantification_is_current:
            return
        self.quantification_is_current = False
        session = self.active_session
        logger.info("Invalidation operation=invalidate density initiating_session=%s session=%s "
                    "scope=density input=%d geometry=%d measurement=%d dependency=%s recovery=%s",
                    session.session_id, session.session_id, session.input_revision, session.geometry_revision,
                    session.measurement_revision, reason, "review sampling and recalculate density")
        self.quantification_result_changed.emit(self.quantification_result, False)

    def clear_quantification_result(self, *, emit: bool = True) -> None:
        had_result = self.quantification_result is not None
        self.quantification_result = None
        self.quantification_is_current = False
        if emit and had_result:
            self.quantification_result_changed.emit(None, False)

    def set_scientific_roi(self, mask, provenance, *, reviewed: bool) -> None:
        roi = np.asarray(mask, dtype=bool)
        if roi.ndim != 3 or not roi.any():
            raise ValueError("Scientific ROI must be a nonempty 3D mask.")
        self.scientific_roi = np.array(roi, copy=True)
        self.scientific_roi_reviewed = bool(reviewed)
        self.scientific_roi_provenance = dict(provenance)
        self.scientific_roi_changed.emit(
            self.scientific_roi, self.scientific_roi_reviewed
        )

    def clear_scientific_roi(self, *, emit: bool = True) -> None:
        self.scientific_roi = None
        self.scientific_roi_reviewed = False
        self.scientific_roi_provenance = None
        if emit:
            self.scientific_roi_changed.emit(None, False)

    def update_filtering_roi_state(self, mask, reviewed: bool) -> None:
        if self.filtering_result is None:
            return
        stored = dict(
            self.filtering_result,
            scientific_roi=np.array(mask, dtype=bool, copy=True),
            roi_reviewed=bool(reviewed),
        )
        self.filtering_result = stored
        self.filtering_result_changed.emit(stored, self.filtering_is_current)

    @property
    def active_channel_index(self) -> int | None:
        return self.active_session.configured_channel_index

    @property
    def segmentation_channel(self) -> str | None:
        return next(
            (
                channel.name
                for channel in self.channels
                if channel.index == self.active_channel_index
            ),
            None,
        )

    def analysis_channel_records(self) -> list[dict]:
        """Return legacy-compatible CHANNELS records without persisting them."""
        return [
            {
                "index": channel.index,
                "name": channel.name,
                "role": (
                    "segmentation" if channel.index == self.active_channel_index
                    else "measurement" if channel.role == "segmentation" else channel.role
                ),
                "colormap": channel.colormap,
                "measure": True,
                "filter_enabled": True,
                "filter_min": None,
                "filter_max": None,
            }
            for channel in self.channels
        ]

    def set_perinuclear_markers(self, markers) -> bool:
        records = []
        seen = set()
        available = {int(channel.index) for channel in self.channels}
        for marker in markers:
            index = int(marker["channel_index"])
            if index not in available:
                raise ValueError(f"Unknown perinuclear marker channel index: {index}")
            if index in seen:
                raise ValueError("A channel can be configured as a perinuclear marker only once.")
            seen.add(index)
            inner = float(marker.get("ring_inner_um", 0.5))
            outer = float(marker.get("ring_outer_um", 3.0))
            threshold = marker.get("pixel_threshold")
            threshold = None if threshold is None else float(threshold)
            fraction = float(marker.get("initial_min_positive_fraction", 0.0))
            if not np.isfinite(inner) or not np.isfinite(outer) or not 0 <= inner < outer:
                raise ValueError("Perinuclear distances must satisfy 0 <= inner < outer.")
            if threshold is not None and not np.isfinite(threshold):
                raise ValueError("Manual perinuclear pixel thresholds must be finite.")
            if not np.isfinite(fraction) or not 0 <= fraction <= 1:
                raise ValueError("Perinuclear positive fraction must be between 0 and 1.")
            records.append({
                "channel_index": index,
                "enabled": bool(marker.get("enabled", True)),
                "ring_inner_um": inner,
                "ring_outer_um": outer,
                "pixel_threshold": threshold,
                "initial_min_positive_fraction": fraction,
            })
        measurement_keys = (
            "channel_index", "enabled", "ring_inner_um", "ring_outer_um",
            "pixel_threshold",
        )
        previous_measurement = [
            tuple(item.get(key) for key in measurement_keys)
            for item in self.perinuclear_markers
        ]
        current_measurement = [
            tuple(item.get(key) for key in measurement_keys) for item in records
        ]
        measurement_changed = previous_measurement != current_measurement
        self.perinuclear_markers = records
        if measurement_changed:
            self.invalidate_filtering("perinuclear measurement settings changed")
        self.perinuclear_markers_changed.emit(tuple(dict(item) for item in records))
        return measurement_changed

    def legacy_perinuclear_markers(self, session=None) -> list[dict[str, Any]]:
        channels = {int(channel.index): channel.name for channel in self.channels}
        return [
            {
                "name": channels[item["channel_index"]],
                "enabled": item["enabled"],
                "ring_inner_um": item["ring_inner_um"],
                "ring_outer_um": item["ring_outer_um"],
                "pixel_threshold": item["pixel_threshold"],
                "initial_min_positive_fraction": item["initial_min_positive_fraction"],
            }
            for item in (session or self.active_session).perinuclear_markers
            if item["channel_index"] in channels
        ]
