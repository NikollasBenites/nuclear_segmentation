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
