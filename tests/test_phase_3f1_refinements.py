from dataclasses import asdict

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLabel

from nuclear_segmentation.design_system import THEMES
from nuclear_segmentation.matching_appearance import HIGHLIGHT_OPACITIES, highlight_ring
from test_contextual_dashboard import configure_sampling
from test_integrated_matching import run_job
from test_matching_explorer import inspection_pair
from test_matching_pair import choose_in_panel, qapp, window_pair
from test_native_project import _wait


def card(grid, name):
    return next(widget for widget in grid.cards if widget.findChild(QLabel, "metricCaption").text() == name)


def test_toolbar_rows_and_interactive_blue(window_pair):
    window, _ = window_pair
    toolbar = window.viewer_toolbar
    layout = toolbar.layout()
    keys = ("2d", "3d", "fit", "pan_zoom", "review", "pick", "paint", "erase")
    assert [layout.getItemPosition(layout.indexOf(toolbar.buttons[key]))[:2] for key in keys] == [
        (0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1)]
    assert toolbar.buttons["paint"].isHidden() and toolbar.buttons["erase"].isHidden()
    viewer = window.embedding.viewer
    layer = viewer.add_labels(np.ones((3, 3), dtype=np.uint8), metadata={"nucytoseg_edit_preview": True})
    viewer.layers.selection.active = layer
    assert toolbar.buttons["paint"].isEnabled() and not toolbar.buttons["erase"].isHidden()
    layer.visible = False
    assert not toolbar.buttons["paint"].isEnabled()
    for name, expected in (("Dark", "#29465D"), ("Light", "#DFEAF4")):
        window.set_theme(name)
        tokens = THEMES[name]
        assert tokens.interactive == expected
        assert all(color in window.styleSheet() for key, color in asdict(tokens).items() if key.startswith("interactive"))
        assert "#metricCard[interactive=\"true\"]:checked" in window.styleSheet()


def test_session_total_uses_authoritative_geometry_and_restores(window_pair, qapp):
    window, _ = window_pair
    window.show()
    state = window.project_state
    nuclear, _ = inspection_pair(window)
    window._select_session(nuclear.session_id)
    state.clear_filtering_result()
    window.set_workflow("quantification")
    window._show_dashboard()
    masks = window.mask_display
    dashboard = window.results.dashboard
    raw = masks.layers["raw"]
    viewer = window.embedding.viewer
    raw.opacity = .43
    raw.visible = False
    selection = viewer.layers.selection
    selection.active = next(layer for layer in viewer.layers if type(layer).__name__ == "Image")
    previous = selection.active
    total = card(dashboard.values, "Total masks")
    assert total.cursor().shape() == Qt.CursorShape.PointingHandCursor
    total.click()
    assert total.isChecked() and raw.visible and selection.active is raw
    total.click()
    assert not total.isChecked() and not raw.visible and raw.opacity == .43 and selection.active is previous

    record = dict(state.segmentation_result)
    record["edited_masks"] = np.where(raw.data == 7, 17, raw.data)
    record["edited_object_count"] = record["object_count"]
    state.set_segmentation_result(record)
    total = card(dashboard.values, "Total masks")
    total.click()
    assert selection.active is masks.layers["edited"] and masks.layers["edited"].data.max() == 17
    state.invalidate_segmentation(active_only=True)
    assert not masks.population_title


def test_pair_cards_share_exact_populations_with_matching(window_pair, qapp):
    window, _ = window_pair
    nuclear, cytoplasmic = inspection_pair(window)
    state = configure_sampling(window, nuclear, qapp)
    window.filtering.accept_roi()
    panel = choose_in_panel(window, nuclear, cytoplasmic)
    panel.total_minimum.setText(".25")
    result = run_job(state.matching_pair)
    review = state.matching_pair.review
    review.decide(result, 2, "Matched", 99)
    review.decide(result, 7, "Matched", 99)
    review.decide(result, 11, "Uncertain")
    state.association_review_changed.emit()

    control = panel.display_controls
    control.apply_filters(("NO_MATCH",), reason="BELOW_MINIMUM_OVERLAP")
    control.restore_options("dim", 25, True)
    before = control.criteria
    window.set_workflow("quantification")
    window._show_dashboard()
    dashboard = window.results.dashboard
    display = window.matching_display
    match = dashboard.outcomes.buttons["Nuclei", "Matched"]
    match.click()
    assert window.navigation.current_workflow == "quantification" and display.layers
    ids = {row.nuclear_id for row in result.nuclei if row.auto_class == "MATCH"}
    assert display.dashboard_scope.nuclei == ids
    assert {row[0] for row in panel.candidate_explorer.objects.model().rows} == ids
    assert control.criteria.classes == {"MATCH"}
    assert match.isChecked()
    control.dim.setValue(17)
    assert dashboard.outcomes.buttons["Nuclei", "Matched"] is match and match.isChecked()
    match.click()
    assert control.criteria == before and control.mode.currentData() == "dim" and control.dim.value() == 17

    window.set_workflow("quality_control")
    dashboard.reasons.set_expanded(True)
    dashboard.reason_table.buttons["No-match nuclei", "Below minimum overlap"].click()
    assert display.dashboard_scope.nuclei == {row.nuclear_id for row in result.nuclei
                                             if row.classification_reason == "BELOW_MINIMUM_OVERLAP"}
    dashboard.reason_table.buttons["No-match nuclei", "Zero overlap"].click()
    assert not display.dashboard_scope.nuclei and not panel.candidate_explorer.objects.model().rows
    window.set_workflow("quantification")
    card(dashboard.pair_grids["overview"], "Nuclei classified").click()
    assert display.dashboard_scope.nuclei == set(result.statistics.nuclear_voxels)
    card(dashboard.pair_grids["overview"], "Retained cytoplasmic objects").click()
    assert display.dashboard_scope.cytoplasmic == frozenset(result.associations)
    assert {row[0] for row in panel.explorer.objects.model().rows} == set(result.associations)
    control.cytoplasmic.setCurrentIndex(0)
    assert display.dashboard_scope is None and not control.cytoplasmic.currentData()
    dashboard.sampling.set_expanded(True)
    card(dashboard.sampling_values, "Eligible nuclei").click()
    assert display.dashboard_scope.nuclei == set(state.quantification_result["retained_mask_ids"])
    dashboard.interpretation.setCurrentText("Reviewed")
    dashboard.outcomes.buttons["Nuclei", "Matched"].click()
    assert display.dashboard_scope.nuclei == {2, 7}
    card(dashboard.pair_grids["multiple"], "Multiple associations").click()
    assert display.dashboard_scope.nuclei == {2, 7} and display.dashboard_scope.cytoplasmic == {99}
    window.set_workflow("matching")
    assert display.dashboard_scope.nuclei == {2, 7}
    state.matching_pair.select("cytoplasmic", None)
    assert display.dashboard_scope is None


def test_graph_reparenting_preserves_widget_and_zoom(window_pair, qapp):
    window, _ = window_pair
    window.show()
    window.set_workflow("quality_control")
    window.context_panel.show_graphs_button.click()
    results = window.results
    assert results.currentWidget() is results.graph_page and not window.graph_window.isVisible()
    left, right = results.graphs, results.comparison_graphs
    left.kind.setCurrentText("Intensity")
    right.kind.setCurrentText("Sphericity")
    left.redraw()
    right.redraw()
    qapp.processEvents()
    before = window.vertical_splitter.sizes()
    left.axes.set_xlim(2, 5)
    results.graph_expand.click()
    assert window.vertical_splitter.sizes()[1] > before[1]
    results.graph_expand.click()
    assert window.vertical_splitter.sizes() == before
    results.graph_detach.click()
    window.context_panel.show_graphs_button.click()
    assert window.graph_window.isVisible() and results.graph_content.parentWidget() is window.graph_window
    window.graph_window.close()
    assert results.graph_content.parentWidget() is results.graph_page
    assert results.graphs is left and results.comparison_graphs is right
    assert left.axes.get_xlim() == (2, 5)
    assert (left.kind.currentText(), right.kind.currentText()) == ("Intensity", "Sphericity")


def test_3d_contours_have_open_faces_and_independent_preferences(window_pair):
    window, _ = window_pair
    panel = window.matching_display.panel
    crop = np.zeros((25, 30, 35), dtype=bool)
    crop[3:-3, 3:-3, 3:-3] = True
    ring = highlight_ring(crop, (0, 1, 2), "selected")
    assert ring.any() and not np.any(ring & crop)
    assert 0 < ring[1].sum() < crop[3].sum()
    assert panel.highlight_opacities() == HIGHLIGHT_OPACITIES
    panel.highlight_controls["selected"].setValue(64)
    preferences = panel.appearance_options()
    window.workspace_settings.save_association_appearance(preferences)
    panel.reset_highlight_appearance()
    panel.apply_appearance_options(window.workspace_settings.association_appearance())
    assert panel.highlight_opacities()["selected"] == 64
