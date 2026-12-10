# NuCytoSeg audit handoff

Resume the audit on `feature/nucytoseg-qt6-shell`. Mask population isolation,
dashboard picking, and measured density per 100 µm cube landed in `cbf1425`.
Saved-project recovery for outdated Multi-marker components landed in `d23ac72`.
The next macOS check is the Retained and Excluded mask display and picking retest,
followed by **EDIT-01** on a project copy. Native checks for association inspection,
density, and saved-project recovery are also open.

## Audit references

- The [contributor guide](AGENTS.md) covers the repository and test conventions.
- The [audit report](docs/audit-followup.md#native-replay) contains the detailed native replay.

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
