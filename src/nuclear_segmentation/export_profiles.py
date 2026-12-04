"""Reusable scientific export selections. Execution is owned by ImageExportController."""
from copy import deepcopy
import json

from qtpy.QtCore import Qt
import numpy as np
import tifffile

from .core import EXACT_TIFF_FORMAT, require_ome_zarr_packages
from .image_export import export_images, validate_tiff_layout
from .syglass_files import validate_exchange_labels
from .settings_documents import transfer

ASSETS = {"syglass": "syGlass TIFF exchange", "ngff": "OME-Zarr image and label pyramids", "original": "Original working fluorescence", "prepared": "Prepared fluorescence",
          "nuclear_labels": "Exact-ID retained nuclear mask", "cytoplasmic_labels": "Exact-ID retained cytoplasmic mask"}


def capture(window):
    panel = window.context_panel.export_page
    names = {c.index: c.name for c in window.project_state.channels}
    return dict(format="NuCytoSeg export profile", version=1, outputs=list(panel.selected_scientific_outputs()),
                prepared_channels=[names[i] for i in panel.selected_channel_order()],
                pixel_type=panel.pixel_type_combo.currentData(), image_format=panel.format_combo.currentData())


def validate(window, data):
    panel = window.context_panel.export_page
    if (set(data) != set(capture(window)) or data["format"] != "NuCytoSeg export profile" or type(data["version"]) != int
            or data["version"] != 1 or data["image_format"] not in {"ome", "imagej"}
            or data["pixel_type"] not in {"float32", "uint16"}):
        raise ValueError("Unsupported scientific export profile.")
    outputs = data["outputs"]
    known = set(panel.scientific_options) | set(panel.compartment_options) | set(panel.asset_options) | {"matched"}
    if not isinstance(outputs, list) or not outputs or len(set(outputs)) != len(outputs) or not set(outputs) <= known:
        raise ValueError("Select supported scientific outputs.")
    names = [c.name for c in window.project_state.channels if c.index in window.image_preparation.prepared_channels]
    order = data["prepared_channels"]
    if not isinstance(order, list) or len(set(order)) != len(order) or not all(isinstance(n, str) for n in order):
        raise ValueError("Invalid prepared channel list.")
    if "prepared" in outputs and (not order or any(names.count(n) != 1 for n in order)):
        raise ValueError("Generate the named prepared channels before applying this profile.")


def apply(window, data):
    validate(window, data)
    panel = window.context_panel.export_page
    selected = data["outputs"]
    fields = panel.scientific_options | panel.compartment_options | panel.asset_options | {"matched": panel.matched}
    for key, field in fields.items():
        field.setChecked(key in selected)
    if "prepared" in selected:
        by_index = {c.index: c.name for c in window.project_state.channels}
        items = [panel.channels.takeItem(0) for _ in range(panel.channels.count())]
        order = data["prepared_channels"]
        def position(item):
            name = by_index[item.data(Qt.ItemDataRole.UserRole)]
            return order.index(name) if name in order else len(order)
        for item in sorted(items, key=position):
            panel.channels.addItem(item)
            item.setCheckState(Qt.CheckState.Checked if position(item) < len(order) else Qt.CheckState.Unchecked)
    panel.pixel_type_combo.setCurrentIndex(panel.pixel_type_combo.findData(data["pixel_type"]))
    panel.format_combo.setCurrentIndex(panel.format_combo.findData(data["image_format"]))


def dialog(window, save):
    if window._project_idle():
        transfer(window, "scientific export profile", save, lambda: capture(window),
                 lambda data: validate(window, data), lambda data: apply(window, data))


def assets(controller, selected):
    state, panel = controller.project_state, controller.panel
    spacing = tuple(state.voxel_spacing_zyx_um)
    grid = state.matching_pair.grid()
    if grid is None:
        raise ValueError("A current calibrated working grid is required.")
    record = dict(spacing_zyx_um=spacing, translation_zyx_um=grid.translation_zyx_um,
                  source=str(state.original_dataset.source_path), series=grid.series_index, time=grid.time_index,
                  channels=[c.name for c in state.channels])
    masks = {}
    if {"nuclear_labels", "ngff", "syglass"}.intersection(selected):
        masks["nuclear"] = state.filtering_result["filtered_masks"]
    if "cytoplasmic_labels" in selected:
        pair = state.matching_pair.capture()
        if pair is None or pair.nuclear.owner.session_id != state.active_session_id:
            raise ValueError("Select compatible, current measured sessions in Associations.")
        masks["cytoplasmic"] = pair.cytoplasmic.labels
    record["label_sources"] = {}
    for role in masks:
        session = state.active_session if role == "nuclear" else state.sessions[pair.cytoplasmic.owner.session_id]
        record["label_sources"][role] = dict(session_id=session.session_id, geometry_revision=session.geometry_revision,
                                             measurement_revision=session.measurement_revision,
                                             filter_settings=deepcopy(session.filtering_result["settings"]))
    prepared = None
    if "prepared" in selected:
        order = panel.selected_channel_order()
        prep = controller.preparation
        if not order or not prep.is_current() or not set(order) <= prep.prepared_channels.keys():
            raise ValueError("Select current prepared channels before exporting.")
        names = {c.index: c.name for c in state.channels}
        prepared = ([prep.prepared_channels[i] for i in order], [names[i] for i in order],
                    [deepcopy(prep.provenance[i]) for i in order], panel.format_combo.currentData(),
                    panel.pixel_type_combo.currentData())
    original = state.working_dataset.data_czyx if {"original", "ngff", "syglass"}.intersection(selected) else None
    if "ngff" in selected:
        try:
            require_ome_zarr_packages()
        except (ImportError, RuntimeError) as error:
            raise ValueError("OME-Zarr export requires the zarr extra. Install "
                             "nuclear-segmentation-app[zarr] and restart NuCytoSeg.") from error
    if "syglass" in selected:
        validate_exchange_labels(masks["nuclear"])
        validate_tiff_layout(original, record["channels"], "ome", "uint16")
    if prepared is not None:
        arrays, names, _, fmt, dtype = prepared
        validate_tiff_layout(arrays, names, fmt, dtype)
    return record, original, masks, prepared, selected


def _write_exact_tiff(path, pixels, axes, record):
    spacing = record["spacing_zyx_um"]
    origin = record["translation_zyx_um"]
    names = record["channels"] if axes == "CZYX" else [path.stem]
    if isinstance(pixels, (tuple, list)):
        shape = (len(pixels), *pixels[0].shape)
        dtype = pixels[0].dtype
        data = (plane for channel in pixels for plane in channel)
        options = dict(shape=shape, dtype=dtype)
    else:
        shape, dtype, data = pixels.shape, pixels.dtype, pixels
        options = {}
    ome = dtype.name in {"bool", "int8", "uint8", "int16", "uint16", "int32", "uint32",
                                "float32", "float64", "complex64", "complex128"}
    metadata = {"axes": axes}
    if ome:
        depth = shape[-3]
        planes = {}
        for axis, step, start in zip("ZYX", spacing, origin, strict=True):
            metadata["PhysicalSize" + axis] = step
            metadata["PhysicalSize" + axis + "Unit"] = "µm"
            positions = [start + z * step if axis == "Z" else start for z in range(depth)]
            planes["Position" + axis] = positions * len(names)
            planes["Position" + axis + "Unit"] = ["µm"] * (depth * len(names))
        metadata.update(Channel={"Name": names}, Plane=planes)
    else:
        metadata["nucytoseg"] = dict(format=EXACT_TIFF_FORMAT, spacing_zyx_um=spacing,
                                     translation_zyx_um=origin, channels=names)
    tifffile.imwrite(path, data, **options, ome=ome, photometric="minisblack", metadata=metadata,
                     bigtiff=int(np.prod(shape)) * dtype.itemsize > 2**32 - 2**25,
                     resolution=(1 / spacing[2], 1 / spacing[1]), resolutionunit="MICROMETER")
    return dict(file=path.name, axes=axes, shape=list(shape), dtype=str(dtype),
                format="OME-TIFF" if ome else EXACT_TIFF_FORMAT)


def write_assets(destination, snapshot):
    record, original, masks, prepared, selected = snapshot
    spacing = record["spacing_zyx_um"]
    if "syglass" in selected:
        from .syglass_files import write_exchange
        write_exchange(destination, original, masks["nuclear"], record)
    if "ngff" in selected:
        from .ngff_export import write_store
        offset = record["translation_zyx_um"]
        write_store(destination / "working.ome.zarr", original, record["channels"], spacing, offset, masks,
                    dict(record, intensity_source="original working fluorescence"))
        if prepared is not None:
            arrays, names, provenance, _, _ = prepared
            write_store(destination / "prepared.ome.zarr", arrays, names, spacing, offset, {},
                        dict(record, channels=names, intensity_source="prepared before TIFF conversion", preparation=provenance))
    if "original" in selected:
        record["original_working"] = _write_exact_tiff(destination / "original_working.tif", original, "CZYX", record)
    for role, pixels in masks.items():
        if role + "_labels" in selected:
            record["label_sources"][role].update(_write_exact_tiff(destination / (role + "_retained.tif"), pixels, "ZYX", record))
    if prepared is not None:
        arrays, names, provenance, fmt, dtype = prepared
        export_images(destination / "prepared", arrays, names, spacing, provenance, file_format=fmt, pixel_type=dtype)
        record["prepared_channel_order"] = names
    with (destination / "export_assets.json").open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)
