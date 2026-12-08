"""Rendered GUI regressions. Run in separate Qt processes for each display scale."""
import numpy as np
import pytest
from qtpy.QtCore import QEvent, QPoint, QSettings, Qt
from qtpy.QtGui import QFont, QFontMetrics, QHelpEvent
from qtpy.QtTest import QTest
from qtpy.QtWidgets import (QApplication, QComboBox, QDialog, QMessageBox, QStyle,
                            QToolTip, QVBoxLayout)

from nuclear_segmentation.collapsible_section import CollapsibleSection
from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.geometry_edit import GeometryEdit
from nuclear_segmentation.image_import import load_tiff_dataset
from nuclear_segmentation.ui_icons import icon
from test_desktop_normalization import _wait, _write_ome
from test_desktop_shell import qapp
from test_native_project import _segment, open_saved, save


@pytest.fixture
def desktop(qapp, tmp_path, monkeypatch):
    if qapp.platformName() in {"minimal", "offscreen"}:
        pytest.skip("Requires a window surface for popup and embedded OpenGL rendering.")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "audit.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    window.show()
    source = tmp_path / "section.ome.tif"
    _write_ome(source)
    assert window._apply_imported_dataset(load_tiff_dataset(source))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, detail: warnings.append(detail))
    try:
        yield window
        assert not warnings
    finally:
        window.project_dirty = False
        window.close()
        window.deleteLater()
        qapp.processEvents()


def open_popup(combo):
    combo.window().activateWindow()
    QApplication.processEvents()
    QTest.mouseClick(combo, Qt.MouseButton.LeftButton, pos=QPoint(combo.width() - 8, combo.height() // 2))
    QTest.qWait(30)
    view = combo.view()
    assert view.isVisible(), (combo.accessibleName(), combo.currentText())
    assert combo.screen().availableGeometry().contains(view.window().frameGeometry())
    return view


def check_rows(combo):
    # Let the enclosing scroll area settle after a stage or theme change.
    QTest.qWait(60)
    width = combo.width()
    view = open_popup(combo)
    try:
        for i in range(combo.count()):
            index = combo.model().index(i, combo.modelColumn(), combo.rootModelIndex())
            view.scrollTo(index)
            QApplication.processEvents()
            rect = view.visualRect(index)
            assert view.viewport().rect().contains(rect.center())
            # Independent check of rendered space, including the selected-item gutter and decoration.
            font = index.data(Qt.ItemDataRole.FontRole) or view.font()
            text_width = QFontMetrics(font, view).horizontalAdvance(combo.itemText(i))
            mark = view.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, view)
            decoration = combo.iconSize().width() if not combo.itemIcon(i).isNull() else 0
            assert rect.width() >= text_width + mark + decoration
        assert not view.horizontalScrollBar().isVisible()
    finally:
        combo.hidePopup()
    assert combo.width() == width


def test_calibration_source_grows_with_wrapped_text(desktop):
    w = desktop
    w.set_workflow("project")
    panel = w.context_panel.project_page
    panel.sections["calibration"].set_expanded(True)
    label = panel.calibration_source
    spacing = (2.0, 0.4, 0.5)
    w.resize(1280, 900)
    QTest.qWait(80)
    widths = []
    heights = []
    viewport = panel.parentWidget()
    for width in (320, 500):
        w.context_container.setFixedWidth(width)
        QTest.qWait(80)
        assert w.context_container.width() == width
        for source in ("OME metadata", "Physical voxel calibration recorded in the original image metadata " * 3):
            panel.set_calibration(spacing, source)
            QTest.qWait(80)
            assert label.isVisible() and label.text() == source
            assert label.contentsRect().height() >= label.heightForWidth(label.width())
            assert label.mapTo(viewport, label.rect().topRight()).x() <= viewport.rect().right()
            assert [float(field.text()) for field in panel.spacing_fields] == list(spacing)
        widths.append(label.width())
        heights.append(label.height())
    assert widths[0] < widths[1] and heights[0] > heights[1], (widths, heights)


@pytest.mark.parametrize("size,theme", [((1024, 680), "Dark"), ((1280, 900), "Light")])
def test_open_header_channel_and_dialog_popups(desktop, size, theme):
    w = desktop
    w.resize(*size)
    w.set_theme(theme)
    state = w.project_state
    owner = state.active_session_id
    state.create_session("Comparison • " + "long session name " * 3, channel_index=1)
    w._update_channel_configuration(1, "name", "Channel Ω • " + "long fluorescence name " * 4)
    for control in (w.theme_combo, w.interface.selector, w.interface.context_selector, w.session_selector):
        check_rows(control)
    assert state.active_session_id == owner
    w.set_workflow("preprocessing")
    w.navigation.set_subpage("crop_roi", emit=True)
    channel = w.context_panel.preprocessing_page.channel_combo
    check_rows(channel)
    point = channel.rect().center()
    QApplication.sendEvent(channel, QHelpEvent(QEvent.Type.ToolTip, point, channel.mapToGlobal(point)))
    assert channel.toolTip() == channel.currentText()
    QToolTip.hideText()
    w.interface.preferences()
    for combo in w.interface.dialog.findChildren(QComboBox):
        if combo.isVisible():
            check_rows(combo)
    w.interface.dialog.close()


def test_screen_limited_popup_with_icons_font_and_scrollbar(desktop):
    w = desktop
    dialog = QDialog(w)
    layout = QVBoxLayout(dialog)
    combo = QComboBox()
    combo.setFixedWidth(combo.fontMetrics().horizontalAdvance("Compact selector"))
    combo.setMaxVisibleItems(5)
    layout.addWidget(combo)
    combo.addItems([f"Object {n}" for n in range(20)])
    combo.setItemIcon(1, icon("select"))
    large = QFont(combo.font())
    large.setPointSize(19)
    combo.setItemData(1, large, Qt.ItemDataRole.FontRole)
    dialog.show()
    bounds = dialog.screen().availableGeometry()
    dialog.move(bounds.right() - dialog.width(), bounds.bottom() - dialog.height() - 10)
    check_rows(combo)
    # Even a single unbroken identifier wider than this display remains readable.
    combo.setItemText(1, "Acquisition_" * 100)
    view = open_popup(combo)
    try:
        index = combo.model().index(1, 0)
        view.scrollTo(index)
        QApplication.processEvents()
        rect = view.visualRect(index)
        assert rect.width() <= view.viewport().width()
        available = rect.width() - combo.iconSize().width()
        assert rect.height() >= QFontMetrics(large, view).height() * (
            QFontMetrics(large, view).horizontalAdvance(combo.itemText(1)) // available)
        assert view.verticalScrollBar().isVisible() and not view.horizontalScrollBar().isVisible()
    finally:
        combo.hidePopup()
        dialog.close()


def test_result_messages_and_geometry_disclosure(desktop, qapp):
    w = desktop
    state = w.project_state
    results = w.results
    w.set_workflow("proofreading")
    w.toggle_results_action.setChecked(True)
    results.setCurrentWidget(results.pages["history"])
    qapp.processEvents()
    history = results.pages["history"]
    assert history.empty.isVisible() and "No geometry edits recorded" in history.empty.text()
    assert history.view.model().rowCount() == 0
    assert results.height() <= w.vertical_splitter.height() / 3
    edit = w.context_panel.mask_review_page.proofreading_page
    sections = {s.key: s for s in edit.findChildren(CollapsibleSection)}
    assert sections["review_selection"].expanded and w.geometry_panel.expanded
    assert not sections["geometry_history"].expanded
    for key in ("review_selection", "geometry_editing"):
        sections[key].header.click()
    w.set_workflow("segmentation")
    w.set_workflow("proofreading")
    assert not w.geometry_panel.expanded and not sections["review_selection"].expanded
    measures = results.pages["measurements"]
    results.setCurrentWidget(measures)
    assert measures.empty.isVisible() and "No current measurements" in measures.empty.text()
    state.active_session.measurement_error = "test reader failure"
    w.filtering.status_changed.emit(w.filtering.working_status)
    assert "test reader failure" in measures.empty.text()
    state.active_session.measurement_error = None
    _segment(w)
    assert w.filtering.calculate()
    _wait(qapp, lambda: not w.filtering.busy)
    assert measures.currentWidget() is measures.view
    edit = GeometryEdit(state)
    edit.remove(90000)
    edit.commit()
    assert history.currentWidget() is history.view
    model = history.view.model()
    assert "remove" in model.index(0, 0).data()
    assert w.filtering.calculate()
    _wait(qapp, lambda: not w.filtering.busy)
    assert state.filtering_is_current and state.filtering_result["properties"].empty
    assert "zero objects" in measures.empty.text()
    state.invalidate_filtering()
    assert "Recalculation required" in measures.empty.text()
    w.set_workflow("matching")
    for key in ("associations", "candidates"):
        results.setCurrentWidget(results.pages[key])
        entry = results.pages[key] if key == "associations" else results.candidates.currentWidget()
        assert entry.empty.isVisible() and "No matching results calculated" in entry.empty.text()


def test_orthogonal_view_survives_workflow_changes(desktop, qapp):
    w = desktop
    state = w.project_state
    masks = np.zeros(state.working_dataset.standardized_shape[1:], dtype=np.uint32)
    masks[:, 2:5, 1:6] = 90000
    state.set_segmentation_result(dict(masks=masks, mask_shape=masks.shape, object_count=1, device="cpu"))
    w.mask_display.show("raw")
    w.viewer_toolbar.activate_tool("review")
    w.mask_selection.select_mask(w.segmentation.result_layer, 90000)
    view = w.results.orthogonal
    w.toggle_results_action.setChecked(True)
    w.set_workflow("preprocessing")
    w.results.setCurrentWidget(w.results.orthogonal_page)
    view.source.setCurrentIndex(1)
    view.fields[2].setValue(3)
    view.options["xy"].setChecked(True)
    view.options["guard"].setChecked(False)
    qapp.processEvents()
    view.draw()
    axis = next(iter(view.views))
    axis.set_xlim(.1, 1.4)
    axis.set_ylim(.5, 2.5)
    point = tuple(f.value() for f in view.fields)
    camera = w.embedding.viewer.scene.camera
    camera.zoom *= 1.2
    old_camera = (camera.zoom, camera.center)
    for stage in ("segmentation", "mask_review", "proofreading", "preprocessing"):
        w.set_workflow(stage)
        assert w.results.currentWidget() is w.results.orthogonal_page
        qapp.processEvents()
        assert view.isVisible() and w.results.orthogonal is view
        assert tuple(f.value() for f in view.fields) == point
        assert view.source.currentIndex() == 1 and not view.options["guard"].isChecked()
        assert axis.get_xlim() == (.1, 1.4) and axis.get_ylim() == (.5, 2.5)
        assert (camera.zoom, camera.center) == old_camera
        assert w.mask_selection.selected_mask_id == 90000
    for stage, manual in (("matching", False), ("proofreading", True)):
        w.set_workflow(stage, manual=manual)
        w.results.setCurrentWidget(w.results.orthogonal_page)
        assert view.isVisible() and view._review_layer() is None


def test_detached_section_axis_labels_fit(desktop, qapp):
    w = desktop
    w.set_workflow("preprocessing")
    view = w.results.orthogonal
    view.options["xy"].setChecked(True)
    w.results.toggle_sections()
    _wait(qapp, lambda: view.isVisible() and len(view.views) == 3)
    try:
        # A wide field of view exposes left-edge clipping and collisions between sections.
        for axis in view.views:
            axis.set_xlim(0, 60)
            axis.set_ylim(0, 40)
        view.canvas.draw()
        renderer = view.canvas.get_renderer()
        frame = view.figure.bbox
        previous = None
        for axis in view.views:
            bounds = axis.get_tightbbox(renderer)
            assert frame.contains(bounds.x0, bounds.y0) and frame.contains(bounds.x1, bounds.y1)
            assert previous is None or previous.x1 < bounds.x0
            previous = bounds
    finally:
        w.results.section_window.close()


def test_rendered_scale_units_follow_calibrated_layers(desktop, qapp, tmp_path):
    w = desktop
    state = w.project_state
    viewer = w.embedding.viewer
    visual, = w.embedding.qt_viewer.canvas._viewer_overlay_to_visual[viewer.canvas.overlays.scale_bar]

    def calibrated():
        _wait(qapp, lambda: any(unit in visual.node.text.text for unit in ("μm", "µm", "nm")))
        assert all(str(u) == "micrometer" for u in viewer.layers.units)
        assert state.voxel_spacing_zyx_um == (2.5, .6, .3)

    calibrated()
    vertices = ((1, 2), (1, 7), (6, 7), (6, 2))
    working = state.apply_crop((1, 7, 2, 8), vertices)
    w._display_working_dataset(working)
    masks = _segment(w, x_start=2)
    w.mask_display.show("raw")
    w.viewer_toolbar.activate_tool("review")
    w.mask_selection.select_mask(w.segmentation.result_layer, 90000)
    for theme, dims in (("Light", 3), ("Dark", 2)):
        w.set_theme(theme)
        w.viewer_toolbar.set_ndisplay(dims)
        calibrated()
    owner = state.active_session_id
    w._select_session(state.create_session("Other", channel_index=1).session_id)
    calibrated()
    w._select_session(owner)
    calibrated()
    folder = tmp_path / "Saved crop"
    save(w, qapp, folder)
    assert w.close_project(confirm=False)
    open_saved(w, qapp, folder)
    calibrated()
    np.testing.assert_array_equal(state.segmentation_result["masks"], masks)
    np.testing.assert_allclose(w.segmentation.result_layer.translate, (0, .6, .6))
    assert w.close_project(confirm=False)
    viewer.add_image(np.zeros((8, 8)), name="Uncalibrated")
    QTest.qWait(60)
    assert all(unit not in visual.node.text.text for unit in ("μm", "µm", "nm"))
