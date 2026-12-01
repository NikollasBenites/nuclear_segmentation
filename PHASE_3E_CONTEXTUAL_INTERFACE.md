# Phase 3E contextual interface

Development started at `ddfd4c4c3ddbf135b9f370df87c1c343443c3530` on `feature/nucytoseg-qt6-shell`. The session isolation implementation is `dfe3cf8f1b0f50158d684ba55c39b77618ff58f7`. The validated scientific reference is `0a5aa3d595fb573f9950bebcf6e80541c847676c`. The protected `main` reference is `2fed532706aa56122fe7091586722d643fc189b7`.

## Context and navigation

The header offers Session Analysis and Association Analysis. The stored scientific role of the active session determines Nuclear Analysis or Cytoplasmic Analysis. The header identifies the source channel and session or ordered pair. Acquisition channel names remain display data. Select a session in the header to return to Session Analysis. Open Manage Project Sessions from Session Pair to reach the shared project controls.

| Nuclear or Cytoplasmic Analysis | Association Analysis |
| --- | --- |
| Project | Session Pair |
| Preprocessing | Automatic Matching |
| Segmentation | Association Review |
| Mask Review | Quantification |
| Proofreading | Quality Control |
| Quantification | Export |
| Quality Control | |
| Export | |

Both profiles show the same stages in a given context. All stages can be opened before their inputs are ready. Scientific execution actions retain their original checks. The geometry transaction keeps its existing navigation and session lock until Save or Discard. Matching and manual review can hand off an identified mask to the owning session's Proofreading stage. Return to Association Analysis restores the pair and its previous association stage. Current mask selection and calibration remain shared between the main viewer and Orthogonal Views. Cytoplasmic Orthogonal Views can display a user-selected, current, reviewed nuclear ROI and its Z boundaries. The overlay identifies the nuclear owner. Cytoplasmic retention continues to use the cytoplasmic session's published measurement record.

## Control inventory and profiles

Essential controls, scientific prerequisites, safety confirmations, stale-result messages, and validity indicators remain available in both profiles. Basic folds secondary controls into expandable sections and gives priority to compact quantification. Advanced opens or exposes detailed results and diagnostic controls. Changing profile switches disclosure and retains values configured for the next execution or recorded by a previous execution.

| Region | Essential controls | Advanced or secondary controls | Applicable context |
| --- | --- | --- | --- |
| Header, Project and workspace | Import and reopen, channel identity, active session, creation and source change, calibration, context, profile and theme | Image provenance, saved layouts and workspace presets | Project controls shared via Session Analysis. Theme, profile, panels and layout are presentation preferences in all contexts. |
| Preprocessing | Shared crop, image projection, correction channels and application routes, normalization mode and application, correction and crop warnings | Correction percentile, smoothing and gain limits, normalization reference geometry, Z diagnostic plots | Shared nuclear and cytoplasmic preprocessing. Normalization belongs to each session. |
| Segmentation | Source and readiness, Cellpose model, threshold, minimum size, run and completed results | Device, segmentation mode, stitch threshold, batching, flow smoothing, resampling, diameter and rescale | Nuclear and cytoplasmic sessions. Model selection stays visible, including custom models. |
| Mask Review | Measurements, morphology and channel intensity filters, retained counts, selection, orthogonal fluorescence inspection, and scientific validity | Selected-object details and visualization. Nuclear review also includes perinuclear controls, reviewed ROI, tissue boundaries, guard settings and counting information. | Nuclear and cytoplasmic sessions. ROI & Counting and perinuclear filters belong to Nuclear Analysis. The optional cytoplasmic nuclear reference is display-only. |
| Proofreading | Select and highlight, Start Editing, protect the selected scope, paint, erase, split, merge, remove, pause, undo, redo, save, discard and recalculate | Edit history, display options and object details | Both session roles. Protected previews, working IDs and selection safeguards share the existing geometry controller. |
| Session Pair and Automatic Matching | Pair selectors, compatibility, existing masks, run, progress and automatic classifications | Thresholds, candidate display filter, appearance and graph options | Association Analysis. Pair inputs use stable IDs. |
| Association Review | Evidence, candidate selection, manual decisions, comments and undo, geometry handoff | Display isolation, color and opacity controls, candidate and classification inspection | Association Analysis. Decision history stays owned by the ordered pair. |
| Quantification and lower Results / Preview | Dashboard, validity, counts, relevant tables and plot access | Sampling and exclusion details, provenance, named measurement summaries, matching histogram controls and comparison plots | All contexts. Sampling Summary is nuclear. Reviewed and automatic outcome views belong to the selected pair. |
| Export | Available scientific results, exact cytoplasmic measurement CSV and provenance, prepared multichannel image workflow, destination and worker status | Additional export outputs, profiles, matching and compartment components where applicable | Prepared fluorescence is shared. Matching export and coverage use Association Analysis and the nuclear-owner prerequisites. |
| Menus, dialogs and detached panels | File, View, Workspace, Tools and Help, confirmations, zoom, keyboard selection and Redock | Existing presets, portable project tools, scientific exchange, detached QC plots and detailed provenance | Controls retain their originating context. Panel size, theme, collapse and detachment are presentation state. |

A Basic user who has changed hidden Cellpose, Z correction or matching parameters sees **Custom advanced settings active** while the section is collapsed. Open the section to inspect the values. The collapsed Z Results summary stays anchored at the top beside its plots. The profile toggle leaves pending device, model, segmentation mode, batch, flow and scale settings and their executed counterparts intact. Z correction, normalization, filtering and matching options retain the same data and signals through disclosure.

## Workflow Assistant

Use the question-mark button or Help → Workflow Assistant. The assistant starts hidden in a new preference store. The expanded panel lists the current stage, session or pair, and tasks based on published prerequisites and validity. Optional inspection and proofreading remain available without setting completion flags. Collapse to keep progress, or hide the panel. Session creation opens Segmentation with the new role's initial instructions. The assistant preserves its previous expanded, collapsed or hidden state.

The assistant is an application-owned Qt widget anchored above the embedded canvas and aligned to its right edge. It occupies its own layout row and does not share the VisPy input surface. Expanded instructions scroll when space is limited. Collapsing the widget returns height to the canvas. The current implementation uses a single anchor. Physical input, display transitions and mixed-monitor behavior remain part of the native checklist.

## Dashboard and scientific sources

The lower Quantification Dashboard opens with Quantification. Selection of another results tab is remembered during the project session. Expand uses the existing results splitter. Detach and Redock move the same widget. Scientific data remains owned by the sessions and the existing matching controller.

| Display | Published source and units |
| --- | --- |
| Total masks | Segmentation publication, using the committed edited object count where available. |
| Retained and excluded masks | Current filtering publication. Excluded is the size of the measured population minus the retained count. Valid zero is displayed as zero. |
| Nuclear sampling volume and density | Nuclear quantification result. Stack and tissue ROI volumes are in µm³, the effective denominator is in mm³, and measured density is in nuclei/mm³. Advanced includes the published nominal-thickness correction in nuclei/(100 µm)³ and the original counting rule, planes and exclusions. |
| Object volume, morphology and intensity | Median of the published per-object columns indexed by current retained IDs. Volume uses µm³, intensity uses acquisition units and sphericity is dimensionless. Nuclear perinuclear summaries use recorded ring-positive fractions. Detailed values are in Measurements. Distribution plots use the established QC views. |
| Automatic association outcomes | Current result for the selected pair, including per-class counts, no-match reasons and multiple nuclei associated with a cytoplasmic object. |
| Reviewed association outcomes | Explicit current decisions and the existing review validity check, with unresolved and ambiguous outcomes shown in their corresponding interpretation. |
| Matched density and fraction | Existing matched quantification checks and metrics. The numerator is the count of nuclei assigned in the selected interpretation. The fraction uses the eligible nuclear population, and density uses the same reviewed effective nuclear sampling volume. A valid positive volume with zero matched nuclei yields a zero density. An empty eligible population has an undefined fraction. |
| Cytoplasmic volume fraction and compartment intensity | The existing explicit compartment inspection worker. Volume fraction reports retained cytoplasmic voxels over effective ROI voxels. Intensity uses the executed channel columns on eligible nuclear objects. The dashboard retains the inspection readout while the inspected inputs remain current. |

Pending, running, preliminary, failed, outdated and unavailable results have dedicated messages. A diagnosis for the pair can be current while its density is unavailable. Activate the pair's nuclear session explicitly to meet the existing ownership check. The dashboard treats missing values separately from measured zeros and never promotes stale values. Pair selection and browsing do not run matching.

The native format retains one automatic result and pair-scoped manual events. Both selectors use the same ordered IDs. Changing a pair with a stored automatic result requires confirmation. Accepting clears that automatic result under the established contract and keeps the decision history. Returning to an earlier pair therefore may require another explicit matching run. Before the first run, the existing checkpoint may omit exploratory pair selections. In both revisions, the first save of the synthetic specimen added an acquisition fingerprint and withdrew the in-memory automatic result. Reopening that checkpoint verified the fingerprint and restored the stored result.

## Preferences and compatibility

The settings store retains the Basic/Advanced profile, theme, and assistant visibility and collapse state. Stage, results-tab and subpage memory are keyed by the active session or ordered pair during the run. Existing layout snapshots continue to restore splitter and collapse state. A snapshot that marked Proofreading as manual review restores Association Review. Historical Matching objectives and Density preferences for matched density or volume fraction open Association Analysis. Other objective preferences open Session Analysis, where the stored session role governs the controls. The project format is unchanged.

## Validation

Implementation and regression revision `4b851dd87efdf813698205dbe82dceace23b1999`. It includes the contextual workspaces in `0f0da5d`, the focused regressions in `8a5c3fd` and the final refresh and compact Z Results adjustments.

The Linux runner used Debian 13, Python 3.12.14, PyQt6 6.11.0, Qt runtime 6.11.2, napari 0.10.0, Matplotlib 3.11.2, NumPy 2.5.4, and pytest 9.2.0 on Xorg/xcb with Mesa software OpenGL. Automated tests include deterministic segmentation publications and worker fixtures, actual Qt widgets and embedded napari input. Cellpose 4.2.1.1 was installed. Real Cellpose model inference and native macOS and Windows validation remain pending.

### Cross-revision scientific parity

Both desktop revisions reopened the same two checkpoints from the starting revision against identical source TIFFs. The comparison covered native scientific records, arrays, table contents, scientific revisions, settings and association history. It excluded session viewing preferences. A second Phase 3E snapshot after displaying both dashboard scopes and changing profiles matched the one taken on open.

| Checkpoint | Packed arrays | Matching SHA-256 |
| --- | ---: | --- |
| Saved full-resolution mask edit | 9 | `d2e423461edf0b2ac8a46527f7152ca7bd3d3f9ef64f8364473825a27b60e268` |
| Reviewed associations | 7 | `9f492eec4a59965ec2400826ccb55894489dedd1a4f71e9c1d8699fc8369cb85` |

Both revisions also reopened a shared, calibrated synthetic specimen with an accepted nuclear ROI and reviewed associations. Six scientific CSVs matched byte-for-byte, covering automatic classifications, sparse intersections, reviewed outcomes, both linked object tables and marker intensities. The three JSON exports matched after excluding the fresh export timestamps and the transient project UUID assigned on open. The session IDs, geometry and measurement revisions, manual decision timestamps, volume fraction, intensity definitions and matched density denominators matched. The shared specimen had 10 eligible nuclei in 4.54896 × 10⁻⁵ mm³, 10 automatic matches and 3 reviewed matches.

### Rendered evidence

The examples use deterministic masks and synthetic fluorescence in the real embedded viewer.

- [Nuclear dashboard with reviewed ROI and auxiliary sampling details](docs/phase-3e/nuclear-dashboard.png)
- [Cytoplasmic dashboard in Basic and Light at the minimum window size](docs/phase-3e/cytoplasmic-dashboard.png)
- [Selected Pair dashboard with the reviewed interpretation](docs/phase-3e/association-dashboard.png)
- [Cytoplasmic dashboard before segmentation at 150% in Light](docs/phase-3e/cytoplasmic-workspace.png)

### Regression gate

The starting revision passed the documented four-process partition on Xorg/xcb. The Phase 3E run uses the same test-file partition, including the new contextual dashboard cases.

| Fresh process | Starting revision | Phase 3E |
| --- | --- | --- |
| Ordinary modules before `test_matching_explorer.py` | 247 tests and 13 scientific subtests | 253 tests and 13 scientific subtests |
| Remaining ordinary modules | 273 tests | 273 tests |
| Workflow and workspace appearance | 12 tests | 12 tests |
| Live plots | 4 tests | 4 tests |
| **Complete gate** | **536 tests and 13 scientific subtests** | **542 tests and 13 scientific subtests** |

Both gates passed with zero failures and zero skips. [Fresh-process commands](PHASE_3_INTEGRATION.md#phase-3c-validation-evidence)

The focused 150% embedded-Qt run passed 23 tests with zero failures or skips. It included native popup sizing, compact Z Results, orthogonal navigation and protected brush input on the embedded canvas with the Workflow Assistant enabled. The added contextual tests cover both profiles by scientific context, independent assistant controls, pending and current dashboard results, pair replacement confirmation and history, the exact cytoplasmic table export, and project reopening.


The dashboard reads published tables by reference, computes retained measurement summaries when the table identity changes, and caches association summaries by published result, review events and quantification identity. Rendering performs no mask-volume scan. The existing compartment worker scans the effective geometry only after explicit inspection. On the 8 × 120 × 156 voxel synthetic pair, 30 repeated cached refreshes averaged about 0.34 ms per call on the Linux runner. This timing excludes the initial measurement, rendering and compartment inspection work. Large-stack timing and native GPU interaction remain on the checklist.

[Consolidated native validation](PHASE_3_NATIVE_VALIDATION.md)
