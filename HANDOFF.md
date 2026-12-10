# NuCytoSeg audit handoff

Native verification is open for saved-project recovery, mask inspection, and density measurements. The recovery fix is in `d23ac72` on `feature/nucytoseg-qt6-shell`.

## Files in this documentation update

- `AGENTS.md` — contributor guide.
- `HANDOFF.md` — workstation checks and acceptance criteria.

## Decisions that govern verification

- Use a copy of the audit project. Compare the same saved masks and calibration on both platforms. Identify each mask by source session and label ID because different sessions can reuse an ID.
- An outdated component retains its last executed thresholds. Recalculation uses the configured thresholds and should mark the component **Current**.
- Both measured densities use the same count and effective volume. Density per (100 µm)³ equals density per mm³ × 0.001. Zero effective volume makes both values unavailable.

## Next steps

1. On the Mac, activate the working NuCytoSeg environment. Update the audit checkout, record its revision and working-tree status, and launch the app.

   ```sh
   cd "/Users/nikollas/Documents/2_NuclearAppSeg_paper/nuclear_segmentation_app_audit" &&
   git switch feature/nucytoseg-qt6-shell &&
   git pull --ff-only origin feature/nucytoseg-qt6-shell &&
   git rev-parse --short HEAD &&
   git status --short &&
   QT_API=pyqt6 PYTHONPATH=src python -B -m nuclear_segmentation.desktop
   ```

2. Open a copy of the affected project. In Multi-marker, choose **Resolve Component Associations**. Check the executed and configured thresholds, let matching finish, and confirm the component is **Current** with the configured values.
3. Run [Native replay, steps 1–6](docs/audit-followup.md#native-replay) on the Mac. Record the selected mask IDs, candidate overlaps, and measured densities for comparison.
4. Follow **INST-03** in the [audit report](docs/audit-followup.md) with a fresh macOS Python 3.12 environment. Verify Cocoa startup, image and label rendering, and inference on CPU and the intended device. Set `NUCYTOSEG_TEST_CPSAM` to the absolute path of the local checkpoint and run `python -m pytest -q -s tests/test_segmentation_cancellation.py::test_stop_with_local_cpsam_checkpoint`.
5. Follow **INST-04** on Windows at 100% and 150% display scaling. Compare the saved-mask results with step 3. Record the revision, OS, device, scaling, and outcome for each workstation in the [audit report](docs/audit-followup.md).
