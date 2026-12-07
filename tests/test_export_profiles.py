import json
import sys
from xml.etree import ElementTree as ET
import numpy as np
import tifffile
import pytest

from nuclear_segmentation import export_profiles
from nuclear_segmentation.image_import import load_tiff_dataset
from test_quantification_gui import scientific_export, qapp
from test_native_project import _wait


def test_export_profile_roundtrip_and_exact_assets(scientific_export, qapp, tmp_path):
    window, measure = scientific_export
    measure(crop=True, max_id=65536)
    panel = window.context_panel.export_page
    data = export_profiles.capture(window)
    data["outputs"] = ["original", "nuclear_labels"]
    export_profiles.apply(window, data)
    assert export_profiles.capture(window) == data
    with pytest.raises(ValueError):
        export_profiles.apply(window, dict(data, version=5))
    folder = tmp_path / "profile"
    assert window.image_export.export_scientific(folder)
    _wait(qapp, lambda: not window.image_export.busy)
    state = window.project_state
    for name, pixels in (("original_working", state.working_dataset.data_czyx),
                         ("nuclear_retained", state.filtering_result["filtered_masks"])):
        found = tifffile.imread(folder / (name + ".tif"))
        assert found.dtype == pixels.dtype
        np.testing.assert_array_equal(found, pixels)
        path = folder / (name + ".tif")
        with tifffile.TiffFile(path) as tif:
            xml = ET.fromstring(tif.ome_metadata)
            metadata = xml.find(".//{*}Pixels")
            assert [float(metadata.get("PhysicalSize" + a)) for a in "ZYX"] == [2., .5, .75]
            assert all(metadata.get("PhysicalSize" + a + "Unit") == "µm" for a in "ZYX")
            planes = metadata.findall("{*}Plane")
            assert len(planes) == int(metadata.get("SizeC")) * int(metadata.get("SizeZ"))
            for plane in planes:
                assert [float(plane.get("Position" + a)) for a in "ZYX"] == [2 * int(plane.get("TheZ")), .5, 1.5]
            if name == "original_working":
                assert [c.get("Name") for c in metadata.findall("{*}Channel")] == ["DNA", "Marker"]
        reopened = load_tiff_dataset(path)
        assert reopened.voxel_spacing_zyx_um == (2., .5, .75)
        np.testing.assert_array_equal(reopened.data_czyx, pixels if pixels.ndim == 4 else pixels[None])
        if pixels.ndim == 4:
            assert [c.name for c in reopened.channels] == ["DNA", "Marker"]
    info = json.loads((folder / "export_assets.json").read_text())
    assert info["spacing_zyx_um"] == list(state.voxel_spacing_zyx_um)
    assert info["channels"] == [c.name for c in state.channels]
    state.invalidate_filtering()
    assert not window.image_export.export_scientific(tmp_path / "stale")


def test_non_ome_dtype_reopens_exactly_without_sidecar(tmp_path):
    images = (np.arange(48, dtype=np.int64) - 24).reshape(2, 2, 3, 4)
    labels = np.zeros((2, 3, 4), dtype=np.uint64)
    labels[1, 0, 0] = 2**63 + 17
    names = ["Marker β", "DNA"]
    record = dict(spacing_zyx_um=(1.8, .4, .2), translation_zyx_um=(0, 3.2, 1.4),
                  channels=names, label_sources={"nuclear": {}})
    export_profiles.write_assets(tmp_path, (record, images, {"nuclear": labels}, None, ["original", "nuclear_labels"]))
    (tmp_path / "export_assets.json").unlink()
    for filename, pixels in (("original_working", images), ("nuclear_retained", labels)):
        path = tmp_path / (filename + ".tif")
        with tifffile.TiffFile(path) as tif:
            assert tif.ome_metadata is None
            meta = json.loads(tif.pages[0].description)["nucytoseg"]
            assert meta["format"] == "NuCytoSeg exact TIFF v1"
            assert meta["spacing_zyx_um"] == [1.8, .4, .2]
            assert meta["translation_zyx_um"] == [0, 3.2, 1.4]
        dataset = load_tiff_dataset(path)
        assert dataset.voxel_spacing_zyx_um == (1.8, .4, .2)
        assert dataset.data_czyx.dtype == pixels.dtype
        np.testing.assert_array_equal(dataset.data_czyx, pixels if pixels.ndim == 4 else pixels[None])
        if pixels.ndim == 4:
            assert [c.name for c in dataset.channels] == names


def test_invalid_embedded_calibration_is_rejected(tmp_path):
    path = tmp_path / "invalid.tif"
    tifffile.imwrite(path, np.zeros((2, 3, 4), np.uint64), photometric="minisblack",
                     metadata={"axes": "ZYX", "nucytoseg": dict(format="NuCytoSeg exact TIFF v1",
                               spacing_zyx_um=[1, 0, 1], translation_zyx_um=[0, 0, 0], channels=["mask"])})
    with pytest.raises(ValueError, match="spacing_zyx_um"):
        load_tiff_dataset(path)


def test_optional_formats_fail_before_worker(scientific_export, tmp_path, monkeypatch):
    window, measure = scientific_export
    measure(max_id=65536)
    panel = window.context_panel.export_page
    monkeypatch.setattr(window.image_export, "_start", lambda *a: pytest.fail("worker started"))
    monkeypatch.setitem(sys.modules, "zarr", None)
    for output, message in (("ngff", "nuclear-segmentation-app[zarr]"), ("tiff_exchange", "exact-ID")):
        profile = export_profiles.capture(window)
        profile["outputs"] = [output]
        export_profiles.apply(window, profile)
        assert not window.image_export.export_scientific(tmp_path / output)
        assert message in panel.scientific_status.text()
        assert not (tmp_path / output).exists()


def test_prepared_format_limits_before_worker(scientific_export, tmp_path, monkeypatch):
    window, measure = scientific_export
    measure()
    prep = window.image_preparation
    panel = window.context_panel.export_page
    monkeypatch.setattr(prep, "is_current", lambda: True)
    monkeypatch.setattr(window.image_export, "_start", lambda *args: pytest.fail("worker started"))
    monkeypatch.setattr(panel, "selected_channel_order", lambda: [0])
    prep.provenance[0] = {}
    for fmt, dtype, pixels, message in (
        ("imagej", "float32", np.broadcast_to(np.uint8(1), (256, 2048, 2048)), "4 GB"),
        ("ome", "uint16", np.array([[[-.25]]], np.float32), "nonnegative"),
    ):
        prep.prepared_channels[0] = pixels
        panel._check_scientific_options(False)
        panel.asset_options["prepared"].setChecked(True)
        panel.format_combo.setCurrentIndex(panel.format_combo.findData(fmt))
        panel.pixel_type_combo.setCurrentIndex(panel.pixel_type_combo.findData(dtype))
        assert not window.image_export.export_scientific(tmp_path / fmt)
        assert message in panel.scientific_status.text()
        assert not (tmp_path / fmt).exists()


def test_historical_exchange_keys_roundtrip(scientific_export):
    window, measure = scientific_export
    state, _ = measure()
    window.open_project_export()
    panel = window.context_panel.export_page.workspace
    old = export_profiles.workspace_profile(panel)
    old["selections"] = [["session", state.active_session_id, "syglass"]]
    export_profiles.apply_workspace_profile(window, old)
    current = export_profiles.workspace_profile(panel)
    assert current["selections"] == [["session", state.active_session_id, "tiff_exchange"]]
    assert export_profiles.migrate_workspace_profile(window, current) == current
    legacy = export_profiles.capture(window)
    legacy["outputs"] = ["syglass"]
    assert export_profiles.migrate_workspace_profile(window, legacy)["selections"] == current["selections"]
    export_profiles.apply(window, legacy)
    assert export_profiles.capture(window)["outputs"] == ["tiff_exchange"]
