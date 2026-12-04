from nuclear_segmentation.display_names import association_label, role_label, session_label
from test_native_project import project
from test_nuclear_pairs import calculate, populations


def test_names_preserve_direction_and_scientific_evidence(populations):
    state, (a, b, _) = populations
    state.nuclear_pairs.select(a, b)
    pair = calculate(state.nuclear_pairs)
    state.nuclear_pairs.decide(7, "Reject")
    owner = state.sessions[a]
    before = state.session_revision(a), owner.measurement_revision, owner.filtering_result, pair.result, pair.reviews
    channel = next(c.name for c in state.channels if c.index == owner.source_channel_index)
    state.rename_session(a, channel.swapcase())
    assert session_label(state, owner, channel=True) == channel.swapcase()
    assert role_label("Nuclear", "nuclear") == "Nuclear"
    assert role_label("Sox", "nuclear") == "Sox · Nuclear"
    state.rename_session(b, channel)
    assert session_label(state, owner) != session_label(state, state.sessions[b])
    assert association_label(state, pair) == session_label(state, owner) + " → " + session_label(state, state.sessions[b])
    assert state.nuclear_pairs.current(pair)
    assert (state.session_revision(a), owner.measurement_revision) == before[:2]
    assert owner.filtering_result is before[2] and pair.result is before[3] and pair.reviews is before[4]


def test_delete_one_reviewed_component_reindexes_other_pair(populations):
    from nuclear_segmentation import association_management as manager, multi_checkpoint
    from test_integrated_matching import run_job
    from test_matching_pair import publish, select_pair
    state, (a, b, _) = populations
    cells = [state.create_session(n, scientific_role="cytoplasmic", channel_index=1) for n in ("One", "Two")]
    for cell in cells:
        publish(state, cell)
    multi = state.multi
    selection = multi.select(a, (b, *(s.session_id for s in cells)))
    for cell in cells:
        context = select_pair(state, state.sessions[a], cell)
        run_job(context)
    review = context.review
    for i in (0, 1, 0, 1):
        multi.open_component(a, cells[i].session_id)
        review.decide(context.current_result, 7, "Matched", 7)
    review.undo()
    first, second = (multi.cytoplasmic[a, s.session_id] for s in cells)
    manager.rename(state, second.association_id, "Remaining cells")
    manager.rename(state, selection.association_id, "Integrated")
    manager.delete(state, manager.impact(state, first.association_id))
    assert multi.active is selection and multi.select(a, selection.targets) is selection
    assert multi.component(a, cells[0].session_id) == (None, "Unavailable")
    assert multi.cyt_current(second) and review.status(context.current_result, 7) == "Matched"
    assert len(review.events) == 3 and review.events[-1]["undone"] == 1
    review.undo()
    assert not review.records and review.events[-1]["undone"] == 0
    saved = multi_checkpoint.snapshot(state)
    assert saved["selections"][0]["component_ids"][cells[0].session_id] is None
    assert saved["selections"][0]["custom_name"] == "Integrated"
    manager.delete(state, manager.impact(state, selection.association_id))
    assert not multi.records and multi.cyt_current(second)
    multi.open_component(a, cells[0].session_id)
    empty, status = multi.component(a, cells[0].session_id)
    assert empty.association_id != first.association_id and status == "Unavailable"
    assert not any(e["cytoplasmic_session"] == cells[0].session_id for e in review.events)
    recreated = multi.select(a, (cells[0].session_id,))
    assert multi.cytoplasmic[a, cells[0].session_id].association_id != first.association_id
    assert recreated.association_id != selection.association_id


def test_checkpoint_preserves_named_reverse_pair_and_missing_dependency(populations):
    from nuclear_segmentation import association_management as manager, multi_checkpoint, nuclear_checkpoint
    state, (a, b, c) = populations
    selected = state.multi.select(a, (c, b))
    owner = state.nuclear_pairs
    owner.select(b, a)
    reverse = calculate(owner)
    owner.decide(7, "Reject")
    manager.rename(state, reverse.association_id, "Reverse direction")
    dropped = owner.records[a, b].association_id
    manager.delete(state, manager.impact(state, dropped))
    nuclear, integrated = nuclear_checkpoint.snapshot(owner), multi_checkpoint.snapshot(state)
    state._replace_matching_pair()
    nuclear_checkpoint.restore(state.nuclear_pairs, nuclear)
    saved = multi_checkpoint.validate(state, integrated, None)
    multi_checkpoint.install(state, saved)
    assert state.multi.active.association_id == selected.association_id
    assert state.multi.active.targets == (c, b)
    assert state.multi.component(a, b) == (None, "Unavailable")
    restored = state.nuclear_pairs.records[b, a]
    assert restored.association_id == reverse.association_id
    assert restored.custom_name == "Reverse direction" and restored.reviews == reverse.reviews



def test_export_rename_and_delete_revalidate_confirmed_plan(populations, tmp_path):
    import pytest
    from nuclear_segmentation import association_management as manager
    from nuclear_segmentation.export_sources import Inventory
    from nuclear_segmentation.export_plan import capture, plan

    state, (a, b, _) = populations
    state.nuclear_pairs.select(a, b)
    pair = calculate(state.nuclear_pairs)
    key = ("association", pair.association_id, "results")
    def preview():
        catalog = Inventory(state)
        return plan(catalog.options, [key], catalog.project, catalog.record)
    before = preview()
    manager.rename(state, pair.association_id, "Forward pair")
    with pytest.raises(ValueError, match="fresh preview"):
        capture(before, tmp_path / "renamed")
    custom = preview()
    assert "Forward_pair" in custom.items[0].path.parts and not custom.items[0].option.reason
    state.rename_session(a, "New reference")
    with pytest.raises(ValueError, match="fresh preview"):
        capture(custom, tmp_path / "participant")
    current = preview()
    assert current.items[0].path == custom.items[0].path
    manager.delete(state, manager.impact(state, pair.association_id))
    with pytest.raises(ValueError, match="fresh preview"):
        capture(current, tmp_path / "deleted")
    assert preview().items[0].option.reason
    assert not list(tmp_path.iterdir())


def test_active_deletion_clears_inspection_and_keeps_other_sources(project, monkeypatch):
    from qtpy.QtWidgets import QMessageBox
    from nuclear_segmentation.association_manager_dialog import AssociationManager
    from test_integrated_matching import run_job
    from test_matching_pair import publish, select_pair

    window, app, _, _, _ = project
    state = window.project_state
    a = state.active_session
    b = state.create_session("Nuclear marker", channel_index=1)
    c = state.create_session("Cell", scientific_role="cytoplasmic", channel_index=1)
    for owner in (a, b, c):
        publish(state, owner, window=window)
    state.nuclear_pairs.select(a.session_id, b.session_id)
    nuclear = calculate(state.nuclear_pairs)
    context = select_pair(state, a, c)
    run_job(context)
    cyt = state.multi.cytoplasmic[a.session_id, c.session_id]
    integrated = state.multi.select(a.session_id, (b.session_id, c.session_id))
    masks = {s.session_id: s.segmentation_result["masks"] for s in (a, b, c)}
    def confirm(box):
        assert box.defaultButton() == box.button(QMessageBox.StandardButton.Cancel)
        next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.DestructiveRole).click()
    monkeypatch.setattr(QMessageBox, "exec", confirm)
    for mode, record in ((2, integrated), (1, nuclear), (0, cyt)):
        window.set_workflow("pair_selection")
        window.association_modality.setCurrentIndex(mode)
        window.set_workflow("association_review")
        manager = AssociationManager(window)
        manager.refresh(record.association_id)
        manager.delete_record()
        app.processEvents()
        assert window.navigation.current_workflow == "pair_selection"
        assert window.recovery.selection()[2] is None
        assert not window.multi_panel.explorer.layers and not window.nuclear_panel.explorer.layers
        assert all(state.sessions[k].segmentation_result["masks"] is array for k, array in masks.items())
        if mode:
            assert state.multi.cyt_current(cyt)
        if mode == 2:
            assert state.nuclear_pairs.current(nuclear)
        manager.close()
    assert context.current_result is None and context.selected_pair_ids == (None, None)
