"""Project-owned output inventory. Provider bindings run on the desktop thread."""
from copy import deepcopy
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

import numpy as np

from . import association_mask_export as class_masks
from . import compartment_metrics, matched_quantification, multi_export, multi_plots, multi_quantification
from . import nuclear_quantification as nuclear
from .export_images_project import ImageSettings, exchange_writer, image_inputs, image_writer
from .display_names import association_label, session_label
from .export_naming import allocate
from .export_plan import CATEGORIES, COMPACT_PRESET, Option, legacy_marker_key, plan
from . import export_members
from .export_profiles import _write_exact_tiff
from .filtering import calculate_perinuclear_filter_keep
from .geometry_edit import effective_masks, retained_geometry
from .matching_pair import check_population, matching_grid, validate_retained_labels
from .normalization import mask_digest
from .syglass_files import EXCHANGE_FILES, EXCHANGE_KEY, EXCHANGE_TITLE, FORMAT as EXCHANGE_FORMAT

RESULTS, IMAGES, MASKS, EXCHANGE = CATEGORIES
SCI, FLUO, SEG, ASSOC, ROI, QC, REPORT, EXTERNAL = map(Path, (
    "01_Scientific_Results", "02_Fluorescence_Images", "03_Segmentation_Masks", "04_Associations",
    "05_Scientific_ROIs", "06_Quality_Control", "07_Reports", "08_External_Exchange"))


def _bundle(writer, args, *, mkdir=False, kwargs=None):
    def write(path):
        if mkdir:
            path.mkdir()
        writer(path, *args, **(kwargs or {}))
        return sorted(f for f in path.rglob("*") if f.is_file())
    return write


def _mask_writer(array, grid, ids=None, invert=False):
    def write(path):
        pixels = array
        if ids is not None:
            if invert:
                wanted = np.asarray(ids, dtype=array.dtype)
                pixels = np.empty_like(array)
                for z, plane in enumerate(array):
                    pixels[z] = np.where(np.isin(plane, wanted), 0, plane)
            else:
                pixels = retained_geometry(array, ids)
        _write_exact_tiff(path, pixels, "ZYX", grid)
        return [path]
    return write


def session_metadata(owner):
    return dict(session_id=owner.session_id, session_name=owner.display_name, scientific_role=owner.scientific_role,
                source_channel_index=owner.source_channel_index, input_revision=owner.input_revision,
                geometry_revision=owner.geometry_revision, measurement_revision=owner.measurement_revision,
                segmentation_current=owner.segmentation_is_current, measurements_current=owner.filtering_is_current,
                roi_reviewed=owner.scientific_roi_reviewed)


def _measurements(owner):
    from .image_export_workspace import _write_object_measurements
    f = owner.filtering_result
    data = dict(session_metadata(owner), session_name=owner.display_name,
                measurement_input=deepcopy(f["measurement_provenance"]), retained_ids=list(f["retained_ids"]),
                executed_filter_settings=deepcopy(f["settings"]), validity="Current at export capture")
    return _bundle(_write_object_measurements, (f["properties"].copy(), data), kwargs={"role": owner.scientific_role})


def _scientific(state, owner, outputs, filtering):
    from .image_export_workspace import scientific_namespace, _write_scientific_package, _validate_scientific_tiffs
    if filtering is not None and state.active_session is owner:
        filtering.validate_roi_layer()
        if (filtering.panel.filter_settings() != owner.filtering_result["settings"] or
                not np.array_equal(owner.scientific_roi, np.asarray(filtering.roi_layer.data) > 0)):
            raise ValueError("Apply the current filters and review the scientific ROI.")
    namespace = scientific_namespace(state, owner, None, outputs)
    _validate_scientific_tiffs(namespace)
    namespace["mntb_roi"] = namespace["mntb_roi"].copy()
    def write(path):
        namespace["desktop_export"]["destination"] = path
        _write_scientific_package(namespace, planned=True)
        return sorted(path.iterdir())
    return write


def _compartments(state, owner, target=None):
    f = owner.filtering_result
    q = owner.quantification_result
    record = dict(nuclear_session=owner.session_id, geometry_revision=owner.geometry_revision,
                  measurement_revision=owner.measurement_revision, filter_settings=deepcopy(f["settings"]),
                  roi_sha256=q["scientific_roi_sha256"], counting_rule=q["counting_rule"],
                  planes=list(q["effective_sampling_planes"]), spacing_zyx_um=q["voxel_spacing_zyx_um"],
                  offset_yx=state.working_offset_yx, acquisition=str(state.original_dataset.source_path),
                  measurement_input=deepcopy(f["measurement_provenance"]))
    geometry = table = None
    if target is not None:
        cyto = state.sessions[target.owner.session_id]
        geometry = (target.labels, owner.scientific_roi.copy(), record["planes"], record["spacing_zyx_um"])
        record.update(cytoplasmic_session=cyto.session_id, cytoplasmic_geometry=dict(asdict(target.owner),
                      project_id=str(target.owner.project_id)), cytoplasmic_measurement_revision=cyto.measurement_revision,
                      cytoplasmic_filters=deepcopy(cyto.filtering_result["settings"]))
    else:
        table = compartment_metrics.intensity_table(f)
        record.update(background_measurements=f["background_table"].to_dict("records"),
                      intensity_channels=deepcopy(f["intensity_definitions"]))
    return _bundle(compartment_metrics.write, ((record, geometry, table),), mkdir=True)


def _density_reason(owner, grid):
    f = owner.filtering_result or {}
    q = nuclear.eligible_counting_record(owner, f.get("retained_ids", ()))
    if not owner.scientific_roi_reviewed:
        return "Review and accept this session’s scientific ROI."
    if (q is None or tuple(q.get("voxel_spacing_zyx_um", ())) != grid.spacing_zyx_um
            or not owner.roi_grid_compatible or owner.scientific_roi is None or owner.scientific_roi.shape != grid.shape_zyx):
        return "Recalculate validated counting and positive effective sampling volume."
    return ""


class OutputCatalog(dict):
    """Attach source revalidation to plans made from this inventory."""


class Inventory:
    def __init__(self, state, preparation=None, settings=ImageSettings(), *, filtering=None,
                 orders=None, formats=None, selected=(), compact=False):
        self.state, self.prep, self.settings = state, preparation, settings
        self.filtering = filtering
        self.orders = orders or {}
        self.formats = formats or {}
        self.selected = set(selected)
        self.compact = compact
        self.grid = matching_grid(state)
        self.project = str(state.session_revision().project_id)
        self.record = {}
        self.options = OutputCatalog()
        self.options.refresh = self.refresh_plan
        self.options.compact = self.compact_items
        self.representations = ["original", "prepared", "corrected"]
        if self.grid is None:
            return
        self.record = dict(asdict(self.grid), translation_zyx_um=self.grid.translation_zyx_um,
                           sample_name=state.original_dataset.source_path.stem, calibration_source=state.calibration_source,
                           crop_mask_sha256=mask_digest(state.roi_mask_yx) if state.roi_mask_yx is not None else None)
        self.representations.extend("normalized/" + k for k, o in state.sessions.items()
                                    if o.normalization_configuration or o.normalized_volume is not None)
        names = {("session", k): o.display_name for k, o in state.sessions.items()}
        self.image_labels = {"original": "Original working", "prepared": "Prepared multichannel",
                             "corrected": "Applied Z correction"}
        for source in self.representations:
            if source.startswith("normalized/"):
                owner = state.sessions[source.partition("/")[2]]
                self.image_labels[source] = "Session-normalized · " + session_label(state, owner)
            names["image", source] = self.image_labels[source]
        for kind, registry in (("association", state.nuclear_pairs.records), ("association", state.multi.cytoplasmic),
                               ("integrated", state.multi.records)):
            for record in registry.values():
                names[kind, record.association_id] = association_label(state, record)
        self.names = allocate(names)
        for source in self.representations:
            self.image(source)
        for owner in state.sessions.values():
            self.session(owner)
        for pairs, modality in ((state.nuclear_pairs.records, "Nuclear_Nuclear"),
                                (state.multi.cytoplasmic, "Nuclear_Cytoplasmic")):
            for pair in pairs.values():
                self.association(pair, modality)
        for selection in state.multi.records.values():
            self.integrated(selection)
        if compact:
            from .compact_export import figure_members
            for key, option in tuple(self.options.items()):
                if key[0] not in ("association", "integrated") or key[2] != "results":
                    continue
                figures = figure_members(option)
                if figures:
                    self.add((*key[:2], "figures"), option.owner, RESULTS, "Standalone association figures",
                             "Save the figures as separate files alongside selected association evidence.",
                             QC / self.names[key[:2]], "figures", option.reason, option.metadata,
                             option.revision, None, option.recovery, files=figures, bundle=True)

    def refresh_plan(self, confirmed):
        latest = Inventory(self.state, self.prep, self.settings, filtering=self.filtering,
                           orders=self.orders, formats=self.formats, selected=confirmed.selection,
                           compact=confirmed.preset == COMPACT_PRESET)
        return plan(latest.options, confirmed.selection, latest.project, latest.record,
                    simple=confirmed.simple, preset=confirmed.preset, skip_empty=confirmed.skip_empty)

    def compact_items(self, items):
        from .compact_export import build_items
        if self.compact:
            return build_items(self, items)
        # A programmatic caller can request the preset from the ordinary catalog.
        latest = Inventory(self.state, self.prep, self.settings, filtering=self.filtering,
                           orders=self.orders, formats=self.formats, selected=self.selected, compact=True)
        return build_items(latest, [replace(item, option=latest.options.get(item.option.key, item.option))
                                    for item in items])

    def add(self, key, *args, **kwargs):
        self.options[key] = Option(key, *args, **kwargs)

    def inputs(self, source):
        order = self.orders.get(source, self.settings.order)
        return image_inputs(self.state, self.prep, source, order, self.grid)

    def image(self, source):
        settings = self.settings
        fmt, dtype = self.formats.get(source, (settings.format, settings.pixel_type))
        session_id = source.partition("/")[2]
        label = self.image_labels[source]
        desc = {"original": "Acquired intensities on the current cropped grid.",
                "prepared": "Published channels in the selected order with their individual processing routes.",
                "corrected": "Published, applied channel-specific Z correction."}.get(source,
                          "Published normalization preview from the selected session and channel.")
        name = self.names["image", source]
        suffix = ".ome.zarr" if fmt == "zarr" else ".tif" if fmt == "imagej" or dtype == "native" else ".ome.tif"
        filename = name + suffix
        meta = dict(representation=source, session_id=session_id or None, format=fmt)
        bind, reason, revision = None, "", ()
        recovery = "normalize" if session_id else "z" if source == "corrected" else "prepare"
        try:
            inputs = self.inputs(source)
            recovery = "outputs"
            arrays, names, reports, indexes = inputs
            meta.update(channels=list(indexes), channel_names=names, processing=reports,
                        intensity_conversion=("per_channel_zero_to_volume_max" if fmt != "zarr" and dtype == "uint16"
                                              else "float32 cast" if fmt != "zarr" and dtype == "float32" else "native"),
                        axes="ZCYX" if fmt == "imagej" else "CZYX",
                        shape=([len(arrays[0]), len(arrays), *arrays[0].shape[1:]] if fmt == "imagej"
                               else [len(arrays), *arrays[0].shape]),
                        dtype=str(np.result_type(*[a.dtype for a in arrays])) if dtype == "native" or fmt == "zarr" else dtype)
            revision = tuple(a.__array_interface__["data"][0] for a in arrays)
            bind = partial(image_writer, inputs, self.record, fmt, dtype)
            if fmt == "zarr" or dtype == "native" or ("image", source, "image") in self.selected:
                bind()
            elif fmt == "imagej" and int(np.prod(meta["shape"])) * np.dtype(dtype).itemsize > 2**32 - 2**25:
                raise ValueError("ImageJ TIFF exceeds its size limit. Choose OME-TIFF.")
        except (ValueError, KeyError) as error:
            reason = str(error)
        self.add(("image", source, "image"), label, IMAGES, label, desc, FLUO, filename, reason, meta, revision,
                 bind, recovery,
                 files=(filename + ".json",) if fmt != "zarr" and dtype != "native" else (), bundle=fmt == "zarr")

    def session(self, owner):
        state, grid = self.state, self.grid
        sid = owner.session_id
        name = self.names["session", sid]
        seg = owner.segmentation_result or {}
        f = owner.filtering_result or {}
        provenance = seg.get("input_provenance", {})
        raw = seg.get("masks")
        effective = effective_masks(seg) if raw is not None else None
        geometry = ""
        if raw is None or not owner.segmentation_is_current:
            geometry = owner.outdated_segmentation_status if raw is not None else "Run segmentation for this session."
        elif (not grid.agrees_with(provenance, provenance.get("segmentation_channel"))
              or seg.get("session_id", sid) != sid or seg.get("geometry_revision", owner.geometry_revision) != owner.geometry_revision
              or any(a.shape != grid.shape_zyx or a.dtype.kind not in "iu" or a.flags.writeable for a in (raw, effective))
              or state.crop_provenance and provenance.get("crop_mask_sha256") != mask_digest(state.roi_mask_yx)):
            geometry = "Committed geometry is incompatible with this acquisition or grid."
        check = check_population(state, sid, owner.scientific_role, grid, None)
        measured = geometry or ("" if check.input else check.message)
        meta = session_metadata(owner)
        revision = (id(raw), id(effective), id(owner.filtering_result), id(owner.quantification_result), id(owner.scientific_roi))
        def add(kind, category, title, desc, folder, filename, reason, bind, *, extra=None, recovery="measure", **kw):
            self.add(("session", sid, kind), session_label(state, owner), category, title, desc, folder, filename,
                     reason, dict(meta, **(extra or {})), revision, bind, recovery, **kw)
        def mask(kind, title, desc, array, reason, count=None, ids=None, invert=False, filename_kind=None):
            data = dict(object_count=count, axes="ZYX", shape=list(grid.shape_zyx),
                        dtype=str(array.dtype) if array is not None else None,
                        segmentation_input=provenance)
            if kind not in ("raw", "edited"):
                data["filter_settings"] = f.get("settings")
                data["retained_ids"] = retained
                if ids is not None and not invert:
                    data["population_ids"] = list(ids)
            def bind():
                if kind not in ("raw", "edited"):
                    validate_retained_labels(effective, f["filtered_masks"], check.input.retained_ids, grid.shape_zyx)
                return _mask_writer(array, self.record, ids, invert)
            add(kind, MASKS, title, desc, SEG / name, name + "_" + (filename_kind or kind) + ".tif", reason, bind, extra=data,
                recovery="segment" if geometry else "measure")
        count = seg.get("object_count")
        current_count = seg.get("edited_object_count", count)
        retained = f.get("retained_ids", ())
        mask("raw", "Raw masks", "Original segmentation before committed edits.", raw, geometry, count)
        mask("edited", "Edited masks", "Committed effective geometry." if seg.get("edited_masks") is not None else
             "Effective geometry is identical to the original.", effective, geometry, current_count)
        mask("retained", "Retained masks", "Whole objects retained by this session’s filters and review.",
             f.get("filtered_masks"), measured, len(retained) if not measured else None)
        mask("excluded", "Excluded masks", "Effective objects outside the retained population. Deleted geometry is absent.",
             effective, measured, current_count - len(retained) if not measured and current_count is not None else None,
             retained, True)
        props = f.get("properties")
        if props is not None and "excluded_by_z_guard" in props:
            ids = tuple(map(int, props.index[props["excluded_by_z_guard"]]))
            mask("guard", "Guard-zone exclusions", "Whole objects flagged by the published physical Z guard.",
                 effective, measured, len(ids), ids)
        filters = f.get("settings", {}).get("perinuclear_filters", {})
        if props is not None and filters:
            markers = allocate({m: m for m in filters})
            for marker, rule in filters.items():
                ids = tuple(map(int, props.index[props[rule["column"]].fillna(0) >= rule["minimum_positive_fraction"]]))
                mask("marker_" + legacy_marker_key(marker, marker), marker + " associated nuclei",
                     "Whole objects satisfying the executed marker threshold.", effective, measured, len(ids), ids,
                     filename_kind="marker_" + markers[marker])
            ids = tuple(map(int, props.index[calculate_perinuclear_filter_keep(props, f["settings"])]))
            mask("combined_marker", "Combined marker-associated nuclei", "Executed perinuclear combination rule.",
                 effective, measured, len(ids), ids)
        add("measurements", RESULTS, "Object measurements", "Complete object table and executed filter provenance.",
            SCI / name, name + "_measurements", measured or ("" if props is not None else "Object table unavailable."),
            partial(_measurements, owner), files=(owner.scientific_role + "_measurements.csv", "measurement_provenance.json"), bundle=True)
        if owner.scientific_role == "nuclear":
            roi = owner.scientific_roi
            status = "Reviewed" if owner.scientific_roi_reviewed else "Provisional"
            roi_ok = (roi is not None and owner.roi_grid_compatible and roi.shape == grid.shape_zyx
                      and grid.agrees_with(owner.scientific_roi_provenance, (owner.scientific_roi_provenance or {}).get("segmentation_channel")))
            add("roi", MASKS, status + " tissue ROI", "Binary scientific tissue geometry with its recorded review status.",
                ROI / name, name + "_tissue_roi.tif", "" if roi_ok else "Compatible scientific ROI geometry is required.",
                lambda: _mask_writer(roi.copy(), self.record), extra=dict(roi_status=status, axes="ZYX",
                shape=list(grid.shape_zyx), dtype="bool", roi_provenance=owner.scientific_roi_provenance), recovery="roi")
            density = measured or _density_reason(owner, grid)
            if not density:
                draft = (self.filtering.panel.filter_settings() if self.filtering is not None and state.active_session is owner
                         else owner.filter_controls)
                if draft is not None and draft != f["settings"]:
                    density = "Apply the current filter and counting settings before exporting."

            counting = owner.quantification_result or {}
            retained_option = self.options[("session", sid, "retained")]
            eligible_ids = counting.get("retained_mask_ids", ()) if not density else ()
            add("counted", MASKS, "Eligible counting nuclei",
                "Whole nuclei included in this session’s validated counting population using its executed sampling rule.",
                SEG / name, name + "_counting_eligible.tif", density, retained_option.bind,
                extra=dict(axes="ZYX", shape=list(grid.shape_zyx), dtype=retained_option.metadata["dtype"],
                           object_count=len(eligible_ids) if not density else None, population_ids=list(eligible_ids),
                           counting_rule=counting.get("counting_rule"), roi_sha256=counting.get("scientific_roi_sha256")),
                recovery="count")
            def counting_mask():
                planes = np.asarray(counting["effective_sampling_planes"], dtype=bool)
                if planes.shape != (len(roi),):
                    raise ValueError("Counting planes are incompatible with the tissue ROI.")
                return _mask_writer(roi & planes[:, None, None], self.record)
            add("counting_roi", MASKS, "Effective counting region", "Reviewed tissue ROI on eligible counting planes.",
                ROI / name, name + "_counting_region.tif", density, counting_mask,
                extra=dict(axes="ZYX", shape=list(grid.shape_zyx), dtype="bool",
                           counting_rule=counting.get("counting_rule"), planes=counting.get("effective_sampling_planes"),
                           roi_sha256=counting.get("scientific_roi_sha256")), recovery="count")
            for key, title, desc, folder in (
                ("csv", "Validated density and scientific tables", "Counts, density, populations, filter settings and analysis summaries.", SCI),
                ("pdf", "Scientific PDF report", "Validated sampling, counting interpretation and scientific figures.", REPORT),
                ("png", "Quality control figures", "Published scientific distributions and exclusion counts with analysis configuration.", QC),
                ("tiff", "Scientific TIFF package", "Legacy uint16 raw, retained, ROI and applicable marker mask package.", SEG)):
                reason = density
                if not reason and key == "tiff" and ("session", sid, key) in self.selected:
                    if any(int(a.min()) < 0 or int(a.max()) > 65535 for a in (raw, effective)):
                        reason = "Legacy scientific TIFFs require uint16 IDs. Choose individual exact-ID masks."
                add(key, MASKS if key == "tiff" else RESULTS, title, desc, folder / name, name + "_" + key,
                    reason, partial(_scientific, state, owner, (key,), self.filtering), bundle=True,
                    recovery="roi" if not owner.scientific_roi_reviewed else "count",
                    files=export_members.scientific_files(key, state, owner) if not density else ())
            add("intensity", RESULTS, "Marker intensities", "Executed compartment measurements of eligible nuclei.",
                SCI / name, name + "_intensity", density or ("" if f.get("intensity_definitions") else
                "No executed marker intensity definitions."), partial(_compartments, state, owner), files=("compartment_metrics.json", "marker_intensities.csv"), bundle=True)
        if self.compact:
            key = ("session", sid, "intensity")
            intensity_reason = measured or ("" if f.get("intensity_definitions") else "No executed marker intensity definitions.")
            if key in self.options:
                self.options[key] = replace(self.options[key], reason=intensity_reason, recovery="measure",
                                            description="Executed compartment measurements of retained nuclei.")
            else:
                add("intensity", RESULTS, "Marker intensities", "Executed compartment measurements of retained objects.",
                    SCI / name, name + "_intensity", intensity_reason, None)
        def ngff():
            return image_writer(self.inputs("original"), dict(self.record, label_sources={owner.scientific_role: meta}),
                                "zarr", "native", {owner.scientific_role: f["filtered_masks"]})
        ngff_reason = measured
        if not ngff_reason:
            try:
                ngff()
            except ValueError as error:
                ngff_reason = str(error)
        add("ngff", MASKS, "Retained label pyramid", "OME-Zarr working fluorescence with this session’s exact retained labels.",
            SEG / name, name + "_retained.ome.zarr", ngff_reason, ngff, bundle=True, extra=dict(format="OME-Zarr 0.4"))
        self.exchange(owner, name, meta, revision, geometry, measured, raw, effective, f.get("filtered_masks"))

    def exchange(self, owner, name, meta, revision, geometry, measured, raw, effective, retained):
        s = self.settings
        array = {"raw": raw, "edited": effective, "retained": retained}[s.mask_version]
        reason = measured if s.mask_version == "retained" else geometry
        source = s.source
        data = dict(meta, format=EXCHANGE_FORMAT, representation=source, mask_version=s.mask_version,
                    intensity_conversion="per_channel_zero_to_volume_max", fluorescence_dtype="uint16",
                    mask_dtype="uint16", mask_axes="ZYX", mask_shape=list(self.grid.shape_zyx))
        recovery_owner = owner.session_id
        recovery = "segment" if geometry else "measure"
        if not reason:
            recovery = "prepare" if source == "prepared" else "z" if source == "corrected" else "outputs"
            if source.startswith("normalized/"):
                recovery, recovery_owner = "normalize", source.partition("/")[2]
        bind = None
        try:
            inputs = self.inputs(source)
            data.update(channels=list(inputs[3]), channel_names=inputs[1], processing=inputs[2])
            revision += tuple(a.__array_interface__["data"][0] for a in inputs[0])
            if not reason:
                recovery = "outputs"
                if s.mask_version == "retained" and max(owner.filtering_result["retained_ids"], default=0) > 65535:
                    raise ValueError("The selected mask exceeds uint16. Select an exact-ID mask TIFF.")
                record = dict(self.record, source=self.grid.source_path, series=self.grid.series_index, time=self.grid.time_index,
                              label_sources={owner.scientific_role: data})
                bind = partial(exchange_writer, inputs, array, record, source)
                if ("session", owner.session_id, EXCHANGE_KEY) in self.selected:
                    bind()
        except (ValueError, KeyError) as error:
            reason = reason or str(error)
        self.add(("session", owner.session_id, EXCHANGE_KEY), session_label(self.state, owner), EXCHANGE, EXCHANGE_TITLE,
                 "Export calibrated fluorescence and integer segmentation masks for external 3D visualization and proofreading.",
                 EXTERNAL / "TIFF_Exchange", name, reason, data, revision, bind,
                 recovery, recovery_owner=recovery_owner, files=EXCHANGE_FILES, bundle=True)

    def association(self, pair, modality):
        state = self.state
        is_nuclear = modality == "Nuclear_Nuclear"
        owners = [state.sessions.get(k) for k in pair.sessions]
        label = association_label(state, pair)
        name = self.names["association", pair.association_id]
        folder = ASSOC / modality / name
        current = all(owners) and (state.nuclear_pairs.current(pair) if is_nuclear else state.multi.cyt_current(pair))
        reason = "" if current else "Run current matching for this association."
        meta = dict(association_id=pair.association_id, modality=modality, sessions=[session_metadata(o) for o in owners if o],
                    matching_settings=asdict(pair.settings) if pair.settings else None, evidence_current=bool(current))
        events = pair.reviews if is_nuclear else [e for e in state.matching_pair.review.events
                                                  if (e["nuclear_session"], e["cytoplasmic_session"]) == pair.sessions]
        meta["review_revision"] = len(events)
        revision = (id(pair.result), len(events), *(id(o.quantification_result) for o in owners if o),
                    repr(pair.display) if is_nuclear else None, repr(pair.ratio_configuration) if is_nuclear else None)
        def add(kind, category, title, desc, directory, filename, blocked, bind, **kw):
            self.add(("association", pair.association_id, kind), label, category, title, desc, directory, filename,
                     blocked, kw.pop("meta", meta), revision, bind, kw.pop("recovery", "pair"), **kw)
        results_reason = reason
        if is_nuclear:
            def bind():
                return _bundle(nuclear.write_package, (nuclear.export_snapshot(state, pair),))
        else:
            if current and not self.compact:
                try:
                    matched_quantification._counting_inputs(owners[0], pair.result)
                except ValueError as error:
                    results_reason = str(error)
            def bind():
                return _bundle(matched_quantification.write_package,
                               (matched_quantification.export_snapshot(state, pair),), mkdir=True)
        add("results", RESULTS, modality.replace("_", "–") + " evidence",
            "Automatic and reviewed associations, object tables and population denominators. Nuclear pairs include QC and configured ratios.",
            folder, name + "_results", results_reason, bind, bundle=True,
            recovery="count" if current and results_reason and not is_nuclear else "pair",
            recovery_owner=pair.sessions[0] if current and results_reason and not is_nuclear else None,
            files=(export_members.nuclear_files(state, pair) if current and is_nuclear else export_members.MATCHED_FILES if not is_nuclear else ()))
        if not is_nuclear and all(owners):
            target = state.multi.source(pair.sessions[1])
            occupancy_reason = _density_reason(owners[0], self.grid)
            missing = not target or not state.multi.source(pair.sessions[0])
            if missing:
                occupancy_reason = "Current measured nuclear and cytoplasmic populations are required."
            add("occupancy", RESULTS, "Cytoplasmic volume fraction", "Retained cytoplasm inside the reference counting region.",
                folder, name + "_occupancy", occupancy_reason, partial(_compartments, state, owners[0], target),
                recovery="measure" if missing else "count", recovery_owner=pair.sessions[1] if not target else pair.sessions[0],
                files=("compartment_metrics.json",), bundle=True)
        for reviewed in (False, True):
            decision = "reviewed" if reviewed else "automatic"
            snapshot = None
            if current:
                snapshot = class_masks.capture(state, is_nuclear, reviewed, ("reference", "target"), pair=pair)
                _, outputs = snapshot
            else:
                outputs = [(side, None, dict.fromkeys(class_masks.classifications(is_nuclear, reviewed, side), ()))
                           for side in ("reference", "target")]
            def bind_classes(classes, snapshot=snapshot):
                return _bundle(class_masks.write_masks, (snapshot,), kwargs={"classes": classes})
            directory = folder / (name + "_" + decision + "_masks")
            for side, array, groups in outputs:
                for cls, ids in groups.items():
                    filename = f"{side}_{decision}_{cls.lower().replace(' ', '_')}.tif"
                    add("/".join((decision, side, cls)), MASKS, f"{decision.title()} · {side} · {cls}",
                        ("Whole cytoplasmic participants can occur in several classes." if not is_nuclear and side == "target"
                         else "Whole retained objects classified by the selected pair evidence."),
                        directory, filename, reason, bind_classes, classification=(side, cls),
                        meta=dict(meta, object_count=len(ids) if current else None, side=side, classification=cls, decisions=decision,
                                  axes="ZYX", shape=list(self.grid.shape_zyx), dtype=None if not current else
                                  "uint16" if max(ids, default=0) <= 65535 else str(array.dtype)))

    def integrated(self, selection):
        state = self.state
        owners = (selection.reference, *selection.targets)
        label = association_label(state, selection)
        name = self.names["integrated", selection.association_id]
        statuses, revisions = [], []
        for target in selection.targets:
            if target in state.sessions and selection.reference in state.sessions:
                pair, status = state.multi.component(selection.reference, target)
            else:
                pair, status = None, "Unavailable"
            statuses.append(dict(target=target, status=status, association_id=pair.association_id if pair else None,
                                 settings=asdict(pair.settings) if pair and pair.settings else None,
                                 evidence=(pair.evidence if hasattr(pair, "evidence") else state.matching_pair.review.identity(pair.result))
                                 if pair and status == "Current" else None,
                                 review_revision=len(pair.reviews) if hasattr(pair, "reviews") else sum(
                                     (e["nuclear_session"], e["cytoplasmic_session"]) == (selection.reference, target)
                                     for e in state.matching_pair.review.events)))
            revisions.append((id(pair.result) if pair else None, len(getattr(pair, "reviews", ()))))
        def bind():
            inputs = multi_quantification.capture(state, selection)
            options = {k: deepcopy(v) for k, v in selection.display.items() if k in
                       {"view", "target", "bins", "intensity", "other", "metric", "pattern", "relative", "separate"}}
            options["view"] = options.get("view", "automatic").lower()
            graph = selection.display.get("graph", multi_plots.RATES)
            def write(path):
                result = multi_quantification.project_evidence(inputs)
                return _bundle(multi_export.write_package, (result, graph, options))(path)
            return write
        reason = "" if all(c["status"] == "Current" for c in statuses) else "Run current matching for each selected component."
        self.add(("integrated", selection.association_id, "results"), label, RESULTS, "Multi-marker evidence",
                 "Unique common-reference objects, component relationships, intensity tables, observed patterns and QC.",
                 ASSOC / "Multi_Marker" / name, name + "_results", reason,
                 dict(association_id=selection.association_id, reference=selection.reference, components=statuses,
                      sessions=[session_metadata(state.sessions[k]) for k in owners if k in state.sessions]),
                 (tuple(revisions), len(state.matching_pair.review.events), repr(selection.display),
                  *(id(state.sessions[k].quantification_result) for k in owners if k in state.sessions)), bind, "pair", bundle=True,
                 files=export_members.integrated_files(selection, statuses, selection.display.get("graph", multi_plots.RATES)))
        if reason:
            if selection.reference in state.sessions and all(k in state.sessions for k in selection.targets) and state.multi.source(selection.reference):
                original = self.options[("integrated", selection.association_id, "results")]
                key = ("integrated", selection.association_id, "partial_results")
                self.options[key] = replace(original, key=key, title="Partial multi-marker evidence",
                    description="Published reference with incomplete component evidence. Tables identify unavailable and outdated components.",
                    name=name + "_partial_results", reason="", recovery="",
                    files=original.files if self.compact else (), metadata=dict(original.metadata, validity="Partial component evidence"))
            return
        inputs = multi_quantification.capture(state, selection)
        by_view = {view: {label: [] for label in inputs.source.retained_ids} for view in ("automatic", "reviewed")}
        for owner, _, pair, _ in inputs.components:
            for label_id, _, row in multi_quantification.component_observations(pair, owner.scientific_role, inputs.review):
                for view, values in by_view.items():
                    values[label_id].append(row[view])
        source = inputs.source
        base = self.options[("integrated", selection.association_id, "results")]
        for view, values in by_view.items():
            patterns = {}
            for label_id, pattern in values.items():
                patterns.setdefault(tuple(pattern), []).append(label_id)
            names = allocate({p: view + "_" + "_and_".join(p) for p in patterns})
            for pattern, ids in patterns.items():
                title = " · ".join(f"{state.sessions[k].display_name} {v}" for k, v in zip(selection.targets, pattern, strict=True))
                population = view + "/" + "/".join(pattern)
                data = dict(base.metadata, decisions=view, target_order=list(selection.targets),
                            pattern=list(pattern), label_ids=ids, object_count=len(ids),
                            axes="ZYX", shape=list(source.labels.shape), dtype=str(source.labels.dtype))
                self.add(("integrated", selection.association_id, population), label, MASKS, view.title() + " · " + title,
                         "Unique reference nuclei with this ordered combination of component outcomes.",
                         ASSOC / "Multi_Marker" / name / (view.title() + "_Masks"),
                         name + "_" + names[pattern] + ".tif", "", data, base.revision,
                         partial(_mask_writer, source.labels, self.record, ids))
