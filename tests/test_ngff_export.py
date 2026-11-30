import numpy as np
import pytest

from nuclear_segmentation.ngff_export import write_store, open_levels


def test_ngff_chunked_levels_and_label_alignment(tmp_path):
    zarr = pytest.importorskip("zarr")
    raw = np.arange(2 * 5 * 9, dtype=np.uint16).reshape(2, 5, 9)
    labels = np.zeros_like(raw, dtype=np.uint64)
    labels[1, 2, 4] = 2**60 + 3
    folder = tmp_path / "working.ome.zarr"
    write_store(folder, [raw, raw + 1], ["DAPI", "marker"], [3., .5, .25], [0., 5., 8.], {"nuclear": labels}, {})
    image, meta = open_levels(folder)
    masks, lm = open_levels(folder, "labels/nuclear")
    assert all(isinstance(a, zarr.Array) for a in image + masks)
    assert [a["name"] for a in meta["axes"]] == list("czyx")
    assert [a["name"] for a in lm["axes"]] == list("zyx")
    root = zarr.open_group(str(folder), mode="r")
    assert [c["label"] for c in root.attrs["omero"]["channels"]] == ["DAPI", "marker"]
    assert root["labels/nuclear"].attrs["image-label"]["source"]["image"] == "../../"
    for level, (a, b) in enumerate(zip(image, masks, strict=True)):
        step = 2**level
        assert b.dtype == labels.dtype
        np.testing.assert_array_equal(a[1], (raw + 1)[:, ::step, ::step])
        np.testing.assert_array_equal(b[:], labels[:, ::step, ::step])
        tr = meta["datasets"][level]["coordinateTransformations"]
        assert tr[0]["scale"] == [1., 3., .5 * step, .25 * step]
        assert tr[1]["translation"] == [0., 0., 5., 8.]
    assert len(image) == 2 and int(masks[1][1, 1, 2]) == 2**60 + 3
    with pytest.raises(FileExistsError):
        write_store(folder, [raw], ["x"], [1]*3, [0]*3, {}, {})


def test_exported_pyramid_renders_in_embedded_canvas(qapp, tmp_path):
    from qtpy.QtTest import QTest
    from nuclear_segmentation.desktop_window import DesktopWindow
    import dask.array as da
    from qtpy.QtCore import QSettings
    pytest.importorskip("zarr")
    if qapp.platformName() in {"offscreen", "minimal"}:
        pytest.skip("Requires an OpenGL display")
    vol = np.zeros((3, 65, 65), np.uint16)
    vol[:, 16:32, 16:32] = 321
    path = tmp_path / "render.ome.zarr"
    write_store(path, [vol], ["marker"], [2, .5, .5], [0, 5, 4], {"nuclear": vol}, {})
    w = DesktopWindow(settings=QSettings(str(tmp_path / "ngff.ini"), QSettings.Format.IniFormat), restore_workspace=False)
    try:
        imgs, _ = open_levels(path)
        masks, _ = open_levels(path, "labels/nuclear")
        viewer = w.embedding.viewer
        viewer.add_image([da.from_zarr(a)[0] for a in imgs], multiscale=True, scale=(2,.5,.5), translate=(0,5,4))
        layer = viewer.add_labels([da.from_zarr(a) for a in masks], multiscale=True, scale=(2,.5,.5), translate=(0,5,4))
        layer.editable = False
        w.show()
        QTest.qWait(150)
        assert layer.multiscale and not layer.editable
        assert not w.embedding.qt_viewer.canvas.screenshot().isNull()
    finally:
        w.close()


from test_desktop_shell import qapp


def test_ngff_scientific_export_uses_published_geometry(scientific_export, qapp, tmp_path):
    from test_native_project import _wait
    window, measure = scientific_export
    measure(max_id=90000)
    panel = window.context_panel.export_page
    panel._check_scientific_options(False)
    panel.asset_options["ngff"].setChecked(True)
    folder = tmp_path / "ngff-only"
    assert window.image_export.export_scientific(folder)
    _wait(qapp, lambda: not window.image_export.busy)
    masks, _ = open_levels(folder / "working.ome.zarr", "labels/nuclear")
    np.testing.assert_array_equal(masks[0][:], window.project_state.filtering_result["filtered_masks"])
    assert not (folder / "original_working.tif").exists()


from test_quantification_gui import scientific_export


def test_lazy_cache_preserves_time_and_calibration(tmp_path):
    import tifffile
    from nuclear_segmentation.core import load_tiff_with_optional_ome_zarr_cache
    zarr = pytest.importorskip("zarr")
    path = tmp_path / "series.ome.tif"
    pixels = np.arange(2*3*4*5, dtype=np.uint16).reshape((2, 3, 4, 5))
    tifffile.imwrite(path, pixels, metadata={"axes": "TZYX"}, photometric="minisblack")
    def read(time, spacing):
        return load_tiff_with_optional_ome_zarr_cache(path, spacing, [{"name": "green", "index": 0}],
                                                      use_cache=True, time_index=time, lazy_cache=True)
    for created in (True, False):
        array, _, info = read(1, (2, 1, 1))
        assert isinstance(array, zarr.Array)
        assert info["reused_existing_cache"] != created
        np.testing.assert_array_equal(array[0, 1], pixels[1, 1])
    for time, spacing in ((0, (2, 1, 1)), (1, (3, 1, 1))):
        with pytest.raises(ValueError, match="cached"):
            read(time, spacing)
