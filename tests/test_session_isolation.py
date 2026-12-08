"""Cross-session scientific isolation through the desktop and native checkpoints."""
from copy import deepcopy
from threading import Event

import numpy as np
import pandas as pd
import pytest
import tifffile
from qtpy.QtCore import QSettings, QTimer, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QInputDialog, QMessageBox

from nuclear_segmentation import filtering_workspace, native_project
from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.geometry_edit import GeometryEdit
from nuclear_segmentation.image_import import load_tiff_dataset
from nuclear_segmentation.manual_review import ManualReview
from test_cellpose_execution import _fake_result
from test_matching_pair import select_pair
from test_native_project import _read_snapshot, _wait, open_saved, save
from test_protected_brush import _click_mask
from test_session_validity import measure, revisions, run_and_measure


_question = QMessageBox.question


@pytest.fixture
def isolated_desktop(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    image = np.arange(3 * 4 * 12 * 14, dtype=np.uint16).reshape(3, 4, 12, 14) + 1
    image[0, :, 0, 0] = 0
    source = tmp_path / "fluorescence.ome.tif"
    tifffile.imwrite(source, image, ome=True, metadata={
        "axes": "CZYX", "Channel": {"Name": ["DAPI", "MAP2", "Marker"]},
        "PhysicalSizeZ": 2.0, "PhysicalSizeY": .5, "PhysicalSizeX": .5,
    })
    window = DesktopWindow(
        settings=QSettings(str(tmp_path / "isolation.ini"), QSettings.Format.IniFormat),
        restore_workspace=False,
    )
    window.resize(1460, 940)
    window.show()
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, text: warnings.append(text))
    assert window._apply_imported_dataset(load_tiff_dataset(source))
    window.segmentation.runner = lambda scientific, progress: _fake_result(scientific)
    try:
        yield window, app, window.project_state
        assert not warnings
    finally:
        window.project_dirty = False
        if window.geometry_panel.busy:
            window.geometry_panel.discard()
        window.close()
        window.deleteLater()
        app.processEvents()


def _assert_equal(actual, expected):
    if isinstance(expected, np.ndarray):
        np.testing.assert_array_equal(actual, expected, strict=True)
    elif isinstance(expected, pd.DataFrame):
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
    elif isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            _assert_equal(actual[key], expected[key])
    elif isinstance(expected, (tuple, list)):
        assert type(actual) is type(expected) and len(actual) == len(expected)
        for value, baseline in zip(actual, expected, strict=True):
            _assert_equal(value, baseline)
    else:
        assert actual == expected


def _activate(window, session):
    combo = window.session_selector
    index = combo.findData(session.session_id)
    assert index >= 0
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def _scientific_record(session):
    fields = (
        "configured_channel_index", "normalization_configuration", "normalization_is_current",
        "scientific_roi", "scientific_roi_provenance", "scientific_roi_reviewed",
        "segmentation_result", "segmentation_is_current", "filtering_result", "filtering_is_current",
        "quantification_result", "quantification_is_current", "pending_geometry_revision",
        "segmentation_invalidation_reason", "measurement_invalidation_reason",
        "input_revision", "geometry_revision", "measurement_revision",
    )
    return {key: getattr(session, key) for key in fields}


def _z_preview(window, app, channel, *, segmentation, measurement, percentile=99):
    panel = window.context_panel.preprocessing_page.z_correction_panel
    panel.inspect_combo.setCurrentIndex(panel.inspect_combo.findData(channel))
    panel.channel_list.clearSelection()
    for row in range(panel.channel_list.count()):
        item = panel.channel_list.item(row)
        item.setSelected(item.data(Qt.ItemDataRole.UserRole) == channel)
    panel.fields["percentile"].setValue(percentile)
    panel.segmentation.setChecked(segmentation)
    panel.measurement.setChecked(measurement)
    panel.calculate_button.click()
    _wait(app, lambda: not window.z_correction.busy)
    assert window.project_state.z_preview_report(channel)["options"] == panel.options_for(channel)
    return panel


def _complete(window, app, state):
    run_and_measure(window, app)
    review = window.context_panel.mask_review_page
    review.minimum_volume.setValue(0)
    review.minimum_sphericity.setValue(0)
    review.z_guard_mode.setCurrentText("none")
    window.filtering.apply_filters()
    review.cancel_scheduled_filters()
    assert state.filtering_result["retained_ids"] == (1,)
    edit = GeometryEdit(state)
    edit.preview[0, 1, 2] = 0
    edit.commit()
    measure(window, app)
    record = state.segmentation_result
    manual = ManualReview(record["masks"], [1])
    manual.set(1, "keep", "Inspected against fluorescence")
    record["manual_review"] = manual.to_record()
    if state.active_session.scientific_role == "nuclear":
        window.filtering.accept_roi()
        assert state.scientific_roi_reviewed and state.quantification_is_current


@pytest.mark.parametrize("reverse", [False, True])
def test_complete_workflow_keeps_inactive_session_exact(isolated_desktop, tmp_path, reverse, monkeypatch):
    window, app, state = isolated_desktop
    nuclear = state.nuclear_session
    if reverse:
        first = state.create_session("MAP2 cells", scientific_role="cytoplasmic", channel_index=1)
        _activate(window, first)
    else:
        first = nuclear

    correction = _z_preview(window, app, first.source_channel_index, segmentation=True, measurement=False)
    correction.apply_button.click()
    _complete(window, app, state)
    window.context_panel.segmentation_page.model_name.setText("pending-first")
    checkpoint = tmp_path / "before other session"
    save(window, app, checkpoint)
    baseline = deepcopy(_scientific_record(first))

    def unchanged():
        app.processEvents()
        _assert_equal(_scientific_record(first), baseline)

    other = nuclear if reverse else state.create_session("MAP2 cells", scientific_role="cytoplasmic", channel_index=1)
    unrelated = state.create_session("Marker cells", scientific_role="cytoplasmic", channel_index=2)
    unchanged()
    _activate(window, other)
    assert state.active_session is other
    unchanged()
    project = window.context_panel.project_page
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: ("Marker", True))
    project.session_source_button.click()
    assert other.source_channel_index == 2
    unchanged()
    source = 0 if reverse else 1
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: ("DAPI" if reverse else "MAP2", True))
    project.session_source_button.click()
    assert other.source_channel_index == source
    unchanged()
    project.channel_panel.table.cellWidget(source, 2).setCurrentText("segmentation")
    assert state.segmentation_channel_index == source
    unchanged()

    segment = window.context_panel.segmentation_page
    segment.model_name.setText("other-model")
    unchanged()
    segment.cellprob.setValue(.42)
    unchanged()
    prep = window.context_panel.preprocessing_page
    prep.normalization_mode_combo.setCurrentIndex(prep.normalization_mode_combo.findData("percentile"))
    prep.normalization_calculate_button.click()
    _wait(app, lambda: not window.normalization.busy)
    unchanged()
    prep.normalization_apply_button.click()
    unchanged()
    correction = _z_preview(window, app, source, segmentation=True, measurement=False)
    unchanged()
    correction.apply_button.click()
    unchanged()

    # Applying the correction to MAP2/DAPI measurements crosses session
    # boundaries because the completed population measured all three channels.
    correction = _z_preview(window, app, source, segmentation=True, measurement=True)
    unchanged()
    correction.apply_button.click()
    assert first.segmentation_is_current and not first.filtering_is_current
    assert first.input_revision == baseline["input_revision"]
    assert first.geometry_revision == baseline["geometry_revision"]
    assert first.measurement_revision == baseline["measurement_revision"] + 1
    assert "measurement correction changed" in first.measurement_invalidation_reason
    assert first.segmentation_result["scientific_config"] == baseline["segmentation_result"]["scientific_config"]
    _activate(window, first)
    measure(window, app)
    baseline = deepcopy(_scientific_record(first))
    _activate(window, other)

    # Reapply normalization for the now corrected model input.
    prep.normalization_input_combo.setCurrentIndex(prep.normalization_input_combo.findData("z_corrected"))
    prep.normalization_calculate_button.click()
    _wait(app, lambda: not window.normalization.busy)
    prep.normalization_apply_button.click()
    unchanged()
    assert window.segmentation.run()
    _wait(app, lambda: not window.segmentation.busy)
    assert other.segmentation_result["model_name"] == "other-model"
    unchanged()
    measure(window, app)
    unchanged()
    window.set_workflow("mask_review")
    review = window.context_panel.mask_review_page
    review.minimum_volume.setValue(0)
    review.minimum_sphericity.setValue(0)
    review.z_guard_mode.setCurrentText("none")
    _wait(app, lambda: not review._filter_timer.isActive())
    assert other.filtering_result["retained_ids"] == (1,)
    unchanged()

    # Exercise the real viewer's protected brush and the Qt geometry commit.
    window.set_workflow("proofreading")
    geometry = window.geometry_panel
    geometry.auto_recalculate.setChecked(False)
    geometry.start()
    layer = geometry.layer
    _click_mask(layer, (0, 1, 2))
    assert geometry.buttons["erase"].isEnabled()
    geometry.buttons["erase"].click()
    layer.brush_size = 1
    viewer = window.embedding.viewer
    viewer.dims.set_current_step(0, 0)
    viewer.reset_view()
    viewer.scene.camera.center = layer.data_to_world((0, 1, 2))
    canvas = window.embedding.qt_viewer.canvas.native
    canvas.setFocus()
    QTest.qWait(120)
    center = canvas.rect().center()
    position = viewer.canvas_to_world((center.y(), center.x()))
    np.testing.assert_array_equal(np.rint(layer.world_to_data(position)), (0, 1, 2))
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=center)
    assert geometry.edit.steps
    unchanged()
    geometry.buttons["commit"].click()
    assert other.segmentation_result["edit_history"]
    unchanged()
    measure(window, app)
    pair = select_pair(state, nuclear, other if not reverse else first)
    window.matching_display.execution.start()
    _wait(app, lambda: not window.matching_display.execution.busy)
    match = pair.current_result
    assert match is not None
    _activate(window, unrelated)
    run_and_measure(window, app)
    assert pair.current_result is match
    unchanged()

    _activate(window, first)
    window.set_theme("Light")
    window.interface.selector.setCurrentText("Advanced")
    window.interface.context_selector.setCurrentIndex(1)
    window.toggle_context_action.toggle()
    view = window.results.orthogonal
    view.source.setCurrentIndex(view.source.findData(("working", 2)))
    view.fields[0].setValue(1)
    window._update_channel_configuration(2, "visible", False)
    window._update_channel_configuration(2, "colormap", "yellow")
    unchanged()
    completed = tmp_path / "three completed sessions"
    save(window, app, completed)
    open_saved(window, app, completed)
    first = state.sessions[first.session_id]
    unchanged()
    assert first.segmentation_result["model_name"] == "test-model"
    assert first.segmentation_settings["MODEL_NAME"] == "pending-first"
    assert state.sessions[other.session_id].segmentation_result["model_name"] == "other-model"
    assert state.matching_pair.current_result is not None


@pytest.mark.parametrize("late_error", [False, True])
def test_stop_segmentation_discards_late_outcome_and_unlocks_desktop(isolated_desktop, late_error):
    window, app, state = isolated_desktop
    window.set_workflow("segmentation")
    panel = window.context_panel.segmentation_page
    _wait(app, panel.execute_button.isEnabled)
    panel.execute_button.click()
    _wait(app, lambda: not window.segmentation.busy)
    previous = state.segmentation_result
    layer = window.segmentation.result_layer
    revision = state.session_revision()
    cyto = state.create_session("Another session", scientific_role="cytoplasmic", channel_index=1)
    entered, release = Event(), Event()

    def blocked(scientific, progress):
        entered.set()
        if not release.wait(5):
            raise TimeoutError("Test runner never released")
        if late_error:
            raise RuntimeError("Late model error")
        return _fake_result(scientific)

    window.segmentation.runner = blocked
    panel.run_new_button.click()
    panel.execute_button.click()
    try:
        _wait(app, entered.is_set)
        assert panel.stop_button.isVisible() and panel.stop_button.isEnabled()
        panel.stop_button.click()
        assert not window.segmentation.stop()
        assert "Stopping Segmentation" in panel.stop_button.text()
        assert "Stopping segmentation" in panel.readiness.text()
        assert not panel.execute_button.isEnabled()
        responsive = []
        QTimer.singleShot(0, lambda: responsive.append(True))
        _wait(app, lambda: responsive)
        assert not window.close_project(confirm=False)
        assert not window.prepare_image_import(state.original_dataset.source_path)
        window._select_session(cyto.session_id)
        assert state.active_session_id == revision.session_id
        assert state.segmentation_result is previous
    finally:
        release.set()
        _wait(app, lambda: not window.segmentation.busy)

    assert state.segmentation_result is previous and state.session_revision() == revision
    assert window.segmentation.result_layer is layer
    assert panel.execution_summary.text() == "Segmentation canceled."
    assert panel.stop_button.isHidden() and panel.execute_button.isEnabled()
    assert panel.return_to_results_button.isVisible()
    window.segmentation.runner = lambda scientific, progress: _fake_result(scientific)
    panel.execute_button.click()
    _wait(app, lambda: not window.segmentation.busy)
    assert state.segmentation_result is not previous and state.segmentation_is_current
    assert panel.results_section.isVisible() and cyto.segmentation_result is None


def test_replacement_preview_discard_and_idempotent_apply(isolated_desktop, tmp_path):
    window, app, state = isolated_desktop
    panel = _z_preview(window, app, 1, segmentation=False, measurement=True)
    panel.apply_button.click()
    _complete(window, app, state)
    session = state.nuclear_session
    before = deepcopy(_scientific_record(session))
    applied = state.z_correction_reports[1]
    pixels = state.corrected_measurement_volumes()["MAP2"].copy()

    applied_layer = window.z_correction.preview_layers[1]
    panel.fields["percentile"].setValue(85)
    panel.segmentation.setChecked(True)
    panel.measurement.setChecked(False)
    assert panel._states[1] == "Outdated settings" and not state.z_correction_pending
    panel.discard_preview_button.click()
    assert panel.options_for(1) == applied["options"]
    assert panel.fields["percentile"].value() == 99
    assert not panel.segmentation.isChecked() and panel.measurement.isChecked()
    assert panel._states[1] == "Applied" and applied_layer.metadata["z_correction_applied"]
    assert window.z_correction.preview_layers[1] is applied_layer
    _assert_equal(_scientific_record(session), before)

    panel = _z_preview(window, app, 1, segmentation=False, measurement=True, percentile=92)
    assert state.z_correction_reports[1] is applied
    np.testing.assert_array_equal(state.corrected_measurement_volumes()["MAP2"], pixels)
    _assert_equal(_scientific_record(session), before)
    folder = tmp_path / "pending replacement"
    save(window, app, folder)
    open_saved(window, app, folder)
    session = state.nuclear_session
    assert state.z_correction_applied == {1}
    assert state.z_correction_reports[1]["options"]["percentile"] == 99
    assert state.z_correction_pending[1]["options"]["percentile"] == 92
    panel.discard_preview_button.click()
    assert not state.z_correction_pending
    assert panel._states[1] == "Applied" and panel.options_for(1) == applied["options"]
    assert "Applied configuration: yes" in panel.results.text.toPlainText()
    restored_layer = window.z_correction.preview_layers[1]
    assert restored_layer.metadata["z_correction_applied"]
    np.testing.assert_array_equal(restored_layer.data, pixels)
    np.testing.assert_array_equal(state.corrected_measurement_volumes()["MAP2"], pixels)
    panel = _z_preview(window, app, 1, segmentation=False, measurement=True)
    panel.apply_button.click()
    _assert_equal(_scientific_record(session), before)
    _z_preview(window, app, 1, segmentation=False, measurement=True, percentile=92).apply_button.click()
    assert session.segmentation_is_current and not session.filtering_is_current
    assert "MAP2 measurement correction changed" in session.measurement_invalidation_reason


@pytest.mark.parametrize("change", ["crop", "calibration"])
def test_shared_change_confirmation_preserves_history(isolated_desktop, tmp_path, monkeypatch, change):
    window, app, state = isolated_desktop
    workspace = window.crop_workspace
    bounds = (0, 10, 0, 12)
    def stage_crop(box):
        y0, y1, x0, x1 = box
        workspace._preview_bbox_original = box
        workspace._preview_vertices_original = np.array([(y0, x0), (y0, x1), (y1, x1), (y1, x0)])
        workspace._preview_roi_mask = np.ones((y1 - y0, x1 - x0), dtype=bool)
        workspace._preview_selection_type = "rectangle"

    stage_crop(bounds)
    assert workspace.confirm_crop()
    _complete(window, app, state)
    nuclear = state.nuclear_session
    cyto = state.create_session("MAP2 cells", scientific_role="cytoplasmic", channel_index=1)
    _activate(window, cyto)
    assert state.active_session is cyto
    _complete(window, app, state)
    before = {session.session_id: deepcopy(_scientific_record(session)) for session in state.sessions.values()}
    dialogs = []
    accepted = False

    def answer(parent, title, text, buttons, default):
        def click_dialog():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, QMessageBox)
            dialogs.append(dialog.text())
            assert dialog.defaultButton() is dialog.button(QMessageBox.StandardButton.Cancel)
            dialog.button(QMessageBox.StandardButton.Apply if accepted else default).click()

        QTimer.singleShot(0, click_dialog)
        return _question(parent, title, text, buttons, default)

    monkeypatch.setattr(QMessageBox, "question", answer)
    preprocessing = window.context_panel.preprocessing_page
    project = window.context_panel.project_page
    for field, spacing in zip(project.spacing_fields, state.voxel_spacing_zyx_um, strict=True):
        field.setText(str(spacing))
    stage_crop(bounds)
    preprocessing.confirm_button.click()
    project.apply_calibration_button.click()
    assert not dialogs
    if change == "crop":
        stage_crop((1, 10, 1, 12))
        apply = preprocessing.confirm_button.click
    else:
        project.spacing_fields[0].setText("3")
        apply = project.apply_calibration_button.click
    working, spacing = state.working_dataset, state.voxel_spacing_zyx_um
    apply()
    assert state.working_dataset is working and state.voxel_spacing_zyx_um == spacing
    for session in state.sessions.values():
        _assert_equal(_scientific_record(session), before[session.session_id])
    message, = dialogs
    assert "entire project" in message
    assert "Nuclear: segmentation, measurements and filtering, density" in message
    assert "MAP2 cells: segmentation, measurements and filtering" in message

    accepted = True
    apply()
    assert len(dialogs) == 2
    for session in state.sessions.values():
        historic = before[session.session_id]
        assert not session.segmentation_is_current and not session.filtering_is_current
        assert not session.quantification_is_current and change in session.segmentation_invalidation_reason
        assert revisions(session) == (
            historic["input_revision"] + 1, historic["geometry_revision"], historic["measurement_revision"] + 1)
        for key in ("segmentation_result", "filtering_result", "quantification_result",
                    "scientific_roi", "scientific_roi_reviewed", "scientific_roi_provenance"):
            _assert_equal(getattr(session, key), historic[key])
    assert nuclear.scientific_roi_reviewed
    folder = tmp_path / "historical results"
    save(window, app, folder)
    open_saved(window, app, folder)
    assert not state.nuclear_session.segmentation_is_current
    for session in state.sessions.values():
        historic = before[session.session_id]
        _assert_equal(session.segmentation_result["edited_masks"], historic["segmentation_result"]["edited_masks"])
        _assert_equal(session.segmentation_result["edit_history"], historic["segmentation_result"]["edit_history"])
        _assert_equal(session.segmentation_result["manual_review"], historic["segmentation_result"]["manual_review"])
    np.testing.assert_array_equal(state.nuclear_session.scientific_roi, nuclear.scientific_roi)
    assert state.nuclear_session.scientific_roi_reviewed and state.nuclear_session.quantification_result is not None


@pytest.mark.parametrize("ambiguous", [False, True])
def test_implicit_checkpoint_uses_executed_channel(isolated_desktop, tmp_path, ambiguous):
    window, app, state = isolated_desktop
    _complete(window, app, state)
    before = deepcopy(_scientific_record(state.nuclear_session))
    folder = tmp_path / "explicit"
    save(window, app, folder)
    snapshot = _read_snapshot(folder)
    snapshot["state"]["segmentation_channel_index"] = 1
    record = snapshot["sessions"]["nuclear"]
    record["configured_channel_index"] = None
    if ambiguous:
        record["segmentation_result"]["input_provenance"]["segmentation_channel"] = "Contradictory name"
    old = tmp_path / "implicit"
    native_project.save_project(old, snapshot)
    open_saved(window, app, old)
    session = state.nuclear_session
    assert state.segmentation_channel_index == 1
    if ambiguous:
        assert session.source_channel_index is None and not session.segmentation_is_current
        assert state.active_channel_index is None
        assert "unresolved" in window.context_panel.project_page.session_details.text()
    else:
        _assert_equal(_scientific_record(session), before)
    np.testing.assert_array_equal(session.segmentation_result["edited_masks"], before["segmentation_result"]["edited_masks"])


def test_queued_filter_and_measurement_completion_keep_their_owner(isolated_desktop, monkeypatch):
    window, app, state = isolated_desktop
    _complete(window, app, state)
    nuclear = state.nuclear_session
    cyto = state.create_session("MAP2 cells", scientific_role="cytoplasmic", channel_index=1)
    state.select_session(cyto.session_id)
    _complete(window, app, state)
    before = deepcopy(_scientific_record(cyto))
    state.select_session(nuclear.session_id)
    review = window.context_panel.mask_review_page
    guard = review.z_guard_mode
    guard.setCurrentIndex((guard.currentIndex() + 1) % guard.count())
    assert review._filter_timer.isActive()
    delivered = []

    def queued_filter():
        review._apply_scheduled_filters()
        delivered.append(True)

    QTimer.singleShot(0, queued_filter)
    state.select_session(cyto.session_id)
    _wait(app, lambda: delivered)
    _assert_equal(_scientific_record(cyto), before)

    started, release = Event(), Event()
    original = filtering_workspace._measure

    def held(*args):
        started.set()
        assert release.wait(5)
        return original(*args)

    monkeypatch.setattr(filtering_workspace, "_measure", held)
    state.select_session(nuclear.session_id)
    assert window.filtering.calculate()
    try:
        assert started.wait(5)
        _activate(window, cyto)
        assert state.active_session is nuclear
        # Simulate a lower-level queued ownership change while the worker runs.
        state.select_session(cyto.session_id)
    finally:
        release.set()
    _wait(app, lambda: not window.filtering.busy)
    _assert_equal(_scientific_record(cyto), before)
