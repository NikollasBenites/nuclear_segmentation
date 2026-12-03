"""Pending Cellpose models, read-only discovery, rendered selection and checkpoint parity."""
from copy import deepcopy
import pickle
import sys
from zipfile import ZipFile
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from qtpy.compat import isalive
from qtpy.QtCore import QCoreApplication, QEvent, QThread, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QFileDialog

from nuclear_segmentation import cellpose_models, model_selector, native_project, processing_presets
from nuclear_segmentation.image_import import load_tiff_dataset
from nuclear_segmentation.segmentation_execution import execute_cellpose_stage
from test_desktop_normalization import _wait
from test_desktop_shell import qapp
from test_native_gui_audit import check_rows, desktop
from test_native_project import _read_snapshot, _segment, open_saved, project, save


DEFAULT = "cpsam_v2"


def registry(tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Discovery attempted to load or download model weights")

    return SimpleNamespace(MODEL_NAMES=[DEFAULT, "cached", "cached", "cpdino"], MODEL_DIR=tmp_path,
                           get_user_models=lambda: ["cached", "custom", "custom", "missing"],
                           CellposeModel=forbidden, cache_model_path=forbidden)


def test_discovery_finishing_after_qt_teardown(qapp, monkeypatch):
    worker = model_selector._Discovery()
    monkeypatch.setattr(model_selector, "discover_models", lambda: object())
    worker.signals.deleteLater()
    QCoreApplication.sendPostedEvents(worker.signals, QEvent.Type.DeferredDelete)
    assert not isalive(worker.signals)
    worker.run()


def test_catalog_uses_installed_api_and_exact_identifiers(monkeypatch, tmp_path):
    models = registry(tmp_path)
    (tmp_path / "cached").touch()
    (tmp_path / "custom").touch()
    unrelated = tmp_path / "gui_models.txt"
    unrelated.touch()
    catalog = cellpose_models.read_model_catalog(models, "4.2.1.1")
    assert list(catalog.entries) == [DEFAULT, "cached", "cpdino", "custom", "missing"]
    assert "download" in catalog.lookup(DEFAULT).description
    assert "cached" in catalog.lookup("cached").description
    assert "Registered" in catalog.lookup("custom").description and catalog.lookup("custom").available
    assert not catalog.lookup("missing").available and not catalog.lookup("unlisted").available
    assert not catalog.lookup("cpdino").available
    models.CPDINO = object
    monkeypatch.setattr(cellpose_models, "find_spec", lambda name: object())
    assert cellpose_models.read_model_catalog(models).lookup("cpdino").available
    del models.get_user_models
    assert not cellpose_models.read_model_catalog(models).lookup("custom").available
    assert cellpose_models.read_model_catalog(models).lookup(str(tmp_path / "custom")).available
    def cached_file(filename, keys):
        path = tmp_path / filename
        with ZipFile(path, "w") as archive:
            archive.writestr("weights/data.pkl", pickle.dumps(dict.fromkeys(keys)))
            archive.writestr("weights/data/0", b"weight payload unused by discovery")
        return str(path)

    keys = ["W2", "encoder.patch_embed.proj.weight", "out.weight"]
    local = cached_file("downloaded without extension", keys)
    legacy = cached_file("older model", ["diam_mean", "output.2.weight"])
    dino = cached_file("DINO fine-tune", keys + ["encoder.cls_token"])
    monkeypatch.setattr(cellpose_models, "find_spec", lambda name: None)
    scanned = cellpose_models.read_model_catalog(models, include_local_cache=True)
    assert scanned.entries[local].available and legacy not in scanned.entries
    assert dino in scanned.entries and not scanned.entries[dino].available
    assert str(unrelated) not in scanned.entries
    assert not cellpose_models.read_model_catalog(models, selected=legacy).lookup(legacy).available
    assert not cellpose_models.read_model_catalog(models, selected=dino).lookup(dino).available
    assert not (tmp_path / DEFAULT).exists()
    with pytest.raises(ValueError, match="requires Cellpose"):
        cellpose_models.read_model_catalog(models, "3.1.1")


def test_execution_rechecks_disappearing_registered_model(tmp_path, monkeypatch):
    models = registry(tmp_path)
    path = tmp_path / "custom"
    path.touch()
    catalog = cellpose_models.read_model_catalog(models)
    assert catalog.lookup("custom").available
    path.unlink()
    assert not catalog.lookup("custom").available
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "cellpose", SimpleNamespace(models=models, io=SimpleNamespace(), version="4.2"))
    job = SimpleNamespace(namespace={"MODEL_NAME": "custom"})
    with pytest.raises(ValueError, match="registered model file is missing"):
        execute_cellpose_stage(job, lambda *args: None)
    assert job.namespace["MODEL_NAME"] == "custom" and not (tmp_path / DEFAULT).exists()


def test_pending_defaults_checkpoints_and_executed_provenance(project, tmp_path):
    w, app, source, _, warnings = project
    state = w.project_state
    panel = w.context_panel.segmentation_page
    select = panel.model_selector.set_identifier
    def pending():
        return panel.pending_config()["MODEL_NAME"]

    assert pending() == DEFAULT
    select("historical model")
    masks = _segment(w)
    result = state.segmentation_result
    executed = deepcopy(result["scientific_config"])
    local = tmp_path / "model Ω for next run"
    local.touch()
    select(str(local))
    nuclear = state.active_session_id
    for role in ("nuclear", "cytoplasmic"):
        session = state.create_session(role.title() + " second", scientific_role=role, channel_index=1)
        w._select_session(session.session_id)
        assert pending() == DEFAULT
        select("explicit " + role)
        w._select_session(nuclear)
        assert pending() == str(local)
        w._select_session(session.session_id)
        assert pending() == "explicit " + role
        w._select_session(nuclear)
    cyto = session.session_id
    folder = tmp_path / "Saved choices"
    save(w, app, folder)
    local.unlink()
    open_saved(w, app, folder)
    assert not warnings and pending() == str(local) and "missing" in panel.model_selector.status.text()
    assert state.segmentation_result["model_name"] == executed["MODEL_NAME"] == "historical model"
    assert state.segmentation_result["scientific_config"] == executed
    np.testing.assert_array_equal(state.segmentation_result["masks"], masks)
    w._select_session(cyto)
    assert pending() == "explicit cytoplasmic"
    snapshot = _read_snapshot(folder)
    for session_id, record in snapshot["sessions"].items():
        record["segmentation_settings"]["MODEL_NAME"] = "" if session_id == cyto else None
    del snapshot["sessions"][nuclear]["segmentation_settings"]["MODEL_NAME"]
    older = tmp_path / "Older pending controls"
    native_project.save_project(older, snapshot)
    open_saved(w, app, older)
    assert not warnings and pending() == DEFAULT
    assert state.segmentation_result["scientific_config"] == executed
    assert all(s.segmentation_settings["MODEL_NAME"] == DEFAULT for s in state.sessions.values())
    w._select_session(cyto)
    assert pending() == DEFAULT
    select("prior project model")
    assert w._apply_imported_dataset(load_tiff_dataset(source)) and pending() == DEFAULT
    w.project_dirty = False


def test_open_search_browse_refresh_and_preset(desktop, qapp, monkeypatch, tmp_path):
    w = desktop
    models = registry(tmp_path)
    long_name = "Model Ω " + "with a long but readable description " * 3
    models.MODEL_NAMES.append(long_name)
    entered, release = Event(), Event()
    calls = []

    def discover():
        calls.append(QThread.currentThread())
        entered.set()
        assert release.wait(5)
        return cellpose_models.read_model_catalog(models)

    monkeypatch.setattr(model_selector, "discover_models", discover)
    panel = w.context_panel.segmentation_page
    picker = panel.model_selector
    assert not calls
    w.resize(1024, 680)
    w.set_workflow("segmentation")
    try:
        _wait(qapp, entered.is_set)
        picker.combo.setEditText("free text while discovering")
        release.set()
        _wait(qapp, lambda: picker.catalog is not None)
        assert calls[0] != qapp.thread() and picker.combo.currentText() == "free text while discovering"
        default_item = picker.combo.model().item(picker.combo.findData(DEFAULT))
        assert default_item.font().bold() and "Default" in default_item.accessibleDescription()
        for profile, theme in (("Basic", "Light"), ("Advanced", "Dark")):
            w.interface.set_profile(profile)
            w.set_theme(theme)
            panel.advanced_section.set_expanded(profile == "Advanced")
            qapp.processEvents()
            area = w.context_panel.stack.currentWidget()
            area.ensureWidgetVisible(picker)
            assert area.horizontalScrollBar().maximum() == 0
            assert picker.combo.width() <= area.viewport().width()
            assert picker.isVisible() and picker.isEnabled()
            check_rows(picker.combo)
        # Search in the middle of an identifier, then choose the native completion.
        edit = picker.combo.lineEdit()
        edit.setFocus()
        edit.selectAll()
        QTest.keyClicks(edit, "readable")
        popup = picker.combo.completer().popup()
        _wait(qapp, popup.isVisible)
        index = popup.model().index(0, 0)
        assert index.data() == long_name
        assert w.screen().availableGeometry().contains(popup.frameGeometry())
        assert popup.viewport().width() >= popup.fontMetrics().horizontalAdvance(long_name)
        QTest.mouseClick(popup.viewport(), Qt.MouseButton.LeftButton, pos=popup.visualRect(index).center())
        assert picker.combo.currentText() == panel.scientific_config()["MODEL_NAME"] == long_name
        local = tmp_path / "local model without an extension"
        local.touch()
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(local), ""))
        picker.browse.click()
        assert panel.scientific_config()["MODEL_NAME"] == edit.toolTip() == str(local)
        preset = processing_presets.capture(w)
        picker.set_identifier(DEFAULT)
        processing_presets.apply(w, preset)
        assert panel.pending_config()["MODEL_NAME"] == str(local)
        _segment(w)
        executed = w.project_state.segmentation_result
        revision = w.project_state.session_revision()
        local.unlink()
        w.project_dirty = False
        picker.refresh_button.click()
        _wait(qapp, lambda: picker._worker is None)
        assert picker.combo.currentText() == str(local) and not panel.execute_button.isEnabled()
        assert "missing" in picker.status.text() and not w.project_dirty
        assert not picker.combo.model().item(picker.combo.findData(str(local))).isEnabled()
        assert w.project_state.segmentation_result is executed and w.project_state.session_revision() == revision
        new_path = tmp_path / "relinked model"
        new_path.touch()
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(new_path), ""))
        picker.browse.click()
        assert panel.pending_config()["MODEL_NAME"] == str(new_path)
        assert executed["scientific_config"]["MODEL_NAME"] == str(local)
    finally:
        release.set()


def test_failed_discovery_can_refresh_without_changing_selection(project, monkeypatch, tmp_path):
    w, app, *_ = project
    picker = w.context_panel.segmentation_page.model_selector

    def failed():
        raise ImportError("Cellpose is not installed")

    monkeypatch.setattr(model_selector, "discover_models", failed)
    picker.refresh_models()
    _wait(app, lambda: picker._worker is None)
    assert picker.combo.currentText() == DEFAULT and picker.combo.findData(DEFAULT) >= 0
    assert "not installed" in picker.status.text() and picker.unavailable
    monkeypatch.setattr(model_selector, "discover_models", lambda: cellpose_models.read_model_catalog(registry(tmp_path)))
    picker.refresh_button.click()
    _wait(app, lambda: picker._worker is None)
    assert picker.combo.currentText() == DEFAULT and not picker.unavailable
    assert "Default" in picker.status.text() and "download" in picker.status.text()
    w.project_dirty = False
