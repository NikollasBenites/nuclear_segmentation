import csv
import json
from types import SimpleNamespace

import numpy as np
import pytest
from qtpy.QtCore import QSettings
from qtpy.QtTest import QTest

from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.geometry_edit import GeometryEdit
from test_mask_review_gui import qapp
from test_matching_pair import choose_in_panel, publish
from test_native_project import project, save, open_saved, _wait
from test_desktop_normalization import _dataset
from test_cellpose_execution import _fake_result
from test_session_validity import run_and_measure


def select(window, reference, target):
    window.set_workflow("matching")
    window.association_modality.setCurrentIndex(1)
    panel = window.nuclear_panel
    for side, owner in (("reference",reference),("target",target)):
        box = panel.selectors[side]
        box.setCurrentIndex(box.findData(owner.session_id))
    return panel


def run(window,app):
    panel = window.nuclear_panel
    assert panel.run.isEnabled(), panel.readiness.text()
    panel.run.click()
    _wait(app,lambda: not panel.execution.busy)
    assert window.project_state.nuclear_pairs.current(window.project_state.nuclear_pairs.active), panel.status.text()


def test_real_canvas_review_filters_and_edit_handoff(qapp,tmp_path):
    if qapp.platformName() in {"offscreen","minimal"}:
        pytest.skip("Embedded rendering needs a window surface")
    window = DesktopWindow(settings=QSettings(str(tmp_path/"canvas.ini"),QSettings.Format.IniFormat),
                           restore_workspace=False)
    try:
        window.resize(1100,700)
        window.show()
        window._apply_imported_dataset(_dataset(tmp_path/"canvas.tif"))
        state = window.project_state
        ref, target = (state.create_session(f"Population {i}",channel_index=i) for i in (0,1))
        for owner in (ref,target):
            publish(state,owner,retained=(7,500),window=window)
        panel = select(window,ref,target)
        assert panel.selectors["target"].findData(ref.session_id) < 0
        run(window,qapp)
        ex = panel.explorer
        assert ex.objects.currentData() == ex.candidates.currentData() == 7
        layers = dict(ex.layers)
        for side, owner in (("reference",ref),("target",target)):
            layer = layers[side]
            assert not layer.editable and not state.owns_mask_layer(layer)
            assert np.shares_memory(layer.data,owner.filtering_result["filtered_masks"])
        window.embedding.viewer.reset_view()
        QTest.qWait(60)
        assert not window.embedding.qt_viewer.canvas.screenshot().isNull()
        ex.classes.setCurrentText("Unmatched")
        assert ex.objects.count() == 0 and all(ids == set() for ids in ex.shown.values())
        ex.classes.setCurrentText("All")
        ex.isolate.click()
        ex.minimum.setValue(1)
        ex.direction.setCurrentIndex(1)
        ex._focus()
        ex.isolate.click()
        event = SimpleNamespace(button=1,modifiers=[],position=layers["target"].data_to_world((1,3,1)),
                                dims_displayed=(1,2),view_direction=None)
        ex._pick(window.embedding.viewer,event)
        assert ex.objects.currentData() == 500
        event.position = layers["target"].data_to_world((1,1,1))
        ex._pick(window.embedding.viewer,event)
        assert ex.objects.currentData() == 7
        ex.opacity["target"].setValue(.3)
        assert layers["target"].opacity == .3
        window.set_workflow("association_review")
        panel.comment.setText("Same nuclear object")
        panel.record.click()
        pair = state.nuclear_pairs.active
        assert pair.reviews[-1]["comment"] == "Same nuclear object"
        window.association_modality.setCurrentIndex(0)
        assert not ex.layers and not ex.links and not ex.edges
        assert ex.objects.count() == ex.candidates.count() == 0
        assert not state.matching_pair.has_automatic_record
        window.association_modality.setCurrentIndex(1)
        assert ex.layers["target"].opacity == .3
        state.select_session(ref.session_id)
        ex.edit.click()
        assert window.navigation.current_workflow == "proofreading"
        assert state.active_session is target and window.mask_selection.selected_mask_id == 7
        before = ref.segmentation_result["masks"].copy()
        edit = GeometryEdit(state,filtered=True)
        edit.preview[0,1,1] = 0
        edit.commit()
        assert not state.nuclear_pairs.current(pair)
        np.testing.assert_equal(ref.segmentation_result["masks"],before)
    finally:
        window.close()
        qapp.processEvents()


def test_native_checkpoint_and_export_worker(project,tmp_path,monkeypatch):
    window,app,source,_,warnings = project
    state = window.project_state
    ref,target = state.active_session,state.create_session("Target",channel_index=1)
    window.segmentation.runner = lambda scientific, progress: _fake_result(scientific)
    cyto = state.create_session("Cell bodies", scientific_role="cytoplasmic", channel_index=1)
    for owner in (cyto,target,ref):
        state.select_session(owner.session_id)
        run_and_measure(window,app)
        review = window.context_panel.mask_review_page
        review.minimum_volume.setValue(0)
        review.minimum_sphericity.setValue(0)
        review.z_guard_mode.setCurrentText("none")
        _wait(app, lambda: not review._filter_timer.isActive())
        window.filtering.apply_filters()
    legacy = choose_in_panel(window, ref, cyto)
    legacy.run.click()
    _wait(app, lambda: not window.matching_display.execution.busy)
    assert state.matching_pair.current_result.nuclei[0].auto_class == "MATCH"
    folder = tmp_path/"native"
    save(window,app,folder)
    assert json.loads((folder/"project.json").read_text())["version"] == 2
    panel = select(window,ref,target)
    run(window,app)
    state.nuclear_pairs.decide(1,"Confirm",comment="Checkpoint")
    before = state.nuclear_pairs.active.association_id
    state.nuclear_pairs.select(target.session_id, ref.session_id)
    run(window,app)
    state.nuclear_pairs.select(ref.session_id, target.session_id)
    save(window,app)
    assert json.loads((folder/"project.json").read_text())["version"] == 3
    assert window.close_project(confirm=False)
    relocated = source.with_name("relocated acquisition.tif")
    source.rename(relocated)
    open_saved(window,app,folder, replacement=relocated)
    assert not warnings
    assert state.matching_pair.current_result.nuclei[0].auto_class == "MATCH"
    assert len(state.nuclear_pairs.records) == 2
    pair = state.nuclear_pairs.active
    assert state.nuclear_pairs.current(pair) and pair.association_id == before
    assert pair.reviews[-1]["comment"] == "Checkpoint"
    window.set_workflow("matching")
    window.set_workflow("quantification")
    assert "1/1 reference" in panel.summary.text()
    window.set_workflow("quality_control")
    assert len(panel.qc_canvas.figure.axes) == 2
    window.set_workflow("export")
    destination = tmp_path/"export"
    monkeypatch.setattr("nuclear_segmentation.image_export_workspace._choose_export_destination",
                        lambda *_: destination)
    panel.export.click()
    _wait(app,lambda: not window.image_export.busy)
    for name in ("candidates", "reference_objects", "target_objects", "reference_measurements", "target_measurements"):
        with (destination/f"nuclear_nuclear_{name}.csv").open(encoding="utf-8", newline="") as stream:
            row = next(csv.DictReader(stream))
        assert (row["reference_session_id"], row["target_session_id"]) == (ref.session_id, target.session_id)
        assert row["association_id"] == before and row["association_type"] == "nuclear_nuclear"
    assert json.loads((destination/"nuclear_nuclear_provenance.json").read_text())["association_id"] == before


def test_interrupted_schema_promotion_preserves_previous_archive(project, tmp_path, monkeypatch):
    from nuclear_segmentation import native_project
    window, app, _, _, warnings = project
    folder = tmp_path / "promoted project"
    save(window, app, folder)
    archive = folder / native_project.CHECKPOINT
    previous = archive.read_bytes()
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(1)
    replace = native_project.os.replace

    def interrupt(source, destination):
        if destination == archive:
            raise OSError("Interrupted checkpoint publication")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(native_project.os, "replace", interrupt)
        save(window, app)
    assert warnings and "Interrupted checkpoint publication" in warnings[-1]
    assert archive.read_bytes() == previous
    assert native_project._manifest(folder)["version"] == 3
    warnings.clear()
    open_saved(window, app, folder)
    assert not warnings
    assert window.project_state.nuclear_pairs.selected == (None, None)
    assert not window.project_state.nuclear_pairs.modality
