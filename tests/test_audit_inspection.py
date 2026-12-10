"""Audit regressions through population cards, viewer gestures and review navigation."""
from types import SimpleNamespace

import numpy as np
import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QPushButton, QToolButton

from nuclear_segmentation.filtering_workspace import calculate_filtering_prerequisites
from nuclear_segmentation.quantification_dashboard import number, session_report
from test_contextual_dashboard import configure_sampling
from test_integrated_matching import run_job
from test_matching_explorer import inspection_pair
from test_matching_pair import choose_in_panel, publish, qapp, select_pair, window_pair
from test_nuclear_pairs import calculate
from test_nuclear_panel import select
from test_native_gui_audit import desktop


def click(window, callback, layer, point, *, drag=False):
    viewer = window.embedding.viewer
    assert callback in viewer.mouse_drag_callbacks
    event = SimpleNamespace(type="mouse_press", button=1, modifiers=[], pos=np.array([50, 50]),
                            position=layer.data_to_world(point), dims_displayed=(1, 2), view_direction=None)
    gesture = callback(viewer, event)
    next(gesture)
    event.type = "mouse_move" if drag else "mouse_release"
    if drag:
        event.pos += 50
    with pytest.raises(StopIteration):
        next(gesture)


@pytest.mark.parametrize("edited", [False, True])
def test_exclusive_mask_review_cards(window_pair, qapp, edited):
    w, _ = window_pair
    state = w.project_state
    raw = publish(state, state.active_session, window=w)
    excluded_id = 500
    if edited:
        geometry = raw.copy()
        geometry[geometry == excluded_id] = 73
        excluded_id = 73
        state.set_segmentation_result(dict(state.segmentation_result, edited_masks=geometry, edited_object_count=2))
        measured = calculate_filtering_prerequisites(state, state.segmentation_result["scientific_config"])
        w.filtering._calculated(dict(measured, retained_ids=(7,), retained_count=1,
                                    filtered_masks=np.where(geometry == 7, geometry, 0)))
    w.set_workflow("mask_review")
    display = w.mask_display
    retained, excluded = w.context_panel.mask_review_page.filter_metrics.cards
    filtered = display.layers["filtered"]
    raw_layer = display.layers["raw"]
    viewer = w.embedding.viewer
    image = next(layer for layer in viewer.layers if type(layer).__name__ == "Image")
    annotation = viewer.add_points([[1, 0, 0]], name="Landmark")
    viewer.layers.selection.active = image
    filtered.opacity = .51
    original = {k: (v.visible, v.opacity) for k, v in display.layers.items() if k != "roi"}
    retained.click()
    pick = w.mask_selection._inspect_click
    assert filtered.visible and not raw_layer.visible
    click(w, pick, filtered, (1, 1, 1))
    assert w.selected_mask_panel.mask_id_label.text() == "Mask ID: 7"
    excluded.click()
    source = display.layers["edited" if edited else "raw"]
    assert source.visible and not filtered.visible
    assert w.mask_selection.selected_mask_id is None
    w.layer_panel.model.toggle_visibility(filtered)
    viewer.layers.selection.active = image
    w._sync_mask_display()
    qapp.processEvents()
    assert source.visible and not filtered.visible
    image.visible = not image.visible
    image_visibility = image.visible
    annotation.visible = False
    click(w, pick, source, (1, 3, 1))
    assert w.selected_mask_panel.mask_id_label.text() == f"Mask ID: {excluded_id}"
    assert w.selected_mask_panel.mask_layer_label.text() == source.name
    assert state.active_session.display_name in w.selected_mask_panel.source.text()
    assert w.mask_selection._highlight_layer is not None
    click(w, pick, source, (1, 1, 1), drag=True)
    assert w.mask_selection.selected_mask_id == excluded_id
    for pos in ((1, 1, 1), (1, 0, 0)):
        click(w, pick, source, pos)
        assert w.mask_selection.selected_mask_id is None and w.mask_selection._highlight_layer is None
    retained.click()
    assert filtered.visible and not source.visible
    retained.click()
    assert viewer.layers.selection.active is image and image.visible == image_visibility
    assert not annotation.visible
    assert all((display.layers[k].visible, display.layers[k].opacity) == v for k, v in original.items())


@pytest.mark.parametrize("role, detached", [("nuclear", False), ("cytoplasmic", True)])
def test_pair_dashboard_to_review(window_pair, role, detached):
    w, _ = window_pair
    w.show()
    state = w.project_state
    choose_in_panel(w, *inspection_pair(w))
    result = run_job(state.matching_pair)
    w.set_workflow("quantification")
    w._show_dashboard()
    dashboard = w.results.dashboard
    dashboard.outcomes.buttons["Nuclei", "Matched"].click()
    if detached:
        w.results.toggle_dashboard()
    display = w.matching_display
    scope = display.dashboard_scope
    layer = display.layers[role]
    w.embedding.viewer.layers.selection.active = layer
    click(w, display._pick, layer, (1, 2, 1))
    label = 7 if role == "nuclear" else 99
    assert display.viewer_selection == (result, role, label)
    assert f"#{label}" in dashboard.inspected_mask.text()
    assert "shared voxels" in dashboard.inspected_mask.text()
    assert not dashboard.inspected_mask.isHidden()
    w.set_workflow("association_review")
    assert display.dashboard_scope is scope
    assert w.results.currentWidget() is w.results.dashboard_page
    assert w.results.dashboard_window.isVisible() == detached
    assert display.viewer_selection == (result, role, label)
    assert w.selected_mask_panel.mask_id_label.text() == f"Mask ID: {label}"
    review = w.association_panel
    assert (review.nuclei if role == "nuclear" else review.targets).currentText() == str(label)
    assert not state.matching_pair.review.events and state.matching_pair.current_result is result
    if detached:
        review.set_expanded(False)
        assert not review.expanded and review.layers
        dashboard.outcomes.buttons["Nuclei", "Ambiguous"].click()
        assert not review.expanded and display.viewer_selection == (result, role, label)
        dashboard.outcomes.buttons["Nuclei", "No match"].click()
        assert not review.expanded and display.viewer_selection is None
        assert w.results.dashboard_window.isVisible()
    else:
        review.layers[0].visible = False
        assert display.viewer_selection is None and w.mask_selection.external_selection is None
    state.matching_pair.select("cytoplasmic", None)
    assert display.dashboard_scope is None and w.mask_selection.external_selection is None


def test_matching_cards_and_manual_nucleus_list(window_pair):
    w, _ = window_pair
    panel = choose_in_panel(w, *inspection_pair(w))
    run_job(w.project_state.matching_pair)
    panel.show_inputs.click()
    settings = next(b for b in w.pair_appearance.findChildren(QToolButton) if b.text() == "Settings")
    menu = settings.menu()
    menu.popup(settings.mapToGlobal(settings.rect().bottomLeft()))
    assert menu.isVisible() and menu.isAncestorOf(panel.opacity["nuclear"])
    assert menu.isAncestorOf(panel.display_controls.dim)
    assert not menu.isAncestorOf(panel.visibility["nuclear"])
    panel.opacity["nuclear"].setValue(37)
    assert w.matching_display.layers["nuclear"].opacity == pytest.approx(.37)
    menu.close()
    for open_panel in (False, True):
        w.toggle_results_action.setChecked(open_panel)
        for button in panel.result_actions.cards:
            button.click()
            assert w.toggle_results_action.isChecked() == open_panel
    for title, key in (("Open Objects Table", "objects"), ("Open Candidates Table", "candidates")):
        w.toggle_results_action.setChecked(False)
        next(b for b in panel.findChildren(QPushButton) if b.text() == title).click()
        assert w.toggle_results_action.isChecked() and w.results.currentWidget() is w.results.pages[key]
    panel.display_controls.apply_filters()
    w.set_workflow("association_review")
    review = w.association_panel
    review.classes.setCurrentText("All")
    review.nuclei.setCurrentText("7")
    review.classes.setCurrentText("MATCH")
    assert review.nuclei.currentText() == "7"
    review.classes.setCurrentText("AMBIGUOUS")
    assert review.nuclei.currentText() == review.nuclei.itemText(0) == "11"
    review.isolation.setChecked(True)
    assert all(layer.visible for layer in review.layers)
    assert review.pick_ids == {"nuclear": {11}, "cytoplasmic": {99}}
    review.filter.setCurrentText("Uncertain")
    assert review.nuclei.count() == 0 and "No nuclei in this view" in review.message.text()


def test_nuclear_dashboard_roles_and_sorted_evidence(window_pair):
    w, _ = window_pair
    state = w.project_state
    a = state.active_session
    b = state.create_session("Sox", channel_index=1)
    publish(state, a, retained=(7, 500), window=w)
    publish(state, b, retained=(7,), window=w)
    panel = select(w, a, b)
    pair = calculate(state.nuclear_pairs)
    w.set_workflow("quantification")
    w._show_dashboard()
    panel.dashboard.outcomes.buttons["Reference", "Matched"].click()
    ex = panel.explorer
    for side in ("reference", "target"):
        layer = ex.layers[side]
        w.embedding.viewer.layers.selection.active = layer
        click(w, ex._click, layer, (1, 1, 1))
        assert ex.side == side and ex.objects.currentData() == 7
        assert "IoU 1.000" in panel.dashboard.inspected_mask.text()
    w.set_workflow("association_review")
    assert w.results.currentWidget() is w.results.nuclear_dashboard_page
    assert ex.shown == {"reference": {7}, "target": {7}}
    assert ex.side == "target" and ex.objects.currentData() == 7
    layer = ex.layers["reference"]
    w.embedding.viewer.layers.selection.active = layer
    click(w, ex._click, layer, (1, 1, 1))
    assert ex.side == "reference" and ex.objects.currentData() == 7
    table = w.results.nuclear_table
    table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    table.selectRow(0)
    assert ex.side == "reference" and ex.objects.currentData() == 500
    assert ex.candidates.count() == 0 and "IoU" not in ex.detail.text()
    table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    for i in range(table.model().rowCount()):
        table.selectRow(i)
        if ex.side == "reference" and ex.objects.currentData() == 7:
            break
    assert ex.side == "reference" and ex.objects.currentData() == ex.candidates.currentData() == 7
    assert "IoU 1.000" in ex.detail.text() and "shared voxels" in ex.detail.text()
    assert not pair.reviews
    state.nuclear_pairs.select(a.session_id, None)
    assert not ex.candidates.count() and "shared voxels" not in ex.detail.text()
    assert w.mask_selection.external_selection is None


def test_multi_dashboard_picks_overlap_and_empty_population(window_pair):
    w, _ = window_pair
    state = w.project_state
    a = state.active_session
    b = state.create_session("Sox", channel_index=1)
    c = state.create_session("MAP2", channel_index=1, scientific_role="cytoplasmic")
    for owner in (a, b, c):
        publish(state, owner, retained=(7, 500), window=w)
    state.nuclear_pairs.select(a.session_id, b.session_id)
    calculate(state.nuclear_pairs)
    run_job(select_pair(state, a, c))
    state.multi.select(a.session_id, (b.session_id, c.session_id))
    w.show_association_stage(2, "quantification")
    panel = w.multi_panel
    w.results.setCurrentWidget(panel.dashboard)
    w.toggle_results_action.setChecked(True)
    panel.inspect({7}, "Matched")
    ex = panel.explorer
    for owner in (a, b, c):
        ex.population.setCurrentIndex(ex.population.findData(owner.session_id))
        layer = ex.layers[owner.session_id]
        click(w, ex._click, layer, (1, 1, 1))
        assert ex.inspected == (owner.session_id, 7, 7)
        assert panel.inspected_mask.text().count("candidates #7") == 2
    w.set_workflow("association_review")
    assert w.results.currentWidget() is panel.dashboard and panel.scope == {7}
    assert ex.inspected == (c.session_id, 7, 7)
    layer.visible = False
    assert w.mask_selection.external_selection is None and not ex.visible.isChecked()
    layer.visible = True
    panel.inspect(set(), "Empty")
    click(w, ex._click, layer, (1, 1, 1))
    assert ex.inspected is None and panel.inspected_mask.isHidden()


def test_dashboard_measured_density_units(window_pair, qapp):
    w, _ = window_pair
    nuclear, _ = inspection_pair(w)
    state = configure_sampling(w, nuclear, qapp)
    w.filtering.accept_roi()
    q = state.quantification_result
    assert q["retained_nuclei_per_100um_cube"] == pytest.approx(.001 * q["retained_nuclei_per_mm3"])
    panel = w.context_panel.mask_review_page
    for condition in ("positive", "zero nuclei", "zero volume"):
        if condition == "zero nuclei":
            panel.minimum_volume.editor.setValue(panel.minimum_volume.editor.maximum())
        if condition == "zero volume":
            panel.z_guard_mode.setCurrentText("both")
            panel.z_guard_um.setValue(100)
        w.filtering.apply_filters()
        result = state.quantification_result
        volume = result["roi_effective_volume_mm3"]
        count = len(result["retained_mask_ids"])
        if condition == "zero volume":
            assert volume == 0
        else:
            assert volume > 0 and (count > 0) == (condition == "positive")
        mm = count / volume if volume else None
        cube = mm * .001 if volume else None
        metrics = dict(session_report(w).metrics)
        assert metrics["Measured nuclear density"] == number(mm, " nuclei/mm³")
        assert metrics["Measured density per 100 µm cube"] == number(cube, " nuclei/(100 µm)³")


def click_canvas(w, layer, point):
    from qtpy.QtTest import QTest

    viewer = w.embedding.viewer
    native = w.embedding.qt_viewer.canvas.native
    world = layer.data_to_world(point)
    viewer.dims.set_point(0, world[0])
    viewer.camera.center = world
    viewer.camera.zoom = 25
    QTest.qWait(100)
    QTest.mouseClick(native, Qt.MouseButton.LeftButton, pos=native.rect().center())
    QTest.qWait(50)


def test_rendered_mask_review_click_and_visibility(desktop):
    w = desktop
    publish(w.project_state, w.project_state.active_session, window=w)
    w.set_workflow("mask_review")
    for card, role, point, label in zip(w.context_panel.mask_review_page.filter_metrics.cards,
                                        ("filtered", "raw"), ((1, 1, 1), (1, 3, 1)), (7, 500), strict=True):
        card.click()
        layer = w.mask_display.layers[role]
        click_canvas(w, layer, point)
        assert w.mask_selection.selected_mask_id == label
        assert w.mask_selection._highlight_layer.visible
        assert w.mask_display.layers["filtered"].visible == (role == "filtered")
        assert w.mask_display.layers["raw"].visible == (role == "raw")


def test_rendered_association_dashboard_picks(desktop):
    w = desktop
    state = w.project_state
    ref = state.active_session
    nuclear = state.create_session("Sox", channel_index=1)
    cyto = state.create_session("MAP2", channel_index=1, scientific_role="cytoplasmic")
    for session in (ref, nuclear, cyto):
        publish(state, session, retained=(7, 500), window=w)
    run_job(select_pair(state, ref, cyto))
    state.nuclear_pairs.select(ref.session_id, nuclear.session_id)
    calculate(state.nuclear_pairs)
    state.multi.select(ref.session_id, (nuclear.session_id, cyto.session_id))
    for mode in (0, 1, 2):
        w.show_association_stage(mode, "quantification")
        w.toggle_results_action.setChecked(True)
        if mode == 0:
            w.results.setCurrentWidget(w.results.dashboard_page)
            dashboard = w.results.dashboard
            dashboard.outcomes.buttons["Nuclei", "Matched"].click()
            layers = w.matching_display.layers
        elif mode == 1:
            w.results.setCurrentWidget(w.results.nuclear_dashboard_page)
            dashboard = w.nuclear_panel.dashboard
            dashboard.outcomes.buttons["Reference", "Matched"].click()
            layers = w.nuclear_panel.explorer.layers
        else:
            dashboard = w.multi_panel
            w.results.setCurrentWidget(dashboard.dashboard)
            dashboard.inspect({7}, "Matched")
            layers = dashboard.explorer.layers
        for key, layer in layers.items():
            if mode == 2:
                selector = dashboard.explorer.population
                selector.setCurrentIndex(selector.findData(key))
            w.embedding.viewer.layers.selection.active = layer
            click_canvas(w, layer, (1, 1, 1))
            assert w.mask_selection.external_selection[1:] == (layer, 7)
            assert "shared voxels" in dashboard.inspected_mask.text()
