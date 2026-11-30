import numpy as np
from qtpy.QtTest import QTest

from test_desktop_normalization import _dataset
from test_native_project import project
from test_quantification_gui import scientific_export
from test_desktop_shell import qapp, settings, window


def test_pending_navigation_and_detachment(window, qapp, tmp_path):
    data = _dataset(tmp_path / "pending.tif")
    assert window._apply_imported_dataset(data)
    state = window.project_state
    window.set_workflow("mask_review")
    window.navigation.set_subpage("roi_counting", emit=True)
    view = window.results.orthogonal
    review = window.context_panel.mask_review_page
    view.draw()
    assert view.isVisible() and len(view.views) == 2
    source = state.active_channel_index
    view.source.setCurrentIndex(1)
    view.fields[0].setValue(1)
    view.assign("first")
    assert review.first_tissue_z.value() == 1
    assert window.context_panel.segmentation_page.initial_sampling()["first_tissue_z"] == 1
    assert state.active_channel_index == source and state.scientific_roi is None
    assert state.filtering_result is state.quantification_result is None
    review.follow_boundary.setChecked(True)
    review.first_tissue_z.slider.setValue(0)
    assert window.embedding.viewer.dims.point[-3] == 0
    view.options["xy"].setChecked(True)
    view.draw()
    assert len(view.views) == 3
    coord = [f.value() for f in view.fields]
    for _ in range(2):
        view.detach_button.click()
        qapp.processEvents()
    assert view.parentWidget() is window.results.orthogonal_page
    assert coord == [f.value() for f in view.fields]
    window.project_dirty = False


def test_annotations_preserve_profile_channel_pixels_and_zoom(window, tmp_path):
    from nuclear_segmentation.z_correction import correct_z

    data = _dataset(tmp_path / "profiles.tif")
    window._apply_imported_dataset(data)
    review = window.context_panel.mask_review_page
    panel = window.context_panel.preprocessing_page.z_correction_panel
    original = data.data_czyx[0]
    corrected, report = correct_z(original)
    report["diagnostic_scope"] = "Working region"
    p = {"mean": original.mean(axis=(1, 2)), "p99": np.percentile(original, 99, axis=(1, 2))}
    report["intensity_profiles"] = {"original": p, "corrected": p}
    before = corrected.tobytes(), np.asarray(report["gain"]).tobytes()
    panel.set_profiles("DAPI", report, data.voxel_spacing_zyx_um[0])
    axes = panel.profile_figure.axes
    curves = [a.lines[0] for a in axes]
    review.z_guard_mode.setCurrentText("both")
    assert window.context_panel.segmentation_page.initial_sampling()["last_tissue_z"] is None
    assert not panel._sampling_artists
    axes[0].set_xlim(.5, 1.5)
    selection = panel.results_channel_combo.currentData()
    review.first_tissue_z.setValue(1)
    for a, curve in zip(axes, curves):
        assert a.lines[0] is curve and a.get_xlim() == (.5, 1.5)
        lines = {line.get_label(): line for line in a.lines}
        assert lines["First tissue Z (pending)"].get_xdata()[0] == data.voxel_spacing_zyx_um[0]
        assert "Last tissue Z (pending)" in lines
    panel.guard_annotations.setChecked(False)
    assert all(not a.patches for a in axes)
    assert panel.results_channel_combo.currentData() == selection
    assert (corrected.tobytes(), np.asarray(report["gain"]).tobytes()) == before
    window.project_dirty = False


def test_pending_project_roundtrip_into_first_measurements(project, tmp_path):
    from test_native_project import save, open_saved, _segment, _wait

    window, app, _, _, warnings = project
    state = window.project_state
    review = window.context_panel.mask_review_page
    seg = window.context_panel.segmentation_page
    review.last_tissue_z.setValue(2)
    review.first_tissue_z.setValue(1)
    review.z_guard_mode.setCurrentText("last")
    review.z_guard_um.editor.setValue(.123456)
    settings = seg.initial_sampling()
    owner = state.active_session_id
    other = state.create_session("Comparison", scientific_role="nuclear", channel_index=1)
    window._select_session(other.session_id)
    assert seg.initial_sampling()["last_tissue_z"] is None
    window._select_session(owner)
    assert seg.initial_sampling() == settings
    path = tmp_path / "Pending sampling"
    save(window, app, path)
    assert window.close_project()
    open_saved(window, app, path)
    assert not warnings
    assert seg.initial_sampling() == settings
    assert (review.first_tissue_z.value(), review.last_tissue_z.value()) == (1, 2)
    assert state.scientific_roi is state.quantification_result is None
    _segment(window)
    assert window.filtering.calculate()
    _wait(app, lambda: not window.filtering.busy)
    assert state.filtering_is_current
    assert {k: state.filtering_result["settings"][k] for k in settings} == settings


def test_drag_defers_filtering_until_release(scientific_export, qapp):
    from test_native_project import _wait
    window, measure = scientific_export
    state, _ = measure(crop=True)
    review = window.context_panel.mask_review_page
    original = state.filtering_result
    slider = review.first_tissue_z.slider
    slider.setSliderDown(True)
    for value in (1, 2, 3):
        slider.setValue(value)
    QTest.qWait(200)
    assert state.filtering_result is original
    assert "awaiting" in window.context_panel.quantification_page.status.text()
    slider.setSliderDown(False)
    _wait(qapp, lambda: state.filtering_result is not original)
    assert state.filtering_result["settings"]["first_tissue_z"] == 3


def test_real_canvas_overlay_is_calibrated_and_outside_layers(qapp, tmp_path):
    import pytest
    from qtpy.QtCore import QSettings
    from nuclear_segmentation.desktop_window import DesktopWindow

    if qapp.platformName() in {"minimal", "offscreen"}:
        pytest.skip("Requires an OpenGL window surface")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "render.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        window.show()
        window._apply_imported_dataset(_dataset(tmp_path / "overlay.tif"))
        state = window.project_state
        working = state.apply_crop((1, 5, 2, 6), ((1, 2), (1, 5), (4, 5), (4, 2)))
        window._display_working_dataset(working)
        window.results.orthogonal.refresh_sources()
        review = window.context_panel.mask_review_page
        review.first_tissue_z.setValue(1)
        view = window.results.orthogonal
        viewer = window.embedding.viewer
        viewer.dims.ndisplay = 3
        viewer.dims.order = (2, 0, 1)
        layers = tuple(viewer.layers)
        selected = viewer.layers.selection.active
        camera = viewer.scene.camera.center, viewer.scene.camera.zoom
        view.plane_indicator.setChecked(True)
        qapp.processEvents()
        visual = view.scene.lines
        assert visual.visible and not visual.interactive
        dz, dy, dx = state.voxel_spacing_zyx_um
        zyx = np.array([dz, (1-.5)*dy, (2-.5)*dx])
        np.testing.assert_allclose(visual.pos[0], zyx[list(viewer.dims.displayed[::-1])])
        assert tuple(viewer.layers) == layers and viewer.layers.selection.active is selected
        assert camera == (viewer.scene.camera.center, viewer.scene.camera.zoom)
        assert not window.embedding.qt_viewer.canvas.screenshot().isNull()
        viewer.dims.ndisplay = 2
        assert not visual.visible
    finally:
        window.project_dirty = False
        window.close()


def test_filter_worker_publishes_latest_boundary_draft(project, monkeypatch):
    from threading import Event
    from nuclear_segmentation import filtering_workspace
    from test_native_project import _segment, _wait

    window, app, *_ = project
    state = window.project_state
    _segment(window)
    assert window.filtering.calculate()
    _wait(app, lambda: not window.filtering.busy)
    # Recalculate the measured session while a new boundary is placed.
    started, release = Event(), Event()
    original = filtering_workspace._measure
    def paused(*args):
        started.set()
        assert release.wait(15)
        return original(*args)
    monkeypatch.setattr(filtering_workspace, "_measure", paused)
    try:
        assert window.filtering.calculate()
        _wait(app, started.is_set)
        window.context_panel.mask_review_page.first_tissue_z.setValue(1)
    finally:
        release.set()
    _wait(app, lambda: not window.filtering.busy)
    assert state.filtering_is_current and state.filtering_result["settings"]["first_tissue_z"] == 1
