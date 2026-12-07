"""Capture explicit fluorescence representations on the calibrated acquisition grid."""
from copy import deepcopy
from dataclasses import dataclass
from functools import partial

import numpy as np

from . import ngff_export
from .syglass_files import validate_exchange_labels, write_exchange
from .core import require_ome_zarr_packages
from .export_profiles import _write_exact_tiff
from .image_export import export_images, validate_tiff_layout


@dataclass(frozen=True)
class ImageSettings:
    source: str = "original"
    order: tuple | None = None
    format: str = "ome"
    pixel_type: str = "float32"
    mask_version: str = "retained"


def channels(state, prep, representation):
    names = {c.index: c.name for c in state.channels}
    if representation == "original":
        return {i: (state.working_dataset.data_czyx[i], dict(channel_index=i, channel_name=name,
                    route="original working")) for i, name in names.items()}
    if representation == "prepared":
        if prep and prep.is_current():
            return {i: (a, prep.provenance[i]) for i, a in prep.prepared_channels.items()}
    elif representation == "corrected":
        return {i: (a, dict(channel_index=i, channel_name=names[i], route="applied Z correction",
                            correction=state.z_correction_reports[i]))
                for i, a in state.published_z_volumes().items()}
    elif representation.startswith("normalized/"):
        owner = state.sessions.get(representation.partition("/")[2])
        if owner and owner.normalization_is_current and owner.normalized_volume is not None:
            report, array = owner.normalized_volume
            if report == (owner.normalization_configuration or {}).get("provenance") and report["mode"] != "disabled":
                from .normalization_workspace import normalization_fingerprint, _options_from_report
                fingerprint = normalization_fingerprint(state, _options_from_report(report))
                if all(report.get(k) == v for k, v in fingerprint.items()):
                    i = report["channel_index"]
                    return {i: (array, dict(report, source_session_id=owner.session_id))}
    return {}


def image_inputs(state, prep, source, order, grid):
    available = channels(state, prep, source)
    if source == "corrected" and not available:
        raise ValueError("Apply a Z correction in Preprocessing to export corrected channels.")
    indexes = tuple(available) if order is None else order
    if not indexes or len(set(indexes)) != len(indexes) or any(i not in available for i in indexes):
        raise ValueError("Select available channels or prepare the requested fluorescence.")
    arrays, reports = zip(*(available[i] for i in indexes), strict=True)
    if any(a.shape != grid.shape_zyx for a in arrays):
        raise ValueError("Selected fluorescence does not share the calibrated working grid.")
    names = {c.index: c.name for c in state.channels}
    return arrays, [names[i] for i in indexes], [deepcopy(r) for r in reports], indexes


def _write_image(path, *, arrays, record, fmt, dtype, reports, labels=None):
    names = record["channels"]
    spacing = record["spacing_zyx_um"]
    if fmt == "zarr":
        ngff_export.write_store(path, arrays, names, spacing, record["translation_zyx_um"], labels or {},
                                dict(record, processing=reports))
        return sorted(f for f in path.rglob("*") if f.is_file())
    if dtype == "native":
        # Stream planes directly from the selected channel buffers.
        _write_exact_tiff(path, arrays, "CZYX", record)
        return [path]
    export_images(path, arrays, names, spacing, reports, file_format=fmt, pixel_type=dtype, origin=record["translation_zyx_um"])
    return [path, path.with_name(path.name + ".json")]


def _validate_intensities(arrays, dtype):
    for volume in arrays:
        if volume.dtype.kind not in "buif":
            raise ValueError("Converted fluorescence requires real numeric intensities.")
        if volume.dtype.kind == "f":
            lo, hi = float(np.min(volume)), float(np.max(volume))
            if not np.isfinite((lo, hi)).all():
                raise ValueError("Selected fluorescence contains nonfinite intensities.")
            if dtype == "float32" and max(abs(lo), abs(hi)) > np.finfo(np.float32).max:
                raise ValueError("Intensity values exceed float32 range. Choose native TIFF.")


def image_writer(inputs, record, fmt, dtype, labels=None):
    arrays, names, reports, _ = inputs
    if fmt == "zarr":
        combined = np.result_type(*[a.dtype for a in arrays])
        if any(a.dtype.kind in "ui" and combined.kind == "f" and a.dtype.itemsize > 4 for a in arrays):
            raise ValueError("These channels need separate stores to preserve exact integer intensities.")
        try:
            require_ome_zarr_packages()
        except (ImportError, RuntimeError) as error:
            raise ValueError("Install the optional zarr extra to write OME-Zarr.") from error
    elif dtype == "native":
        if fmt != "ome" or any(a.dtype != arrays[0].dtype for a in arrays):
            raise ValueError("Exact TIFF requires one common native channel dtype and the OME/exact TIFF format.")
    else:
        if fmt not in ("ome", "imagej") or dtype not in ("uint16", "float32"):
            raise ValueError("Unsupported fluorescence format or pixel type.")
        _validate_intensities(arrays, dtype)
        validate_tiff_layout(arrays, names, fmt, dtype)
    return partial(_write_image, arrays=arrays, record=dict(record, channels=names), fmt=fmt,
                   dtype=dtype, reports=reports, labels=labels)


def exchange_writer(inputs, labels, record, source):
    arrays, names, reports, _ = inputs
    validate_exchange_labels(labels)
    _validate_intensities(arrays, "uint16")
    validate_tiff_layout(arrays, names, "ome", "uint16")
    def write(path):
        path.mkdir()
        write_exchange(path, arrays, labels, dict(record, channels=names),
                                    fluorescence_source=source, provenance=reports)
        return sorted(path.iterdir())
    return write
