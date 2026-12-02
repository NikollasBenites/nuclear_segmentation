import json
from dataclasses import replace

import numpy as np
import pytest
import tifffile

from nuclear_segmentation.core import file_sha256, read_voxel_spacing_um
from nuclear_segmentation.export_profiles import _write_exact_tiff
from nuclear_segmentation.image_import import inspect_tiff, inspect_tiff_catalog, load_tiff_dataset
from nuclear_segmentation.native_project import _open_source, snapshot_state
from nuclear_segmentation.project_state import ProjectState
from nuclear_segmentation.tiff_metadata import EXACT_TIFF_FORMAT, IMAGEJ, OME, OME_PLANES, SHAPED, TIFF


SPACING = {"PhysicalSizeZ": 2.0, "PhysicalSizeY": 0.4, "PhysicalSizeX": 0.5}


def _write_ome(path, metadata, **kwargs):
    data = np.arange(3 * 5 * 7, dtype=np.uint16).reshape(3, 5, 7)
    tifffile.imwrite(path, data, ome=True, photometric="minisblack",
                    metadata={"axes": "ZYX", **metadata}, **kwargs)
    return data


def _axes(inspection):
    return {axis.axis: axis for axis in inspection.calibration}


@pytest.mark.parametrize("keys", [("X", "Y"), ("X",)])
def test_partial_ome_preserves_independent_axes(tmp_path, keys):
    source = tmp_path / "partial.ome.tif"
    pixels = _write_ome(source, {f"PhysicalSize{axis}": SPACING[f"PhysicalSize{axis}"] for axis in keys})
    result = inspect_tiff(source)
    assert result.needs_resolution
    assert result.voxel_spacing_zyx_um is None
    axes = _axes(result)
    for axis in "ZYX":
        if axis in keys:
            assert axes[axis].preferred.source == OME
            assert axes[axis].preferred.spacing_um == SPACING[f"PhysicalSize{axis}"]
        else:
            assert axes[axis].status == "missing"
            assert f"PhysicalSize{axis} was not found" in " ".join(axes[axis].diagnostics)
    overrides = {axis: SPACING[f"PhysicalSize{axis}"] for axis in "ZYX" if axis not in keys}
    dataset = load_tiff_dataset(source, calibration_overrides=overrides)
    np.testing.assert_array_equal(dataset.data_czyx[0], pixels)
    resolved = dataset.acquisition_metadata["tiff_metadata"]["calibration"]
    assert [resolved[axis]["decision"] for axis in "ZYX"] == [
        "automatic" if axis in keys else "manual" for axis in "ZYX"
    ]


@pytest.mark.parametrize("unit, x, y", [("INCH", 2.54, 5.08), ("CENTIMETER", 1.0, 2.0)])
def test_tiff_resolution_completes_ome_z(tmp_path, unit, x, y):
    source = tmp_path / "hybrid.ome.tif"
    _write_ome(source, {"PhysicalSizeZ": 3}, resolution=(10000, 5000), resolutionunit=unit)
    assert not inspect_tiff(source).needs_resolution
    dataset = load_tiff_dataset(source)
    assert dataset.voxel_spacing_zyx_um == pytest.approx((3, y, x))
    record = dataset.acquisition_metadata["tiff_metadata"]["calibration"]["X"]
    assert record["source"] == TIFF
    assert record["candidates"][0]["original_value"] == [10000, 1]


def test_unitless_tiff_resolution_does_not_create_physical_spacing(tmp_path):
    source = tmp_path / "unitless.tif"
    tifffile.imwrite(source, np.zeros((3, 5, 7), "uint8"), photometric="minisblack",
                    metadata={"axes": "ZYX"}, resolution=(5, 10), resolutionunit="NONE")
    result = inspect_tiff(source)
    assert all(axis.status == "missing" for axis in result.calibration)
    assert "no reliable physical unit" in " ".join(_axes(result)["X"].diagnostics)
    assert _axes(result)["X"].candidates[0].original_value == [5, 1]


def test_imagej_calibration_and_consistent_plane_labels(tmp_path):
    source = tmp_path / "fiji.tif"
    pixels = np.arange(3 * 2 * 5 * 7, dtype=np.uint16).reshape(3, 2, 5, 7)
    tifffile.imwrite(source, pixels, imagej=True, photometric="minisblack",
                    resolution=(2, 4), resolutionunit="NONE",
                    metadata={"axes": "ZCYX", "unit": "um", "spacing": 2.5,
                              "Labels": ["first", "second"] * 3, "finterval": 0.1})
    dataset = load_tiff_dataset(source)
    assert dataset.voxel_spacing_zyx_um == (2.5, 0.25, 0.5)
    assert dataset.calibration_source == IMAGEJ
    assert [channel.original_name for channel in dataset.channels] == ["first", "second"]
    assert dataset.acquisition_metadata["imagej"]["finterval"] == 0.1
    np.testing.assert_array_equal(dataset.data_czyx, pixels.transpose(1, 0, 2, 3))


@pytest.mark.parametrize("unit, raw, expected", [
    ("nm", 500, 0.5), ("µm", 0.5, 0.5), ("μm", 0.5, 0.5),
    ("mm", 0.002, 2), ("cm", 0.002, 20), ("m", 0.000002, 2),
])
def test_physical_units_and_original_provenance(tmp_path, unit, raw, expected):
    source = tmp_path / "units.ome.tif"
    _write_ome(source, {**SPACING, "PhysicalSizeX": raw, "PhysicalSizeXUnit": unit})
    record = load_tiff_dataset(source).acquisition_metadata["tiff_metadata"]["calibration"]["X"]
    candidate = record["candidates"][0]
    assert candidate["original_unit"] == unit
    assert float(candidate["original_value"]) == raw
    assert record["spacing_um"] == pytest.approx(expected)


@pytest.mark.parametrize("value, unit", [
    (0, "µm"), (-0.5, "µm"), ("NaN", "µm"), ("inf", "µm"),
    ("-inf", "µm"), ("bad", "µm"), (1.0, "reference frame"),
])
def test_invalid_calibration_retains_specific_diagnostics(tmp_path, value, unit):
    source = tmp_path / "invalid.ome.tif"
    _write_ome(source, {**SPACING, "PhysicalSizeZ": value, "PhysicalSizeZUnit": unit})
    axis = _axes(inspect_tiff(source))["Z"]
    assert axis.status == "invalid"
    assert axis.candidates[0].spacing_um is None
    assert "PhysicalSizeZ" in axis.diagnostics[0]
    with pytest.raises(ValueError, match="PhysicalSizeZ"):
        load_tiff_dataset(source)
    result = load_tiff_dataset(source, calibration_overrides={"Z": 1.5})
    json.dumps(result.acquisition_metadata, allow_nan=False)


def test_malformed_ome_axes_are_explicitly_recoverable(tmp_path):
    source = tmp_path / "malformed.ome.tif"
    pixels = np.arange(3 * 5 * 7, dtype="uint8").reshape(3, 5, 7)
    tifffile.imwrite(source, pixels, photometric="minisblack", metadata=None,
                    description="<?xml version='1.0'?><OME><Image></OME>")
    inspection = inspect_tiff(source)
    assert inspection.needs_resolution
    assert "could not be parsed" in inspection.axes_diagnostics[0]
    with pytest.raises(ValueError, match="Confirm"):
        load_tiff_dataset(source, spacing_override=(2, 0.4, 0.5))
    result = load_tiff_dataset(source, axes_override="ZYX", spacing_override=(2, 0.4, 0.5))
    np.testing.assert_array_equal(result.data_czyx[0], pixels)
    assert result.acquisition_metadata["tiff_metadata"]["axes_decision"] == "manual"


@pytest.mark.parametrize("tag_spacing, status", [(1.5, "conflicting"), (0.5002, "detected")])
def test_source_conflicts_and_rounding(tmp_path, tag_spacing, status):
    source = tmp_path / "sources.ome.tif"
    _write_ome(source, SPACING, resolution=(10000 / tag_spacing, 25000), resolutionunit="CENTIMETER")
    inspected = inspect_tiff(source)
    axis = _axes(inspected)["X"]
    assert axis.status == status
    if status == "conflicting":
        assert "OME-XML" in axis.diagnostics[-1] and TIFF in axis.diagnostics[-1]
        with pytest.raises(ValueError, match="Conflicting X"):
            load_tiff_dataset(source)
        choice = next(i for i, candidate in enumerate(axis.candidates) if candidate.source == TIFF)
        result = load_tiff_dataset(source, calibration_choices={"X": choice})
        assert result.voxel_spacing_zyx_um[-1] == pytest.approx(tag_spacing)
        assert result.acquisition_metadata["tiff_metadata"]["calibration"]["X"]["decision"] == "selected metadata"
    else:
        assert load_tiff_dataset(source).voxel_spacing_zyx_um[-1] == 0.5


def test_shaped_metadata_has_explicit_units_and_channel_count(tmp_path):
    source = tmp_path / "shaped.tif"
    metadata = {"axes": "CZYX", "channel_names": ["One", "Two"]}
    for axis in "ZYX":
        metadata[f"PhysicalSize{axis}"] = SPACING[f"PhysicalSize{axis}"]
        metadata[f"PhysicalSize{axis}Unit"] = "um"
    pixels = np.zeros((2, 3, 5, 7), "uint16")
    tifffile.imwrite(source, pixels, photometric="minisblack", metadata=metadata)
    assert load_tiff_dataset(source).calibration_source == SHAPED
    assert inspect_tiff(source).channel_names == ("One", "Two")
    metadata["channel_names"] = ["Extra", "Labels", "Here"]
    tifffile.imwrite(source, pixels, photometric="minisblack", metadata=metadata)
    assert "channel count" in inspect_tiff(source).axes_diagnostics[0]
    assert [c.name for c in load_tiff_dataset(source, axes_override="CZYX").channels] == ["Channel 1", "Channel 2"]


def test_independent_ome_series_pyramid_and_missing_duplicate_names(tmp_path):
    source = tmp_path / "multiple.ome.tif"
    first = np.arange(2 * 3 * 10 * 14, dtype="uint16").reshape(2, 3, 10, 14)
    second = np.full((4, 3, 5, 7), 65500, dtype="uint16")
    with tifffile.TiffWriter(source, ome=True) as writer:
        writer.write(first, photometric="minisblack", subifds=1, metadata={
            "axes": "CZYX", "Name": "Series A", **SPACING, "Channel": {"Name": ["A", "B"]},
        })
        writer.write(first[..., ::2, ::2], photometric="minisblack", subfiletype=1)
        writer.write(second, photometric="minisblack", metadata={
            "axes": "CZYX", "Name": "Series B", **SPACING, "PhysicalSizeZ": 5,
            "AcquisitionDate": "2026-01-15T10:30:00",
            "Channel": {"Name": ["Same", "Same", "", "Same (2)"],
                        "EmissionWavelength": [405, 450, 500, 610],
                        "ExcitationWavelength": [300, 350, 390, 550],
                        "Fluor": ["one", "two", "", ""], "Color": [1, 2, 3, 4]},
        })
    catalog, _ = inspect_tiff_catalog(source)
    assert [(entry.index, entry.name) for entry in catalog] == [(0, "Series A"), (1, "Series B")]
    assert catalog[0].channel_names == ("A", "B")
    result = load_tiff_dataset(source, series_index=1)
    assert result.voxel_spacing_zyx_um == (5, 0.4, 0.5)
    assert [c.original_name for c in result.channels] == ["Same", "Same", "", "Same (2)"]
    assert [c.name for c in result.channels] == ["Same", "Same (2)", "Channel 3", "Same (2) (2)"]
    assert result.series_identifier == "1"
    assert result.acquisition_metadata["acquisition_date"] == "2026-01-15T10:30:00"
    channel = result.acquisition_metadata["tiff_metadata"]["detected_channels"][0]
    assert channel["emission_wavelength"] == "405" and channel["excitation_wavelength"] == "300"
    assert channel["emission_wavelength_unit"] == "nm"
    assert channel["color"] == "1" and channel["fluorophore"] == "one"
    assert result.data_czyx.dtype == second.dtype
    np.testing.assert_array_equal(result.data_czyx, second)


@pytest.mark.parametrize("z, expected", [([-750, 500, 1750], 1.25), ([0, 1000, 2600], None)])
def test_plane_positions_are_regular_or_require_explicit_resolution(tmp_path, z, expected):
    source = tmp_path / "position.ome.tif"
    _write_ome(source, {
        "PhysicalSizeX": 0.5, "PhysicalSizeY": 0.4,
        "Plane": {"PositionZ": z, "PositionZUnit": ["nm"] * 3},
    })
    inspected = inspect_tiff(source)
    if expected is None:
        assert _axes(inspected)["Z"].status == "invalid"
        assert "irregularly spaced" in _axes(inspected)["Z"].diagnostics[-1]
        with pytest.raises(ValueError, match="irregularly spaced"):
            load_tiff_dataset(source)
    else:
        result = load_tiff_dataset(source)
        assert result.voxel_spacing_zyx_um[0] == expected
        assert result.acquisition_metadata["tiff_metadata"]["calibration"]["Z"]["source"] == OME_PLANES


def test_ome_positions_with_default_reference_frame_do_not_provide_spacing(tmp_path):
    source = tmp_path / "reference.ome.tif"
    _write_ome(source, {"PhysicalSizeX": 0.5, "PhysicalSizeY": 0.4,
                        "Plane": {"PositionZ": [1, 3, 5]}})
    axis = _axes(inspect_tiff(source))["Z"]
    assert axis.status == "missing"
    assert "physical unit" in " ".join(axis.diagnostics)


def test_axes_are_never_guessed_and_inspection_does_not_decode_pixels(tmp_path, monkeypatch):
    source = tmp_path / "unknown.tif"
    pixels = np.arange(3 * 5 * 7, dtype="uint16").reshape(3, 5, 7)
    tifffile.imwrite(source, pixels, photometric="minisblack", metadata={"axes": "QYX"})
    with monkeypatch.context() as patch:
        patch.setattr(tifffile.TiffPageSeries, "asarray", lambda *a: pytest.fail("Pixels were decoded"))
        inspection = inspect_tiff(source)
        assert inspection.needs_resolution
    with pytest.raises(ValueError, match="Unsupported non-singleton axis 'Q'"):
        load_tiff_dataset(source, spacing_override=(2, 0.4, 0.5))
    result = load_tiff_dataset(source, axes_override="TYX", time_index=1, spacing_override=(2, 0.4, 0.5))
    np.testing.assert_array_equal(result.data_czyx[0, 0], pixels[1])


@pytest.mark.parametrize("dtype", ["float32", "int64"])
def test_nucytoseg_exported_tiff_preserves_spacing_names_and_values(tmp_path, dtype):
    source = tmp_path / "exact.tif"
    original = np.arange(2 * 3 * 5 * 7, dtype=dtype).reshape(2, 3, 5, 7) - 52
    spacing = (1.5, 0.55, 0.4)
    record = {"spacing_zyx_um": spacing, "translation_zyx_um": (0.0, 1.2, 0.8),
              "channels": ["First", "Second"]}
    _write_exact_tiff(source, original, "CZYX", record)
    dataset = load_tiff_dataset(source)
    assert dataset.voxel_spacing_zyx_um == spacing
    assert read_voxel_spacing_um(source)[0] == spacing
    assert [c.name for c in dataset.channels] == record["channels"]
    assert dataset.calibration_source == (OME if dtype == "float32" else EXACT_TIFF_FORMAT)
    if dtype == "float32":
        assert float(dataset.acquisition_metadata["first_reported_plane_position"]["PositionY"]) == 1.2
    else:
        assert dataset.acquisition_metadata["exported_translation_zyx_um"] == [0, 1.2, 0.8]
    assert dataset.data_czyx.dtype == original.dtype
    np.testing.assert_array_equal(dataset.data_czyx, original)


def test_older_native_imagej_checkpoint_with_generic_names_reopens(tmp_path):
    source = tmp_path / "old-fiji.tif"
    tifffile.imwrite(source, np.zeros((3, 5, 7), "uint8"), imagej=True,
                    resolution=(2, 4), resolutionunit="NONE",
                    metadata={"axes": "ZYX", "unit": "um", "spacing": 2,
                              "Labels": ["DNA"] * 3})
    dataset = load_tiff_dataset(source)
    assert dataset.channels[0].name == "DNA"
    old = replace(dataset, source_sha256=file_sha256(source), acquisition_metadata={"axes_interpreted_before_reorder": "CZYX",
                  "standardized_axes": "CZYX"},
                  channels=(replace(dataset.channels[0], name="Channel 1", original_name=""),))
    state = ProjectState()
    state.set_dataset(old)
    reopened = _open_source(snapshot_state(state)["source"], None, None)
    assert reopened.channels[0].name == "Channel 1"
    assert reopened.acquisition_metadata == old.acquisition_metadata


def test_resolution_decisions_are_bound_to_the_inspected_file(tmp_path):
    source = tmp_path / "changing.ome.tif"
    _write_ome(source, SPACING)
    _, stamp = inspect_tiff_catalog(source)
    source.unlink()
    _write_ome(source, {**SPACING, "PhysicalSizeZ": 12})
    with pytest.raises(ValueError, match="changed since metadata inspection"):
        load_tiff_dataset(source, inspection_stamp=stamp)
