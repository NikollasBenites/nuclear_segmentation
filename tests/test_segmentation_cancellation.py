"""Stop at known points in the installed Cellpose loop and in Qt signal delivery."""
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
from threading import Event
from time import monotonic

import numpy as np
import pytest
from qtpy.QtCore import Qt, QTimer

from nuclear_segmentation.scientific_input import prepare_scientific_input
from nuclear_segmentation.segmentation_execution import SegmentationController
from nuclear_segmentation.segmentation_panel import SegmentationPanel
from test_cellpose_execution import _config, _fake_result, _state, _Viewer, _wait, qapp


def _click_stop(app, controller, *, release=None, timeout=10):
    panel = controller.panel
    canceled = []

    def status_changed(message):
        if message == "Segmentation canceled.":
            canceled.append(monotonic())

    controller.status_changed.connect(status_changed)
    try:
        clicked = monotonic()
        panel.stop_button.click()
        assert controller.busy and not canceled
        assert panel.stop_button.text() == "Stopping Segmentation…"
        assert not panel.execute_button.isEnabled()
        if release is not None:
            # Only the GUI event loop can release the operation already in flight.
            QTimer.singleShot(0, release.set)
        _wait(app, lambda: not controller.busy, timeout)
        assert len(canceled) == 1 and panel.execute_button.isEnabled()
        return (canceled[0] - clicked) * 1000
    finally:
        controller.status_changed.disconnect(status_changed)


@pytest.mark.parametrize("stop_at,expected", [
    ("model load", (0, 0)), ("second dispatch", (2, 1)), ("second forward", (2, 2)),
    ("device drain", (2, 2)), ("flow smoothing", None),
])
def test_stop_in_cellpose_3d_loop(qapp, tmp_path, monkeypatch, stop_at, expected):
    torch = pytest.importorskip("torch")
    models = pytest.importorskip("cellpose.models")
    from cellpose import core, io

    reached, release = Event(), Event()
    batches, forwards, mask_stages = [], [], []

    def pause_at(point):
        if point == stop_at:
            reached.set()
            assert release.wait(10)

    class TestNet(torch.nn.Module):
        device = torch.device("cpu")
        dtype = torch.float32

        def forward(self, tiles):
            forwards.append(len(tiles))
            if len(forwards) == 2:
                pause_at("second forward")
            return torch.zeros((len(tiles), 3, *tiles.shape[-2:])), torch.zeros((len(tiles), 256))

    class TestModel(models.CellposeModel):
        def __init__(self, device, pretrained_model):
            self.device = device
            self.pretrained_model = pretrained_model
            self.backbone = "sam_vitl"
            self.net = TestNet()
            pause_at("model load")

        def _compute_masks(self, *args, **kwargs):
            mask_stages.append(True)
            return super()._compute_masks(*args, **kwargs)

    forward = core._forward

    def dispatch(net, tiles):
        batches.append(len(tiles))
        if len(batches) == 2:
            pause_at("second dispatch")
        return forward(net, tiles)

    smooth = models.gaussian_filter

    def smooth_flows(*args, **kwargs):
        pause_at("flow smoothing")
        return smooth(*args, **kwargs)

    if stop_at == "device drain":
        # Simulate an MPS forward that has returned while its kernels are pending.
        def synchronize():
            if len(forwards) == 2:
                pause_at("device drain")

        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        monkeypatch.setattr(torch.backends.mps, "is_built", lambda: True)
        monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
        monkeypatch.setattr(torch.mps, "empty_cache", lambda: None)
        monkeypatch.setattr(torch.mps, "synchronize", synchronize)
    monkeypatch.setattr(core, "_forward", dispatch)
    monkeypatch.setattr(models, "gaussian_filter", smooth_flows)
    monkeypatch.setattr(models, "CellposeModel", TestModel)
    monkeypatch.setattr(io, "logger_setup", lambda: None)
    state, _ = _state(tmp_path)
    state.select_session(state.create_session(
        "MAP2", scientific_role="cytoplasmic", channel_index=1
    ).session_id)
    panel = SegmentationPanel(state)
    controller = SegmentationController(_Viewer(), state, panel)
    config = _config(state)
    state.set_segmentation_result(dict(
        _fake_result(prepare_scientific_input(state, config)), scientific_config=deepcopy(config),
    ))
    previous = state.segmentation_result
    raw = previous["masks"].copy()
    provenance = deepcopy(previous["input_provenance"])
    state.set_filtering_result({"filtered_masks": raw.copy(), "volumes_um3": [2.5]})
    state.set_quantification_result({"retained_count": 1})
    measured, counts = state.filtering_result, state.quantification_result
    layer, owner = controller.result_layer, state.session_revision()
    try:
        panel.run_new_button.click()
        panel.device.setCurrentIndex(panel.device.findData("auto" if stop_at == "device drain" else "cpu"))
        panel.batch_size.setValue(1)
        panel.execute_button.click()
        _wait(qapp, reached.is_set)
        dispatched, started = len(batches), len(forwards)
        if expected is None:
            assert dispatched == started and started > 2
        else:
            assert (dispatched, started) == expected
        latency_ms = _click_stop(qapp, controller, release=release)
        assert (len(batches), len(forwards)) == (dispatched, started)
        assert not mask_stages
        print(f"Stop during {stop_at}: {latency_ms:.1f} ms, "
              f"{dispatched} batches dispatched before click, 0 after")
        assert state.segmentation_result is previous and state.segmentation_is_current
        assert state.filtering_result is measured and state.filtering_is_current
        assert state.quantification_result is counts and state.quantification_is_current
        assert controller.result_layer is layer and layer.data is previous["masks"]
        np.testing.assert_array_equal(layer.data, raw)
        np.testing.assert_array_equal(measured["filtered_masks"], raw)
        assert measured["volumes_um3"] == [2.5]
        assert previous["input_provenance"] == provenance and previous["scientific_config"] == config
        assert state.session_revision() == owner
        assert panel.execute_button.isEnabled()
        panel.execute_button.click()
        _wait(qapp, lambda: not controller.busy, timeout=20)
        assert state.segmentation_result is not previous, panel.execution_log.toPlainText()
        assert state.segmentation_is_current
        assert mask_stages == [True]
    finally:
        release.set()
        _wait(qapp, lambda: not controller.busy)
        controller.dispose()
        panel.dispose()


@pytest.mark.skipif(not os.getenv("NUCYTOSEG_TEST_CPSAM"), reason="requires a local CPSAM checkpoint")
def test_stop_with_local_cpsam_checkpoint(qapp, tmp_path, monkeypatch):
    """Timed hardware check. Observers leave the real network and batch loop running."""
    import torch
    from cellpose import core, io, vit

    checkpoint = Path(os.environ["NUCYTOSEG_TEST_CPSAM"]).expanduser()
    assert checkpoint.is_file(), checkpoint
    mps = torch.backends.mps.is_available()
    device = "mps" if mps else "cpu"
    state, _ = _state(tmp_path)
    if mps:
        image = np.random.default_rng(42).integers(0, 4096, (2, 76, 195, 316), dtype=np.uint16)
        state.set_dataset(replace(state.original_dataset, data_czyx=image,
                                  reported_shape=image.shape, standardized_shape=image.shape))
    state.set_calibration((0.603, 0.5, 0.5))
    state.select_session(state.create_session("MAP2", scientific_role="cytoplasmic", channel_index=1).session_id)

    loading, inside_forward = Event(), Event()
    batches = []
    load_model, forward = vit.CPSAM.load_model, core._forward

    def load_weights(net, *args, **kwargs):
        loading.set()
        return load_model(net, *args, **kwargs)

    def dispatch(net, tiles):
        batches.append(len(tiles))
        with net.encoder.blocks[0].register_forward_hook(lambda *_: inside_forward.set()):
            try:
                return forward(net, tiles)
            finally:
                inside_forward.clear()

    monkeypatch.setattr(vit.CPSAM, "load_model", load_weights)
    monkeypatch.setattr(core, "_forward", dispatch)
    monkeypatch.setattr(io, "logger_setup", lambda: None)
    panel = SegmentationPanel(state)
    controller = SegmentationController(_Viewer(), state, panel)
    state.set_segmentation_result(_fake_result(prepare_scientific_input(state, _config(state))))
    previous = state.segmentation_result
    try:
        panel.run_new_button.click()
        panel.model_selector.set_identifier(str(checkpoint))
        panel.device.setCurrentIndex(panel.device.findData("auto" if mps else "cpu"))
        panel.batch_size.setValue(32 if mps else 1)
        for phase, signal, expected in (("load", loading, 0), ("active", inside_forward, 1)):
            panel.execute_button.click()
            _wait(qapp, lambda: signal.is_set() or not controller.busy, timeout=300)
            assert signal.is_set(), panel.execution_log.toPlainText()
            assert len(batches) == expected
            latency_ms = _click_stop(qapp, controller, timeout=300)
            assert len(batches) == expected and state.segmentation_result is previous
            print(f"{device} {phase}: {latency_ms:.1f} ms, {expected} batches dispatched before click, 0 after")
        panel.execute_button.click()
        _wait(qapp, lambda: not controller.busy, timeout=1800)
        assert state.segmentation_result is not previous, panel.execution_log.toPlainText()
        assert state.segmentation_result["device_type"] == device and state.segmentation_is_current
        print(f"{device} rerun completed with {len(batches) - 1} batches")
    finally:
        if controller.busy:
            controller.stop()
            _wait(qapp, lambda: not controller.busy, timeout=300)
        controller.dispose()
        panel.dispose()


@pytest.mark.parametrize("stop_first", [True, False])
def test_stop_racing_queued_success(qapp, tmp_path, stop_first):
    state, _ = _state(tmp_path)
    panel = SegmentationPanel(state)
    release, emitted = Event(), Event()

    def runner(scientific, progress):
        assert release.wait(5)
        return _fake_result(scientific)

    controller = SegmentationController(_Viewer(), state, panel, runner=runner)
    try:
        panel.execute_button.click()
        controller._worker.succeeded.connect(lambda *_: emitted.set(), Qt.ConnectionType.DirectConnection)
        release.set()
        # The result has been queued, but the GUI cannot receive it until we pump events.
        assert emitted.wait(5)
        if stop_first:
            panel.stop_button.click()
        else:
            # Click as soon as the GUI accepts the result, before the thread finishes.
            state.segmentation_result_changed.connect(lambda *_: panel.stop_button.click())
        _wait(qapp, lambda: not controller.busy)
        if stop_first:
            assert state.segmentation_result is None
            assert panel.execution_summary.text() == "Segmentation canceled."
        else:
            assert state.segmentation_is_current
            assert "Segmentation complete:" in panel.execution_summary.text()
            assert "canceled" not in panel.execution_log.toPlainText()
    finally:
        release.set()
        _wait(qapp, lambda: not controller.busy)
        controller.dispose()
        panel.dispose()
