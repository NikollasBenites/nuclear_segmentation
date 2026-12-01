"""Phase 3E regressions through the desktop entry points."""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from qtpy.QtCore import QSettings, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QFileDialog, QMessageBox

from nuclear_segmentation.analysis_objectives import ASSOCIATION_STAGES, SESSION_STAGES
from nuclear_segmentation.matched_quantification import summary
from nuclear_segmentation.quantification_dashboard import number, session_report
from test_integrated_matching import run_job
from test_matching_explorer import inspection_pair
from test_matching_pair import choose_in_panel, publish, qapp, window_pair
from test_native_gui_audit import desktop
from test_native_project import _wait, open_saved, project, save


@pytest.mark.parametrize("profile", ["Basic", "Advanced"])
def test_context_tools_follow_role_and_pair(window_pair, profile):
    w, _ = window_pair
    w.show()
    nuclear, cyto = inspection_pair(w)
    w.interface.set_profile(profile)
    for session in (nuclear, cyto):
        w._select_session(session.session_id)
        w.set_workflow("mask_review")
        assert w.interface.presentation.title == f"{session.scientific_role.title()} Analysis"
        assert [key for key, button in w.navigation._buttons.items() if button.isVisible()] == list(SESSION_STAGES)
        assert all(w.navigation._buttons[key].isEnabled() for key in SESSION_STAGES)
        roi = w.navigation._subpage_buttons["mask_review"]["roi_counting"]
        assert roi.isVisible() == (session is nuclear)
        assert w.context_panel.mask_review_page.marker_section.isVisible() == (session is nuclear)
        w.set_workflow("proofreading")
        assert w.geometry_panel.isVisible() and not w.association_panel.isVisible()
        assert w.results.orthogonal.source.count() >= 2
        w.navigation._buttons["quantification"].click()
        assert w.results.currentWidget() is w.results.dashboard_page
        assert w.context_panel.quantification_page.inspect.isVisible() == (session is nuclear)
    w.interface.context_selector.setCurrentText("Association Analysis")
    assert [key for key, button in w.navigation._buttons.items() if button.isVisible()] == list(ASSOCIATION_STAGES)
    assert w.context_panel.matching_page.selectors["nuclear"].isVisible()
    w.navigation._buttons["matching"].click()
    assert w.context_panel.matching_page.run.isVisible() and not w.geometry_panel.isVisible()
    w.navigation._buttons["association_review"].click()
    assert w.association_panel.isVisible() and not w.geometry_panel.isVisible()
    assert w.navigation.stage_bar.isVisible()


def configure_sampling(w, nuclear, app):
    w._select_session(nuclear.session_id)
    state = w.project_state
    state.segmentation_result["segmentation_channel"] = state.segmentation_channel
    controls = w.context_panel.mask_review_page
    controls.minimum_volume.editor.setValue(0)
    controls.minimum_sphericity.editor.setValue(0)
    controls.z_guard_mode.setCurrentText("none")
    _wait(app, lambda: not controls._filter_timer.isActive())
    return state


def test_session_dashboard_validity_reference_and_csv(window_pair, qapp, tmp_path, monkeypatch):
    w, _ = window_pair
    nuclear, cyto = inspection_pair(w)
    state = configure_sampling(w, nuclear, qapp)
    assert session_report(w).status == "Preliminary"
    w.filtering.accept_roi()
    report = session_report(w)
    assert report.status == "Current"
    result = state.quantification_result
    assert dict(report.metrics)["Measured nuclear density"] == number(result["retained_nuclei_per_mm3"], " nuclei/mm³")
    assert dict(report.metrics)["Effective sampling volume"] == number(result["roi_effective_volume_mm3"], " mm³")
    w._select_session(cyto.session_id)
    report = session_report(w)
    assert report.status == "Current"
    assert dict(report.metrics)["Retained objects"] == str(cyto.filtering_result["retained_count"])
    assert "Measured nuclear density" not in dict(report.metrics)
    w.set_workflow("mask_review")
    view = w.results.orthogonal
    view.nuclear_reference.setCurrentIndex(view.nuclear_reference.findData(nuclear.session_id))
    geometry, label, roi = view.sampling_overlay()
    assert roi is nuclear.scientific_roi and nuclear.display_name in label
    np.testing.assert_array_equal(geometry.effective, result["effective_sampling_planes"])
    assert state.active_session is cyto and state.scientific_roi is cyto.scientific_roi
    w.set_workflow("export")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    assert w.image_export.export_cytoplasmic_measurements()
    _wait(qapp, lambda: not w.image_export.busy)
    destination = next(tmp_path.glob("test_export_*"))
    published = cyto.filtering_result["properties"]
    exported = pd.read_csv(destination / "cytoplasmic_measurements.csv")
    assert tuple(exported.object_id) == tuple(published.index)
    provenance = json.loads((destination / "measurement_provenance.json").read_text())
    assert provenance["retained_ids"] == list(cyto.filtering_result["retained_ids"])
    assert provenance["session_id"] == cyto.session_id


def test_selected_pair_guard_counts_and_explicit_nuclear_recovery(project, monkeypatch, tmp_path):
    w, qapp, _, _, warnings = project
    w.show()
    nuclear, cyto = inspection_pair(w)
    state = configure_sampling(w, nuclear, qapp)
    w.filtering.accept_roi()
    alternate = state.create_session(cyto.display_name + " alternate", scientific_role="cytoplasmic", channel_index=0)
    labels = publish(state, alternate, window=w)
    alternate.segmentation_result["maximum_label_id"] = int(labels.max())
    w._select_session(nuclear.session_id)
    choose_in_panel(w, nuclear, cyto)
    pair = state.matching_pair
    result = run_job(pair)
    pair.review.decide(result, result.nuclei[0].nuclear_id, "Matched", next(iter(result.associations)))
    state.association_review_changed.emit()
    events = tuple(pair.review.events)
    expected = summary(state)
    w.set_workflow("quantification")
    dashboard = w.results.dashboard
    dashboard.interpretation.setCurrentText("Reviewed")
    report = dashboard.association_report(state)
    assert dict(report.metrics)["Matched nuclei"] == str(expected["manual_counts"]["Matched"])
    assert dict(report.metrics)["Matched nuclear density"] == number(expected["reviewed_matched_nuclei_per_mm3"], " nuclei/mm³")
    w._select_session(alternate.session_id)
    assert dict(dashboard.association_report(state).metrics)["Matched nuclear density"] == "Unavailable"
    assert state.active_session is alternate and dashboard.recover.isVisible()
    dashboard.recover.click()
    assert state.active_session is nuclear and pair.current_result is result

    decision = QMessageBox.StandardButton.Cancel
    prompts = []
    def choose(parent, title, text, *_):
        prompts.append((title, text))
        return decision
    monkeypatch.setattr(QMessageBox, "question", choose)
    selector = dashboard.selectors["cytoplasmic"]
    selector.setCurrentIndex(selector.findData(alternate.session_id))
    dashboard.select_pair("cytoplasmic")
    assert pair.current_result is result and selector.currentData() == cyto.session_id
    decision = QMessageBox.StandardButton.Yes
    selector.setCurrentIndex(selector.findData(alternate.session_id))
    dashboard.select_pair("cytoplasmic")
    assert len(prompts) == 2 and all("Manual decision history" in text for _, text in prompts)
    assert state.matching_pair.session_id("cytoplasmic") == alternate.session_id
    assert w.context_panel.matching_page.selectors["cytoplasmic"].currentData() == alternate.session_id
    assert dashboard.association_report(state).status == "Unavailable"
    assert pair.job is None and tuple(pair.review.events) == events
    assert cyto.filtering_is_current and alternate.filtering_is_current
    destination = tmp_path / "pair-choice"
    save(w, qapp, destination)
    assert w.close_project(confirm=False)
    open_saved(w, qapp, destination)
    restored = state.matching_pair
    assert restored.selected_pair_ids == (nuclear.session_id, alternate.session_id)
    assert restored.job is None and restored.current_result is None
    assert not warnings
    assert len(restored.review.events) == len(events)
    for saved, original in zip(restored.review.events, events, strict=True):
        assert {key: value for key, value in saved.items() if key != "dependencies"} == {
            key: value for key, value in original.items() if key != "dependencies"}
        assert saved["dependencies"]["sources"] == original["dependencies"]["sources"]


def test_profile_changes_preserve_records_and_hidden_inputs(window_pair, qapp):
    w, _ = window_pair
    nuclear, cyto = inspection_pair(w)
    state = configure_sampling(w, nuclear, qapp)
    w.filtering.accept_roi()
    choose_in_panel(w, nuclear, cyto)
    pair = state.matching_pair
    result = run_job(pair)
    pair.review.decide(result, result.nuclei[0].nuclear_id, "Uncertain")
    segmentation = w.context_panel.segmentation_page
    segmentation.device.setCurrentIndex(segmentation.device.findData("cpu"))
    segmentation.batch_size.setValue(17)
    segmentation.diameter_enabled.setChecked(True)
    segmentation.diameter.setValue(19.25)
    before = segmentation.pending_config()
    revisions = tuple(state.session_revision(session_id) for session_id in state.sessions)
    data = (state.segmentation_result, state.filtering_result, state.scientific_roi, state.quantification_result)
    events = tuple(pair.review.events)
    for _ in range(2):
        w.interface.set_profile("Basic")
        assert segmentation.custom_advanced.isHidden() is False
        assert not segmentation.advanced_section.expanded
        w.interface.set_profile("Advanced")
        assert segmentation.pending_config() == before
        assert all(old is current for old, current in zip(data, (state.segmentation_result, state.filtering_result,
                                                                state.scientific_roi, state.quantification_result)))
        assert revisions == tuple(state.session_revision(session_id) for session_id in state.sessions)
        assert tuple(pair.review.events) == events and pair.current_result is result


def test_assistant_persists_and_dashboard_detaches(desktop, qapp, tmp_path):
    w = desktop
    w.resize(1024, 680)
    w.assistant_action.setChecked(True)
    w.set_workflow("segmentation")
    assert "Pending" in w.assistant.instructions.text()
    w._create_session("Marker nuclei", "cytoplasmic", 1)
    assert w.interface.presentation.title == "Cytoplasmic Analysis"
    assert "Marker nuclei" in w.assistant.instructions.text()
    assistant = w.assistant
    point = assistant.mapTo(w, assistant.rect().bottomRight())
    canvas = w.embedding.mapTo(w, w.embedding.rect().topLeft())
    assert point.y() < canvas.y()
    QTest.mouseClick(assistant.collapse, Qt.MouseButton.LeftButton)
    w.interface.set_profile("Basic")
    assert w.navigation.stage_bar.isVisible() and assistant.collapsed
    w.toggle_results_action.trigger()
    w.toggle_results_action.trigger()
    assert not w.toggle_results_action.isChecked()
    w.set_workflow("quantification")
    assert not w.toggle_results_action.isChecked()
    dashboard = w.results.dashboard
    w.results.toggle_dashboard()
    assert w.results.dashboard_window.isVisible() and dashboard.parentWidget() is w.results.dashboard_window
    w.results.toggle_dashboard()
    assert dashboard.parentWidget() is w.results.dashboard_page
    w._show_dashboard()
    qapp.processEvents()
    sizes = w.vertical_splitter.sizes()
    dashboard.expand.click()
    assert w.vertical_splitter.sizes()[1] > sizes[1]
    dashboard.expand.click()
    assert w.vertical_splitter.sizes() == sizes
    settings = QSettings(w.interface.settings.fileName(), QSettings.Format.IniFormat)
    assert settings.value("assistant/enabled", type=bool)
    assert settings.value("assistant/collapsed", type=bool)
    destination = tmp_path / "phase-3e"
    save(w, qapp, destination)
    assert w.close_project()
    open_saved(w, qapp, destination)
    assert w.project_state.active_session.display_name == "Marker nuclei"
    assert w.interface.presentation.title == "Cytoplasmic Analysis"
    assert w.assistant.collapsed and w.assistant_action.isChecked()

    evidence = os.environ.get("NUCYTOSEG_PHASE3E_EVIDENCE")
    if evidence:
        w.set_theme("Light")
        assistant.toggle_collapsed()
        w.set_workflow("quantification")
        w._show_dashboard()
        qapp.processEvents()
        assert w.grab().save(str(Path(evidence) / "cytoplasmic-workspace.png"))
