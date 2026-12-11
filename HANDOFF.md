# NuCytoSeg audit handoff

Resume the audit on `feature/nucytoseg-qt6-shell`. Mask population isolation,
dashboard picking, and measured density per 100 µm cube landed in `cbf1425`.
Saved-project recovery for outdated Multi-marker components landed in `d23ac72`.
Compact Session Analysis measurements and row-to-mask selection landed in
`6a2784d`, based on audit revision `dde99ea`. On a copy of the audit project,
retest the Retained and Excluded cards, replay the measurement checks below,
then continue with **EDIT-01**. Native checks for association inspection,
density, and saved-project recovery are also open.

## Audit references

- The [contributor guide](AGENTS.md) covers the repository and test conventions.
- The [audit report](docs/audit-followup.md#native-replay) contains the detailed native replay.

## Compact Measurements

The Measurements tab in Session Analysis shows all measured IDs, calibrated volume,
sphericity, published retained/excluded status, and the source channel's mean and
median. Additional pairs follow applied intensity filters in channel-index order.
Both statistics use the recorded within-mask voxel values before background
subtraction. A dash marks a missing measurement in a saved project.

Clicking a sorted row selects the label in its source session and geometry revision.
The viewer highlights the mask and centers on one of its voxels. Excluded objects use complete
committed geometry. During proofreading, the editor checks its current preview and
reports an out-of-scope ID without changing the editing scope.

**Linux verification.** The synthetic Dapi replay shows retained #720 selected
from the second row after sorting by volume, alongside excluded #770.
[View the Linux/X11 screenshot](docs/session-measurements.png).

Seven focused tests cover applied filter changes, source-channel switching, overlapping
IDs, edited geometry, filtered proofreading, stale and empty results, a reopened
checkpoint missing a median, the complete exported object CSV, and unchanged
quantification and matching results. The rendered test checks highlight pixels in
2D and 3D. Run it on an OpenGL-capable display with
`python -m pytest -q tests/test_session_measurements.py`. Verification used
Python 3.12.14, PyQt6 6.11.0 and napari 0.10.0 on Linux/X11 with software OpenGL.
All 87 distinct checks passed, including the seven new tests, 14 results-workspace
and dashboard checks, and 66 related selection, proofreading, persistence,
quantification and export regressions. The existing splitter-height restore test also passed on X11. Qt offscreen reproduced
its height mismatch on the audit baseline.

**Pending on macOS and Windows**

1. Open **Session Analysis → Results / Preview → Measurements** in the Dapi audit session.
   With intensity filtering off, check the Dapi pair. Enable only gfp and sox, disable
   one, then turn filtering off. Confirm the columns at each step and switch to a
   cytoplasmic session to check its source pair.
2. Sort by volume and start on a plane without the target. Click Dapi #720 if present
   and verify **Selected Mask**, the highlighted label and its optical section.
   Repeat with an excluded row and in 3D. Sort again, change the visible channels,
   then switch to a session that reuses an ID and verify the selection owner.
3. In active **Proofreading**, click a retained row and check **Selected Object ID**.
   Click an excluded row in filtered scope and confirm the selection stays on the
   retained object. Switch to **Edit All Masks** and select the excluded object.
   Record the session, IDs, revision, OS and display scaling for each workstation.

## Decisions that govern verification

- Use a copy of the audit project. Compare the same saved masks and calibration on both platforms. Identify each mask by source session and label ID because different sessions can reuse an ID.
- An outdated component retains its last executed thresholds. Recalculation uses the configured thresholds and should mark the component **Current**.
- Both measured densities use the same count and effective volume. Density per (100 µm)³ equals density per mm³ × 0.001. Zero effective volume makes both values unavailable.

## Launch on macOS

Use the working `.venv-nucytoseg` environment for this audit run. Run the commands
from the Git checkout root. If you use a separate audit checkout, change the
first path to that checkout and keep the activation path for the working environment.
Record the revision and working-tree status printed before launch.

```sh
cd "$HOME/nuclear_segmentation" &&
git switch feature/nucytoseg-qt6-shell &&
git pull --ff-only origin feature/nucytoseg-qt6-shell &&
git rev-parse --short HEAD &&
git status --short &&
source "$HOME/nuclear_segmentation/.venv-nucytoseg/bin/activate" &&
QT_API=pyqt6 PYTHONPATH="$PWD/src" python -B -m nuclear_segmentation.desktop
```

## Resume the native audit

1. In **Session Analysis → Mask Review → Filtering**, choose a Z plane with a retained and an excluded mask. In each card's view, click the corresponding mask and verify its source session and ID in **Selected Mask**. With **Excluded masks** active, **Live filtered masks** should be hidden and clicks on retained masks should clear the selection. Toggle the active card again and check that the prior display returns.
2. Continue with **EDIT-01** on a project copy. Confirm that selecting by click and by ID reaches the same mask. Exercise protected paint and erase, split, merge, undo, and discard. Save one edit and check that the edited session requires remeasurement and that an unrelated session remains current. For an edited nuclear session, inspect the counting ROI before accepting it again.
3. Open a copy of the affected Multi-marker project and choose **Resolve Component Associations**. Check the executed and configured thresholds, let matching finish, and confirm the component is **Current** with the configured values.
4. Complete the remaining [native replay checks](docs/audit-followup.md#native-replay) on the Mac. Record mask IDs, candidate overlaps, measured densities, and any UI discrepancies in the checklist.
5. Follow [INST-03](docs/audit-followup.md#inst-03--fresh-macos-cocoa-startup-pending) with a fresh macOS Python 3.12 environment. Verify Cocoa startup, image and label rendering, and inference on CPU and the intended device. Set `NUCYTOSEG_TEST_CPSAM` to the absolute path of the local checkpoint and run `python -m pytest -q -s tests/test_segmentation_cancellation.py::test_stop_with_local_cpsam_checkpoint`.
6. Follow [INST-04](docs/audit-followup.md#inst-04--windows-workstation-pending) on Windows at 100% and 150% display scaling. Compare the saved-mask results with macOS. Record the revision, OS, device, scaling, and outcome for each workstation.

## Open issue for ASSOC-01

In Nuclear–Cytoplasmic **Quantification**, filter **Matched** and click a nucleus
in the viewer. Enter **Manual Association Review** and choose a different
nucleus in the **Nuclear object** list while the dashboard stays open.
On `cbf1425`, the Linux offscreen replay changed the review object from #7 to
#2 while the dashboard details and **Selected Mask** still showed #7. Verify
on macOS. The two readouts should update to the same session and ID as the
review object and show that object's candidate metrics.
