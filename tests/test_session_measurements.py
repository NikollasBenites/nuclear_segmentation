from dataclasses import replace

import numpy as np
import pandas as pd
from qtpy.QtCore import Qt
from qtpy.QtTest import QTest

from nuclear_segmentation.filtering_workspace import calculate_filtering_prerequisites
from nuclear_segmentation.project_state import ChannelDescriptor
from nuclear_segmentation.scientific_input import prepare_scientific_input
from test_desktop_normalization import _wait
from test_mask_review_gui import qapp
from test_matching_pair import window_pair
from test_native_project import _segment, open_saved, project, save


def publish_masks(window, *, edited=False):
    state = window.project_state
    config = window.context_panel.segmentation_page.scientific_config()
    prepared = prepare_scientific_input(state, config)
    masks = np.zeros(state.working_dataset.standardized_shape[1:], dtype=np.uint32)
    masks[2, 1:4, 1:5] = 720
    masks[0, 5:7, 5:7] = 770
    record = dict(masks=masks, mask_shape=masks.shape, object_count=2, maximum_label_id=770,
                  device="cpu", scientific_config=config, input_provenance=prepared.provenance)
    if edited:
        committed = masks.copy()
        committed[committed == 770] = 0
        committed[1, 5:7, 5:7] = 770
        record["edited_masks"] = committed
    state.set_segmentation_result(record)
    result = calculate_filtering_prerequisites(state, config)
    window.filtering._calculated(dict(result, filtered_masks=np.where(masks == 720, masks, 0),
                                       retained_ids=(720,), retained_count=1))
    return state.filtering_result


def headers(model):
    return [model.headerData(i, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            for i in range(model.columnCount())]


def show_table(window, stage):
    window.show()
    window.set_workflow(stage)
    window.toggle_results_action.setChecked(True)
    page = window.results.pages["measurements"]
    window.results.setCurrentWidget(page)
    return page.view


def click_label(table, label):
    model = table.model()
    index = next(model.index(row, 0) for row in range(model.rowCount())
                 if model.index(row, 0).data() == str(label))
    table.scrollTo(index)
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=table.visualRect(index).center())


def test_columns_follow_applied_channels_and_executed_values(window_pair, qapp):
    window, data = window_pair
    pixels = np.concatenate((data.data_czyx, data.data_czyx[:1] + 300), axis=0)
    channels = tuple(ChannelDescriptor(i, name, name, "measurement" if i else "segmentation")
                     for i, name in enumerate(("Dapi", "gfp", "sox")))
    assert window._apply_imported_dataset(replace(data, channels=channels, data_czyx=pixels,
                                                  standardized_shape=pixels.shape, reported_shape=pixels.shape))
    state = window.project_state
    record = publish_masks(window)
    table = show_table(window, "mask_review")
    model = table.model()
    review = window.context_panel.mask_review_page

    def apply():
        _wait(qapp, lambda: not review._filter_timer.isActive())

    review.intensity_master.setChecked(False)
    apply()
    base = ["Object ID", "Volume (µm³)", "Sphericity", "Filter status", "Dapi Mean intensity", "Dapi Median intensity"]
    assert headers(model) == base
    frame = record["properties"]
    assert all(col in frame for col in ("max_z", "mean_intensity_gfp", "median_intensity_sox"))
    for row in range(model.rowCount()):
        label = int(model.index(row, 0).data())
        for col, key in ((4, "mean_intensity_Dapi"), (5, "median_intensity_Dapi")):
            assert model.index(row, col).data() == f"{frame.loc[label, key]:.2f}"
    table.sortByColumn(4, Qt.SortOrder.AscendingOrder)
    assert [model.label_at(model.index(i, 0)) for i in range(model.rowCount())] == [770, 720]
    assert "background" in model.headerData(4, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole)
    checkboxes = [review.intensity_controls[i][1] for i in range(3)]
    for checkbox in checkboxes:
        checkbox.setChecked(True)
    review.intensity_master.setChecked(True)
    apply()
    extra = ["gfp Mean intensity", "gfp Median intensity", "sox Mean intensity", "sox Median intensity"]
    assert headers(model) == base + extra
    checkboxes[0].setChecked(False)
    apply()
    assert headers(model) == base + extra
    checkboxes[1].setChecked(False)
    apply()
    assert headers(model) == base + extra[2:]
    review.intensity_master.setChecked(False)
    apply()
    assert headers(model) == base
    cyto = state.create_session("Sox objects", scientific_role="cytoplasmic", channel_index=2)
    state.select_session(cyto.session_id)
    publish_masks(window)
    review.intensity_master.setChecked(False)
    apply()
    assert headers(model) == base[:4] + extra[2:]


def test_sorted_click_focuses_owned_layers_and_survives_refresh(window_pair, qapp):
    window, _ = window_pair
    state = window.project_state
    record = publish_masks(window, edited=True)
    source = record["properties"].copy()
    table = show_table(window, "segmentation")
    model = table.model()
    selection = window.mask_selection
    viewer = window.embedding.viewer
    panel = window.selected_mask_panel
    qapp.processEvents()
    table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [model.index(i, 0).data() for i in range(2)] == ["770", "720"]
    assert [model.index(i, 3).data() for i in range(2)] == ["Excluded", "Retained"]
    for label, z, role in ((720, 2, "filtered"), (770, 1, "edited")):
        viewer.dims.set_current_step(0, 0)
        click_label(table, label)
        assert selection.selected_mask_id == label
        assert selection.selected_layer is window.mask_display.layers[role]
        assert panel.mask_id_label.text() == f"Mask ID: {label}"
        assert state.active_session.display_name in panel.source.text()
        assert viewer.dims.current_step[0] == z
        layer = selection.selected_layer
        point = (viewer.dims.point[0], *viewer.scene.camera.center[-2:])
        assert layer.data[tuple(round(x) for x in layer.world_to_data(point))] == label
        assert selection._highlight_layer is not None
    table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    assert model.label_at(table.selectionModel().selectedRows()[0]) == 770
    assert selection.selected_mask_id == 770
    assert state.filtering_result is record
    pd.testing.assert_frame_equal(record["properties"], source)
    old_index = table.currentIndex()
    state.set_filtering_result(dict(record, settings=dict(record["settings"], intensity_filtering_enabled=True,
                                  intensity_filters={"MAP2": {"column": "mean_intensity_MAP2"}})))
    assert model.label_at(table.selectionModel().selectedRows()[0]) == 770
    assert selection.selected_mask_id == 770
    cyto = state.create_session("Other", scientific_role="cytoplasmic", channel_index=1)
    state.select_session(cyto.session_id)
    publish_masks(window)
    assert not table.selectionModel().selectedRows()
    window.results.inspect_measurement(old_index)
    assert not selection.selected_mask_id
    assert "outdated" in window.statusBar().currentMessage()
    click_label(table, 770)
    assert panel.source.text() == "Session · Other" and selection.selected_layer is window.segmentation.result_layer
    stale = table.currentIndex()
    state.invalidate_filtering()
    assert model.rowCount() == 0 and "No current measurements" in window.results.pages["measurements"].empty.text()
    window.results.inspect_measurement(stale)
    assert "outdated" in window.statusBar().currentMessage()
    state.set_filtering_result(dict(state.filtering_result, geometry_revision=cyto.geometry_revision - 1))
    assert model.rowCount() == 0 and "current geometry" in window.results.pages["measurements"].empty.text()


def test_filter_refresh_keeps_selected_object_when_membership_changes(window_pair, qapp):
    window, _ = window_pair
    state = window.project_state
    publish_masks(window)
    table = show_table(window, "mask_review")
    qapp.processEvents()
    click_label(table, 720)
    assert window.mask_selection.selected_layer is window.filtering.filtered_layer
    window.embedding.viewer.dims.set_current_step(0, 0)
    controls = window.context_panel.mask_review_page
    controls.intensity_master.setChecked(False)
    controls.minimum_volume.editor.setValue(50)
    _wait(qapp, lambda: not controls._filter_timer.isActive())
    assert 720 not in state.filtering_result["retained_ids"]
    assert table.model().selected_label() == window.mask_selection.selected_mask_id == 720
    assert window.mask_selection.selected_layer is window.segmentation.result_layer
    assert window.embedding.viewer.dims.current_step[0] == 0


def test_proofreading_click_respects_live_edit_scope(window_pair, qapp):
    window, _ = window_pair
    publish_masks(window)
    table = show_table(window, "proofreading")
    panel = window.geometry_panel
    panel.start()
    try:
        qapp.processEvents()
        original = panel.edit.preview.copy()
        click_label(table, 720)
        assert panel.selected_object.text() == "720" and panel.selected_id == 720
        assert window.mask_selection.selected_layer is panel.layer
        click_label(table, 770)
        assert panel.edit.filtered and panel.selected_id == table.model().selected_label() == 720
        assert "current editing scope" in window.statusBar().currentMessage()
        np.testing.assert_array_equal(panel.edit.preview, original)
        panel.scope.setCurrentIndex(1)
        click_label(table, 770)
        assert panel.selected_id == panel.brush_id == window.mask_selection.selected_mask_id == 770
        assert not panel.edit.steps
    finally:
        panel.discard()


def test_old_checkpoint_missing_median_and_empty_result(project, tmp_path):
    window, app, _, _, warnings = project
    state = window.project_state
    _segment(window)
    assert window.filtering.calculate()
    _wait(app, lambda: not window.filtering.busy)
    result = state.filtering_result
    name = result["intensity_definitions"][0]["name"]
    frame = result["properties"].drop(columns=[f"median_intensity_{name}"])
    state.set_filtering_result(dict(result, properties=frame))
    folder = tmp_path / "Older measurements"
    save(window, app, folder)
    window.close_project()
    open_saved(window, app, folder)
    assert not warnings and state.filtering_is_current
    table = show_table(window, "quantification")
    model = table.model()
    assert model.index(0, 4).data() == f"{frame.iloc[0][f'mean_intensity_{name}']:.2f}"
    assert model.index(0, 5).data() == "—"
    window.results.dashboard.show_intensity_measurements()
    state.set_filtering_result(dict(state.filtering_result, properties=frame.iloc[:0], retained_ids=(),
                                    retained_count=0, filtered_masks=np.zeros_like(result["filtered_masks"])))
    assert model.rowCount() == 0 and "zero objects" in window.results.pages["measurements"].empty.text()


def test_table_inspection_preserves_scientific_results_and_export(window_pair, tmp_path):
    from nuclear_segmentation.export_plan import capture
    from nuclear_segmentation.export_sources import Inventory
    from test_integrated_matching import run_job
    from test_matching_pair import measured_pair, select_pair
    from test_project_export import select

    window, _ = window_pair
    state = window.project_state
    nuclear, cyto = measured_pair(window)
    pair = select_pair(state, nuclear, cyto)
    window.filtering.accept_roi()
    matching = run_job(pair)
    assert state.quantification_is_current
    counts = state.quantification_result
    original = state.filtering_result["properties"].copy()
    table = show_table(window, "quantification")
    table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    click_label(table, 7)
    assert state.quantification_result is counts and pair.current_result is matching
    key = ("session", nuclear.session_id, "measurements")
    folder = capture(select(Inventory(state), [key]), tmp_path / "export").write()
    exported = pd.read_csv(next(folder.rglob("nuclear_measurements.csv")), index_col="object_id", keep_default_na=False,
                           na_values={c: [""] for c in original.select_dtypes("number")})
    pd.testing.assert_frame_equal(exported, original, check_names=False, check_dtype=False)
    window.set_workflow("matching")
    window.results.dashboard.show_intensity_measurements()
    assert headers(table.model()) == ["Object ID", *original.columns]
    assert pair.current_result is matching


def test_sorted_click_on_rendered_canvas(qapp, tmp_path):
    import pytest
    from qtpy.QtCore import QSettings
    from nuclear_segmentation.desktop_window import DesktopWindow
    from test_desktop_normalization import _dataset

    if qapp.platformName() in {"offscreen", "minimal"}:
        pytest.skip("The embedded napari canvas requires a window system.")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "canvas.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        assert window._apply_imported_dataset(_dataset(tmp_path / "canvas.tif"))
        publish_masks(window)
        table = show_table(window, "mask_review")
        viewer = window.embedding.viewer
        table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        for dimensions, label in ((2, 720), (3, 770)):
            assert window.viewer_toolbar.set_ndisplay(dimensions)
            viewer.dims.set_current_step(0, 0 if dimensions == 2 else 2)
            viewer.reset_view()
            QTest.qWait(100)
            click_label(table, label)
            QTest.qWait(100)
            overlay = window.mask_selection._highlight_layer
            assert overlay is not None and overlay.visible
            assert window.mask_selection.selected_mask_id == label
            # A padded highlight can extend the viewer grid below section zero.
            z = window.mask_selection.selected_layer.world_to_data(viewer.dims.point)[0]
            assert round(z) == (2 if label == 720 else 0)
            canvas = window.embedding.qt_viewer.canvas
            highlighted = canvas.screenshot()
            overlay.visible = False
            QTest.qWait(100)
            hidden = canvas.screenshot()
            assert not highlighted.isNull() and highlighted != hidden, f"Missing {dimensions}D highlight for {label}"
    finally:
        window.close()
