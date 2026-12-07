import pytest
from qtpy.QtTest import QTest

from test_matching_pair import qapp, window_pair, choose_in_panel
from test_matching_explorer import inspection_pair
from test_integrated_matching import run_job


def test_display_filters_preserve_science_and_reveal_picked_ids(window_pair):
    w, _ = window_pair
    p = choose_in_panel(w, *inspection_pair(w))
    pair = w.project_state.matching_pair
    result = run_job(pair)
    evidence = dict(result.statistics.intersections)
    revision = w.project_state.session_revision()
    p.display_overlap.setValue(30)
    assert {r.label_id for r in p.explorer.candidates.model().rows} == {2, 7}
    assert set(p.explorer.selection.other_candidate_ids) == {11, 13}
    w.matching_display.select_object("nuclear", 13)
    ui = p.candidate_explorer
    assert {r[0] for r in ui.candidates.model().rows} == {23}
    ui.accepted.setCurrentIndex(1)
    assert ui.nucleus is None
    w.matching_display.select_object("nuclear", 2)
    assert ui.nucleus == 2
    ui.review_filter.setCurrentText("Matched")
    assert ui.nucleus is None
    pair.review.decide(result, 2, "Matched", 99)
    w.project_state.association_review_changed.emit()
    assert [r[0] for r in ui.objects.model().rows] == [2]
    p.display_overlap.setValue(0)
    assert pair.current_result is result and pair.pending_settings == result.settings
    assert evidence == result.statistics.intersections and w.project_state.session_revision() == revision


def test_explicit_modes_and_readonly_handoff(window_pair, qapp):
    w, _ = window_pair
    w.show()
    nuclear, cyto = inspection_pair(w)
    p = choose_in_panel(w, nuclear, cyto)
    pair = w.project_state.matching_pair
    result = run_job(pair)
    w.matching_display.select_object("nuclear", 13)
    p.review_selected.click()
    assert w.navigation.current_workflow == "association_review"
    assert w.association_panel.isVisible() and not w.geometry_panel.isVisible()
    assert w.association_panel.nuclei.currentText() == "13"
    w.association_panel.edit_geometry.click()
    assert w.geometry_panel.isVisible() and not w.association_panel.isVisible()
    assert w.geometry_panel.reference_target_role == "nuclear"
    assert w.geometry_panel.reference_layer is not None and not w.geometry_panel.reference_layer.editable
    w.geometry_panel.start()
    try:
        w.navigation._buttons["segmentation"].click()
        assert w.navigation.current_workflow == "proofreading" and w.geometry_panel.busy
        assert w.navigation._buttons["proofreading"].isChecked()
    finally:
        w.geometry_panel.discard()
    w.set_workflow("matching")
    assert result is pair.current_result and p.candidate_explorer.nucleus == 13


@pytest.mark.parametrize("from_review", [False, True], ids=["matching", "manual-review"])
@pytest.mark.parametrize(("role", "label"), [("nuclear", 13), ("cytoplasmic", 23)])
def test_edit_geometry_opens_the_selected_masks_2d_slice(window_pair, qapp, from_review, role, label):
    w, _ = window_pair
    nuclear, cyto = inspection_pair(w)
    owner, other = (nuclear, cyto) if role == "nuclear" else (cyto, nuclear)
    w.project_state.select_session(other.session_id)
    panel = choose_in_panel(w, nuclear, cyto)
    run_job(w.project_state.matching_pair)
    viewer = w.embedding.viewer
    viewer.dims.set_point(0, 0)
    w.matching_display.select_object("nuclear" if from_review else role, 13 if from_review else label)
    edit = panel.edit_selected
    if from_review:
        panel.review_selected.click()
        review = w.association_panel
        assert review.nuclei.currentText() == "13"
        review.follow.setChecked(False)
        if role == "cytoplasmic":
            review.targets.setCurrentText("99")
            review.targets.setCurrentText("23")
        edit = review.edit_geometry

    viewer.dims.set_point(0, 0)
    viewer.scene.camera.center = (0, 3, 3)
    viewer.scene.camera.zoom = 2
    assert edit.isEnabled()
    edit.click()
    qapp.processEvents()

    assert w.navigation.current_workflow == "proofreading"
    assert w.project_state.active_session is owner
    layer = viewer.layers.selection.active
    assert w.project_state.owns_mask_layer(layer)
    assert w.mask_selection.selected_mask_id == label
    assert viewer.dims.ndisplay == 2 and viewer.dims.current_step[0] == 2
    world = (viewer.dims.point[0], *viewer.scene.camera.center[-2:])
    voxel = tuple(round(v) for v in layer.world_to_data(world))
    assert layer.data[voxel] == label
    assert viewer.scene.camera.zoom == pytest.approx(2)
