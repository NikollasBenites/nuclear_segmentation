"""Presentation regressions spanning Qt, sparse association data, and mask layers."""
import numpy as np
import pytest
from qtpy.QtCore import QSettings, QSize, Qt
from qtpy.QtGui import QColor
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QLabel, QPushButton

from nuclear_segmentation.association_checkpoint import snapshot
from nuclear_segmentation.automatic_matching import COLORS
from nuclear_segmentation.design_system import THEMES
from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.ui_icons import PATHS, icon
from test_desktop_shell import FakeQtViewer, qapp
from test_integrated_matching import run_job, window_pair
from test_matching_explorer import click_mask, inspection_pair
from test_matching_pair import choose_in_panel


def contrast(first, second):
    def luminance(value):
        components = QColor(value).getRgbF()[:3]
        return sum(weight * (level / 12.92 if level <= .04045 else ((level + .055) / 1.055) ** 2.4)
                   for level, weight in zip(components, (.2126, .7152, .0722), strict=True))

    low, high = sorted((luminance(first), luminance(second)))
    return (high + .05) / (low + .05)


@pytest.mark.parametrize("theme, orange", (("Dark", "#FB923C"), ("Light", "#C2410C")))
def test_palette_contrasts(theme, orange):
    colors = THEMES[theme]
    assert colors.highlight == orange
    assert colors.viewer == "#000000"
    assert contrast(colors.on_accent, colors.accent) >= 4.5
    assert contrast(colors.control_border, colors.field) >= 3
    for surface in (colors.background, colors.surface, colors.raised, colors.field, colors.selection):
        assert contrast(colors.text, surface) >= 4.5
        assert contrast(colors.muted, surface) >= 4.5
    for tone in (colors.accent, colors.highlight, colors.information, colors.analysis,
                 colors.success, colors.warning, colors.destructive, colors.neutral):
        assert contrast(tone, colors.surface) >= 3


def test_svg_and_detached_font_preferences(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "appearance.ini"), QSettings.Format.IniFormat)
    window = DesktopWindow(load_demo=True, qt_viewer_factory=FakeQtViewer, settings=settings, restore_workspace=False)
    window.show()
    preferences = window.interface
    preferences.preferences()
    try:
        old_icon = icon("paint").pixmap(32, 32).toImage()
        window.set_theme("Light")
        assert old_icon != icon("paint").pixmap(32, 32).toImage()
        assert all(not icon(name).pixmap(32, 32).isNull() for name in PATHS)
        crisp = icon("paint").pixmap(QSize(19, 19), 2.)
        assert crisp.size() == QSize(38, 38) and crisp.devicePixelRatio() == 2.
        window.set_font_points(13)
        assert preferences.dialog.font().pointSize() == 13
        label = QLabel("λ · 2 µm · 3 µm² · 4 µm³", preferences.dialog)
        assert all(label.fontMetrics().inFont(char) for char in "λµ²³")
        controls = window.matching_display.panel.display_controls
        controls.restore_options("dim", 30, True)
        window.pair_appearance.set_expanded(True)
        window.matching_display.panel.styles["nuclear"].setCurrentIndex(2)
    finally:
        window.close()
    window = DesktopWindow(load_demo=True, qt_viewer_factory=FakeQtViewer, settings=settings, restore_workspace=False)
    try:
        panel = window.matching_display.panel
        assert window.theme_combo.currentText() == "Light" and window.font().pointSize() == 13
        assert panel.display_controls.mode.currentData() == "dim"
        assert panel.display_controls.dim.value() == 30
        assert panel.styles["nuclear"].currentIndex() == 2
        assert window.pair_appearance.expanded
        window.restore_default_appearance()
        assert window.theme_combo.currentText() == "Dark" and window.font().pointSize() == 14
        assert panel.display_controls.dim.value() == 12
        assert panel.styles["nuclear"].currentIndex() == 0
    finally:
        window.close()


def test_display_buttons_and_detached_layout(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "layout.ini"), QSettings.Format.IniFormat)
    window = DesktopWindow(load_demo=True, qt_viewer_factory=FakeQtViewer, settings=settings, restore_workspace=False)
    window.show()
    try:
        button = window.open_image_button
        qapp.processEvents()
        normal = button.grab().toImage()
        QTest.mousePress(button, Qt.MouseButton.LeftButton)
        assert button.isDown() and button.grab().toImage() != normal
        button.setDown(False)
        button.setEnabled(False)
        assert button.grab().toImage() != normal
        window.results.toggle_dashboard()
        window.layers_section.set_expanded(False)
        original = window.workspace_snapshot()
        assert "dashboard" in dict(original.detached_geometry)
        window.workspace_settings.write(original, "custom")
        window.results.dashboard_window.close()
        window.layers_section.set_expanded(True)
        revived = window.workspace_settings.read("custom")
        window.apply_snapshot(revived)
        assert window.results.dashboard_window.isVisible()
        assert not window.layers_section.expanded
        window.results.dashboard_window.close()
    finally:
        window.close()


def test_sparse_display_dashboard_and_dimmed_pick(window_pair):
    window, _ = window_pair
    state = window.project_state
    n, c = inspection_pair(window)
    panel = choose_in_panel(window, n, c)
    panel.total_minimum.setText(".25")
    result = run_job(state.matching_pair)
    display = window.matching_display
    controls = panel.display_controls
    review = state.matching_pair.review
    review.decide(result, 11, "Uncertain")
    state.association_review_changed.emit()
    science = snapshot(state.matching_pair)
    owners = tuple(state.session_revision(s.session_id) for s in (n, c))
    ndata = n.filtering_result["filtered_masks"]
    cdata = c.filtering_result["filtered_masks"]
    before = ndata.copy(), cdata.copy()

    for names in (("MATCH",), ("AMBIGUOUS",), ("NO_MATCH",), ("MATCH", "NO_MATCH"), tuple(COLORS), ()):
        controls.apply_filters(names)
        assert controls.populations(panel.explorer.index, review).nuclei == {
            r.nuclear_id for r in result.nuclei if r.auto_class in names}
    reason = "BELOW_MINIMUM_OVERLAP"
    controls.apply_filters(("NO_MATCH",), reason=reason, review="Uncertain")
    controls.cytoplasmic.setCurrentIndex(1)
    assert controls.populations(panel.explorer.index, review).cytoplasmic == {99}
    nuclear, cyto = display.layers.values()
    assert nuclear.colormap.map(11)[3] == cyto.colormap.map(99)[3] == 1
    assert nuclear.colormap.map(13)[3] == cyto.colormap.map(23)[3] == 0
    assert "1 / 4" in controls.summary.text()

    panel.explorer_mode.setCurrentIndex(1)
    ui = panel.candidate_explorer
    ui.multiple.setChecked(False)
    point = nuclear.data_to_world((2, 0, 1))
    display.viewer.dims.set_point(0, point[0])
    previous = ui.nucleus
    click_mask(display, point)
    assert ui.nucleus == previous
    controls.restore_options("dim", 25, True)
    assert nuclear.colormap.map(13)[3] == cyto.colormap.map(23)[3] == .25
    click_mask(display, point)
    assert ui.nucleus == 13 and "dimmed context" in controls.summary.text()
    panel.opacity["nuclear"].setValue(40)
    assert nuclear.opacity == .4 and nuclear.colormap.map(13)[3] == .25
    panel.visibility["cytoplasmic"].setChecked(False)
    assert not cyto.visible and nuclear.visible
    panel.styles["nuclear"].setCurrentIndex(2)
    edge = display.renderer.edges["nuclear"][1]
    controls.dim.setValue(15)
    assert display.renderer.edges["nuclear"][1] is edge
    assert edge.colormap.map(13)[3] == pytest.approx(.15)
    ui.isolate.setChecked(True)
    assert nuclear.colormap.map(13)[3] == 1
    ui.restore.click()
    assert nuclear.colormap.map(13)[3] == pytest.approx(.15)
    assert controls.criteria.review == "Uncertain"

    card = next(card for card in panel.result_actions.cards if card.accessibleName().startswith("Multiple associations,"))
    card.click()
    assert card.isChecked() and controls.criteria.multiple
    assert controls.populations(panel.explorer.index, review).nuclei == {2, 7}
    assert window.results.currentWidget() is window.results.pages["objects"]
    window.set_theme("Light")
    assert card.isChecked() and controls.criteria.multiple
    assert snapshot(state.matching_pair) == science
    assert tuple(state.session_revision(s.session_id) for s in (n, c)) == owners
    np.testing.assert_array_equal(ndata, before[0])
    np.testing.assert_array_equal(cdata, before[1])
    assert np.shares_memory(nuclear.data, ndata) and np.shares_memory(cyto.data, cdata)

    panel.total_minimum.setText(".3")
    assert state.matching_pair.current_result is None
    assert not any(control.isEnabled() for control in controls.classes.values())
    assert not display._pick_ids


def test_ordinary_explorer_filter_preserves_or_falls_back(window_pair):
    window, _ = window_pair
    n, c = inspection_pair(window)
    panel = choose_in_panel(window, n, c)
    run_job(window.project_state.matching_pair)
    ui = panel.candidate_explorer
    ui.multiple.setChecked(False)
    panel.explorer_mode.setCurrentIndex(1)
    window.matching_display.select_object("nuclear", 13)
    ui.classes.setCurrentText("MATCH")
    assert ui.nucleus == 13
    ui.classes.setCurrentText("AMBIGUOUS")
    assert ui.nucleus == 11 and "of 1" in ui.position.text()
    ui.accepted.setCurrentIndex(2)
    assert ui.nucleus is None and ui.position.text().startswith("0 nuclei")
    panel.reset_explorer.click()
    assert ui.nucleus == 2 and "of 4" in ui.position.text()
    assert ui.objects.minimumHeight() >= 90 and ui.candidates.minimumHeight() >= 90
    assert ui.objects.sizeHint().height() >= 150 and ui.candidates.sizeHint().height() >= 150
    assert ui.objects.horizontalHeader().sectionsClickable()


def test_session_population_cards_use_published_ids(window_pair):
    window, _ = window_pair
    n, _ = inspection_pair(window)
    state = window.project_state
    state.select_session(n.session_id)
    window.set_workflow("mask_review")
    display = window.mask_display
    science = state.session_revision()
    record = state.filtering_result
    data = n.segmentation_result["masks"]
    before = data.copy()
    ui = window.context_panel.mask_review_page
    button = next(card for card in ui.filter_metrics.cards if card.accessibleName().startswith("Retained masks,"))
    assert isinstance(button, QPushButton)
    button.click()
    assert button.isChecked() and display.population_title == "Retained masks"
    assert state.session_revision() == science and state.filtering_result is record
    np.testing.assert_array_equal(data, before)
    button.click()
    assert not button.isChecked() and not display.population_title
