from copy import deepcopy
import json
import pytest

from nuclear_segmentation.processing_presets import apply, capture
from test_native_project import project, save, open_saved, _segment


def test_preset_pending_controls_round_trip_and_validation(project, tmp_path):
    window, app, _, _, warnings = project
    _segment(window)
    state = window.project_state
    executed = deepcopy(state.segmentation_result["scientific_config"])
    data = json.loads(json.dumps(capture(window)))
    data["segmentation"]["BATCH_SIZE"] = 5
    data["next_analysis"]["INITIAL_Z_GUARD_UM"] = 1.5
    data["next_analysis"]["NOMINAL_SECTION_THICKNESS_UM"] = 32.
    data["matching"]["match_min"] = .9
    bad = deepcopy(data)
    bad["next_analysis"]["INITIAL_LAST_TISSUE_Z"] = 9000
    before = capture(window)
    with pytest.raises(ValueError):
        apply(window, bad)
    assert capture(window) == before
    apply(window, data)
    assert capture(window) == data
    assert state.segmentation_result["scientific_config"] == executed
    destination = tmp_path / "pending"
    save(window, app, destination)
    open_saved(window, app, destination)
    assert capture(window) == data and state.segmentation_result["scientific_config"] == executed
    assert not warnings


def test_control_precision_bounds_and_atomic_rejection(project):
    window, _, _, _, _ = project
    _segment(window)
    result = window.project_state.segmentation_result
    executed = deepcopy(result["scientific_config"])
    before = capture(window)
    for section, changes in (
        ("segmentation", dict(CELLPOSE_DO_3D=False, CELLPOSE_STITCH_THRESHOLD=.00001)),
        ("segmentation", dict(CELLPOSE_DO_3D=False, CELLPOSE_STITCH_THRESHOLD=0)),
        ("segmentation", dict(DIAMETER_PIXELS=.0001)),
        ("segmentation", dict(CELLPOSE_RESCALE=1000.000001)),
        ("segmentation", dict(FLOW3D_SMOOTH=[0, .00001, 1])),
        ("normalization", dict(lower=.00001)),
        ("preparation", dict(lower=99.9999, upper=100)),
        ("matching", dict(match_min=.1, minimum_total_overlap_fraction=.2)),
        ("z_correction", dict(max_gain=100.001)),
    ):
        proposal = deepcopy(before)
        proposal["segmentation"]["BATCH_SIZE"] = 11
        target = proposal[section][0] if section == "z_correction" else proposal[section]
        target.update(changes)
        with pytest.raises(ValueError):
            apply(window, proposal)
        assert capture(window) == before
        assert window.project_state.segmentation_result is result
        assert result["scientific_config"] == executed
    valid = deepcopy(before)
    valid["segmentation"].update(CELLPOSE_DO_3D=False, CELLPOSE_STITCH_THRESHOLD=.0001,
                                 CELLPOSE_RESCALE=.000001, DIAMETER_PIXELS=.001)
    apply(window, valid)
    assert capture(window) == valid
    assert window.context_panel.segmentation_page.scientific_config()["CELLPOSE_STITCH_THRESHOLD"] == .0001


def test_corrected_preset_round_trip_on_fresh_acquisition(project, tmp_path):
    from test_native_project import _wait
    window, app, source, _, _ = project
    state = window.project_state
    prep = window.context_panel.preprocessing_page
    data = capture(window)
    data["z_correction"][0]["percentile"] = 95.
    data["normalization"].update(input_source="z_corrected", mode="percentile", channel_index=0)
    data["preparation_routes"] = {"0": "z_corrected_normalized", "1": "original"}
    apply(window, data)
    saved = json.loads(json.dumps(capture(window)))
    assert saved == data
    other = tmp_path / "new.ome.tif"
    other.write_bytes(source.read_bytes())
    assert window.prepare_image_import(other, confirm_replacement=False)
    _wait(app, lambda: window._import_thread is None)
    assert capture(window)["normalization"]["input_source"] == "working_original"
    apply(window, saved)
    assert capture(window) == saved and state.original_dataset.source_path == other
    routes = window.context_panel.export_page.image_preparation_panel.selected_routes()
    assert not state.z_correction_reports and not state.z_correction_applied
    assert not window.normalization.calculate(prep.normalization_options())
    assert not window.image_preparation.prepare(routes, saved["preparation"])
    assert window.z_correction.calculate({0: saved["z_correction"][0]}, 0, False)
    _wait(app, lambda: not window.z_correction.busy)
    assert not window.normalization.calculate(prep.normalization_options())
    assert window.z_correction.apply([0])
    assert window.normalization.calculate(prep.normalization_options())
    _wait(app, lambda: not window.normalization.busy)
    assert window.normalization.preview_layer is not None
    assert window.image_preparation.prepare(routes, saved["preparation"])
    _wait(app, lambda: not window.image_preparation.busy)
    assert set(window.image_preparation.prepared_channels) == {0, 1}
    assert capture(window) == saved
    next_preset = deepcopy(saved)
    next_preset["z_correction"][0]["percentile"] = 93.
    report = state.z_correction_reports[0]
    existing = window.image_preparation.prepared_channels[0]
    apply(window, next_preset)
    assert not window.normalization.calculate(prep.normalization_options())
    assert not window.image_preparation.prepare(routes, saved["preparation"])
    assert state.z_correction_reports[0] is report and report["options"]["percentile"] == 95.
    assert window.image_preparation.prepared_channels[0] is existing


def test_preview_only_offers_representable_preset(project, tmp_path, monkeypatch):
    from qtpy.QtWidgets import QDialog, QFileDialog, QPlainTextEdit
    from nuclear_segmentation.processing_presets import dialog
    window, _, _, _, warnings = project
    data = capture(window)
    proposal = deepcopy(data)
    proposal["segmentation"].update(CELLPOSE_DO_3D=False, CELLPOSE_STITCH_THRESHOLD=.00001)
    path = tmp_path / "preset.json"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    previews = []
    def accept_preview(widget):
        previews.append(widget.findChild(QPlainTextEdit).toPlainText())
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", accept_preview)
    path.write_text(json.dumps(proposal))
    dialog(window, False)
    assert warnings and "decimal places" in warnings[-1]
    assert not previews and capture(window) == data
    proposal["segmentation"]["CELLPOSE_STITCH_THRESHOLD"] = .0001
    path.write_text(json.dumps(proposal))
    dialog(window, False)
    assert len(previews) == 1 and '+    "CELLPOSE_STITCH_THRESHOLD": 0.0001' in previews[0]
    assert capture(window) == proposal
