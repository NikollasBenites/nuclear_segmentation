"""Desktop TIFF inspection, resolution and verified pixel loading."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import tifffile
from qtpy.QtCore import QObject, Signal, Slot

from .core import file_sha256, safe_key, standardize_to_czyx, standardized_czyx_shape
from .tiff_metadata import (
    AXES, AxisCalibration, image_series, ome_document, read_series_metadata,
    resolve_calibration, series_metadata,
)
from .project_state import ChannelDescriptor, ImportedDataset


TIFF_SUFFIXES = (".tif", ".tiff", ".ome.tif", ".ome.tiff")
DEFAULT_COLORMAPS = ("cyan", "magenta", "green", "red", "yellow", "gray")


def _file_stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def source_digest(path):
    stamp = _file_stamp(path)
    digest = file_sha256(path)
    if _file_stamp(path) != stamp:
        raise ValueError("The original image changed while it was being verified.")
    return digest


class SourceFingerprintMismatch(ValueError):
    """A readable acquisition has different bytes from the recorded source."""


def load_verified_image(path, read, expected=None):
    """Tie the digest to the same file identity observed by the importer."""
    path = Path(path)
    stamp = _file_stamp(path)
    digest = source_digest(path)
    if expected is not None and digest != expected:
        raise SourceFingerprintMismatch("The selected image does not match the saved SHA-256 fingerprint.")
    dataset = read()
    if _file_stamp(path) != stamp:
        raise ValueError("The original image changed while it was being loaded.")
    return replace(dataset, source_sha256=digest)


@dataclass(frozen=True)
class TiffInspection:
    source_path: Path
    source_format: str
    index: int
    name: str
    reported_axes: str
    reported_shape: tuple[int, ...]
    dtype: str
    calibration: tuple[AxisCalibration, ...] = ()
    sources: tuple[str, ...] = ()
    channels: tuple[dict, ...] = ()
    acquisition: dict | None = None
    warnings: tuple[str, ...] = ()
    axes_diagnostics: tuple[str, ...] = ()
    limitation: str = ""

    def axis_size(self, axis, axes=None):
        axes = axes or self.reported_axes
        return self.reported_shape[axes.index(axis)] if axis in axes else 1

    @property
    def supported(self):
        return not self.limitation

    @property
    def dimensions(self):
        return self.reported_axes

    @property
    def shape(self):
        return self.reported_shape

    @property
    def channel_count(self):
        return self.axis_size("C")

    @property
    def z_planes(self):
        return self.axis_size("Z")

    @property
    def time_points(self):
        return self.axis_size("T")

    @property
    def objective_magnification(self):
        return (self.acquisition or {}).get("objective", {}).get("NominalMagnification")

    @property
    def acquisition_date(self):
        record = self.acquisition or {}
        return record.get("acquisition_date") or record.get("DateTime")

    @property
    def channel_names(self):
        return tuple(record.get("original_name", "").strip() for record in self.channels)

    @property
    def voxel_spacing_zyx_um(self):
        if self.calibration and all(axis.status == "detected" for axis in self.calibration):
            return tuple(axis.preferred.spacing_um for axis in self.calibration)
        return None

    @property
    def calibration_source(self):
        if self.voxel_spacing_zyx_um is not None:
            return " + ".join(dict.fromkeys(axis.preferred.source for axis in self.calibration))
        return None

    def resolved_shape(self, axes_override=None, time_index=0):
        if self.axes_diagnostics and not axes_override:
            raise ValueError("Confirm the image axes explicitly. " + " ".join(self.axes_diagnostics))
        return standardized_czyx_shape(self.shape, self.dimensions, axes_override, time_index)

    @property
    def needs_resolution(self):
        if self.voxel_spacing_zyx_um is None:
            return True
        try:
            self.resolved_shape()
        except ValueError:
            return True
        return False


def _source_path(path):
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Image file does not exist: {source}")
    if not source.name.lower().endswith(TIFF_SUFFIXES):
        raise ValueError("Select a TIFF, OME-TIFF, or Leica LIF image.")
    return source


def _inspection(source, series, index, source_format, metadata=None, limitation=""):
    name = series.name or source.stem
    if metadata is None:
        values = ()
    else:
        values = (metadata.calibration, metadata.sources, metadata.channels,
                  metadata.acquisition, metadata.warnings, metadata.axes_diagnostics)
    return TiffInspection(source, source_format, index, name, str(series.axes),
                          tuple(int(value) for value in series.shape), str(series.dtype),
                          *values, limitation=limitation)


def inspect_tiff_catalog(path):
    """Enumerate base series and capture the file identity used by the dialog."""
    source = _source_path(path)
    stamp = _file_stamp(source)
    with tifffile.TiffFile(source) as tif:
        document = ome_document(tif)
        inspections = []
        for index, series in image_series(tif, document[0]):
            source_format = "OME-TIFF" if document[2] else "TIFF"
            try:
                metadata = read_series_metadata(tif, series, document)
            except ValueError as error:
                inspection = _inspection(source, series, index, source_format, limitation=str(error))
            else:
                inspection = _inspection(source, series, index, source_format, metadata)
            inspections.append(inspection)
    if _file_stamp(source) != stamp:
        raise ValueError("The image changed during metadata inspection. Reopen it and review its metadata.")
    return tuple(inspections), stamp


def inspect_tiff(path, *, series_index=0) -> TiffInspection:
    """Read lightweight metadata for one series without decoding its volume."""
    source = _source_path(path)
    with tifffile.TiffFile(source) as tif:
        metadata = series_metadata(tif, series_index)
        return _inspection(source, metadata.series, series_index, metadata.source_format, metadata)


def _make_channels(original_names):
    used = set()
    channels = []
    for index, original in enumerate(original_names):
        base = original or f"Channel {index + 1}"
        try:
            key = safe_key(base).casefold()
        except ValueError:
            base = f"Channel {index + 1}"
            key = safe_key(base).casefold()
        name = base
        suffix = 2
        while key in used:
            name = f"{base} ({suffix})"
            key = safe_key(name).casefold()
            suffix += 1
        used.add(key)
        channels.append(ChannelDescriptor(
            index=index, original_name=original, name=name,
            role="segmentation" if index == 0 else "measurement",
            colormap=DEFAULT_COLORMAPS[index % len(DEFAULT_COLORMAPS)], visible=index == 0,
        ))
    return tuple(channels)


def load_tiff_dataset(
    path, *, series_index=0, axes_override=None, spacing_override=None,
    calibration_overrides=None, calibration_choices=None, time_index=0, inspection_stamp=None,
) -> ImportedDataset:
    """Resolve metadata and decode pixels from the same TIFF series and handle."""
    source = _source_path(path)
    if inspection_stamp is not None and _file_stamp(source) != inspection_stamp:
        raise ValueError("The image changed since metadata inspection. Reopen it and review its metadata.")
    if spacing_override is not None:
        if calibration_overrides is not None:
            raise ValueError("Use either full or per-axis spacing overrides.")
        values = tuple(spacing_override)
        if len(values) != len(AXES):
            raise ValueError("Voxel spacing must contain exactly (Z, Y, X).")
        calibration_overrides = dict(zip(AXES, values))
    axes_override = str(axes_override).strip().upper() if axes_override else None
    time_index = int(time_index)
    with tifffile.TiffFile(source) as tif:
        metadata = series_metadata(tif, series_index)
        inspection = _inspection(source, metadata.series, series_index, metadata.source_format, metadata)
        shape = inspection.resolved_shape(axes_override, time_index)
        spacing, calibration_source, calibration = resolve_calibration(
            inspection.calibration, calibration_overrides, calibration_choices,
        )
        data, interpreted_axes = standardize_to_czyx(
            metadata.series.asarray(), inspection.reported_axes, axes_override, time_index,
        )
        if data.shape != shape or data.dtype != metadata.series.dtype:
            raise ValueError("Decoded TIFF pixels disagree with the selected series dimensions or data type.")
    resolved_axes = axes_override or inspection.reported_axes
    original_names = list(inspection.channel_names)
    warnings = list(inspection.warnings)
    if original_names and (
        "C" in resolved_axes and resolved_axes.index("C") != inspection.reported_axes.find("C")
        or len(original_names) != shape[0]
    ):
        warnings.append("Detected channel descriptors do not match the resolved channel axis. Generic names were used.")
        original_names = []
    original_names.extend("" for _ in range(shape[0] - len(original_names)))
    provenance = {
        "version": 1,
        "series_index": inspection.index,
        "reported_axes": inspection.reported_axes,
        "resolved_axes": resolved_axes,
        "axes_decision": "manual" if axes_override else "automatic",
        "time_index": time_index,
        "sources_inspected": list(inspection.sources),
        "axes_diagnostics": list(inspection.axes_diagnostics),
        "warnings": warnings,
        "calibration": calibration,
        "detected_channels": [dict(item, index=index) for index, item in enumerate(inspection.channels)],
    }
    return ImportedDataset(
        source_path=source,
        source_format=inspection.source_format,
        series_index=inspection.index,
        series_identifier=str(inspection.index),
        series_name=inspection.name,
        reported_axes=inspection.reported_axes,
        reported_shape=inspection.reported_shape,
        standardized_shape=shape,
        dtype=str(data.dtype),
        data_czyx=data,
        voxel_spacing_zyx_um=spacing,
        calibration_source=calibration_source,
        channels=_make_channels(original_names),
        time_index=time_index,
        axes_override=axes_override,
        acquisition_metadata={
            **inspection.acquisition,
            "axes_interpreted_before_reorder": interpreted_axes,
            "standardized_axes": "CZYX",
            "tiff_metadata": provenance,
        },
    )


class TiffImportWorker(QObject):
    """Read pixels outside the GUI thread; layer creation remains GUI-owned."""

    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, path, options, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self.options = dict(options)

    @Slot()
    def run(self) -> None:
        try:
            dataset = load_verified_image(
                self.path, lambda: load_tiff_dataset(self.path, **self.options)
            )
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit(dataset)
        finally:
            self.finished.emit()
