"""Reusable scientific export selections. Execution is owned by ImageExportController."""
from copy import deepcopy
import json

from qtpy.QtCore import Qt
import numpy as np
import tifffile

from .core import EXACT_TIFF_FORMAT, require_ome_zarr_packages
from .image_export import export_images, validate_tiff_layout
from .export_naming import readable
from .syglass_files import EXCHANGE_KEY, EXCHANGE_TITLE, exchange_key, validate_exchange_labels
from .settings_documents import transfer

ASSETS = {EXCHANGE_KEY: EXCHANGE_TITLE, "ngff": "OME-Zarr image and label pyramids", "original": "Original working fluorescence", "prepared": "Prepared fluorescence",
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
    if not isinstance(outputs, list) or not outputs or len(set(outputs)) != len(outputs) or not {exchange_key(k) for k in outputs} <= known:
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
    selected = {exchange_key(k) for k in data["outputs"]}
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
        workspace = window.context_panel.export_page.workspace
        workspace.refresh()
        transfer(window, "project export profile", save, lambda: workspace_profile(workspace),
                 lambda data: migrate_workspace_profile(window, data), lambda data: apply_workspace_profile(window, data),
                 transform=lambda data: migrate_workspace_profile(window, data))


def assets(controller, selected):
    selected = {exchange_key(k) for k in selected}
    state, panel = controller.project_state, controller.panel
    spacing = tuple(state.voxel_spacing_zyx_um)
    grid = state.matching_pair.grid()
    if grid is None:
        raise ValueError("A current calibrated working grid is required.")
    record = dict(spacing_zyx_um=spacing, translation_zyx_um=grid.translation_zyx_um,
                  source=str(state.original_dataset.source_path), series=grid.series_index, time=grid.time_index,
                  channels=[c.name for c in state.channels])
    masks = {}
    if {"nuclear_labels", "ngff", EXCHANGE_KEY}.intersection(selected):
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
    original = state.working_dataset.data_czyx if {"original", "ngff", EXCHANGE_KEY}.intersection(selected) else None
    if "ngff" in selected:
        try:
            require_ome_zarr_packages()
        except (ImportError, RuntimeError) as error:
            raise ValueError("OME-Zarr export requires the zarr extra. Install "
                             "nuclear-segmentation-app[zarr] and restart NuCytoSeg.") from error
    if EXCHANGE_KEY in selected:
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
    if EXCHANGE_KEY in selected:
        from .syglass_files import MANIFEST, write_exchange
        owner = record["label_sources"]["nuclear"]["session_id"]
        folder = destination / "08_External_Exchange" / "TIFF_Exchange" / readable(owner)
        folder.mkdir(parents=True)
        write_exchange(folder, original, masks["nuclear"], record)
        record["tiff_exchange_manifest"] = (folder / MANIFEST).relative_to(destination).as_posix()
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


def workspace_profile(workspace):
    scope = workspace.inventory.record if workspace.inventory else {}
    acquisition = {k: scope.get(k) for k in ("source_path", "source_sha256", "series_index", "time_index")}
    return dict(format="NuCytoSeg export profile", version=2, preset=workspace.preset.currentText(), acquisition=acquisition,
                selections=sorted([kind, owner, exchange_key(output) if kind == "session" else output]
                                  for kind, owner, output in workspace.selected), simple=workspace.simple.isChecked(),
                skip_empty=workspace.skip_empty.isChecked(), orders=deepcopy(workspace.orders),
                formats={k: list(v) for k, v in workspace.formats.items()},
                exchange_source=workspace.representation.currentData() or "original",
                mask_version=workspace.mask_version.currentData())


def migrate_workspace_profile(window, data):
    """Translate v1's contextual ownership once, before showing its explicit v2 selection."""
    from .export_plan import PRESETS
    if not isinstance(data, dict) or data.get("format") != "NuCytoSeg export profile" or type(data.get("version")) != int:
        raise ValueError("Expected a NuCytoSeg export profile.")
    if data["version"] == 1:
        state = window.project_state
        owner = state.active_session
        outputs = data["outputs"]
        if not isinstance(outputs, list) or not all(isinstance(k, str) for k in outputs):
            raise ValueError("Invalid legacy output list.")
        if owner.scientific_role != "nuclear" and set(outputs) - {"prepared", "original"}:
            raise ValueError("This legacy profile refers to the nuclear session in use when applied. Choose its owner first.")
        source = owner.session_id
        ids = state.matching_pair.selected_pair_ids
        pair = state.multi.cytoplasmic.get(ids)
        legacy_order = data["prepared_channels"]
        orders = {}
        formats = {"original": ["ome", "native"], "prepared": [data["image_format"], data["pixel_type"]]}
        selected = []
        for k in map(exchange_key, outputs):
            if k in ("csv", "pdf", "png", "tiff", "intensity", EXCHANGE_KEY, "ngff"):
                key = ("session", source, k)
            elif k in ("matched", "occupancy", "cytoplasmic_labels"):
                if ids[0] != source or ids[1] not in state.sessions:
                    raise ValueError(f"Choose the legacy profile’s measured reference and target for {k}.")
                if k == "cytoplasmic_labels":
                    key = ("session", ids[1], "retained")
                elif pair:
                    key = ("association", pair.association_id, "results" if k == "matched" else "occupancy")
                else:
                    raise ValueError(f"The legacy {k} option has no saved association identity.")
            elif k == "nuclear_labels":
                key = ("session", source, "retained")
            elif k in ("original", "prepared"):
                key = ("image", k, "image")
            else:
                raise ValueError(f"Unsupported legacy selection: {k}")
            selected.append(list(key))
        if "ngff" in outputs and ("prepared" in outputs or "cytoplasmic_labels" in outputs):
            raise ValueError("This legacy profile requests a combined OME-Zarr store. Choose its image and label packages explicitly.")
        if "prepared" in outputs:
            if not legacy_order or len(set(legacy_order)) != len(legacy_order):
                raise ValueError("Legacy prepared channel order is missing or ambiguous.")
            order = []
            for name in legacy_order:
                matches = [c.index for c in state.channels if name in (c.name, c.original_name)]
                if len(matches) != 1:
                    raise ValueError(f"Cannot identify legacy prepared channel {name!r}. Select its channel index.")
                order.extend(matches)
            orders["prepared"] = order
        data = dict(format=data["format"], version=2, preset=PRESETS[0], selections=selected, simple=False,
                    skip_empty=False, orders=orders, formats=formats, exchange_source="original", mask_version="retained")
    if (data["version"] != 2 or data.get("preset") not in PRESETS or type(data.get("simple")) is not bool
            or type(data.get("skip_empty")) is not bool or data.get("mask_version") not in {"raw", "edited", "retained"}
            or not isinstance(data.get("exchange_source"), str)):
        raise ValueError("Unsupported project export settings.")
    recorded = data.get("acquisition")
    if recorded is not None:
        if not isinstance(recorded, dict):
            raise ValueError("Invalid profile acquisition identity.")
        source = window.project_state.original_dataset
        if source is not None and recorded.get("source_path"):
            same = (recorded.get("source_sha256") == source.source_sha256
                    if recorded.get("source_sha256") and source.source_sha256 else
                    recorded.get("source_path") == str(source.source_path))
            if not same or (recorded.get("series_index"), recorded.get("time_index")) != (source.series_index, source.time_index):
                raise ValueError("This source-bound profile belongs to another acquisition, series or timepoint. "
                                 "Choose a built-in preset for this project or open the profile’s acquisition.")
    keys = data.get("selections")
    if not isinstance(keys, list) or not all(isinstance(k, list) and len(k) == 3 and
       all(isinstance(v, str) and v for v in k) and k[0] in {"session", "association", "image", "integrated"} for k in keys):
        raise ValueError("Invalid source or output identity in the project export profile.")
    if not isinstance(data.get("orders"), dict) or not isinstance(data.get("formats"), dict):
        raise ValueError("Expected source-specific channel orders and image formats.")
    for rep, order in data["orders"].items():
        if (not isinstance(rep, str) or not isinstance(order, list) or any(type(i) != int or i < 0 for i in order)
                or len(set(order)) != len(order)):
            raise ValueError("Invalid channel order in the export profile.")
    for rep, choice in data["formats"].items():
        if (not isinstance(rep, str) or not isinstance(choice, list) or len(choice) != 2
                or choice[0] not in ("ome", "imagej", "zarr") or choice[1] not in ("native", "float32", "uint16")):
            raise ValueError("Invalid image format or intensity representation.")
    migrated = deepcopy(data)
    migrated["selections"] = [[kind, owner, exchange_key(output) if kind == "session" else output]
                              for kind, owner, output in keys]
    return migrated


def apply_workspace_profile(window, profile):
    from qtpy.QtCore import QSignalBlocker
    data = migrate_workspace_profile(window, profile)
    panel = window.context_panel.export_page.workspace
    panel.refresh()
    panel.selected = {tuple(k) for k in data["selections"]}
    panel.orders = data["orders"]
    panel.formats = data["formats"]
    panel.simple.setChecked(data["simple"])
    panel.skip_empty.setChecked(data["skip_empty"])
    panel.preset.setCurrentText(data["preset"])
    panel.mask_version.setCurrentIndex(panel.mask_version.findData(data["mask_version"]))
    source = data["exchange_source"]
    with QSignalBlocker(panel.representation):
        if panel.representation.findData(source) < 0:
            panel.representation.addItem("Unavailable fluorescence source", source)
        panel.representation.setCurrentIndex(panel.representation.findData(source))
    panel.refresh()
    missing = panel.selected.difference(panel.inventory.options)
    if missing:
        panel.tree_box.set_expanded(True)
        panel.message.setText(f"This profile contains {len(missing)} unavailable source or output selections. "
                              "Review them in the export preview.")
