"""Desktop contracts for provisional Multi-marker setup and reopening saved analyses."""

from dataclasses import replace

import pytest
from qtpy.QtCore import Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QInputDialog, QStyle, QStyleOptionViewItem

from nuclear_segmentation import association_management as management
from nuclear_segmentation.association_manager_dialog import AssociationManager
from nuclear_segmentation.multi_setup import ITEM_ID, component_readiness
from test_integrated_matching import run_job
from test_matching_pair import publish, select_pair
from test_native_project import open_saved, project, save
from test_nuclear_pairs import calculate, populations


def readiness(state, reference, target):
    return component_readiness(state, reference, target, "Reference", "Target")


def test_readiness_reads_ordered_components_and_input_requirements(populations):
    state, (a, b, c) = populations
    nuclear = state.nuclear_pairs
    nuclear.select(b, a)
    reverse = calculate(nuclear)
    missing = readiness(state, a, b)
    assert missing.status == "Missing association evidence"
    assert "No ordered pairwise association is stored" in missing.details
    assert set(nuclear.records) == {(b, a)}
    assert readiness(state, b, a).status == "Existing current association"

    nuclear.select(a, c)
    outdated = calculate(nuclear)
    nuclear.configure(replace(outdated.settings, min_iou=.75))
    assert readiness(state, a, c).status == "Existing outdated association"

    unavailable = state.create_session("Unmeasured", scientific_role="cytoplasmic", channel_index=1)
    blocked = readiness(state, a, unavailable.session_id)
    assert blocked.status == "Unavailable or incompatible inputs"
    assert "Target · Run segmentation" in blocked.details
    assert not blocked.incompatible
    same_channel = state.create_session("Same channel", channel_index=state.sessions[a].source_channel_index)
    blocked = readiness(state, a, same_channel.session_id)
    assert blocked.incompatible and "different source channel" in blocked.details
    assert nuclear.records == {(b, a): reverse, (a, c): outdated}
    assert not state.multi.records and not state.multi.cytoplasmic


def items_by_id(setup):
    return {item.data(ITEM_ID): item for item in setup.items(setup.targets)}


def test_setup_pairwise_reuse_cancel_confirm_reopen_and_edit(project, monkeypatch):
    window, app, _, _, warnings = project
    state = window.project_state
    reference = state.active_session
    marker = state.create_session("Nuclear marker", channel_index=1)
    cyto = state.create_session("Cytoplasmic marker", scientific_role="cytoplasmic", channel_index=1)
    future = state.create_session("Future marker", scientific_role="cytoplasmic", channel_index=1)
    a, b, c = reference.session_id, marker.session_id, cyto.session_id
    for owner in (reference, marker, cyto):
        publish(state, owner, window=window)

    nuclear = state.nuclear_pairs
    nuclear.select(a, b)
    nuclear_pair = calculate(nuclear)
    nuclear.decide(7, "Reject", comment="Existing review")
    run_job(select_pair(state, reference, cyto))
    cyto_pair = state.multi.cytoplasmic[a, c]
    evidence = nuclear_pair.result, cyto_pair.result
    before = tuple(dict(registry) for _, registry in management.registries(state))
    selections = state.multi.selected, nuclear.selected, state.matching_pair.selected_pair_ids

    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    assert window.context_title.text() == "Association Setup"
    assert window.navigation._buttons["pair_selection"].accessibleName() == "Association Setup"
    setup = window.multi_panel.setup
    setup.open_mode.click()
    assert setup.empty.isVisibleTo(setup.open_page) and setup.saved.isHidden()
    assert setup.empty.text() == (
        "No integrated associations have been created yet. Existing pairwise associations can be reused "
        "when creating a new Multi-marker analysis."
    )
    setup.new_mode.click()
    setup.ref.setCurrentIndex(setup.ref.findData(a))
    targets = items_by_id(setup)
    assert a not in targets and "Nuclear · Ch 1" in targets[b].text()
    assert "Cytoplasmic · Ch 1" in targets[c].text()

    def check_current():
        for key in (b, c):
            items_by_id(setup)[key].setCheckState(Qt.CheckState.Checked)

    check_current()
    targets[future.session_id].setCheckState(Qt.CheckState.Checked)
    assert [row.status for row in setup.preview_rows] == [
        "Existing current association", "Existing current association", "Unavailable or incompatible inputs",
    ]
    assert reference.display_name in setup.generated.text()
    setup.custom_name.setText("Abandoned draft")
    setup.cancel.click()
    assert not setup.checked_targets() and not setup.custom_name.text()
    assert tuple(registry for _, registry in management.registries(state)) == before
    assert (state.multi.selected, nuclear.selected, state.matching_pair.selected_pair_ids) == selections

    setup.new_mode.click()
    check_current()
    window.association_modality.setCurrentIndex(1)
    assert window.navigation._buttons["pair_selection"].accessibleName() == "Session Pair"
    window.association_modality.setCurrentIndex(2)
    assert not setup.checked_targets() and not state.multi.records
    setup.ref.setCurrentIndex(setup.ref.findData(a))
    check_current()

    def unexpected_execution():
        pytest.fail("Confirming a configuration must leave matching to the user")

    monkeypatch.setattr(window.nuclear_panel.execution, "start", unexpected_execution)
    monkeypatch.setattr(window.matching_display.execution, "start", unexpected_execution)
    setup.custom_name.setText("a" * 81)
    setup.create.click()
    assert "up to 80" in setup.create_message.text() and not state.multi.records
    setup.custom_name.setText("Combined evidence")
    setup.create.click()
    record = state.multi.active
    assert record.reference == a and record.targets == (b, c) and record.custom_name == "Combined evidence"
    assert len(state.multi.records) == setup.saved.count() == 1
    assert "2 components · Current (2 current)" in setup.saved_details.text()
    assert "1 recorded event" in setup.saved_details.text()
    assert setup.next.text() == "View Integrated Results"
    setup.next.click()
    results = window.multi_panel.result
    assert results.patterns("automatic") == {("Associated", "Associated"): [7]}
    assert results.master[7][b]["reviewed"] == "Rejected"
    assert results.summary("automatic")["retained"] == 1
    assert nuclear_pair.result is evidence[0] and cyto_pair.result is evidence[1]

    window.set_workflow("pair_selection")
    setup.use_configuration.click()
    assert setup.checked_targets() == (b, c)
    assert setup.create.text() == "Open Equivalent Association"
    assert "already uses this reference and these targets" in setup.create_message.text()
    setup.create.click()
    assert state.multi.active is record and len(state.multi.records) == 1

    setup.use_configuration.click()
    items_by_id(setup)[future.session_id].setCheckState(Qt.CheckState.Checked)
    assert state.multi.active is record and record.targets == (b, c)
    setup.create.click()
    expanded = state.multi.active
    assert len(state.multi.records) == 2 and expanded.targets == (b, c, future.session_id)
    assert record.custom_name == "Combined evidence"
    assert setup.next.text() == "Go to Automatic Matching"

    setup.highlight(record.association_id)
    setup.refresh_saved_details()
    assert state.multi.active is expanded
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Renamed analysis", True))
    setup.rename.click()
    assert record.custom_name == "Renamed analysis" and state.multi.active is expanded
    setup.open.click()
    assert state.multi.active is record and record.targets == (b, c)
    assert not warnings


def test_native_inventory_restores_inactive_and_incomplete_records(project, tmp_path):
    window, app, _, _, warnings = project
    state = window.project_state
    a = state.active_session_id
    b = state.create_session("Nuclear marker", channel_index=1).session_id
    c = state.create_session("Cytoplasmic marker", scientific_role="cytoplasmic", channel_index=1).session_id
    kept = state.multi.select(a, (b, c), custom_name="Survey A")
    inactive = state.multi.select(a, (b,), custom_name="Earlier configuration")
    removed = state.multi.select(a, (c,), custom_name="Deleted configuration")
    pair = state.nuclear_pairs.records[a, b]
    for record in (pair, removed):
        management.delete(state, management.impact(state, record.association_id))
    assert state.multi.selected is None

    folder = tmp_path / "inventory"
    save(window, app, folder)
    assert window.close_project(confirm=False)
    open_saved(window, app, folder)
    assert not warnings and state.multi.active is None

    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    setup = window.multi_panel.setup
    assert setup.open_mode.isChecked()
    identities = {kept.association_id, inactive.association_id}
    assert {item.data(ITEM_ID) for item in setup.items(setup.saved)} == identities
    assert setup.saved_details.text().startswith("Survey A")
    assert "Incomplete (0 current)" in setup.saved_details.text()
    assert (a, b) not in state.nuclear_pairs.records

    manager = AssociationManager(window)
    manager.refresh(inactive.association_id)
    manager.open_record()
    assert setup.saved_identity() == state.multi.active.association_id == inactive.association_id
    window.association_modality.setCurrentIndex(0)
    window.session_selector.activated.emit(window.session_selector.findData(b))
    assert state.active_session_id == b
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    assert {item.data(ITEM_ID) for item in setup.items(setup.saved)} == identities
    setup.highlight(kept.association_id)
    setup.select_saved()
    assert state.multi.active.association_id == kept.association_id
    assert state.multi.active.targets == (b, c)
    assert (a, b) not in state.nuclear_pairs.records


def test_native_open_refreshes_visible_setup_after_switching_from_pairwise(project, tmp_path):
    window, app, _, _, warnings = project
    state = window.project_state
    a = state.active_session_id
    b = state.create_session("Nuclear marker", channel_index=1).session_id
    c = state.create_session("Cytoplasmic marker", scientific_role="cytoplasmic", channel_index=1).session_id
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    record = state.multi.select(a, (b,), custom_name="Saved survey")
    folder = tmp_path / "survey"
    save(window, app, folder)

    state.multi.select(a, (b, c), custom_name="Unsaved survey")
    setup = window.multi_panel.setup
    setup.open_mode.click()
    assert setup.saved.count() == 2
    window.association_modality.setCurrentIndex(1)
    assert window.multi_panel.stage is None

    open_saved(window, app, folder)
    assert not warnings
    assert state.multi.active.association_id == record.association_id
    assert window.multi_panel.stage == "pair_selection"
    assert setup.saved.count() == 1 and setup.saved_identity() == record.association_id
    assert setup.saved_details.text().startswith("Saved survey")


@pytest.mark.parametrize("size,panel_width", [((1024, 680), 300), ((1560, 900), 550)])
def test_setup_mouse_keyboard_and_layout(project, size, panel_width):
    window, app, _, _, _ = project
    state = window.project_state
    reference = state.active_session
    for name in ("Nuclear marker with a deliberately long name", "Cytoplasmic marker"):
        state.create_session(name, scientific_role=name.split()[0].lower(), channel_index=1)
    window.resize(*size)
    window.splitter.setSizes([180, size[0] - 180 - panel_width, panel_width])
    window.show()
    app.processEvents()
    widths = window.splitter.sizes()
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    app.processEvents()
    assert window.splitter.sizes() == widths
    setup = window.multi_panel.setup
    assert setup.ref.currentData() == reference.session_id
    assert setup.ref.width() == setup.targets.width()
    assert setup.ref.width() <= window.multi_page.viewport().width()
    first = setup.targets.item(0)
    window.multi_page.ensureWidgetVisible(setup.targets)
    app.processEvents()
    option = QStyleOptionViewItem()
    option.initFrom(setup.targets)
    option.rect = setup.targets.visualItemRect(first)
    option.features = QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    indicator = setup.targets.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, setup.targets)
    QTest.mouseClick(setup.targets.viewport(), Qt.MouseButton.LeftButton, pos=indicator.center())
    assert first.checkState() == Qt.CheckState.Checked
    setup.targets.setFocus()
    QTest.keyClick(setup.targets, Qt.Key.Key_Down)
    QTest.keyClick(setup.targets, Qt.Key.Key_Space)
    assert len(setup.checked_targets()) == 2 and not state.multi.records
    setup.create.setFocus()
    QTest.keyClick(setup.create, Qt.Key.Key_Space)
    assert len(state.multi.records) == 1 and len(state.multi.active.targets) == 2
    assert setup.open_mode.isChecked() and setup.next.text() == "Go to Automatic Matching"
