import numpy as np
from qtpy.QtTest import QTest

from test_desktop_normalization import _dataset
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
