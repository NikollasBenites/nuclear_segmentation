# Association refinement and multi-marker implementation report

## Revisions and scope

The supplied workspace was clean on `work` at `2fed532`. The local development branch was at `48ba8bc`. Fetching the requested branch and fast-forwarding it established the implementation baseline at `80b72b3ef3759df8375c6b4cce3e0bd92d235cf7` on `feature/nucytoseg-qt6-shell`. Phase 1B is `74817511f066e536947373778f08bcb8cb21c17d`. The Phase 2 commit contains this report. Both commits are local.

The initial audit covered the nuclear pair registry and worker, retained-mask/grid checks, the single selected cytoplasmic result and project-wide pair-keyed review history, geometry handoff, both native checkpoint validators, the QC workspace and the existing dashboard components. Both scientific classifiers and their defaults remain in their existing modules.

## Implementation and file inventory

Application names in this table refer to `src/nuclear_segmentation/`.

| Stage | Added | Modified |
| --- | --- | --- |
| Phase 1B | `nuclear_matching_plots.py`, `nuclear_qc.py`, `nuclear_dashboard.py`, `tests/test_nuclear_refinement.py`, `docs/nuclear-refinement.md` | `desktop_window.py`, `results_workspace.py`, `nuclear_panel.py`, `nuclear_explorer.py`, `matching_explorer.py`, `candidate_explorer.py`, `nuclear_quantification.py`, `ui_icons.py`, `README.md` |
| Phase 2 domain and persistence | `multi_association.py`, `multi_checkpoint.py`, `multi_quantification.py`, `multi_export.py` | `project_state.py`, `matching_pair.py`, `association_review.py`, `native_project.py`, `nuclear_quantification.py`, `image_export_workspace.py` |
| Phase 2 desktop | `multi_panel.py`, `multi_explorer.py`, `multi_plots.py`, `multi_tables.py` | `desktop_window.py`, `analysis_objectives.py`, `interface_profiles.py`, `results_workspace.py`, `matching_panel.py`, `workflow_progress.py`, `workflow_assistant.py`, `model_selector.py`, `nuclear_matching_plots.py`, `nuclear_qc.py` |
| Phase 2 tests and documentation | `tests/test_multi_association.py`, `docs/multi-marker-association.md`, `docs/association-refinement-validation.md` | `tests/test_cellpose_model_selector.py`, `README.md` |

The nuclear QC selector provides classification proportions, grouped nuclear-volume histograms and ECDFs, per-object link counts, ranked IoU, decision space, accepted reference-versus-target volume plots, reciprocal overlap, physical distance versus IoU and candidate metric histograms. The original two-metric overview remains available. The selected plot, data, thresholds and preferences use the same captured pair. The dashboard shares the responsive metric-card design, distinguishes both outcome views, and uses temporary viewer layers for population inspection. The existing reference counting rule controls density.

The common-reference integration layer consumes current pair results. It validates session identity, retained membership, revisions, grid and buffer ownership. The cytoplasmic archive holds sparse outcomes for previously calculated pairs and shares the existing review history. The integrated table includes incomplete components and preserves exact label IDs. Native v4 saves the target set, stable component IDs, validity and preferences. Restore validates sparse pair evidence and recreates integrated views. Export includes reference, relationship, count and intensity CSVs, sparse evidence and settings JSON, and PNG/SVG figures.

Integrated graphs show per-target states, observed combinations, reference volume histograms and ECDFs, marker intensities, compatible paired reference-mask intensities, per-target candidate metrics and review completeness. The combination matrix and dashboard show up to 20 frequent observed patterns together. The graphs can select a single observed pattern, and exports include them all.

## Test environment and evidence

Linux, Python 3.12.14, Qt/PyQt6 6.11, qtpy 2.4.3, napari 0.10.0, NumPy 2.5.4, Matplotlib 3.11.2 and pytest 9.2.0. Desktop tests used Xorg with software OpenGL. The initial offscreen launch hit a read-only napari cache during collection. The numerical and desktop baseline below used a writable cache and the dedicated X display. A second Python environment shared the GUI/scientific dependencies and excluded Cellpose and PyTorch. No application dependencies changed.

| Check | Observed result |
| --- | --- |
| Untouched baseline | 604 passed, 2 failed, plus 13 passing subtests. Both failures were the 320-pixel dropdown layout cases in `test_desktop_shell.py`. |
| Phase 1B gate | 77 existing association, review, quantification, checkpoint, export and graph tests passed. All 13 nuclear pair, desktop and refinement cases passed together in the lightweight environment. The counts overlap. |
| Phase 1B high DPI | 58 passed and one layout-restore assertion failed at 150%. The same test failed independently at the untouched revision. |
| Complete final regression, run in file groups | 619 passed, one failed, plus 13 passing subtests. The failure was `test_matching_type_and_slider_at_narrow_and_wide_sizes`. Under the isolated Qt setup, the sampling spin box reported 9 pt while the application requested 14 pt. The same assertion reproduced at the original revision. Both original 320-pixel dropdown tests passed in the grouped run. |
| Phase 2 focused behavior | Synthetic tests exercise all four evaluable two-target patterns, empty and incompatible inputs, multiple cytoplasmic and nuclear targets, ambiguity, conflict, selectable reviewed alternatives, cancelled pair jobs, exact eligible density, intensity identity, selective geometry invalidation and stale integrated worker completions. |
| Native and GUI | Desktop tests exercise both session-creation outcomes, card clicks, filter reset, pair switching, real napari picking and shared-memory mask layers, edit handoff, detached graph infrastructure, component worker execution, export and native restore. Legacy v1/v2/v3 paths run in the same regression suite as the new v4 path. |

The full run and the grouped runs use different process lifetimes, which affect Qt layout state. The layout failures reported above are distinct. During final validation, a model-discovery completion arrived after Qt had destroyed its signal object. The worker now discards that completion. The new regression case and all 42 other tests in its group passed, and the process exited normally.

The full New Session label fits beside the active-session selector at 1024 × 680 with 150% scaling. The rendered header, real canvas selection and editing handoff passed a dedicated repeat. The session button opens the existing Project Panel dialog.

The native and association regression group passed all 64 cases in the environment without Cellpose or PyTorch. A second overlapping group of 19 passed with 150% Qt scaling. A rendered 1024 × 680 dark-theme session used a common reference, a second nuclear marker and a cytoplasmic compartment. The detached combination figure displayed two axes and counted the two reference nuclei once each. Numerical render tests also use sparse, empty and missing-candidate data.

For a local repeat, use the project's existing test environment, a writable napari cache and a display with OpenGL. Run `python -m pytest -q` from the repository root. Set `QT_SCALE_FACTOR=1.5` to repeat the high-DPI checks. For a focused existing-mask check, run `python -m pytest -q tests/test_nuclear_pairs.py tests/test_nuclear_refinement.py tests/test_nuclear_panel.py tests/test_multi_association.py`.

## Performance and remaining validation

A synthetic integration benchmark used three Z planes on a 192 × 256 grid, 3,072 retained reference nuclei, two nuclear targets, two cytoplasmic targets and 12,288 candidate edges. After pair matching, input capture took 0.006 s and integrated projection took 0.025 s. Process peak RSS rose 8.5 MiB during projection. These measurements exclude pair matching, GUI painting and I/O. The large-projection worker checks its dependency key before publishing. Tables read individual cells from sparse records, plots render on selection, and viewer layers share segmentation storage. Pattern cardinality, review history and candidates still affect memory and latency.

Native macOS and Windows rendering, production acquisition sizes and biological threshold selection need local validation. An associated segmentation supplies spatial evidence only. The optional containment bound can identify a violation of expected containment inside one reference mask. A zero bound leaves the spatial relationship open.

## Manual acceptance

1. Open a calibrated acquisition with independent reference, nuclear and cytoplasmic masks. At 1024 × 680, create a session from the header. Check the role, channel, active session and Segmentation destination. Cancel a second creation and check that the active session and pair results persist.
2. In nuclear QC compare the best and second-best eligible scores with the candidate table. Check a tie, a single qualifying candidate and a reference with zero intersections. Switch histogram normalization and layout. Review an alternative and check the accepted-volume plot and unique target counts.
3. On the nuclear dashboard inspect a class card, restore the full population, then switch ordered pairs. Change a scientific threshold and confirm the old graph clears. Inspect absolute values in the exported observation CSV and vector figure.
4. Select one common reference and at least two distinct targets in Multi-marker Association. Run missing components. Switch between Automatic and Reviewed, inspect two combined target conditions and check the wide and normalized tables. Verify the source session before editing an individual mask.
5. Edit and remeasure one target. Check that the other component stays current and that incomplete evidence has its own status. Recalculate, revisit stale decisions and verify density against the eligible reference count and effective mm³.
6. Save, close and reopen a copy of the project. Compare association IDs, component histories, target order, graph settings and exported tables. Repeat at native DPI on macOS and Windows and compare representative acquisition performance with the synthetic observations.
