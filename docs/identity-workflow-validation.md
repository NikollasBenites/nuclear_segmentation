# Session identity, association management and Multi-marker validation

## Revisions and scope

Work started on `feature/nucytoseg-qt6-shell` at `2ef5d564138e5b1081e71e45364d4e22dfe7c16b` with a clean checkout and matching remote branch. The tested implementation ends at `09eab8196dfcbe6501a9e24794b6156e4a48d785` on the same branch. The final documentation commit follows it.

| Phase | Local commit | Change |
| --- | --- | --- |
| R1 | `94a5d3e` | Shared session and generated association labels, header renaming and scientific invariance |
| R2 | `b13a8ff` | Management dialog, names, deletion, review cleanup and compatible checkpoints |
| R3 | `e93e04d` | Readable path allocation, namespace validation, source tree and preview |
| R3 follow-up | `df46632` | Participant-name provenance and stale-plan detection for custom-named associations |
| R4 | `acf2063` | Component controls, return navigation, display conditions, combination tables and independent QC panels |
| R4 figure export | `919f76a` | Independent PNG, SVG, PDF and resolution preferences |
| Presentation follow-up | `74a13b9` | Scrollable export summary, role-label deduplication and narrow component controls |
| R2 compatibility follow-up | `09eab81` | Native v2/v3 primary-pair identity and display-name persistence |

## Implemented behavior

Session IDs and ordered pair identities own the evidence. Display names can change after segmentation. Shared labels suppress a channel that repeats the session name after case folding. Role, channel and ordinal distinguish duplicate session names. Manual association names survive participant renaming. Generated names follow the current ordered participants.

The manager uses the nuclear pair registry, archived cytoplasmic pair registry and integrated configurations. Deletion rechecks the selected record and its dependencies immediately before removal. For cytoplasmic review, the code replays surviving events and translates the decision indexes that each undo event references. Deleting a pair leaves a missing component in each dependent integrated configuration. Opening its matching controls explicitly can create a fresh, empty record. Deleting an integrated configuration keeps its component evidence. A native v4 manifest can store a version-two Multi-marker record with a missing dependency. A standalone primary pair keeps its v2 or v3 manifest and uses optional metadata on its existing checkpoint. The previous record format remains readable.

Export allocates source names across the full project before output selection. Examples include `Original_working.tif`, `Sox_raw.tif`, `Nuclear_to_Sox` and `Nuclear_to_Sox_and_gfp`. Two sources named Sox can receive `Sox` and `Sox_02`. A genuine source named `Sox_02` reserves that spelling. Canonically equivalent Unicode, case, unsafe characters and long stems use the same collision rules. Organized and simple exports share the resolved plan. Specialized package members keep their formats and internal identifiers. Each exported file remains indexed by relative path, size and SHA-256. A renamed participant invalidates a confirmed preview even when a custom association name keeps its directory path the same.

Setup lists every target. Matching exposes the pair's existing scientific controls, single-component execution, pending execution and recovery. Association Review provides reference-first inspection, target-specific review and simultaneous display conditions. Return navigation restores the originating selection and a compatible reference. Quantification uses the published common-reference result and lists every observed pattern. The two QC graph tabs have separate scientific options and Matplotlib toolbars. Each panel also remembers its own figure format and resolution. Both use the existing plot providers. Only the primary graph configuration supplies the integrated package figure. Optional containment estimates a lower bound inside the common reference.

## Scientific evidence

- Synthetic ordered pairs exercised direction, ambiguity, conflict, alternative review links, large label IDs, empty retained populations and stale evidence. Session renaming retained the same filtering result, matching evidence and reviews. A desktop assertion verified the integrated result object stayed the same across a rename.
- Four distinct reference nuclei with two targets produced four observed automatic patterns. Each contained one reference, a fraction of 0.25 and a density of 500/mm³ at a validated reference volume of 0.002 mm³. Changing the eligible IDs disabled density. The reviewed view retained the explicit unreviewed state. A separate case exercised three targets.
- Sparse pair data, shared cytoplasmic undo history, reversed nuclear pairs and checkpoint restoration were exercised. The native desktop test saved, relocated the input, reopened the project, cancelled a deletion, confirmed a deletion, saved again and reopened the integrated selection with its missing component.
- A native v4 checkpoint created before this work contained a version-one integrated record with no custom-name fields. The current desktop opened it with a relocated TIFF and recovered the original association ID, all three targets, the observed automatic pattern and the reviewed target link.
- The project export test compared the complete list of expected relative files with disk, read mask TIFFs back, checked the counted population and compared the density summary and full object CSV byte-for-byte with the established writer. Other focused tests checked original/prepared intensities, class masks, exchange reference integrity, profile migration and NGFF output.
- Closing a project while cytoplasmic review was active originally allowed a napari callback to republish an overlay during layer removal. The final code exits that workflow before clearing the viewer. The test continued through project reopening after this correction.
- The existing nuclear export regression exposed an unintended v2-to-v4 manifest promotion for a standalone cytoplasmic pair. The restored v2 path now has a disk round-trip assertion for its stable ID, custom name and current scientific evidence. Projects with stored nuclear pairs retain v3 when they have no independent Multi-marker archive.

## Test environment

The full suite ran with Qt offscreen in three disjoint file groups on Linux, using Python 3.12.14, PyQt6 6.11.0, napari 0.10.0, NumPy 2.5.4 and pytest 9.2.0. The separate lightweight environment ran X11 checks with software OpenGL, an Xorg virtual display, and the actual embedded napari canvas for the rendering tests. The disk-checkpoint fixture uses a test viewer and deterministic segmentation. Native-window validation here means Linux/X11 rendering on that virtual display.

| Run | Passed | Skipped | Failed | Scientific subtests passed |
| --- | ---: | ---: | ---: | ---: |
| Historical export report (prior environment) | 638 | 29 | 2 | 13 |
| Measured clean baseline at `2ef5d56` | 637 | 29 | 3 | 13 |
| Final implementation at `09eab81` | 647 | 29 | 3 | 13 |

The final run covered all 79 test modules. The following assertions failed at both the baseline and final revisions.

- `tests/test_desktop_shell.py::test_z_correction_sections_collapse_to_headers_and_expand_in_place`
- `tests/test_results_workspace.py::test_drag_layers_divider_and_restore_layout`
- `tests/test_sampling_controls.py::test_matching_type_and_slider_at_narrow_and_wide_sizes`

On X11 at 100% scaling, the divider and collapsed Z-correction assertions passed. The sampling font assertion still reported 9 pt against an expected 14 pt. The baseline Z-section failure accounts for the difference from the historical report.

| Focused check | Result |
| --- | --- |
| R1 naming and shell | 22 passed, 1 skipped, and the baseline offscreen divider failure |
| R2 association lifecycle, integrated analysis and checkpoints | 22 passed, 1 skipped. Three additional ownership and checkpoint cases passed together. |
| R3 export, profiles, class masks and NGFF at 150% X11 | 31 passed |
| Multi-marker, recovery and project export at 100% X11 | 27 passed |
| Rendered canvas, relocated checkpoint and complete package at 150% X11 | 3 passed |
| QC options, SVG export, Multi-marker and recovery at 150% X11 | 26 passed |
| Final sidebar, export, manager and recovery checks at 150% X11 | 23 passed in the recovery group and 16 passed in the Multi-marker group |
| Standalone v2/v3 compatibility, native projects and association persistence | 32 passed |
| Pre-change v4 project with version-one integrated record | 1 passed |

The focused groups overlap. Their counts are separate from the full-suite total. The rendering checks exercised 1024 × 680 light and 1440 × 900 dark layouts. A direct window capture exposed a clipped package name. After the adjustment, the export summary received its full wrapped height and the Multi-marker panel fit within the scroll viewport.

## Presentation and interoperability limits

Long target lists and wide observed-pattern tables can require scrolling. At compact widths, some existing header selectors shorten their displayed text. Their menus show the complete choices. Writer-defined package members such as `pair_<association-id>.json` retain their identity-based names. The containment figure describes only intersections inside the selected common reference. External syGlass operation and biological interpretation require separate validation.

## Repeat the acceptance checks

1. Open a calibrated test acquisition. Create at least two nuclear sessions and two targets, including cytoplasm. Segment, retain and measure known labels. Record the reference count, a few label IDs and the scientific density, if eligible.
2. Use the header pencil on a completed session. Give two sessions equivalent names. Check the session selector, association header, export sources and component rows. Verify the original masks, count and current results.
3. Create a nuclear pair in both directions, a cytoplasmic pair and an integrated selection with multiple targets. Open **Tools → Manage Associations**. Rename an association, then rename a participant. Clear the custom name to verify generated naming.
4. Open **Matching**. Inspect per-component thresholds. Open Settings and return. Run pending components. Open **Association Review**, choose a reference, apply conditions to two targets, review one relationship in its own workflow and return. Check the view, target, reference and conditions. Switch to Reviewed and check explicit unreviewed states.
5. Open Quantification. Inspect a marker row and an observed combination. Check the IDs on the canvas against the row and confirm the original denominator. In QC, pick different graph types and histogram settings in each tab. In Advanced Spatial Checks, choose two accepted targets and inspect the containment lower bound.
6. Open Project Export. Inspect complete values at a narrow width, expand the preview and export to a new directory. Compare relative paths with the manifest. Repeat with duplicate names and simple organization. Repeat with a wide window and both themes.
7. In the manager, cancel a pair deletion and confirm both directions remain. Delete one reviewed pair. Verify the reverse pair and an unrelated pair retain their evidence, and the integrated selection displays the missing component. Save and reopen. Delete the integrated configuration and verify its surviving components and sessions. Repeat from active review and confirm the viewer releases its evidence.
8. Repeat display checks on physical macOS and Windows hardware. Native external syGlass round trip, hardware GPU inference, large-acquisition throughput and visual inspection on physical high-DPI monitors remain open.

## Changed files

### New files

- `docs/association-management.md`
- `docs/identity-workflow-validation.md`
- `src/nuclear_segmentation/association_management.py`
- `src/nuclear_segmentation/association_manager_dialog.py`
- `src/nuclear_segmentation/display_names.py`
- `src/nuclear_segmentation/export_naming.py`
- `src/nuclear_segmentation/multi_components.py`
- `src/nuclear_segmentation/multi_graph_panel.py`
- `src/nuclear_segmentation/multi_summary_tables.py`
- `tests/test_association_management.py`
- `tests/test_export_naming.py`

### Modified files

- `README.md`
- `docs/multi-marker-association.md`
- `docs/project-export.md`
- `src/nuclear_segmentation/analysis_objectives.py`
- `src/nuclear_segmentation/association_review.py`
- `src/nuclear_segmentation/context_panel.py`
- `src/nuclear_segmentation/desktop_window.py`
- `src/nuclear_segmentation/export_plan.py`
- `src/nuclear_segmentation/export_sources.py`
- `src/nuclear_segmentation/matching_panel.py`
- `src/nuclear_segmentation/multi_association.py`
- `src/nuclear_segmentation/multi_checkpoint.py`
- `src/nuclear_segmentation/multi_explorer.py`
- `src/nuclear_segmentation/multi_panel.py`
- `src/nuclear_segmentation/native_project.py`
- `src/nuclear_segmentation/nuclear_checkpoint.py`
- `src/nuclear_segmentation/nuclear_dashboard.py`
- `src/nuclear_segmentation/nuclear_explorer.py`
- `src/nuclear_segmentation/nuclear_pairs.py`
- `src/nuclear_segmentation/nuclear_panel.py`
- `src/nuclear_segmentation/project_export_panel.py`
- `src/nuclear_segmentation/project_panel.py`
- `src/nuclear_segmentation/results_workspace.py`
- `src/nuclear_segmentation/workflow_recovery.py`
- `tests/test_multi_association.py`
- `tests/test_nuclear_panel.py`
- `tests/test_project_export.py`
- `tests/test_project_export_desktop.py`
- `tests/test_results_workspace.py`
