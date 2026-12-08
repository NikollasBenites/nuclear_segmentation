from qtpy.QtCore import QPoint, QSize, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QFileDialog, QToolButton

from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.analysis_objectives import ASSOCIATION_ANALYSIS, ASSOCIATION_STAGES, SESSION_ANALYSIS, SESSION_STAGES
from test_cellpose_execution import _fake_result
from test_desktop_shell import FakeQtViewer, qapp, settings
from test_matching_pair import window_pair, choose_in_panel
from test_matching_explorer import inspection_pair
from test_integrated_matching import run_job
from test_native_project import project, save, _wait


def test_welcome_and_minimum_workspace(qapp, settings, monkeypatch, tmp_path):
    from test_desktop_normalization import _write_ome
    w = DesktopWindow(qt_viewer_factory=FakeQtViewer, settings=settings, show_welcome=True)
    try:
        w.resize(1024, 680)
        w.show()
        qapp.processEvents()
        assert w.screens.currentWidget() is w.welcome
        profile, theme = w.interface.controls[0]
        profile.setCurrentText("Basic")
        theme.setCurrentText("Light")
        new = next(b for b in w.welcome.findChildren(QToolButton) if b.defaultAction() is w.project_actions[0])
        source = tmp_path / "new.ome.tif"
        _write_ome(source)
        selections = iter(["", str(source)])
        def choose(parent, title, directory, filters):
            assert title == "New Project — Open Image" and "*.lif" in filters and "*.tif" in filters
            return next(selections), ""
        monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
        QTest.mouseClick(new, Qt.MouseButton.LeftButton)
        assert w.screens.currentWidget() is w.welcome and not w.project_state.dataset_ready
        QTest.mouseClick(new, Qt.MouseButton.LeftButton)
        _wait(qapp, lambda: w._import_thread is None)
        assert w.project_state.original_dataset.source_path == source
        w._ask_project_changes = lambda: "discard"
        assert w.screens.currentWidget() is w.workspace_page and w.navigation.stage_bar.isVisible()
        assert w.theme_combo.currentText() == "Light" and w.interface.selector.currentText() == "Basic"
        assert w.size() == QSize(1024, 680)
        for control in (w.session_selector, w.interface.selector, w.theme_combo, w.interface.context_selector):
            assert control.isVisible() and w.rect().contains(control.mapTo(w, QPoint(control.width()-1, 1)))
    finally:
        w.close()


def test_basic_keeps_free_navigation_and_optional_assistant(window_pair):
    w, _ = window_pair
    w.show()
    w.interface.selector.setCurrentText("Basic")
    assert not w.assistant.isVisible() and w.navigation.stage_bar.isVisible()
    w.navigation._buttons["quantification"].click()
    assert w.navigation.current_workflow == "quantification"
    w.assistant_action.setChecked(True)
    assert w.assistant.isVisible() and w.navigation.stage_bar.isVisible()
    w.assistant.collapse.click()
    w.navigation._buttons["segmentation"].click()
    assert w.assistant.collapsed and not w.assistant.details.isVisible()
    w.interface.selector.setCurrentText("Advanced")
    assert w.assistant.collapsed and w.assistant.isVisible()
    w.assistant_action.setChecked(False)
    assert w.navigation.stage_bar.isVisible() and not w.assistant.isVisible()


def test_profile_objective_and_transaction_share_one_state(window_pair):
    w, _ = window_pair
    nuclear, cyto = inspection_pair(w)
    p = choose_in_panel(w, nuclear, cyto)
    pair = w.project_state.matching_pair
    result = run_job(pair)
    pair.review.decide(result, 2, "Matched", 99)
    w.project_state.association_review_changed.emit()
    w.matching_display.select_object("nuclear", 2)
    def snapshot():
        return (w.project_state.session_revision(), pair.pending_settings, tuple(pair.review.events),
                w.context_panel.segmentation_page.pending_config(), w.project_dirty,
                p.candidate_explorer.nucleus, tuple(w.embedding.viewer.layers))
    original = snapshot()
    advanced = w.context_panel.segmentation_page.advanced_section
    advanced.set_expanded(True)
    ui = w.interface
    ui.selector.setCurrentText("Basic")
    assert not advanced.expanded
    ui.selector.setCurrentText("Advanced")
    assert advanced.expanded and pair.current_result is result and snapshot() == original
    w.set_workflow("proofreading")
    w.geometry_panel.start()
    try:
        edit = w.geometry_panel.edit
        ui.selector.setCurrentText("Basic")
        assert w.geometry_panel.edit is edit and not w.navigation.stage_bar.isEnabled()
        assert not ui.context_selector.isEnabled() and not w.session_selector.isEnabled()
    finally:
        w.geometry_panel.discard()


def test_recent_project_opens_native_checkpoint(project, tmp_path):
    w, app, _, _, warnings = project
    folder = tmp_path / "Recent analysis"
    save(w, app, folder)
    current = w.project_state.active_session_id
    w.close_project()
    assert w.screens.currentWidget() is w.welcome
    item = w.interface.recents.item(0)
    assert item.text() == folder.name
    w.interface.recents.itemActivated.emit(item)
    _wait(app, lambda: w._import_thread is None)
    assert not warnings and w.project_directory == folder
    assert w.project_state.active_session_id == current and w.screens.currentWidget() is w.workspace_page


def test_advanced_parameters_stay_hidden_in_basic_for_independent_sessions(project):
    w, app, _, _, _ = project
    state = w.project_state
    panel = w.context_panel.segmentation_page
    w.set_workflow("segmentation")
    w.segmentation.runner = lambda scientific, progress: _fake_result(scientific)
    panel.batch_size.setValue(5)
    panel.execute_button.click()
    _wait(app, lambda: not w.segmentation.busy)
    nuclear = state.active_session
    executed = nuclear.segmentation_result["scientific_config"]
    panel.run_new_button.click()
    panel.batch_size.setValue(8)
    panel.advanced_section.set_expanded(True)

    w.interface.selector.setCurrentText("Basic")
    assert panel.advanced_section.isHidden()
    assert not panel.advanced_section.header.isVisible()
    cyto = state.create_session("MAP2", scientific_role="cytoplasmic", channel_index=1)
    w._select_session(cyto.session_id)
    assert panel.advanced_section.isHidden()
    panel.batch_size.setValue(11)
    w.interface.selector.setCurrentText("Advanced")
    assert not panel.advanced_section.isHidden() and panel.batch_size.value() == 11
    w._select_session(nuclear.session_id)
    panel.run_new_button.click()
    assert panel.advanced_section.expanded and not panel.advanced_section.isHidden()
    assert panel.batch_size.value() == 8
    assert nuclear.segmentation_result["scientific_config"] is executed and executed["BATCH_SIZE"] == 5


def test_all_objectives_change_navigation_only(window_pair):
    w, _ = window_pair
    state, ui = w.project_state, w.interface
    nuclear, cyto = inspection_pair(w)
    w._select_session(nuclear.session_id)
    choose_in_panel(w, nuclear, cyto)
    pair = state.matching_pair
    result = run_job(pair)
    pair.review.decide(result, 2, "Matched", 99)
    state.association_review_changed.emit()
    w.set_workflow("project")
    original = (state.session_revision(), state.active_session.scientific_role,
                w.context_panel.segmentation_page.pending_config(), w.project_dirty)
    record = state.segmentation_result
    masks = record["masks"].copy()
    frame = state.filtering_result["properties"].copy()
    events = tuple(pair.review.events)
    for profile in ("Basic", "Advanced"):
        ui.selector.setCurrentText(profile)
        for mode, stages in ((SESSION_ANALYSIS, SESSION_STAGES), (ASSOCIATION_ANALYSIS, ASSOCIATION_STAGES)):
            ui.context_selector.setCurrentText(mode)
            assert ui.presentation.stages == stages
            assert {key for key, button in w.navigation._buttons.items() if not button.isHidden()} == set(stages)
            assert all(w.navigation._buttons[key].isEnabled() for key in stages)
            assert original == (state.session_revision(), state.active_session.scientific_role,
                                w.context_panel.segmentation_page.pending_config(), w.project_dirty)
            assert state.segmentation_result is record and (masks == record["masks"]).all()
            assert state.filtering_result["properties"].equals(frame)
            assert pair.current_result is result and tuple(pair.review.events) == events
