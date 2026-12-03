import json

import numpy as np
import pytest
import tifffile

from nuclear_segmentation import association_mask_export as masks
from test_integrated_matching import run_job
from test_matching_explorer import inspection_pair, population, BIG, CYTO
from test_matching_pair import choose_in_panel, qapp, window_pair
from test_native_project import _wait
from test_nuclear_pairs import calculate, populations


def test_shared_cytoplasm_and_exact_id_tiffs(tmp_path):
    groups = masks.cytoplasmic_groups(population(), None, False)
    assert groups["reference"] == {"MATCH": {7, BIG, 13}, "AMBIGUOUS": {11}, "NO_MATCH": {15, 17}}
    assert groups["target"] == {"MATCH": {CYTO, CYTO + 1}, "AMBIGUOUS": {CYTO},
                                "NO_MATCH": set(), "No participation": {CYTO + 2}}
    labels = np.array([0, CYTO, CYTO + 1, CYTO + 2] * 4, dtype=np.uint64).reshape(2, 2, 4)
    record = dict(decisions="automatic", spacing_zyx_um=(2., .5, .5), translation_zyx_um=(0., 1., 2.))
    folder = tmp_path / "class masks"
    snapshot = record, [("target", labels, groups["target"])]
    masks.write_masks(folder, snapshot)
    manifest = json.loads((folder / "association_class_masks.json").read_text())
    for item in manifest["files"]:
        ids = groups["target"][item["classification"]]
        pixels = tifffile.imread(folder / item["file"])
        np.testing.assert_array_equal(pixels, np.where(np.isin(labels, np.array(sorted(ids), dtype=labels.dtype)), labels, 0))
        assert item["label_ids"] == sorted(ids)
        assert item["shared_with_other_classes"] == ([CYTO] if CYTO in ids else [])
    with pytest.raises(FileExistsError):
        masks.write_masks(folder, snapshot)


def test_nuclear_reference_and_target_decisions(populations):
    state, (a, b, _) = populations
    registry = state.nuclear_pairs
    registry.select(a, b)
    calculate(registry)
    record, outputs = masks.capture(state, True, False, ("reference", "target"))
    assert record["sessions"]["target"]["id"] == b
    for _, _, classes in outputs:
        assert classes == {"Matched": {7}, "Unmatched": set(), "Conflict": set(), "Ambiguous": set()}
    registry.decide(7, "Reject")
    _, outputs = masks.capture(state, True, True, ("reference", "target"))
    assert outputs[0][2]["Rejected"] == {7}
    assert outputs[1][2]["No reviewed link"] == {7}
    registry.decide(7, "Confirm")
    _, outputs = masks.capture(state, True, True, ("target",))
    assert len(outputs) == 1 and outputs[0][2]["Matched"] == {7}


def test_cytoplasmic_export_button_and_worker(window_pair, qapp, tmp_path, monkeypatch):
    window, _ = window_pair
    state = window.project_state
    nuclear, cyto = inspection_pair(window)
    choose_in_panel(window, nuclear, cyto)
    result = run_job(state.matching_pair)
    review = state.matching_pair.review
    # Label 11 has no intersection with 23. Its explicit decision controls the reviewed mask.
    review.decide(result, 11, "Matched", 23)
    state.association_review_changed.emit()
    window.set_workflow("export")
    button = window.context_panel.export_page.export_class_masks
    assert button.isEnabled() and not button.isHidden()
    module = "nuclear_segmentation.image_export_workspace."
    monkeypatch.setattr(module + "choose_class_mask_options", lambda *_: (True, ("target",)))
    folder = tmp_path / "reviewed masks"
    monkeypatch.setattr(module + "_choose_export_destination", lambda *_: folder)
    button.click()
    _wait(qapp, lambda: not window.image_export.busy)
    record = json.loads((folder / "association_class_masks.json").read_text())
    assert record["association_id"] == state.multi.cytoplasmic[(nuclear.session_id, cyto.session_id)].association_id
    assert all(item["side"] == "target" for item in record["files"])
    labels = cyto.filtering_result["filtered_masks"]
    with tifffile.TiffFile(folder / "target_reviewed_matched.tif") as tif:
        assert tif.series[0].dtype == np.uint16
        np.testing.assert_array_equal(tif.asarray(), np.where(labels == 23, 23, 0))
        assert 'PositionX=' in tif.ome_metadata
    state.matching_pair.set_settings(None)
    assert not button.isEnabled()


def test_nuclear_button_with_population_dialog(window_pair, qapp, tmp_path, monkeypatch):
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication, QComboBox

    from test_matching_pair import publish
    from test_nuclear_panel import select, run

    window, _ = window_pair
    state = window.project_state
    ref, target = (state.create_session(f"Channel {i}", channel_index=i) for i in (0, 1))
    for owner in (ref, target):
        publish(state, owner, window=window)
    panel = select(window, ref, target)
    run(window, qapp)
    window.set_workflow("export")
    folder = tmp_path / "nuclear masks"
    monkeypatch.setattr("nuclear_segmentation.image_export_workspace._choose_export_destination", lambda *_: folder)

    def select_target():
        dialog = QApplication.activeModalWidget()
        view, side = dialog.findChildren(QComboBox)
        view.setCurrentText("Reviewed")
        side.setCurrentIndex(2)
        dialog.accept()

    QTimer.singleShot(0, select_target)
    assert panel.export_class_masks.isEnabled()
    panel.export_class_masks.click()
    _wait(qapp, lambda: not window.image_export.busy)
    manifest = json.loads((folder / "association_class_masks.json").read_text())
    assert manifest["decisions"] == "reviewed"
    assert {row["classification"]: row["label_ids"] for row in manifest["files"]} == {
        "Matched": [], "No reviewed link": [7]}
    np.testing.assert_array_equal(tifffile.imread(folder / "target_reviewed_no_reviewed_link.tif"),
                                  target.filtering_result["filtered_masks"])
