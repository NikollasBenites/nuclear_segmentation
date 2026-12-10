"""Recovery controls operate on published state and the owning desktop context."""
from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pytest
from qtpy.QtWidgets import QLabel

from nuclear_segmentation.automatic_matching import MatchingSettings
from nuclear_segmentation.geometry_edit import GeometryEdit
from nuclear_segmentation.nuclear_dashboard import NuclearDashboard
from nuclear_segmentation.nuclear_matching import NuclearSettings, match
from nuclear_segmentation.nuclear_pairs import NuclearPair
from test_mask_review_gui import qapp, retained_second_mask, review_window
from test_matching_pair import publish, select_pair
from test_native_project import _wait, project
from test_nuclear_panel import select
from test_nuclear_pairs import calculate


@pytest.mark.parametrize("automatic", [True, False])
def test_edit_defer_measure_review_and_undo(retained_second_mask, qapp, automatic):
    window, _, _ = retained_second_mask
    window.set_workflow("proofreading")
    window.assistant_action.setChecked(True)
    state, edit, notice = window.project_state, window.geometry_panel, window.recovery_notice
    window.filtering.accept_roi()
    original = state.scientific_roi.copy()
    edit.auto_recalculate.setChecked(automatic)
    edit.start()
    with pytest.raises(ValueError):
        edit.commit()
    edit.discard()
    assert not window.recovery.edited
    edit.start()
    edit.layer.brush_size = 1
    edit.layer.paint((0, 0, 0), 2)
    edit.commit()
    assert not state.scientific_roi_reviewed and not state.filtering_is_current
    assert notice.current().action == "measure"
    if not automatic:
        assert not window.filtering.busy
        assert "Mask changes saved" in notice.message.text()
        notice.later.click()
        assert notice.isHidden()
        window._refresh_progress()
        assert notice.isHidden()
        window.assistant.recovery_controls.go.click()
    assert window.filtering.busy and not notice.go.isEnabled()
    _wait(qapp, lambda: not window.filtering.busy)
    assert state.filtering_is_current and not state.scientific_roi_reviewed
    assert window.navigation.current_workflow == "proofreading"
    assert "Measurements updated" in notice.message.text()
    assert "existing compatible ROI" in notice.message.text()
    before = state.active_session.measurement_revision
    notice.later.click()
    window.assistant.recovery_controls.go.click()
    panel = window.context_panel.mask_review_page
    assert window.navigation.current_workflow == "mask_review"
    assert window.navigation.current_subpage == "roi_counting"
    assert panel.roi_section.expanded and panel.accept_roi_button.isEnabled()
    assert window.filtering.roi_layer.visible
    assert not state.scientific_roi_reviewed and state.active_session.measurement_revision == before
    np.testing.assert_array_equal(original, state.scientific_roi)
    panel.accept_roi_button.click()
    assert state.scientific_roi_reviewed and notice.current() is None
    GeometryEdit.undo(state)
    assert notice.current().action == "measure" and not state.scientific_roi_reviewed


def test_incompatible_roi_and_empty_sampling_have_distinct_actions(retained_second_mask):
    window, _, _ = retained_second_mask
    window.set_workflow("quantification")
    state, controller = window.project_state, window.filtering
    controller.roi_layer.translate = (5, 0, 0)
    assert not state.active_session.roi_grid_compatible
    assert "incompatible" in window.recovery_notice.current().reason
    window.recovery_notice.go.click()
    window.context_panel.mask_review_page.accept_roi_button.click()
    assert not state.scientific_roi_reviewed
    controller.roi_layer.translate = (0, 0, 0)
    controller.roi_layer.data = np.zeros_like(controller.roi_layer.data)
    controller.invalidate_roi()
    assert "empty" in window.recovery_notice.current().reason
    controller.accept_roi()
    assert not state.scientific_roi_reviewed


@pytest.mark.parametrize("mode,stage", [(0, "export"), (1, "quality_control"), (2, "matching")])
def test_input_recovery_and_explicit_return(project, mode, stage):
    window, app, *_ = project
    state = window.project_state
    ref = state.nuclear_session
    role = "cytoplasmic" if mode == 0 else "nuclear"
    target = state.create_session("Target", scientific_role=role, channel_index=1)
    publish(state, ref, window=window)
    publish(state, target, window=window)
    if not mode:
        select_pair(state, ref, target)
    elif mode == 1:
        state.nuclear_pairs.select(ref.session_id, target.session_id)
    else:
        state.multi.select(ref.session_id, [target.session_id])
    edit = GeometryEdit(state)
    edit.remove(500)
    edit.commit()
    state.select_session(ref.session_id)
    window.set_workflow("matching")
    window.association_modality.setCurrentIndex(mode)
    window.set_workflow(stage)
    if stage == "export":
        window.open_project_export(("session", target.session_id, "retained"), 2)
    notice = window.recovery_notice
    issue = notice.current()
    assert issue.action == "measure" and issue.owner == target.session_id
    stale_scope = notice.scope
    notice.go.click()
    assert window.navigation.current_workflow == "mask_review" and state.active_session is target
    assert window.filtering.busy
    _wait(app, lambda: not window.filtering.busy, timeout=20)
    assert state.filtering_is_current and window.return_to_association.isEnabled()
    if mode == 0:
        assert notice.current() is None
    window.recovery.execute(stale_scope, issue)
    assert not window.filtering.busy
    window.return_to_association.click()
    assert window.association_modality.currentIndex() == mode and window.navigation.current_workflow == stage
    assert window.recovery.selection()[1] == (ref.session_id, target.session_id)
    assert not state.nuclear_pairs.job and not state.matching_pair.job and not window.multi_panel.queue


def test_dashboard_routes_to_inactive_reference_and_returns(project):
    window, _, *_ = project
    state = window.project_state
    ref = state.nuclear_session
    target = state.create_session("Other", channel_index=1)
    for owner in (ref, target):
        publish(state, owner, window=window)
    panel = select(window, ref, target)
    pair = calculate(state.nuclear_pairs)
    window.set_workflow("quantification")
    assert state.active_session is target
    panel.dashboard.cards.cards[1].click()
    assert panel.dashboard.selection[0] == "relationships"
    controls = panel.dashboard.recovery_controls
    assert controls.current().action == "roi" and controls.current().owner == ref.session_id
    controls.go.click()
    assert state.active_session is ref and window.navigation.current_subpage == "roi_counting"
    assert window.filtering.roi_layer.visible and not state.scientific_roi_reviewed
    window.return_to_association.click()
    assert state.nuclear_pairs.active is pair and window.navigation.current_workflow == "quantification"
    assert not panel.dashboard.results.isHidden()
    assert panel.dashboard.selection[0] == "relationships"
    assert panel.explorer.shown == {"reference": {7}, "target": {7}}


def values(card):
    return [label.text() for label in card.findChildren(QLabel) if label.text()]


@pytest.mark.parametrize("nref, ntarget, accepted, repeated", [(326, 385, 234, False), (3, 2, 2, True), (0, 0, 0, False)])
def test_population_dashboard_counts(qapp, nref, ntarget, accepted, repeated):
    a = np.zeros((1, 1, max(nref + ntarget, 1)), dtype=np.uint32)
    b = np.zeros_like(a)
    a.flat[:nref] = np.arange(1, nref + 1)
    unique_targets = 1 if repeated else accepted
    b.flat[:accepted] = 1 if repeated else np.arange(1, accepted + 1)
    b.flat[nref:nref + ntarget - unique_targets] = np.arange(unique_targets + 1, ntarget + 1)
    pair = NuclearPair(("ref", "target"), settings=NuclearSettings(one_to_one=not repeated))
    pair.evidence = {"settings": asdict(pair.settings)}
    pair.result = match(a, b, (1, 1, 1), pair.settings)
    owner = SimpleNamespace(display_name="First", quantification_is_current=False,
                            quantification_result=None, filtering_result={})
    target = SimpleNamespace(display_name="Second")
    state = SimpleNamespace(sessions={"ref": owner, "target": target})
    panel = SimpleNamespace(window=None, state=state, stage="matching",
                            explorer=SimpleNamespace(dashboard_population=None))
    dashboard = NuclearDashboard(panel)
    dashboard.bind(pair, ["First", "Second"], "Current", True)
    assert values(dashboard.cards.cards[1]) == ["Accepted relationships" if repeated else "Matched pairs", str(accepted)]
    assert dashboard.associated_counts == (accepted, unique_targets)
    expected = ("71.8% · 234/326", "60.8% · 234/385") if nref == 326 else (
        ("66.7% · 2/3", "50.0% · 1/2") if repeated else ("Unavailable · 0/0", "Unavailable · 0/0"))
    assert tuple(values(card)[1] for card in dashboard.quantification.cards[:2]) == expected
    assert dashboard.outcomes.buttons["Reference", "Unmatched"].text().startswith(f"{nref - accepted} ·")
    assert dashboard.outcomes.buttons["Target", "Unmatched"].text().startswith(f"{ntarget - unique_targets} ·")
    if nref == 326:
        volume = accepted / 97350.1234
        owner.session_id, owner.geometry_revision = "ref", 1
        owner.quantification_is_current = owner.scientific_roi_reviewed = True
        owner.scientific_roi_provenance = {"source": "reference"}
        owner.quantification_result = dict(
            density_status="valid", scientific_roi_provenance=owner.scientific_roi_provenance,
            session_id="ref", geometry_revision=1, retained_mask_ids=tuple(pair.result["reference"]),
            retained_nuclei_in_roi=nref, roi_effective_volume_mm3=volume, counting_rule="Reference",
            scientific_roi_sha256="a" * 64, effective_sampling_planes=(True,),
        )
        dashboard.bind(pair, ["First", "Second"], "Current", True)
        assert values(dashboard.quantification.cards[2]) == ["Associated First nuclear density", "97,350.12 nuclei/mm³"]
        assert owner.quantification_result["roi_effective_volume_mm3"] == volume
    owner.display_name = "Renamed"
    dashboard.bind(pair, ["Renamed", "Second"], "Current", True)
    assert "Renamed" in values(dashboard.cards.cards[0])[0]
    assert "Renamed" in dashboard.outcomes.buttons["Reference", "Matched"].accessibleName()
    dashboard.deleteLater()



@pytest.mark.parametrize("theme,automatic", [("Light", False), ("Dark", True)])
def test_rendered_recovery_and_shared_explorer(qapp, tmp_path, theme, automatic):
    from qtpy.QtCore import QSettings
    from nuclear_segmentation.desktop_window import DesktopWindow
    from test_desktop_normalization import _dataset

    if qapp.platformName() in {"offscreen", "minimal"}:
        pytest.skip("The desktop smoke test needs a rendered OpenGL canvas.")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        window.resize(1024, 680)
        window.set_theme(theme)
        window.show()
        window._apply_imported_dataset(_dataset(tmp_path / "existing-masks.tif"))
        state = window.project_state
        ref = state.active_session
        target = state.create_session("Target marker", channel_index=1)
        for owner in (target, ref):
            publish(state, owner, retained=(7, 500), window=window)
        panel = select(window, ref, target)
        pair = calculate(state.nuclear_pairs)
        explorer = panel.explorer
        explorer.objects.setCurrentIndex(explorer.objects.findData(500))
        explorer.opacity["target"].setValue(.32)
        layers = dict(explorer.layers)
        window.results.setCurrentWidget(window.results.graph_page)
        window.results.detach_graph()
        window.set_workflow("association_review")
        assert window.graph_window.isVisible() and window.results.isTabVisible(window.results.indexOf(window.results.graph_page))
        assert not panel.sections["review"].isHidden()
        assert panel.explorer is explorer and explorer.layers == layers
        assert explorer.objects.currentData() == 500 and explorer.layers["target"].opacity == .32
        assert window.embedding.viewer.mouse_drag_callbacks.count(explorer._click) == 1
        state.nuclear_pairs.decide(7, "Confirm")
        window.set_workflow("matching")
        assert panel.sections["review"].isHidden() and window.graph_window.isVisible()
        window.set_workflow("quantification")
        dashboard = panel.dashboard
        dashboard.view.setCurrentText("Reviewed")
        dashboard.cards.cards[1].click()
        assert explorer.shown == {"reference": {7}, "target": {7}}
        assert all(layer.visible for layer in explorer.layers.values())
        dashboard.view.setCurrentText("Automatic")
        dashboard.cards.cards[1].click()
        assert explorer.shown == {"reference": {7, 500}, "target": {7, 500}}
        dashboard.recovery_controls.go.click()
        assert window.navigation.current_subpage == "roi_counting" and window.filtering.roi_layer.visible
        review = window.context_panel.mask_review_page
        review.accept_roi_button.click()
        window.set_workflow("proofreading")
        editor = window.geometry_panel
        editor.auto_recalculate.setChecked(automatic)
        for x in ((1,) if automatic else (1, 2)):
            editor.scope.setCurrentIndex(editor.scope.findData(False))
            editor.start()
            window.mask_selection.select_mask(editor.layer, 7)
            editor.layer.brush_size = 1
            editor.layer.paint((0, 1, x), 0)
            editor.commit()
            assert not state.scientific_roi_reviewed
        notice = window.recovery_notice
        if not automatic:
            assert not window.filtering.busy
            notice.go.click()
        _wait(qapp, lambda: not window.filtering.busy, timeout=30)
        assert notice.current().action == "roi" and state.filtering_is_current
        assert state.nuclear_pairs.current(pair) is False
        notice.later.click()
        window.assistant_action.setChecked(True)
        if window.assistant.collapsed:
            window.assistant.toggle_collapsed()
        window.assistant.recovery_controls.go.click()
        assert review.roi_section.expanded and window.filtering.roi_layer.visible
        review.accept_roi_button.click()
        assert state.scientific_roi_reviewed
        window.return_and_recalculate.click()
        _wait(qapp, lambda: not panel.execution.busy, timeout=30)
        assert window.navigation.current_workflow == "quantification" and state.nuclear_pairs.current(pair)
        assert state.nuclear_pairs.active is pair
    finally:
        if window.geometry_panel.busy:
            window.geometry_panel.discard()
        _wait(qapp, lambda: not window.filtering.busy and not window.nuclear_panel.execution.busy, timeout=30)
        window.close()
        qapp.processEvents()


def test_rendered_cytoplasmic_edit_and_selective_component_return(qapp, tmp_path):
    from qtpy.QtCore import QSettings
    from nuclear_segmentation.desktop_window import DesktopWindow
    from test_desktop_normalization import _dataset

    if qapp.platformName() in {"offscreen", "minimal"}:
        pytest.skip("The desktop smoke test needs a rendered OpenGL canvas.")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "components.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        window.resize(1024, 680)
        window.show()
        window._apply_imported_dataset(_dataset(tmp_path / "components.tif"))
        state = window.project_state
        ref = state.active_session
        cyto = state.create_session("Cell body", scientific_role="cytoplasmic", channel_index=1)
        marker = state.create_session("Nuclear target", channel_index=1)
        for owner in (cyto, marker, ref):
            publish(state, owner, window=window)
        review = window.context_panel.mask_review_page
        window.filtering.accept_roi()
        assert ref.scientific_roi_reviewed
        window.set_workflow("matching")
        window.association_modality.setCurrentIndex(2)
        association = state.multi.select(ref.session_id, (marker.session_id, cyto.session_id))
        window.multi_panel.start()
        _wait(qapp, lambda: window.multi_panel.queue is None, timeout=30)
        unaffected, validity = state.multi.component(ref.session_id, marker.session_id)
        assert validity == "Current"
        original = unaffected.result
        state.select_session(cyto.session_id)
        window.set_workflow("proofreading", transfer_inspection=False)
        editor = window.geometry_panel
        editor.scope.setCurrentIndex(editor.scope.findData(False))
        editor.start()
        window.mask_selection.select_mask(editor.layer, 7)
        editor.layer.brush_size = 1
        editor.layer.paint((0, 1, 1), 0)
        editor.commit()
        notice = window.recovery_notice
        assert notice.current().action == "measure"
        assert cyto.display_name in notice.message.text() and "ROI" not in notice.message.text()
        notice.go.click()
        _wait(qapp, lambda: not window.filtering.busy, timeout=30)
        assert state.active_session is cyto and not notice.items and ref.scientific_roi_reviewed
        assert window.return_and_recalculate.isVisible()
        window.return_and_recalculate.click()
        _wait(qapp, lambda: window.multi_panel.queue is None, timeout=30)
        assert state.multi.active is association and unaffected.result is original
        assert state.multi.component(ref.session_id, cyto.session_id)[1] == "Current"
        window.multi_panel.open_pair("quantification", target=cyto.session_id)
        assert window.association_modality.currentIndex() == 0 and state.active_session is cyto
        assert notice.current().action == "activate"
        notice.go.click()
        assert state.active_session is ref
        window.set_workflow("export")
        window.open_project_export(("session", ref.session_id, "csv"))
        # Invalidating a reviewed ROI leaves spatial matching and its class masks available.
        window.filtering.roi_layer.translate = (3, 0, 0)
        assert not state.scientific_roi_reviewed
        window.filtering.roi_layer.translate = (0, 0, 0)
        assert notice.current().action == "roi"
        notice.go.click()
        assert window.navigation.current_subpage == "roi_counting"
        review.accept_roi_button.click()
        window.return_to_association.click()
        assert window.navigation.current_workflow == "export" and window.association_modality.currentIndex() == 0
        window.navigation.set_subpage("multichannel_images", emit=True)
        assert notice.current().action == "prepare"
        notice.go.click()
        button = window.context_panel.export_page.image_preparation_panel.preview_button
        assert button.isVisible() and window.navigation.current_subpage == "multichannel_images"
    finally:
        if window.geometry_panel.busy:
            window.geometry_panel.discard()
        _wait(qapp, lambda: not window.filtering.busy and not window.nuclear_panel.execution.busy
              and not window.matching_display.execution.busy, timeout=30)
        window.close()
        qapp.processEvents()


def test_interrupted_measurement_and_incompatible_roi_replacement(retained_second_mask, qapp, monkeypatch):
    from nuclear_segmentation import filtering_workspace

    window, *_ = retained_second_mask
    state = window.project_state
    window.set_workflow("proofreading")
    edit = GeometryEdit(state)
    edit.remove(1)
    edit.commit()
    publications = []
    window.filtering.measurements_published.connect(lambda *args: publications.append(args))
    with monkeypatch.context() as override:
        def interrupted(*_):
            raise InterruptedError("Measurement interrupted")
        override.setattr(filtering_workspace, "_measure", interrupted)
        window.recovery_notice.go.click()
        _wait(qapp, lambda: not window.filtering.busy)
    assert not publications and "Measurement interrupted" in window.recovery_notice.current().reason
    window.recovery_notice.go.click()
    _wait(qapp, lambda: not window.filtering.busy)
    assert len(publications) == 1
    roi = window.filtering.roi_layer
    small = np.zeros_like(roi.data)
    small[0, 1, 1] = 1
    roi.data = small
    roi.translate = (4, 0, 0)
    assert not state.active_session.roi_grid_compatible
    assert window.filtering.calculate()
    _wait(qapp, lambda: not window.filtering.busy)
    assert publications[-1][2] == "replaced"
    assert not np.array_equal(state.scientific_roi, small)
    assert window.recovery_notice.current().action == "roi"
    assert not state.scientific_roi_reviewed


def test_project_change_invalidates_captured_action(retained_second_mask):
    window, *_ = retained_second_mask
    state = window.project_state
    window.set_workflow("proofreading")
    edit = GeometryEdit(state)
    edit.remove(1)
    edit.commit()
    scope, item = window.recovery_notice.scope, window.recovery_notice.current()
    assert window.close_project(confirm=False)
    window.recovery.execute(scope, item)
    assert not window.filtering.busy and not window.recovery.edited and not window.recovery.can_return()
    assert window.recovery_notice.current().action == "image"


def test_preprocessing_and_export_destinations(project):
    from nuclear_segmentation.z_correction import DEFAULTS

    window, *_ = project
    state = window.project_state
    notice = window.recovery_notice
    window.set_workflow("segmentation")
    panel = window.context_panel.segmentation_page
    panel.model_name.setText("test-model")
    state.normalization_configuration = {"mode": "percentile", "cellpose_normalize": True}
    state.normalization_is_current = False
    window.interface.set_profile("Basic")
    panel.refresh()
    window._refresh_progress()
    assert notice.current().action == "normalize"
    notice.go.click()
    assert window.interface.profile == "Advanced"
    assert window.navigation.current_subpage == "normalization"

    state.normalization_configuration = None
    state.z_correction_options[state.active_channel_index] = dict(DEFAULTS)
    state.z_correction_applied.add(state.active_channel_index)
    window.set_workflow("segmentation")
    panel.refresh()
    window._refresh_progress()
    assert notice.current().action == "z"
    notice.go.click()
    assert window.navigation.current_subpage == "z_correction"

    window.set_workflow("export")
    export = window.context_panel.export_page
    export._check_scientific_options(False)
    window._refresh_progress()
    assert notice.current().action == "outputs"
    notice.go.click()
    assert not export.selected_scientific_outputs()


@pytest.mark.parametrize("integrated", [False, True])
def test_invalid_threshold_recovery_focuses_the_owning_control(project, integrated):
    window, app, *_ = project
    state = window.project_state
    ref = state.nuclear_session
    cyto = state.create_session("Cytoplasm", scientific_role="cytoplasmic", channel_index=1)
    for session in (ref, cyto):
        publish(state, session, window=window)
    pair = select_pair(state, ref, cyto)
    window.show()
    window.show_association_stage(0, "matching")
    panel = window.context_panel.matching_page
    panel.minimum.setText("0.4")
    panel.maximum.setText("0.5")
    panel.total_minimum.setText("0.5")
    assert panel.layout().indexOf(panel.sections["automatic"]) < panel.layout().indexOf(panel.sections["results"])
    assert panel.sections["automatic"].isAncestorOf(panel.threshold_warning)
    assert "at most the minimum best" in panel.threshold_warning.text()
    assert not panel.run.isEnabled()

    mode, action = 0, "match_settings"
    if integrated:
        state.multi.select(ref.session_id, (cyto.session_id,))
        mode, action = 2, "component_settings"
    window.show_association_stage(mode, "quantification")
    panel.sections["automatic"].set_expanded(False)
    window.hide_context_panel()
    app.processEvents()

    notice = window.recovery_notice
    assert notice.current().action == action
    notice.go.click()
    app.processEvents()
    assert window.navigation.current_workflow == "matching"
    assert window.association_modality.currentIndex() == 0 and window.context_container.isVisible()
    assert panel.sections["automatic"].expanded and panel.total_minimum.hasFocus()
    assert panel.minimum.text() == "0.4" and panel.maximum.text() == "0.5"
    panel.total_minimum.setText("0.25")
    assert pair.pending_settings == MatchingSettings(0.4, 0.5, 0.25)
    assert panel.threshold_warning.isHidden() and panel.run.isEnabled() and not pair.job
    if integrated:
        window.return_to_multi.click()
        assert window.association_modality.currentIndex() == 2
        assert window.navigation.current_workflow == "quantification"


@pytest.mark.parametrize("mode", [0, 1, 2])
def test_export_recovery_opens_matching_for_the_requested_record(project, mode):
    window, _, *_ = project
    state = window.project_state
    ref = state.nuclear_session
    cyto = state.create_session("Cytoplasm", scientific_role="cytoplasmic", channel_index=1)
    alternative = state.create_session("Other cytoplasm", scientific_role="cytoplasmic", channel_index=1)
    nuclear = state.create_session("Nuclear marker", channel_index=1)
    for session in (ref, cyto, alternative, nuclear):
        publish(state, session, window=window)
    ids = ref.session_id, cyto.session_id
    original = select_pair(state, ref, alternative)
    original_settings = MatchingSettings(.7, .3, .1)
    original.set_settings(original_settings)
    integrated = state.multi.select(ref.session_id, (nuclear.session_id, cyto.session_id))
    pair = state.multi.cytoplasmic[ids]
    pair.settings = MatchingSettings(.8, .25, .2)
    state.multi.select(ref.session_id, (alternative.session_id,))
    pair_to_export = (pair, state.nuclear_pairs.records[ref.session_id, nuclear.session_id], integrated)[mode]
    export_key = ("integrated" if mode == 2 else "association", pair_to_export.association_id, "results")
    window.show_association_stage(0, "matching")
    window.open_project_export(export_key)
    notice = window.recovery_notice
    assert notice.current().export_source == export_key[:2]
    assert notice.go.text() == "Open Automatic Matching"
    notice.go.click()
    assert window.navigation.current_workflow == "matching"
    assert window.recovery.selection()[0::2] == (mode, pair_to_export.association_id)
    assert not state.matching_pair.job and not state.nuclear_pairs.job and not window.multi_panel.queue
    panel = window.context_panel.matching_page
    if mode == 0:
        assert panel.threshold_input()[0] == pair.settings
    window.return_to_association.click()
    assert window.navigation.current_workflow == "export"
    assert window.navigation.current_subpage == "scientific_results"
    assert original.pending_settings == original_settings
