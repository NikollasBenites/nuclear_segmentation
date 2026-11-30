"""Mouse-level selection contracts across the embedded napari and Matplotlib canvases."""
import numpy as np
import pytest
from qtpy.QtCore import QPoint, QSettings, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

from nuclear_segmentation.counting_inspector import SECTIONS, section
from nuclear_segmentation.desktop_window import DesktopWindow
from test_desktop_normalization import _dataset, _wait
from test_desktop_shell import qapp


FIRST = 2**53 + 1
SECOND = FIRST + 1
THIRD = FIRST + 2


@pytest.fixture
def workspace(qapp, tmp_path):
    if qapp.platformName() in {"minimal", "offscreen"}:
        pytest.skip("Physical napari mouse input requires an OpenGL window surface.")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "selection.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        window.resize(1500, 950)
        window.show()
        state = window.project_state
        assert window._apply_imported_dataset(_dataset(tmp_path / "selection.tif"))
        working = state.apply_crop((1, 8, 2, 9), ((1, 2), (1, 8), (7, 8), (7, 2)))
        window._display_working_dataset(working)
        masks = np.zeros(working.standardized_shape[1:], dtype=np.uint64)
        masks[:2, 1:3, 1:3] = FIRST
        masks[1:, 2:4, 4:6] = SECOND
        masks[2, 4:6, 4:6] = THIRD
        state.set_segmentation_result(dict(masks=masks, mask_shape=masks.shape, object_count=3, device="cpu"))
        window.set_workflow("mask_review")
        window.navigation.set_subpage("roi_counting", emit=True)
        view = window.results.orthogonal
        view.refresh_sources()
        view.options["xy"].setChecked(True)
        view.expand_action.trigger()
        window.mask_display.show("raw")
        assert window.viewer_toolbar.activate_tool("review")
        _wait(qapp, lambda: view.isVisible() and len(view.views) == 3)
        yield window, masks
    finally:
        if window.geometry_panel.busy:
            window.geometry_panel.discard()
        window.project_dirty = False
        window.close()
        window.deleteLater()
        qapp.processEvents()


def click_section(window, name, local):
    view = window.results.orthogonal
    state = window.project_state
    _wait(QApplication.instance(), lambda: not view.timer.isActive())
    view.canvas.draw()
    axes = SECTIONS[name]
    axis = next(ax for ax, dims in view.views.items() if dims == axes)
    voxel = np.asarray(local) + (0, *state.working_offset_yx)
    world = voxel * state.voxel_spacing_zyx_um
    v, h = axes
    x, y = axis.transData.transform((world[h], world[v])) / view.canvas.device_pixel_ratio
    point = QPoint(round(x), round(view.canvas.height() - y))
    QTest.mouseClick(view.canvas, Qt.MouseButton.LeftButton, pos=point)
    np.testing.assert_array_equal([field.value() for field in view.fields], voxel)
    np.testing.assert_allclose(window.embedding.viewer.dims.point, world)


def assert_highlight(window, masks, local, label, qapp):
    view = window.results.orthogonal
    selection = window.mask_selection
    assert selection.selected_mask_id == label
    panel = window.selected_mask_panel
    assert panel.mask_id_label.text() == ("Mask ID: —" if label is None else f"Mask ID: {label}")
    overlay = selection._highlight_layer
    if label is None:
        assert overlay is None
    else:
        layer = selection.selected_layer
        assert panel.mask_layer_label.text() == layer.name and not overlay.editable
        selected_voxels = [layer.world_to_data(overlay.data_to_world(p)) for p in np.argwhere(overlay.data)]
        np.testing.assert_allclose(selected_voxels, np.argwhere(masks == label), atol=1e-8)
    # Allow the queued, selection-driven draw to run just as it does in the app.
    _wait(qapp, lambda: not view.timer.isActive())
    for axis, axes in view.views.items():
        rgba = np.asarray(axis.images[1].get_array())
        highlighted = np.all(rgba == (99, 217, 208, 204), axis=-1)
        expected = section(masks, axes, local)
        np.testing.assert_array_equal(highlighted, expected == label if label is not None else np.zeros_like(expected))


def test_bidirectional_mouse_selection_and_z_navigation(workspace, qapp):
    window, masks = workspace
    before = masks.copy()
    state = window.project_state
    viewer = window.embedding.viewer
    layer = window.mask_selection.selected_layer
    viewer.dims.set_point(0, 0)
    viewer.reset_view()
    local = (0, 2, 2)
    world = layer.data_to_world(local)
    viewer.scene.camera.center = world
    widget = window.embedding.qt_viewer.canvas.native
    QTest.qWait(120)
    center = widget.rect().center()
    np.testing.assert_array_equal(np.rint(layer.world_to_data(viewer.canvas_to_world((center.y(), center.x())))), local)

    selected = []
    window.mask_selection.selection_changed.connect(lambda layer, label: selected.append(label))
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=center)
    assert_highlight(window, masks, local, FIRST, qapp)
    view = window.results.orthogonal
    np.testing.assert_array_equal([f.value() for f in view.fields], np.array(local) + (0, *state.working_offset_yx))
    for name, local, label in (("XZ", (1, 2, 4), SECOND), ("YZ", (2, 4, 4), THIRD),
                               ("XY", (2, 3, 4), SECOND)):
        click_section(window, name, local)
        assert_highlight(window, masks, local, label, qapp)
    assert selected == [FIRST, SECOND, THIRD, SECOND]

    overlay = window.mask_selection._highlight_layer
    for name in SECTIONS:
        click_section(window, name, local)
        assert_highlight(window, masks, local, SECOND, qapp)
        assert window.mask_selection._highlight_layer is overlay
    viewer.dims.set_point(0, 0)
    assert_highlight(window, masks, (0, 3, 4), SECOND, qapp)
    assert window.mask_selection._highlight_layer is overlay
    assert view.fields[0].value() == 0
    click_section(window, "YZ", (0, 0, 4))
    assert_highlight(window, masks, (0, 0, 4), None, qapp)
    assert not window.geometry_panel.busy and not layer.editable
    np.testing.assert_array_equal(masks, before)


def test_visibility_permissions_and_ownership(workspace, qapp):
    window, masks = workspace
    state = window.project_state
    viewer = window.embedding.viewer
    layer = window.mask_selection.selected_layer
    view = window.results.orthogonal
    # The fixed XZ coordinate is acquisition Y, including the crop translation.
    view.fields[1].setValue(state.working_offset_yx[0] + 2)
    first, second = (1, 2, 2), (1, 2, 4)
    click_section(window, "XZ", first)
    assert_highlight(window, masks, first, FIRST, qapp)
    layer.visible = False
    assert_highlight(window, masks, first, None, qapp)
    layer.visible = True
    assert_highlight(window, masks, first, FIRST, qapp)
    window.mask_display.show("selected")
    click_section(window, "XZ", second)
    assert_highlight(window, masks, second, None, qapp)

    for attr, hidden, visible in (("visible", False, True), ("opacity", 0, .7)):
        setattr(layer, attr, hidden)
        click_section(window, "XZ", first)
        assert_highlight(window, masks, first, None, qapp)
        setattr(layer, attr, visible)
    window.viewer_toolbar.activate_tool("pan_zoom")
    click_section(window, "XZ", second)
    assert_highlight(window, masks, second, None, qapp)
    foreign = viewer.add_labels(masks, name="Reference", scale=layer.scale, translate=layer.translate)
    window.viewer_toolbar.activate_tool("review")
    click_section(window, "XZ", first)
    assert_highlight(window, masks, first, None, qapp)
    viewer.layers.remove(foreign)

    window.mask_display.show("raw")
    click_section(window, "XZ", first)
    assert_highlight(window, masks, first, FIRST, qapp)
    # Reuse the very same raw napari layer and integer IDs at a new revision.
    owner = state.mask_identity(FIRST)
    state.set_segmentation_result(dict(state.segmentation_result))
    assert window.segmentation.result_layer is layer and state.mask_identity(FIRST) != owner
    assert_highlight(window, masks, first, None, qapp)
    click_section(window, "XZ", second)
    assert_highlight(window, masks, second, SECOND, qapp)
    owner_session = state.active_session_id
    other = state.create_session("Comparison", scientific_role="nuclear", channel_index=0)
    window._select_session(other.session_id)
    assert_highlight(window, masks, second, None, qapp)
    window._select_session(owner_session)
    assert_highlight(window, masks, second, None, qapp)


def test_committed_representation_with_3d_main_viewer(workspace, qapp):
    window, raw = workspace
    state = window.project_state
    edited = raw.copy()
    edited[edited == FIRST] = 707
    state.set_segmentation_result(dict(state.segmentation_result, edited_masks=edited))
    window.geometry_panel.show_edited()
    assert window.mask_selection.selected_layer is window.mask_display.layers["edited"]
    window.viewer_toolbar.set_ndisplay(3)
    view = window.results.orthogonal
    view.fields[1].setValue(state.working_offset_yx[0] + 2)
    point = (1, 2, 2)
    click_section(window, "XZ", point)
    assert_highlight(window, edited, point, 707, qapp)
    window.mask_display.show("raw")
    click_section(window, "XZ", point)
    assert_highlight(window, raw, point, FIRST, qapp)


def test_filtered_visibility_and_protected_edit_mouse_clicks(workspace, qapp):
    from test_protected_brush import adjacent_objects

    window, masks = workspace
    raw, kept = adjacent_objects(window, masks.shape, False)
    state = window.project_state
    before, filtered_before = raw.copy(), kept.copy()
    window.mask_display.show("filtered")
    window.viewer_toolbar.activate_tool("review")
    view = window.results.orthogonal
    view.fields[1].setValue(state.working_offset_yx[0] + 3)
    retained, excluded = (1, 3, 4), (1, 3, 5)
    click_section(window, "XZ", excluded)
    assert_highlight(window, kept, excluded, None, qapp)
    click_section(window, "XZ", retained)
    assert_highlight(window, kept, retained, 49, qapp)
    window.mask_display.show("raw")
    view.options["excluded"].setChecked(False)
    click_section(window, "XZ", excluded)
    assert_highlight(window, raw, excluded, None, qapp)
    view.options["excluded"].setChecked(True)
    click_section(window, "XZ", excluded)
    assert_highlight(window, raw, excluded, 73, qapp)

    window.mask_display.show("filtered")
    click_section(window, "XZ", retained)
    panel = window.geometry_panel
    panel.start()
    preview = panel.edit.preview.copy()
    assert panel.edit.filtered and panel.brush_id == 49
    for tool in ("review", "paint"):
        assert window.viewer_toolbar.activate_tool(tool)
        click_section(window, "XZ", excluded)
        assert panel.brush_id == 49 and panel.selected_id == 49
        assert panel.busy and not panel.edit.steps
        np.testing.assert_array_equal(panel.edit.preview, preview)
    panel.discard()
    np.testing.assert_array_equal(state.segmentation_result["masks"], before)
    np.testing.assert_array_equal(state.filtering_result["filtered_masks"], filtered_before)
