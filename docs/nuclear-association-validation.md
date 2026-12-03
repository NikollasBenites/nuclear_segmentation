# Nuclear association implementation and validation

## Repository and scope

The supplied checkout was clean on `work` at `2fed532`. The local development branch was at `48ba8bc`. A read-only remote check and fast-forward established `6cdc94323ce3e082b9e51ab9479851448cdd95cc` as the implementation baseline on `feature/nucytoseg-qt6-shell`. The implementation commits are `0ee4117` (calibrated sparse matching) and `a450cd9` (desktop, state, persistence, export and integration tests). Commit `13c081d` adds session identifiers to exported table rows and exercises interrupted saves and source relocation. Validation used a detached baseline checkout. All development commits are local.

## Files and boundaries

| Area | Added files | Updated files |
| --- | --- | --- |
| Engine | `nuclear_matching.py` | `label_geometry.py`, `automatic_matching.py` |
| Session ownership, validity and worker | `nuclear_pairs.py` | `project_state.py`, `matching_pair.py`, `matching_execution.py` |
| Desktop and viewer | `nuclear_panel.py`, `nuclear_explorer.py` | `desktop_window.py`, `analysis_objectives.py`, `interface_profiles.py`, `results_workspace.py`, `workflow_assistant.py`, `workflow_progress.py` |
| Scientific export and checkpoints | `nuclear_quantification.py`, `nuclear_checkpoint.py` | `image_export_workspace.py`, `native_project.py` |
| Validation | `tests/test_nuclear_matching.py`, `tests/test_nuclear_pairs.py`, `tests/test_nuclear_panel.py` | |
| Documentation | `docs/nuclear-association.md`, this report | `README.md` |

Application modules in the table are under `src/nuclear_segmentation/`. The nuclear–cytoplasmic algorithm uses the extracted sparse intersection utility through its existing interface. The nuclear workflows also share the retained-mask validator, Qt thread lifecycle, session-owned edit transactions and export worker. Pair identities, scientific results and decisions remain independently owned.

## Automated and desktop verification

The configured Linux Python 3.12.14 environment provided NumPy 2.5.4, PyQt6 6.11.0, napari 0.10.0 and pytest 9.2.0. Runs used Xorg and software OpenGL. The baseline ran as one process. The final suite ran in groups to release Qt and OpenGL state between groups.

| Verification | Result |
| --- | --- |
| Baseline, 590 tests | 588 passed, 2 failed, 13 additional scientific subtests passed |
| Final, 606 distinct tests, including repeat runs of two complete groups | 605 passed, 1 failed, 13 additional scientific subtests passed |
| New nuclear association cases | All 16 passed |

The baseline failures were the two 320-pixel cases of `test_scientific_dropdowns_fit_panel_and_long_popup_options`. They passed when rerun separately and in the final grouped suite. The remaining final failure was `test_matching_type_and_slider_at_narrow_and_wide_sizes`. Its sampling spin box reported 9 pt against an expected 14 pt. The same assertion reproduced on the untouched baseline in a fresh test process.

One keyboard-focus assertion failed with multiple Qt processes sharing the display. Its complete 117-test group passed on a dedicated X display. One grouped process segfaulted inside the existing image display panel while constructing a subsequent desktop window. The complete 73-test group passed in a fresh process, and 12 consecutive real desktop open/context-switch/close cycles succeeded. The cause of the one native crash remains undetermined. These totals count each test once. Existing test assertions were preserved.

* The engine cases exercised mixed label identities, large unsigned IDs, calibrated centroids, physical and fractional overlap, empty populations, score ties, competing objects, optional constraints, cancellation and inclusive thresholds.
* Project tests exercised selective invalidation, crop inclusion, session role and channel eligibility, stale completions, review provenance, alternative candidates, one-to-one reviewed decisions, density eligibility and fluorescence intensity summaries.
* A real embedded canvas exercised reference-first and target-first navigation, direct picking, isolation, metric and class filtering, independent layer ownership, modality switching, target editing and safe shutdown. The rendered workflow also passed at 150% scaling.
* A separate Python environment with both Cellpose and PyTorch absent started the normal desktop at 1024 × 680 and 150% scaling, displayed the nuclear matching page and closed successfully. The numerical engine and real-canvas workflow also passed in that environment.
* The native-project integration saved a v2 project containing a nuclear–cytoplasmic match, promoted it in place to v3, and reopened it after relocating the original acquisition. Both ordered nuclear pairs, an explicit review comment, the original nuclear–cytoplasmic result and the quantification/export path survived. Existing v1/v2 checkpoint tests exercised older projects. A simulated interruption after manifest promotion checked that the previous archive remained readable.
* A synthetic Linux run used two 96 × 512 × 512 uint32 volumes (192 MiB of input), 12,288 objects per side and 12,288 intersecting pairs. Every object matched its shifted counterpart with IoU 0.8 and a 0.5 µm centroid displacement. The engine took 2.82 seconds and raised process peak RSS by 34.8 MiB beyond the input setup on this host.

## Interpretation and remaining validation

The overlap engine requires a shared calibrated grid and at least one common voxel. The starting IoU of 0.25 is an exploratory setting. The default ambiguity gap keeps all qualifying targets and one-to-one enforcement withholds contested assignments. Density additionally requires the existing eligible reference count and effective sampling volume. Matching and intensity summaries alone do not establish marker expression.

Native macOS and Windows rendering, platform-specific driver behavior, and performance on representative production acquisitions require local validation. The synthetic measurements establish implementation behavior and do not validate biological accuracy or threshold choice for a particular marker.

For manual acceptance, open two measured nuclear sessions, run a pair, inspect both sides, review an alternative, and edit a target object through Proofreading. Verify the other session's masks, remeasure the edited session, rerun, inspect stale review history, then save, reopen and export. For Phase 2, join validated pairs by common reference session, label and compatible revision, with an explicit counting population for each combined statistic. The scientific definitions, controls, export columns and native format are described in the [workflow guide](nuclear-association.md).
