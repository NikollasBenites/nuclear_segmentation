# NuCytoSeg audit follow-up through ASSOC-03 and Mask Review

Work started at `d98258f072ef71c031725f6b99596d06c7ba1a7f` on `NikollasBenites/nuclear_segmentation`, branch `feature/nucytoseg-qt6-shell`. The filled checklist records an earlier macOS run on `99fbe19`. Its population counts and object IDs below are reference observations from that run.

To replay the delivered patch on another machine, place `NuCytoSeg-audit-followup.patch` beside a clean checkout at the starting revision. From inside the checkout, run `git apply --check ../NuCytoSeg-audit-followup.patch`, then `git apply ../NuCytoSeg-audit-followup.patch`.

## Changes and verification

| Area | Files under `src/nuclear_segmentation/` | Checks |
| --- | --- | --- |
| Mask Review | `session_display.py`, `mask_selection.py`, `selected_mask_panel.py`, `desktop_window.py` | On the starting revision, switching to Excluded, toggling Live filtered masks through Layers, and refreshing left both mask layers visible. The regression uses two IDs on one Z plane. It checks both card orders across selection and reset, a late visibility event, active image selection, highlight, background, dragging and restoration of the previous display. A second geometry uses a committed edit with a different excluded ID. A rendered Qt test sends mouse clicks to the embedded canvas. |
| Nuclear–Cytoplasmic | `matching_panel.py`, `association_panel.py`, `association_display.py`, `quantification_dashboard.py` | Both roles are selectable at the same voxel. The dashboard identifies the owner and displays candidate overlaps. Tests exercise docked and detached review handoffs, a shared target still eligible after a class change, an empty filter, role visibility, exact isolation, classification list fallback, Settings and explicit table actions. |
| Nuclear–Nuclear | `nuclear_explorer.py`, `nuclear_dashboard.py`, `nuclear_panel.py`, `results_workspace.py` | Reference and target can both have ID 7. Switching the preferred visible layer disambiguates them. A sorted evidence row resolves its object and candidate metrics. An unlinked object clears those metrics. The dashboard explains outcome colors and viewer role colors. |
| Multi-marker | `multi_explorer.py`, `multi_panel.py` | A common reference and two targets share numeric IDs. Picking each owner exposes the reference, target-specific outcomes, candidates and available overlap metrics. Review retains the filtered population. Tests also exercise a hidden layer and an empty filter. |
| Density | `quantification_dashboard.py` | The dashboard reads the counting record's measured density in both units. The tests recalculate filters for positive density, zero eligible nuclei with positive volume and zero effective volume. Nominal-thickness-corrected density has a separate label. |

`tests/test_audit_inspection.py` contains the follow-up regressions. One test clicks the rendered canvas through Qt for both roles in each pairwise dashboard and all three sessions in a multi-marker association. Their masks overlap and have the same numeric ID. `tests/test_workflow_recovery.py` checks that the shared explorer registers its click handler once. Scientific calculations and the project file format use the existing implementations.

### Automated replay

**169 distinct cases passed and one was skipped**, counting each case once across the suite and its focused reruns. The skip was the timed test with a production CPSAM checkpoint. This workspace had no local checkpoint for it. An initial Settings test read the layer before using Show Pair Masks. The corrected test opens the layers, changes the Settings control and checks the rendered layer opacity.

The Linux environment used Python 3.12.14, PyQt6 6.11.0, Qt 6.11.2, napari 0.10.0, Cellpose 4.2.1.1 and PyTorch 2.9.1 on CPU. The canvas checks used an X11 display and software OpenGL. Calibration Source fit at panel widths of 320 and 500 logical pixels. The suite also exercises discarding a replacement Z preview after reopening a project, Basic and Advanced visibility, saving and reopening a zero-object result, and cancellation inside Cellpose's 3D batch loop with an instrumented CPU network.

From the patched checkout with the GUI and test dependencies installed, run the following on a desktop with an OpenGL-capable Qt display. The two keyboard-focus cases were run separately under Qt's offscreen platform in the Linux environment.

```sh
python -m pytest -q -ra \
  tests/test_audit_inspection.py tests/test_workflow_recovery.py \
  tests/test_mask_review_gui.py tests/test_contextual_dashboard.py \
  tests/test_matching_navigation.py tests/test_matching_explorer.py \
  tests/test_orthogonal_mask_selection.py tests/test_nuclear_panel.py \
  tests/test_multi_association.py tests/test_unified_review.py \
  tests/test_association_checkpoint.py tests/test_association_review.py \
  tests/test_nuclear_refinement.py tests/test_results_workspace.py \
  tests/test_phase_3f_appearance.py tests/test_phase_3f1_refinements.py \
  tests/test_project_export.py tests/test_z_boundaries.py \
  tests/test_interface_profiles.py tests/test_segmentation_cancellation.py \
  tests/test_session_isolation.py::test_replacement_preview_discard_and_idempotent_apply \
  tests/test_native_project.py::test_zero_object_rerun_replaces_old_result_and_reopens \
  tests/test_desktop_normalization.py::test_basic_normalization_uses_automatic_input_and_preserves_advanced_selection \
  tests/test_native_gui_audit.py::test_calibration_source_grows_with_wrapped_text
```

## Native replay

Use a copy of the audit project and the patched source on each workstation. Record the source revision and whether the checkout includes local changes. Retain the original project for comparison.

1. **Population isolation.** In Session Analysis → Mask Review → Filtering, use a Z plane containing a retained and an excluded DAPI nucleus. Note both IDs, the active layer and current visibility and opacity. Click Retained masks, then Excluded masks. Try to turn Live filtered masks back on via Layers, activate the fluorescence image, change Z and return. Only the excluded population should be visible and pickable in the second view. Plain-click both known locations and background. Check the highlight and Selected Mask session, layer and ID. Pan by dragging and toggle an annotation and the image independently. Click the active card again and compare the restored display. Repeat after committing a geometry edit and measuring again. The historical example reported 1,163 retained and 249 excluded of 1,412 measured DAPI masks.
2. **Pairwise dashboards.** Open a measured Nuclear–Cytoplasmic or Nuclear–Nuclear pair in Association Analysis → Quantification. Click a nonempty class in the dashboard. Find an overlap, select the reference layer in Layers, click it, then repeat with the other layer active. Compare role, session, ID, candidates, shared voxels, fractions and IoU with the underlying evidence. Hide the preferred layer and repeat. The other visible layer may be selected where the two overlap. A background click should clear the inspected mask. Repeat with an empty filter and drag across the masks to pan. Open Manual Review from the dashboard. Check the filter, selected object, dashboard visibility and panel disclosure. Repeat after detaching the dashboard. Change a source and confirm the previous result and its candidate metrics clear.
3. **Nuclear evidence.** In Measurements → Association evidence, sort by Label, select DAPI #251 and inspect its Sox #41 candidate if the original project contains that pair. The audit expected 1,061 shared voxels and IoU 0.731. Reverse the sort, select a row without a relationship, then select a target row with a relationship. Compare the explorer's role, ID and metrics after each selection. Check the Nuclear–Nuclear dashboard legend against the role colors under Mask appearance.
4. **Multi-marker.** Open a current common-reference association with two measured targets. Select a pattern in the dashboard. Use the explorer's population selector to disambiguate overlapping masks, then pick the reference and each target in turn. Confirm each displayed target outcome and candidate ID against the corresponding component. Enter Manual Review, verify the same selection and filter, and repeat with a hidden target and an empty pattern.
5. **Matching and manual review.** With Results / Preview collapsed, click MATCH, AMBIGUOUS, NO_MATCH and a reason card. Repeat with the panel expanded. Verify the displayed population and panel state each time. Click Open Objects Table and Open Candidates Table with the panel collapsed. Open Association display → Settings, change opacity, mask style and a highlight setting, then save and reopen the project and compare the values. In Manual Association Review, change Automatic classification once with the current nucleus eligible and once with it ineligible. Expect the same ID, then the first eligible ID. Select an empty list and check the message. With both review layers visible, select a nucleus with several candidates, choose one target and enable Isolate selected nucleus and target. Inspect both layers for exactly those IDs.
6. **Counting and earlier findings.** In Session Analysis → Quantification Dashboard, compare measured values with the Nuclear Density panel. At positive effective volume, density per 100 µm cube equals density per mm³ multiplied by 0.001. Set filters to exclude every nucleus and verify both measured figures are zero. Set guard depth to eliminate all effective planes and verify both are unavailable. With long calibration metadata, resize the context panel to roughly 320 and 500 logical pixels and read the last word of Source. In Advanced, change Input Normalization and segmentation Advanced Parameters, switch to Basic, then return to Advanced and verify visibility and retained values. Apply Z correction on a channel, change its settings, create and discard the replacement preview, and compare the Applied settings. Run a negative control, save and reopen the zero-mask result. Start another segmentation with a local checkpoint, wait for active inference, press Stop and check that the prior completed result remains and a new run succeeds.

### INST-03 · fresh macOS Cocoa startup pending

On the Mac, use a fresh Python 3.12 environment in the patched checkout. Record OS version, architecture, display scaling, cached model status and the intended device. Run the standalone Qt check and the application from the same activated shell. Keep both terminal logs.

```sh
python3.12 -m venv .venv-audit-followup
source .venv-audit-followup/bin/activate
python -m pip install ".[gui,segmentation,test]"
python -m pip check
QT_DEBUG_PLUGINS=1 python -c 'from PyQt6.QtWidgets import QApplication; app = QApplication([]); print(app.platformName())' 2>&1 | tee qt-standalone.log
QT_DEBUG_PLUGINS=1 nucytoseg 2>&1 | tee qt-app.log
```

Look for `cocoa` in the standalone output. Verify Welcome, a rendered image and labels, then complete a small CPU run and a run on the intended device. Record the device from the run record. If startup fails, retain the first plugin loader error and its library path. Launch the same patched checkout with the existing working environment and compare the two logs. For the timed active-inference test, set `NUCYTOSEG_TEST_CPSAM` to the absolute path of the local checkpoint and run `python -m pytest -q -s tests/test_segmentation_cancellation.py::test_stop_with_local_cpsam_checkpoint`.

### INST-04 · Windows workstation pending

In PowerShell in the patched checkout, run the following. Record Windows version, GPU, driver, PyTorch build and actual inference device.

```powershell
py -3.12 -m venv .venv-audit-followup
.\.venv-audit-followup\Scripts\python.exe -m pip install ".[gui,segmentation,test]"
.\.venv-audit-followup\Scripts\python.exe -m pip check
.\.venv-audit-followup\Scripts\nucytoseg.exe
```

Repeat steps 1–6 at 100% and 150% display scaling. Use the same acquisition, calibration, model and settings as on the Mac. Record segmentation counts and any label differences. Reopen the same saved masks on both machines and compare retained and excluded IDs, association candidates, shared voxels and measured densities.
