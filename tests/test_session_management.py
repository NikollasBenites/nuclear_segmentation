"""Session removal, dependent evidence and native project lifecycle."""
from copy import deepcopy

import numpy as np
import pytest
from qtpy.QtCore import QTimer, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QDialogButtonBox, QInputDialog, QPushButton

from nuclear_segmentation import session_management as manager
from nuclear_segmentation.export_plan import capture
from nuclear_segmentation.export_profiles import apply_workspace_profile, workspace_profile
from nuclear_segmentation.session_manager_dialog import ConfirmSessionDeletion, SessionManager
from test_cellpose_execution import _fake_result
from test_integrated_matching import run_job
from test_matching_pair import publish, select_pair
from test_native_project import _forbid_calculations, _wait, open_saved, project, save
from test_nuclear_pairs import calculate, populations
from test_project_export_desktop import screenshot
from test_session_validity import run_and_measure


def test_cascade_preserves_other_directions_review_and_workers(populations):
    state, (a, b, c) = populations
    one = state.create_session("Cell one", scientific_role="cytoplasmic", channel_index=1)
    two = state.create_session("Cell two", scientific_role="cytoplasmic", channel_index=1)
    for cell in (one, two):
        publish(state, cell)
    reg = state.nuclear_pairs
    records = {}
    for pair in ((a, b), (b, a), (a, c)):
        reg.select(*pair)
        records[pair] = calculate(reg)
        reg.decide(7, "Confirm")
    for ref, cell in ((b, one), (a, two), (a, one)):
        context = select_pair(state, state.sessions[ref], cell)
        result = run_job(context)
        context.review.decide(result, 7, "Matched", 7)
    state.multi.open_component(a, two.session_id)
    context.review.undo()
    context.review.decide(context.current_result, 7, "Matched", 7)
    surviving_result = context.current_result
    dropped = (state.multi.select(a, (b, c)), state.multi.select(b, (a, one.session_id)))
    kept = state.multi.select(a, (c, two.session_id))
    state.select_session(c)
    remaining = {sid: (state.session_revision(sid), owner.segmentation_result, owner.filtering_result,
                      owner.measurement_revision) for sid, owner in state.sessions.items() if sid != b}
    reg.select(b, a)
    job = reg.begin()
    confirmed = manager.impact(state, b)
    assert confirmed.reviews == 3
    assert {item.modality for item in confirmed.associations} == {"Multi-marker", "Nuclear–Nuclear", "Nuclear–Cytoplasmic"}
    with pytest.raises(ValueError, match="active association operation"):
        manager.delete(state, confirmed)
    assert b in state.sessions and reg.finish(job, job.calculate(lambda _: None))
    with pytest.raises(ValueError, match="dependencies changed"):
        manager.delete(state, confirmed)
    confirmed = manager.impact(state, b)
    observed = []
    state.sessions_changed.connect(lambda: observed.append((
        state.active_session_id, b in state.sessions, reg.selected, tuple(state.multi.records.values()))))
    manager.delete(state, confirmed)
    assert observed == [(c, False, (None, None), (kept,))]
    assert not reg.finish(job, None)
    assert all(item not in state.multi.records.values() for item in dropped)
    assert reg.records == {(a, c): records[(a, c)]} and reg.current(records[(a, c)])
    assert records[(a, c)].reviews[-1]["action"] == "Confirm"
    assert context.current_result is surviving_result
    assert [e["undone"] for e in context.review.events if e["action"] == "undo"] == [0]
    context.review.undo()
    assert context.review.events[-1]["undone"] == 3
    assert context.review.status(context.current_result, 7) == "Not Reviewed"
    for sid, (revision, segmentation, filtering, measurements) in remaining.items():
        owner = state.sessions[sid]
        assert state.session_revision(sid) == revision and owner.measurement_revision == measurements
        assert owner.segmentation_result is segmentation and owner.filtering_result is filtering
    confirmed = manager.impact(state, one.session_id)
    manager.delete(state, confirmed)
    assert one.session_id not in state.sessions
    assert state.active_session_id == c and state.multi.active is kept and reg.current(records[(a, c)])
    assert all(one.session_id not in (e["nuclear_session"], e["cytoplasmic_session"]) for e in context.review.events)


def test_delete_confirmation_export_invalidation_and_native_roundtrip(project, tmp_path, monkeypatch):
    window, app, _, _, warnings = project
    state = window.project_state
    original = state.active_session
    assert "active session" in manager.restriction(state, original.session_id)
    marker = state.create_session("Nuclear marker", channel_index=1)
    cell = state.create_session("Cell", scientific_role="cytoplasmic", channel_index=1)
    extra = state.create_session("Extra cells", scientific_role="cytoplasmic", channel_index=1)
    assert "native project" in manager.restriction(state, original.session_id)
    with pytest.raises(ValueError, match="native project"):
        manager.delete(state, manager.impact(state, original.session_id))
    window.segmentation.runner = lambda scientific, _: _fake_result(scientific)
    preparation = window.context_panel.export_page.image_preparation_panel
    assert window.image_preparation.prepare({0: "original", 1: "normalized"}, preparation.options())
    _wait(app, lambda: not window.image_preparation.busy)
    shared_pixels = window.image_preparation.prepared_channels[1]
    for owner in (original, marker, cell, extra):
        state.select_session(owner.session_id)
        run_and_measure(window, app)
        review = window.context_panel.mask_review_page
        review.minimum_volume.setValue(0)
        review.minimum_sphericity.setValue(0)
        review.z_guard_mode.setCurrentText("none")
        _wait(app, lambda: not review._filter_timer.isActive())
        window.filtering.apply_filters()
        if owner is original:
            window.filtering.accept_roi()
    state.nuclear_pairs.select(original.session_id, marker.session_id)
    pair = calculate(state.nuclear_pairs)
    context = select_pair(state, original, extra)
    run_job(context)
    kept = deepcopy(context.review.events)
    integrated = state.multi.select(original.session_id, (marker.session_id, cell.session_id))
    context = select_pair(state, original, cell)
    result = run_job(context)
    label = next(iter(result.statistics.nuclear_voxels))
    context.review.decide(result, label, "Uncertain")
    state.select_session(original.session_id)
    assembly = window.context_panel.export_page.workspace
    window.open_project_export()
    keep = ("session", original.session_id, "raw")
    old = {("session", cell.session_id, "raw"), ("integrated", integrated.association_id, "results")}
    assembly.selected.update(old | {keep})
    assembly.refresh()
    profile = workspace_profile(assembly)
    stale = assembly.preview
    original_revision = state.session_revision()
    geometry = original.segmentation_result
    quantification = deepcopy(original.quantification_result)
    original_pixels = state.original_dataset.data_czyx
    session_manager = SessionManager(window)
    window.show()
    session_manager.show()
    app.processEvents()
    session_manager.refresh(marker.session_id)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("Sox", True))
    QTest.mouseClick(session_manager.rename_button, Qt.MouseButton.LeftButton)
    assert marker.display_name == "Sox" and state.nuclear_pairs.current(pair)
    session_manager.refresh(cell.session_id)
    scale = round(100 * session_manager.devicePixelRatioF())
    screenshot(session_manager, f"sessions-{scale}.png")

    def confirm(accept, replacement=None):
        def choose():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, ConfirmSessionDeletion)
            actions = dialog.findChild(QDialogButtonBox)
            cancel = actions.button(QDialogButtonBox.StandardButton.Cancel)
            assert cancel.isDefault()
            if not accept:
                screenshot(dialog, f"deletion-impact-{scale}.png")
            if replacement is not None:
                target = dialog.replacement.findData(replacement)
                assert target > 0
                dialog.replacement.setCurrentIndex(target)
            button = (next(b for b in actions.buttons() if actions.buttonRole(b) == QDialogButtonBox.ButtonRole.DestructiveRole)
                      if accept else cancel)
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTimer.singleShot(0, choose)
        QTest.mouseClick(session_manager.delete_button, Qt.MouseButton.LeftButton)
        app.processEvents()

    confirm(False)
    assert cell.session_id in state.sessions and assembly.selected == old | {keep}
    window.geometry_panel.start()
    assert window.geometry_panel.busy
    try:
        assert not window.delete_segmentation_session(window.session_deletion_impact(cell.session_id))
    finally:
        window.geometry_panel.discard()
    confirm(True)
    assert cell.session_id not in state.sessions and integrated not in state.multi.records.values()
    assert context.review.events == kept
    assert assembly.selected == {keep} and state.active_session is original
    assert window.image_preparation.is_current() and window.image_preparation.prepared_channels[1] is shared_pixels
    assert not any(key[:2] == ("session", cell.session_id) for key in assembly.inventory.options)
    assert not any(item.option.key in old for item in assembly.preview.items)
    with pytest.raises(ValueError, match="changed"):
        capture(stale, tmp_path / "Stale")
    apply_workspace_profile(window, profile)
    assert old <= assembly.selected
    assert all(item.option.reason for item in assembly.preview.items if item.option.key in old)
    assert not assembly.execute(False)
    assembly.remove_unavailable()
    assert assembly.selected == {keep}

    session_manager.refresh(extra.session_id)
    QTest.mouseClick(session_manager.open_button, Qt.MouseButton.LeftButton)
    assert state.active_session is extra
    session_manager.show()
    session_manager.refresh(extra.session_id)
    confirm(True, replacement=original.session_id)
    assert state.active_session is original and extra.session_id not in state.sessions
    assert state.session_revision() == original_revision
    assert original.segmentation_result is geometry and original.scientific_roi_reviewed
    assert original.quantification_result == quantification
    assert state.original_dataset.data_czyx is original_pixels and state.nuclear_pairs.current(pair)
    assert window.image_preparation.is_current() and window.image_preparation.prepared_channels[1] is shared_pixels
    session_manager.close()

    folder = tmp_path / "Session lifecycle.ncs-project"
    save(window, app, folder)
    assert not warnings
    _forbid_calculations(monkeypatch)
    open_saved(window, app, folder)
    assert not warnings
    assert set(state.sessions) == {original.session_id, marker.session_id}
    assert state.active_session_id == original.session_id
    assert state.sessions[marker.session_id].display_name == "Sox"
    assert state.active_session.scientific_roi_reviewed and state.active_session.quantification_result == quantification
    assert state.nuclear_pairs.current(state.nuclear_pairs.records[original.session_id, marker.session_id])
    assert not state.multi.records and not state.multi.cytoplasmic and not state.matching_pair.review.events
    np.testing.assert_array_equal(state.original_dataset.data_czyx, original_pixels)
