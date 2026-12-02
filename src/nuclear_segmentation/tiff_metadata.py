"""Series-scoped TIFF metadata readers. Pixel decoding belongs to the importer."""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from statistics import median
from xml.etree import ElementTree as ET

AXES = "ZYX"
OME = "OME-XML"
OME_PLANES = "OME-XML plane positions"
IMAGEJ = "ImageJ/Fiji TIFF metadata"
TIFF = "TIFF resolution tags"
SHAPED = "tifffile-shaped metadata"
EXACT_TIFF_FORMAT = "NuCytoSeg exact TIFF v1"
LSM = "Zeiss LSM metadata"
SOURCE_PRIORITY = (EXACT_TIFF_FORMAT, OME, OME_PLANES, IMAGEJ, LSM, SHAPED, TIFF)
REL_TOL = 0.001
ABS_TOL_UM = 1e-9

UNIT_TO_UM = {"µm": 1.0, "um": 1.0, "micron": 1.0, "microns": 1.0}
for abbreviation, name, multiplier in (
    ("nm", "nanometer", 1e-3),
    ("µm", "micrometer", 1.0),
    ("mm", "millimeter", 1e3),
    ("cm", "centimeter", 1e4),
    ("m", "meter", 1e6),
):
    for unit in (abbreviation, name, name + "s", name.replace("meter", "metre"),
                 name.replace("meter", "metre") + "s"):
        UNIT_TO_UM[unit] = multiplier


def unit_factor_to_um(unit):
    key = str(unit or "").strip().replace("μ", "µ").lower()
    if key not in UNIT_TO_UM:
        raise ValueError(f"Unsupported or missing physical unit {unit!r}")
    return UNIT_TO_UM[key]


def resolution_as_float(value):
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return float(value[0]) / float(value[1])
    return float(value)


def close_spacing(first, second):
    return math.isclose(first, second, rel_tol=REL_TOL, abs_tol=ABS_TOL_UM)


def _raw(value):
    """Keep raw values serializable, including invalid NaN and infinity."""
    if isinstance(value, (list, tuple)):
        return [_raw(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _raw(item) for key, item in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


@dataclass(frozen=True)
class CalibrationCandidate:
    source: str
    field: str
    original_value: object
    original_unit: str | None
    spacing_um: float | None
    diagnostic: str | None = None
    assumed_unit: str | None = None


@dataclass(frozen=True)
class AxisCalibration:
    axis: str
    candidates: tuple[CalibrationCandidate, ...]
    status: str
    diagnostics: tuple[str, ...]

    @property
    def preferred(self):
        return next((candidate for candidate in self.candidates if candidate.spacing_um is not None), None)


@dataclass(frozen=True)
class SeriesMetadata:
    series: object
    source_format: str
    calibration: tuple[AxisCalibration, ...]
    sources: tuple[str, ...]
    channels: tuple[dict, ...]
    acquisition: dict
    warnings: tuple[str, ...]
    axes_diagnostics: tuple[str, ...]


@dataclass
class _Metadata:
    candidates: dict = field(default_factory=lambda: {axis: [] for axis in AXES})
    sources: list = field(default_factory=list)
    channels: tuple = ()
    acquisition: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    axes_diagnostics: list = field(default_factory=list)
    notes: dict = field(default_factory=lambda: {axis: [] for axis in AXES})

    def add(self, axis, source, field_name, value, unit, *, default_unit=None, reciprocal=False):
        try:
            if isinstance(value, bool):
                raise ValueError("Expected a number")
            number = resolution_as_float(value) if reciprocal else float(value)
            if not math.isfinite(number) or number <= 0:
                raise ValueError("Expected a positive finite number")
            physical_unit = unit if unit is not None else default_unit
            if source == TIFF and physical_unit == "inch":
                factor = 25400.0
            else:
                factor = unit_factor_to_um(physical_unit)
            spacing = factor / number if reciprocal else factor * number
            if not math.isfinite(spacing) or spacing <= 0:
                raise ValueError("Converted spacing must be positive and finite")
        except (ValueError, TypeError, ArithmeticError) as error:
            spacing, diagnostic = None, f"{source} {field_name} ({axis}): {error}."
        else:
            diagnostic = None
        self.candidates[axis].append(CalibrationCandidate(
            source, field_name, _raw(value), None if unit is None else str(unit), spacing, diagnostic,
            default_unit if unit is None else None,
        ))

    def resolve_axes(self):
        result = []
        for axis in AXES:
            candidates = tuple(sorted(self.candidates[axis], key=lambda c: SOURCE_PRIORITY.index(c.source)))
            valid = [c for c in candidates if c.spacing_um is not None]
            diagnostics = [c.diagnostic for c in candidates if c.diagnostic]
            conflict = any(
                not close_spacing(first.spacing_um, second.spacing_um)
                for index, first in enumerate(valid) for second in valid[index + 1:]
            )
            if conflict:
                values = ", ".join(f"{c.spacing_um:g} µm ({c.source})" for c in valid)
                diagnostics.append(f"Conflicting {axis} spacing values: {values}. Select a source or enter a value.")
            status = "conflicting" if conflict else "invalid" if diagnostics else "detected" if valid else "missing"
            if not valid and not diagnostics:
                diagnostics.append(f"{axis} spacing is missing. Enter the spacing in µm.")
            result.append(AxisCalibration(axis, candidates, status, tuple(self.notes[axis] + diagnostics)))
        return tuple(result)


_UNSET = object()


def resolve_axis_calibration(axis, *, override=_UNSET, choice=_UNSET):
    """Validate one decision without copying the raw metadata."""
    if override is not _UNSET:
        try:
            value = float(override)
            if isinstance(override, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError
        except (ValueError, TypeError, OverflowError) as error:
            raise ValueError(f"{axis.axis} spacing must be a positive finite number in µm.") from error
        return {"decision": "manual", "spacing_um": value, "source": "manual override",
                "selected_field": None}

    if choice is _UNSET:
        if axis.status != "detected":
            explanation = " ".join(axis.diagnostics)
            raise ValueError(f"Complete physical calibration requires resolving {axis.axis} spacing. {explanation}")
        candidate, decision = axis.preferred, "automatic"
    else:
        if type(choice) is not int or not 0 <= choice < len(axis.candidates):
            raise ValueError(f"Choose an available metadata value for {axis.axis} spacing.")
        candidate, decision = axis.candidates[choice], "selected metadata"
    if candidate is None or candidate.spacing_um is None:
        raise ValueError(f"Choose a valid metadata value for {axis.axis} spacing.")
    return {"decision": decision, "spacing_um": candidate.spacing_um, "source": candidate.source,
            "selected_field": candidate.field}


def resolve_calibration(calibration, overrides=None, choices=None):
    """Apply explicit per-axis decisions and serialize the complete audit record."""
    overrides = overrides or {}
    choices = choices or {}
    if (set(overrides) | set(choices)) - set(AXES) or set(overrides) & set(choices):
        raise ValueError("Choose at most one calibration decision for each Z/Y/X axis.")
    records = {}
    for axis in calibration:
        resolution = resolve_axis_calibration(
            axis, override=overrides.get(axis.axis, _UNSET), choice=choices.get(axis.axis, _UNSET),
        )
        records[axis.axis] = {
            **resolution,
            "status": axis.status,
            "candidates": [asdict(item) for item in axis.candidates],
            "diagnostics": list(axis.diagnostics),
        }
    spacing = tuple(records[axis]["spacing_um"] for axis in AXES)
    source = " + ".join(dict.fromkeys(records[axis]["source"] for axis in AXES))
    return spacing, source, records


def _children(node, name):
    return [child for child in node if child.tag.rsplit("}", 1)[-1] == name]


def _child(node, name):
    return next(iter(_children(node, name)), None)


def _axis_size(series, axis):
    return series.shape[series.axes.index(axis)] if axis in series.axes else 1


def ome_document(tif):
    xml = tif.ome_metadata
    if not xml:
        description = tif.pages.first.description or ""
        if re.search(r"<(?:[\w.-]+:)?OME(?:\s|>)", description):
            xml = description
    if not xml:
        return None, None, False
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as error:
        return None, f"OME-XML could not be parsed ({error}). Verify the image axes.", True
    return (root, None, True) if root.tag.rsplit("}", 1)[-1] == "OME" else (None, None, False)


def image_series(tif, ome_root=None):
    """Use generic TIFF axes when broken OME layout cannot be interpreted."""
    try:
        series_list = tif.series
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        if ome_root is None and not (tif.is_shaped or tif.is_imagej or tif.is_lsm):
            raise
        series_list = tif.series(kind="generic")
    series = tuple((index, item) for index, item in enumerate(series_list)
                   if not item.keyframe.is_reduced)
    if not series:
        raise ValueError("The TIFF contains no readable full-resolution image series.")
    return series


def _ome_image(tif, root, series):
    """Bind OME Image metadata to a physical IFD belonging to its Pixels."""
    if series.kind != "ome":
        return None, None
    first_ifd = series.keyframe.index
    matching = []
    for image in _children(root, "Image"):
        pixels = _child(image, "Pixels")
        if pixels is None:
            continue
        for entry in _children(pixels, "TiffData"):
            uuid = _child(entry, "UUID")
            if uuid is not None and (uuid.text or "").strip() != root.get("UUID"):
                if (uuid.get("FileName") or "").casefold() != tif.filename.casefold():
                    continue
            try:
                start = int(entry.get("IFD", 0))
                count = int(entry.get("PlaneCount", entry.get("NumPlanes", 1 if "IFD" in entry.attrib else len(tif.pages))))
            except ValueError:
                continue
            if start <= first_ifd < start + count:
                matching.append((image, pixels))
                break
    return matching[0] if len(matching) == 1 else (None, None)


def _ome_plane_spacing(meta, pixels, series):
    groups = {}
    planes = [plane for plane in _children(pixels, "Plane") if "PositionZ" in plane.attrib]
    count = _axis_size(series, "Z")
    if not planes or count < 2:
        return
    meta.sources.append(OME_PLANES)
    raw = [
        {key: plane.get(key) for key in ("TheZ", "TheC", "TheT", "PositionZ", "PositionZUnit")}
        for plane in planes
    ]
    try:
        for plane in raw:
            t, c, z = (int(plane[key]) for key in ("TheT", "TheC", "TheZ"))
            group = groups.setdefault((t, c), {})
            if not (0 <= t < _axis_size(series, "T") and 0 <= c < _axis_size(series, "C")
                    and 0 <= z < count and z not in group):
                raise ValueError("Plane indices are inconsistent or duplicated")
            # OME PositionZ defaults to reference-frame units, which are nonphysical.
            value = float(plane["PositionZ"]) * unit_factor_to_um(plane["PositionZUnit"])
            if not math.isfinite(value):
                raise ValueError("Plane positions must be finite")
            group[z] = value
        if any(len(group) != count for group in groups.values()):
            raise ValueError("A timepoint/channel with positions lacks one or more Z planes")
        steps = [[group[z + 1] - group[z] for z in range(count - 1)] for group in groups.values()]
        if any(not (all(step > 0 for step in stack) or all(step < 0 for step in stack)) for stack in steps):
            raise ValueError("Z positions are repeated or out of order")
        distances = [abs(step) for stack in steps for step in stack]
        spacing = median(distances)
        if not math.isfinite(spacing) or any(not close_spacing(step, spacing) for step in distances):
            raise ValueError("Z-plane positions are irregularly spaced")
    except (ValueError, TypeError, ArithmeticError) as error:
        diagnostic = f"OME-XML PositionZ could not establish uniform Z spacing. {error}."
        if "irregularly spaced" in str(error) or "repeated or out of order" in str(error):
            meta.candidates["Z"].append(CalibrationCandidate(OME_PLANES, "PositionZ", raw, None, None, diagnostic))
        else:
            meta.notes["Z"].append(diagnostic)
    else:
        meta.candidates["Z"].append(CalibrationCandidate(OME_PLANES, "PositionZ", raw, None, spacing))


def _read_ome(meta, tif, root, series):
    meta.sources.append(OME)
    image, pixels = _ome_image(tif, root, series)
    if image is None:
        meta.axes_diagnostics.append(
            "OME-XML could not be matched unambiguously to this TIFF series. Confirm how to interpret its axes."
        )
        return
    for axis in AXES:
        name = f"PhysicalSize{axis}"
        if name in pixels.attrib:
            meta.add(axis, OME, name, pixels.get(name), pixels.get(name + "Unit"), default_unit="µm")
        else:
            meta.notes[axis].append(f"{name} was not found in OME-XML.")
    channels = _children(pixels, "Channel")
    for axis in "TCZYX":
        try:
            expected = int(pixels.get("Size" + axis))
        except (ValueError, TypeError):
            expected = None
        if expected != _axis_size(series, axis):
            meta.axes_diagnostics.append(f"OME-XML Size{axis} ({expected}) disagrees with TIFF dimensions.")
    if len(channels) != _axis_size(series, "C"):
        meta.axes_diagnostics.append(
            f"OME-XML describes {len(channels)} channel(s) for {_axis_size(series, 'C')} TIFF channel(s)."
        )
    elif all(int(channel.get("SamplesPerPixel", "1")) == 1 for channel in channels):
        keys = {
            "ID": "id", "Name": "original_name", "Fluor": "fluorophore", "Color": "color",
            "ExcitationWavelength": "excitation_wavelength",
            "ExcitationWavelengthUnit": "excitation_wavelength_unit",
            "EmissionWavelength": "emission_wavelength",
            "EmissionWavelengthUnit": "emission_wavelength_unit",
        }
        records = []
        for channel in channels:
            record = {key: channel.get(attr) for attr, key in keys.items() if attr in channel.attrib}
            for key in ("excitation_wavelength", "emission_wavelength"):
                if key in record:
                    record.setdefault(key + "_unit", "nm")
            records.append(dict(record, source=OME))
        meta.channels = tuple(records)
    _ome_plane_spacing(meta, pixels, series)
    for attr, key in (("ID", "ome_image_id"), ("Name", "ome_image_name")):
        if image.get(attr):
            meta.acquisition[key] = image.get(attr)
    for attr, key in (("AcquisitionDate", "acquisition_date"), ("Description", "description")):
        node = _child(image, attr)
        if node is not None and node.text:
            meta.acquisition[key] = node.text.strip()
    for plane in _children(pixels, "Plane"):
        if any("Position" + axis in plane.attrib for axis in AXES):
            keys = ("TheZ", "TheC", "TheT", "PositionX", "PositionY", "PositionZ",
                    "PositionXUnit", "PositionYUnit", "PositionZUnit")
            meta.acquisition["first_reported_plane_position"] = {
                key: plane.get(key) for key in keys if key in plane.attrib
            }
            break
    for key in ("TimeIncrement", "TimeIncrementUnit", "DimensionOrder", "Type", "SignificantBits"):
        if pixels.get(key) is not None:
            meta.acquisition[key] = pixels.get(key)
    settings = _child(image, "ObjectiveSettings")
    instrument_ref = _child(image, "InstrumentRef")
    if settings is not None and instrument_ref is not None:
        for instrument in _children(root, "Instrument"):
            if instrument.get("ID") == instrument_ref.get("ID"):
                objective = next((item for item in _children(instrument, "Objective")
                                  if item.get("ID") == settings.get("ID")), None)
                if objective is not None:
                    meta.acquisition["objective"] = dict(objective.attrib)


def _read_resolution(meta, tags, imagej):
    meta.sources.append(TIFF)
    unit = tags.get("ResolutionUnit")
    try:
        code = int(unit.value) if unit is not None else None
    except (TypeError, ValueError):
        code = str(unit.value)
    for axis in "XY":
        tag = tags.get(axis + "Resolution")
        if tag is None:
            continue
        if code in (2, 3, 4, 5):
            physical_unit = {2: "inch", 3: "centimeter", 4: "millimeter", 5: "micrometer"}[code]
            meta.add(axis, TIFF, tag.name, tag.value, physical_unit, reciprocal=True)
        elif code in (None, 1):
            if imagej.get("unit"):
                meta.add(axis, IMAGEJ, tag.name, tag.value, imagej["unit"], reciprocal=True)
            else:
                unit_name = "none" if code == 1 else None
                meta.candidates[axis].append(CalibrationCandidate(TIFF, tag.name, _raw(tag.value), unit_name, None))
                if tag.value != (1, 1):
                    meta.notes[axis].append(f"{tag.name} has no reliable physical unit.")
        else:
            meta.add(axis, TIFF, tag.name, tag.value, f"TIFF ResolutionUnit {code}", reciprocal=True)


def _channel_records(names, source):
    return tuple({"original_name": name, "source": source} for name in names)


def _read_imagej(meta, tif, series):
    if not tif.is_imagej or series.keyframe.index != 0:
        return {}
    meta.sources.append(IMAGEJ)
    if series.kind != "imagej":
        meta.axes_diagnostics.append("ImageJ/Fiji hyperstack dimensions could not be read. Verify the image axes.")
        return {}
    record = tif.imagej_metadata or {}
    if "spacing" in record:
        meta.add("Z", IMAGEJ, "spacing", record["spacing"], record.get("unit"))
    for key in ("finterval", "tunit", "fps", "mode", "Info"):
        if key in record:
            meta.acquisition.setdefault("imagej", {})[key] = _raw(record[key])
    labels = record.get("Labels")
    count = _axis_size(series, "C")
    planes = count * _axis_size(series, "Z") * _axis_size(series, "T")
    if isinstance(labels, list) and len(labels) == planes and all(isinstance(label, str) for label in labels):
        # ImageJ labels describe individual planes. Only a label repeated for
        # the same channel throughout a hyperstack can name that channel.
        names = [labels[index] if len(set(labels[index::count])) == 1 else "" for index in range(count)]
        if any(names):
            meta.channels = _channel_records(names, IMAGEJ)
    return record


def _read_shaped(meta, series):
    description = series.keyframe.shaped_description
    if description is None:
        return
    meta.sources.append(SHAPED)
    try:
        record = json.loads(description)
        if not isinstance(record, dict):
            raise ValueError("Expected a JSON object")
    except (TypeError, ValueError) as error:
        meta.axes_diagnostics.append(f"The tifffile-shaped description is malformed ({error}). Verify the image axes.")
        return
    declared_shape = record.get("shape")
    declared_axes = record.get("axes")
    if ((declared_shape is not None and declared_shape != list(series.shape))
            or (declared_axes is not None and declared_axes != series.axes)):
        meta.axes_diagnostics.append("The tifffile-shaped description disagrees with TIFF dimensions or axes.")
    for axis in AXES:
        name = f"PhysicalSize{axis}"
        if name in record:
            meta.add(axis, SHAPED, name, record[name], record.get(name + "Unit"))
    exact = record.get("nucytoseg")
    if isinstance(exact, dict) and exact.get("format") == EXACT_TIFF_FORMAT:
        meta.sources.append(EXACT_TIFF_FORMAT)
        values = exact.get("spacing_zyx_um")
        if not isinstance(values, list) or len(values) != 3:
            values = [None] * 3
        for axis, value in zip(AXES, values):
            meta.add(axis, EXACT_TIFF_FORMAT, "spacing_zyx_um", value, "µm")
        if series.axes not in ("CZYX", "ZYX"):
            meta.axes_diagnostics.append("NuCytoSeg exact TIFF requires CZYX or ZYX axes. Verify the image axes.")
        translation = exact.get("translation_zyx_um")
        if (isinstance(translation, list) and len(translation) == 3
                and all(type(value) in (int, float) and math.isfinite(value) for value in translation)):
            meta.acquisition["exported_translation_zyx_um"] = translation
        else:
            meta.warnings.append("NuCytoSeg exact TIFF translation is missing or invalid.")
        names, source = exact.get("channels"), EXACT_TIFF_FORMAT
    else:
        channel = record.get("Channel")
        names = channel.get("Name") if isinstance(channel, dict) else record.get("channel_names")
        if isinstance(names, str):
            names = [names]
        source = SHAPED
    if (isinstance(names, list) and len(names) == _axis_size(series, "C")
            and all(isinstance(name, str) for name in names)):
        if not meta.channels:
            meta.channels = _channel_records(names, source)
    elif names is not None:
        meta.axes_diagnostics.append(f"{source} channel names do not match the TIFF channel count.")


def _read_lsm(meta, tif, series):
    if not tif.is_lsm or series.keyframe.index != 0:
        return
    meta.sources.append(LSM)
    if series.kind != "lsm":
        meta.axes_diagnostics.append("Zeiss LSM dimensions could not be read. Verify the image axes.")
        return
    record = tif.lsm_metadata or {}
    for axis in AXES:
        key = f"VoxelSize{axis}"
        if key in record:
            meta.add(axis, LSM, key, record[key], "m")
    channel_colors = record.get("ChannelColors") or {}
    names = channel_colors.get("ColorNames")
    colors = channel_colors.get("Colors")
    count = _axis_size(series, "C")
    if names is not None and len(names) != count:
        meta.axes_diagnostics.append("Zeiss LSM channel names do not match the TIFF channel count.")
    if (names is not None and len(names) == count) or (colors is not None and len(colors) == count):
        records = []
        for index in range(count):
            channel = {"source": LSM}
            if names is not None and len(names) == count:
                channel["original_name"] = str(names[index])
            if colors is not None and len(colors) == count:
                channel["color"] = [int(component) for component in colors[index]]
            records.append(channel)
        meta.channels = tuple(records)
    for key in ("ScanType", "TimeIntervall", "SpectralScan"):
        if key in record:
            meta.acquisition.setdefault("lsm", {})[key] = _raw(record[key])


def read_series_metadata(tif, series, ome_document):
    root, syntax_warning, is_ome = ome_document
    meta = _Metadata()
    if syntax_warning:
        meta.sources.append(OME)
        meta.axes_diagnostics.append(syntax_warning)
    if root is not None:
        if _child(root, "BinaryOnly") is not None:
            raise ValueError("This OME-TIFF uses a companion metadata file.")
        _read_ome(meta, tif, root, series)
    if series.kind == "ome" and (series.is_multifile or any(page is None for page in series)):
        raise ValueError("This OME-TIFF series needs companion files or contains missing image planes.")
    _read_lsm(meta, tif, series)
    imagej = _read_imagej(meta, tif, series)
    _read_shaped(meta, series)
    tags = series.keyframe.tags
    _read_resolution(meta, tags, imagej)
    for name in ("DateTime", "Make", "Model", "Software", "Artist", "HostComputer", "Orientation"):
        tag = tags.get(name)
        if tag is not None:
            meta.acquisition[name] = _raw(tag.value)
    if "acquisition_date" in meta.acquisition:
        try:
            datetime.fromisoformat(meta.acquisition["acquisition_date"])
        except ValueError:
            meta.warnings.append("OME acquisition date is not a valid date or time.")
    elif "DateTime" in meta.acquisition:
        try:
            datetime.strptime(str(meta.acquisition["DateTime"]), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            meta.warnings.append("The TIFF DateTime tag is not a valid date and time.")
    else:
        meta.warnings.append("Acquisition date is unavailable.")
    if not meta.channels or not any(str(item.get("original_name") or "").strip() for item in meta.channels):
        meta.warnings.append("Channel names are unavailable. Generic channel names will be used.")
    if any(not item.get("fluorophore") for item in meta.channels):
        meta.warnings.append("Fluorophore metadata is unavailable for one or more channels.")
    return SeriesMetadata(series, "OME-TIFF" if is_ome else "TIFF",
                          meta.resolve_axes(), tuple(meta.sources), meta.channels,
                          meta.acquisition, tuple(meta.warnings), tuple(meta.axes_diagnostics))


def series_metadata(tif, series_index=0):
    document = ome_document(tif)
    series = dict(image_series(tif, document[0])).get(series_index)
    if series is None:
        raise ValueError(f"Image series {series_index} is unavailable.")
    return read_series_metadata(tif, series, document)
