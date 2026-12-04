# Association dashboard validation

## Native Linux screenshots

The desktop was rendered with PyQt6 and napari under Linux/Xorg with software OpenGL.
The screenshots use deterministic, synthetic acquisitions and masks.

- [Nuclear–Cytoplasmic, Automatic, expanded Results in Dark theme](association-dashboards/nuc-cyto-automatic.png)
- [Nuclear–Nuclear, Automatic, expanded Results in Light theme](association-dashboards/nuc-nuc-automatic.png)
- [Nuclear–Nuclear, partially Reviewed, detached Results in Light theme](association-dashboards/nuc-nuc-reviewed.png)
- [Fluorescence ratio histogram in Quality Control](association-dashboards/fluorescence-ratio-qc.png)

The native audit exercised normal and 150% Qt scale, 1024 × 680 window dimensions,
expanded and detached Results, long session names, a partially reviewed population,
and the 2D/3D opacity transition. macOS and Windows native rendering remain untested.

## Automated results

The 640-test Linux regression suite was run in six groups. After focused reruns,
637 tests passed. Three remaining GUI assertions also failed at the starting
commit `2ffcec7`. They cover two narrow preprocessing dropdown cases and the sampling-control
font assertion. Two additional preprocessing popup assertions at 150% scale
also reproduced on the starting commit with the virtual display dimensions.

The full parallel run exceeded the original test deadline while the export worker
produced the expanded figure package. The focused run passed with a 30-second
worker deadline. Two legacy live-plot timer assertions passed when rerun separately.

Focused coverage exercises numerical validity, same-mask and paired-mask measurements,
repeated targets, reviewed and stale decisions, native save and reopen, display-name
changes, background correction, histogram selections, CSV and JSON agreement,
PNG and SVG figures, and association-class TIFF memberships and instance labels.

## Changed files

All source paths below are relative to `src/nuclear_segmentation`.

| Work | Files |
| --- | --- |
| Shared and modality-specific dashboards | `association_dashboard.py` (new), `design_system.py`, `nuclear_dashboard.py`, `quantification_dashboard.py`, `results_workspace.py` |
| Viewer defaults and population inspection | `desktop_window.py`, `filtering_workspace.py`, `matching_panel.py`, `nuclear_explorer.py`, `nuclear_panel.py`, `segmentation_execution.py` |
| Fluorescence ratio, QC and exports | `nuclear_fluorescence_ratio.py` (new), `nuclear_ratio_panel.py` (new), `nuclear_ratio_plots.py` (new), `nuclear_matching_plots.py`, `nuclear_qc.py`, `nuclear_quantification.py` |
| Native project and channel identity | `native_project.py`, `nuclear_checkpoint.py`, `nuclear_pairs.py`, `project_state.py` |
| Automated tests | `tests/test_nuclear_fluorescence_ratio.py` (new), `tests/test_contextual_dashboard.py`, `tests/test_matching_pair.py`, `tests/test_nuclear_panel.py`, `tests/test_nuclear_refinement.py`, `tests/test_phase_3f1_refinements.py`, `tests/test_session_validity.py` |
| Documentation | `README.md`, `docs/nuclear-association.md`, `docs/association-dashboard-validation.md` (new), four new screenshots under `docs/association-dashboards` |
