# SEG-01 — Stop Segmentation

## Where the audited run continued

At `9116b85`, the Qt button emitted `SegmentationPanel.stop_requested`, connected to `SegmentationController.stop()`. The controller immediately rejected further results for the job and called `QThread.requestInterruption()`. The worker polled the flag during application progress messages, after input preparation and after its runner returned. This explains why an early click could stop inference before it began.

The shared `stages/segment.py` then made one blocking `CellposeModel.eval()` call. In the installed Cellpose 4.2.1.1, the single-volume 3D path goes through `_run_net → core.run_3D → run_net → _forward → net(X)`. Each `net(X)` evaluates one batch of tiles. After all three orientations, Cellpose resamples flows as needed, optionally smooths them and calls `_compute_masks`. On MPS the 3D mask dynamics run on the CPU.

Although the application passed `progress=True`, this version of `eval` did not forward it to `run_3D` for this input. Even a direct `run_3D(progress=...)` updates its progress object only after an orientation. The terminal progress bar counts groups of planes and can print during unwinding. Its timestamp alone cannot establish when a forward began.

With ZYX `(76, 195, 316)`, anisotropy 1.206, batch size 32, default CPSAM tiling and no diameter override, the installed loop operated on 91 rescaled Z planes. We counted 6, 13 and 10 batch dispatches across its three orientations. Using synthetic MAP2 input and a gated CPU test network, we clicked during the second forward. The audited worker started all **27 remaining forwards**, then entered mask computation. The GUI finished stopping **80.0 s** after the click. With the fix, the same reproduction started **zero** further forwards or mask stages and the GUI finished cleanup in **about 0.06 s**. These two times include the test's GUI polling interval.

## Where Stop takes effect

The Qt6 worker installs PyTorch pre-forward and post-forward hooks on its own network for the duration of `_run_net`. A batch that passed the pre-forward check before the click can finish submitting and executing its kernels. The worker synchronizes the selected device and checks Stop before Cellpose can proceed to the next batch. Cellpose already copies each batch's outputs back to the CPU. If Stop arrives during tiling or input transfer, preparation may reach the next pre-forward hook, which rejects the forward. The worker also checks at entry to `eval` and on both sides of the network and mask stages.

**MPS latency depends on the operation in flight.** Metal commands submitted for an accepted batch must drain. A model download or load, input preparation, flow resize or smoothing, or a 3D mask-dynamics call already in progress can run until the next checkpoint. Batch size 32 has no fixed cancellation time. A spawned process could isolate a blocking CPU operation, but would require a separate model/device lifetime, input and output transfer, and child reaping. It would still lack a guarantee of immediate Metal kernel preemption. The per-model hooks let the desktop retain its in-memory scientific input and existing Qt worker.

The GUI stays in **Stopping Segmentation…** while the worker unwinds. The worker removes its hooks, synchronizes outstanding device work and releases the stage namespace. The controller restores Run and reports **Segmentation canceled.** on thread completion. A Stop accepted before delivery of a queued success or error wins. Once the GUI has accepted success, Stop is disabled. Previous masks, measurements and executed provenance are replaced only by an accepted successful run.

## Linux validation

Click-to-cancel was timed from the Qt button click to the controller's final cancellation status. Times below are individual observations on Linux x86-64 with Cellpose 4.2.1.1 and PyTorch 2.9.1+cpu.

| Execution | Stop clicked during | Click to canceled | Batches dispatched before / after click |
| --- | --- | ---: | ---: |
| Installed 3D loop, gated test network | Model load | 11.7 ms | 0 / 0 |
| Installed 3D loop, gated test network | Second network forward | 12.7 ms | 2 / 0 |
| Full CPSAM network on CPU | Local checkpoint load | 773 ms | 0 / 0 |
| Full CPSAM network on CPU | First forward, after the first encoder block | 2.79 s | 1 / 0 |

The deterministic tests also clicked during input dispatch, a simulated device drain and flow smoothing. They verified the explicit stopping state, a responsive GUI, preserved MAP2 results and measurements, and zero subsequent mask-stage calls. Both orderings of the queued-success race were exercised, along with a late worker error. The cancellation, Cellpose execution and options, model selector, scientific input, segmentation panel, and session validity and isolation suites passed 70 tests and 13 subtests.

The full CPU run used a local checkpoint with seeded, randomly initialized CPSAM weights, a `(3, 5, 7)` stack, anisotropy 1.206 and batch size 1. This exercised model loading, the complete network and the real Cellpose postprocessing path. A fresh run completed all 15 batches and registered its result. These measurements cover execution and cancellation only.

## Native macOS/MPS validation

Native MPS latency is unmeasured. The original macOS observation established progress after Stop, with no confirmed cancellation time. The opt-in test below uses a local CPSAM checkpoint, a synthetic MAP2 session, the reported stack shape, batch size and anisotropy on MPS. It clicks during loading and again after the first encoder block has run, counts actual batch dispatches, then completes a fresh run. Output identifies the device. On a CPU-only system it uses the smaller CPU case above.

```sh
QT_QPA_PLATFORM=cocoa NUCYTOSEG_TEST_CPSAM="$HOME/.cellpose/models/cpsam_v2" \
  python -m pytest -qs tests/test_segmentation_cancellation.py::test_stop_with_local_cpsam_checkpoint
```
