import numpy as np
import pandas as pd
import pytest

from nuclear_segmentation.compartment_metrics import intensity_table, occupancy_overlay, volume_fraction
from nuclear_segmentation.core import calculate_mask_properties


def test_clipped_retained_occupancy_on_irregular_reference():
    labels = np.zeros((3, 2, 3), np.uint64)
    labels[:, 0, :] = 2**53 + 1
    roi = np.ones_like(labels, dtype=bool)
    roi[1, 0, 0] = False
    result = volume_fraction(labels, roi, [False, True, True], (2, .5, 3))
    assert result == dict(occupied_voxels=5, sampling_voxels=11, occupied_um3=15,
                          effective_um3=33, volume_fraction=5/11)
    assert volume_fraction(labels * 0, roi, [1, 1, 1], (2, .5, 3))["volume_fraction"] == 0
    with pytest.raises(ValueError, match="empty"):
        volume_fraction(labels, roi, [0, 0, 0], (2, .5, 3))
    mask, origin = occupancy_overlay(labels, roi, [False, True, True], (2, .5, 3))
    assert origin == (1, 0, 0) and mask.dtype == np.uint8 and not mask.flags.writeable
    np.testing.assert_array_equal(mask, (labels[1:, :1] != 0) & roi[1:, :1])
    assert mask.sum() == result["occupied_voxels"]


def test_marker_means_use_executed_geometry_and_exclude_unretained_objects():
    labels = np.zeros((2, 3, 3), np.uint16)
    labels[0, 1, 1:3] = 7
    labels[1, 0, 0] = 9
    image = np.full(labels.shape, 2)
    image[0, 1, 1:3] = (5, 11)
    frame, _ = calculate_mask_properties(labels, {"Marker": image}, [{"name": "Marker", "measure": True}],
                                         (2, 1, 1), 10)
    defs = [{"index": 3, "name": "Marker", "column": "mean_intensity_Marker"}]
    data = dict(properties=frame, retained_ids=(7,), intensity_definitions=defs)
    assert intensity_table(data).iloc[0].tolist() == [7, 3, "Marker", "mean_intensity_Marker", 8.]
    defs[0]["column"] = "background_corrected_mean_Marker"
    assert intensity_table(data).intensity_au.tolist() == [6.]
    assert intensity_table(dict(data, retained_ids=())).empty


def test_volume_fraction_scientific_export(window_pair, qapp, tmp_path, monkeypatch):
    import json
    from test_matching_explorer import inspection_pair
    from test_matching_pair import choose_in_panel
    from test_native_project import _wait
    window, _ = window_pair
    state = window.project_state
    nuclear, cyto = inspection_pair(window)
    state.select_session(nuclear.session_id)
    state.segmentation_result["segmentation_channel"] = state.segmentation_channel
    controls = window.context_panel.mask_review_page
    controls.minimum_volume.editor.setValue(0)
    controls.minimum_sphericity.editor.setValue(0)
    controls.z_guard_mode.setCurrentText("none")
    _wait(qapp, lambda: not controls._filter_timer.isActive())
    window.filtering.accept_roi()
    choose_in_panel(window, nuclear, cyto)
    panel = window.context_panel.export_page
    panel._check_scientific_options(False)
    panel.compartment_options["occupancy"].setChecked(True)
    panel.compartment_options["intensity"].setChecked(True)
    from qtpy.QtWidgets import QLabel, QMessageBox
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: messages.append(text))
    window.context_panel.quantification_page.metric_button.click()
    assert window.centralWidget().isEnabled()
    _wait(qapp, lambda: window._project_job is None)
    assert not messages
    dashboard = window.results.dashboard.compartments
    assert dashboard.volume_status.text() == dashboard.intensity_status.text() == "Current"
    fraction, intensity = [measurement.value for measurement in window._compartment_readout[1]]
    assert intensity["records"] > 0 and intensity["nuclei"] > 0
    assert dashboard.volume_values.cards[0].findChild(QLabel, "metricValue").text() == f"{fraction['volume_fraction']:.2%}"
    viewer = window.embedding.viewer
    previous = viewer.layers.selection.active
    dashboard.inspect.click()
    _wait(qapp, lambda: window._project_job is None)
    layer = window._occupancy_layer
    assert not layer.editable and layer.data.sum() == fraction["occupied_voxels"]
    dashboard.inspect.click()
    assert layer not in viewer.layers and viewer.layers.selection.active is previous
    dashboard.view.click()
    assert window.results.currentWidget() is window.results.pages["measurements"]
    assert window.results.isTabVisible(window.results.currentIndex())
    dest = tmp_path / "occupancy"
    assert window.image_export.export_scientific(dest), panel.scientific_status.text()
    _wait(qapp, lambda: not window.image_export.busy)
    data = json.loads((dest / "compartment_metrics.json").read_text())
    assert data["provenance"]["cytoplasmic_session"] == cyto.session_id
    assert data["provenance"]["background_measurements"] == state.filtering_result["background_table"].to_dict("records")
    assert data["provenance"]["intensity_channels"][0]["column"] in set(pd.read_csv(dest / "marker_intensities.csv").measurement)
    reference = state.scientific_roi & np.array(state.quantification_result["effective_sampling_planes"])[:, None, None]
    assert data["cytoplasmic_volume_fraction"]["volume_fraction"] == pytest.approx(
        (cyto.filtering_result["filtered_masks"][reference] != 0).mean())
    state.matching_pair.select("cytoplasmic", None)
    window.results.dashboard.refresh(force=True)
    assert dashboard.volume_status.text().startswith("Outdated")
    assert dashboard.intensity_status.text() == "Current"
    window._inspect_metrics()
    _wait(qapp, lambda: window._project_job is None)
    assert dashboard.summary.text().endswith("Partial") and dashboard.volume_status.text().startswith("Unavailable")
    assert not window.image_export.export_scientific(tmp_path / "withdrawn")


def test_failed_readout_is_reported_in_dashboard(window_pair, qapp, monkeypatch):
    from nuclear_segmentation import compartment_metrics
    from test_native_project import _wait

    def fail(*args):
        raise RuntimeError("Measurement worker failed")

    monkeypatch.setattr(compartment_metrics, "inspection_results", fail)
    window, _ = window_pair
    window.set_workflow("quantification")
    window._inspect_metrics()
    _wait(qapp, lambda: window._project_job is None)
    dashboard = window.results.dashboard.compartments
    assert dashboard.intensity_status.text() == "Failed · RuntimeError: Measurement worker failed"
    assert not dashboard.export.isEnabled()


from test_matching_pair import qapp, window_pair
