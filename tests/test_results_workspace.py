from qtpy.QtTest import QTest

from test_desktop_shell import qapp, settings, window
from test_matching_pair import window_pair


def test_results_and_focus_restore_live_layout(window, qapp):
    window.set_workflow("matching")
    results = window.results
    window.toggle_results_action.setChecked(True)
    results.setCurrentWidget(results.pages["candidates"])
    window.vertical_splitter.setSizes([470, 190])
    QTest.qWait(30)
    original = window.workspace_snapshot()
    for action in (window.toggle_results_action, window.focus_action):
        action.toggle()
        qapp.processEvents()
        action.toggle()
        qapp.processEvents()
        snapshot = window.workspace_snapshot()
        assert snapshot.results_tab == original.results_tab
        assert snapshot.results_height == original.results_height
        assert snapshot.splitter_sizes == original.splitter_sizes
    window.save_custom_layout()
    for name in ("Image Focus", "Proofreading Workspace", "Data Inspection", "Default Workspace"):
        window.set_configuration(name)
    window.restore_custom_layout()
    assert window.workspace_snapshot().results_tab == original.results_tab
    assert window.workspace_snapshot().results_height == original.results_height


def test_header_selection_and_progress_use_session_state(window):
    from test_desktop_normalization import _dataset
    from pathlib import Path
    state = window.project_state
    state.set_dataset(_dataset(Path("header.tif")))
    other = state.create_session("Membrane", scientific_role="cytoplasmic", channel_index=1)
    selector = window.session_selector
    index = selector.findData(other.session_id)
    selector.activated.emit(index)
    assert state.active_session is other and selector.currentText() == "Membrane" and selector.currentData() == other.session_id
    assert window.navigation._buttons["project"].accessibleDescription() == "Complete"
    window.set_workflow("segmentation")
    assert window.navigation._buttons["segmentation"].accessibleDescription() == "Pending"


def test_bottom_table_state_survives_collapse(window_pair, qapp):
    from qtpy.QtCore import Qt
    from test_guided_merge import open_candidates
    window, _ = window_pair
    window.show()
    _, _, explorer = open_candidates(window)
    table = explorer.candidates
    table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    window.results.setCurrentWidget(window.results.pages["candidates"])
    table.setColumnWidth(0, 1200)
    table.selectRow(0)
    qapp.processEvents()
    table.horizontalScrollBar().setValue(table.horizontalScrollBar().maximum())
    def view():
        return (explorer.nucleus, explorer.selection().ids, table.model().order,
                table.horizontalScrollBar().value(), window.results.currentWidget())
    before = view()
    assert before[1] and before[3] > 0
    window.toggle_results_action.setChecked(False)
    window.toggle_results_action.setChecked(True)
    qapp.processEvents()
    assert view() == before


def test_local_controls_remain_clickable(window, qapp):
    from qtpy.QtCore import Qt
    for size, theme in (((1024, 680), "Dark"), ((1440, 900), "Light")):
        window.resize(*size)
        window.set_theme(theme)
        window.toggle_results_action.setChecked(True)
        qapp.processEvents()
        left, bottom, right = (window.navigation_edge_button, window.results_collapse_button, window.context_collapse_button)
        assert [b.text() for b in (left, bottom, right)] == ["Tools", "Results / Preview", "Parameters"]
        assert left.x() < bottom.x() < right.x()
        assert left.y() >= window.embedding.geometry().bottom()
        for button, content, extent in (
            (window.navigation_edge_button, window.navigation.tools_scroll, window.navigation.width),
            (window.context_collapse_button, window.context_container, window.context_container.width),
            (window.results_collapse_button, window.results, window.results.height),
        ):
            before = extent()
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            qapp.processEvents()
            assert not content.isVisible()
            assert button.isVisible() and button.accessibleName().startswith("Expand")
            assert button.toolTip() and button.visibleRegion().contains(button.rect().center())
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            qapp.processEvents()
            assert content.isVisible() and extent() == before
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)
            QTest.keyClick(button, Qt.Key.Key_Space)
            assert content.isVisible()


def test_collapsed_sidebar_packs_headers_and_preserves_hidden_layers(window, qapp):
    from qtpy.QtCore import Qt
    from qtpy.QtWidgets import QToolButton, QWidget
    from nuclear_segmentation.collapsible_section import CollapsibleSection
    header = window.findChild(QWidget, "applicationHeader")
    for button in header.findChildren(QToolButton):
        assert button.defaultAction() not in (
            window.toggle_navigation_action, window.toggle_context_action, window.toggle_results_action)
    layers = tuple(window.embedding.viewer.layers)
    active = window.embedding.viewer.layers.selection.active
    for layer in layers:
        layer.visible = False
    for size, theme in [((1024, 680), "Light"), ((1440, 900), "Dark")]:
        window.resize(*size)
        window.set_theme(theme)
        tools = window.navigation.tools
        for section in window.navigation.tools_body.findChildren(CollapsibleSection):
            if section.isVisible() and section.expanded:
                QTest.mouseClick(section.header, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        widgets = [tools.itemAt(i).widget() for i in range(tools.count())]
        visible = [w for w in widgets if w and w.isVisible()]
        sections = (window.tool_section, window.layers_section, window.image_display_panel.section)
        for section in sections:
            assert section.isVisible() and section.height() == section.header.height()
        for upper, lower in zip(visible, visible[1:]):
            assert lower.y() == upper.y() + upper.height() + tools.spacing()
        assert window.navigation.tools_scroll.verticalScrollBar().maximum() == 0
        window.toggle_navigation_action.trigger()
        assert window.navigation.collapsed and not window.navigation.isVisible()
        QTest.mouseClick(window.navigation_edge_button, Qt.MouseButton.LeftButton)
        assert window.toggle_navigation_action.isChecked() and window.navigation.isVisible()
        assert all(not s.expanded for s in sections)
        assert tuple(window.embedding.viewer.layers) == layers and all(not layer.visible for layer in layers)
        assert window.embedding.viewer.layers.selection.active is active


def test_drag_layers_divider_and_restore_layout(window, qapp, settings):
    import numpy as np
    from qtpy.QtCore import QPoint, Qt
    from nuclear_segmentation.desktop_window import DesktopWindow
    from test_desktop_shell import FakeQtViewer

    viewer = window.embedding.viewer
    window.resize(1320, 880)
    for index in range(14):
        viewer.add_image(np.zeros((4, 6)), name=f"Channel {index + 1}")
    tree = window.layer_panel.tree
    model, selected = tree.model(), viewer.layers.selection.active
    handle = window.layers_splitter.handle(1)
    qapp.processEvents()
    initial = tree.height()
    start = handle.rect().center()
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(handle, start - QPoint(0, 95))
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=handle.rect().center())
    qapp.processEvents()
    smaller = tree.height()
    assert smaller < initial - 50
    assert tree.verticalScrollBar().isVisible() and tree.verticalScrollBar().maximum() > 0
    window.layers_section.header.click()
    qapp.processEvents()
    assert not handle.isEnabled() and not tree.isVisible()
    window.layers_section.header.click()
    qapp.processEvents()
    assert tree.height() == smaller and tree.model() is model and viewer.layers.selection.active is selected
    window.save_custom_layout()
    window.layers_splitter.setSizes([1, 1000])
    window.restore_custom_layout()
    qapp.processEvents()
    assert tree.height() == smaller
    window.save_layout()
    reopened = DesktopWindow(load_demo=True, qt_viewer_factory=FakeQtViewer, settings=settings)
    try:
        reopened.show()
        qapp.processEvents()
        assert reopened.layer_panel.tree.height() == smaller
    finally:
        reopened.close()


def test_independent_qc_columns_survive_detach(window, qapp):
    from qtpy.QtCore import QPoint

    window.set_workflow("quality_control")
    left, right = window.results.graphs, window.results.comparison_graphs
    right.kind.setCurrentText("Intensity")
    left.kind.setCurrentText("Z profile")
    for detached in (False, True, False):
        if detached:
            window.results.detach_graph()
        elif window.graph_window.isVisible():
            window.graph_window.close()
        qapp.processEvents()
        assert left.isVisible() and right.isVisible()
        assert left.geometry().right() < right.geometry().left()
        assert abs(left.width() - right.width()) <= 1
        assert left.kind.currentText() == "Z profile" and right.kind.currentText() == "Intensity"
    window.resize(1024, 680)
    window.vertical_splitter.setSizes([450, 175])
    left.redraw()
    right.redraw()
    qapp.processEvents()
    area = window.results.graph_pair
    scrollbar = area.verticalScrollBar()
    assert scrollbar.maximum() > 0
    scrollbar.setValue(scrollbar.maximum())
    for plot in (left, right):
        bottom = plot.canvas.mapTo(area.viewport(), QPoint(0, plot.canvas.height() - 1))
        assert 0 <= bottom.y() < area.viewport().height()
    window.toggle_results_action.setChecked(False)
    assert not left.timer.isActive() and not right.timer.isActive()


def test_candidate_empty_state_tracks_display_filter_and_failed_matching(window_pair):
    from test_guided_merge import open_candidates

    w, _ = window_pair
    w.show()
    _, _, explorer = open_candidates(w)
    matching = w.context_panel.matching_page
    results = w.results
    results.setCurrentWidget(results.pages["candidates"])
    page = results.candidates.currentWidget()
    assert page.view is explorer.candidates and page.view.isVisible()
    result = w.project_state.matching_pair.current_result
    matching.display_overlap.setValue(100)
    assert page.empty.isVisible() and "No candidates for the selected object" in page.empty.text()
    assert w.project_state.matching_pair.current_result is result
    matching.display_overlap.setValue(0)
    assert page.view.isVisible()
    pair = w.project_state.matching_pair
    job = pair.begin()
    pair.fail(job, "Test calculation failure")
    assert page.empty.isVisible() and "Test calculation failure" in page.empty.text()
