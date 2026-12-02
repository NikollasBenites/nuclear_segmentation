# Phase 3F visual design and UX

Phase 3F started from `771ed31df738cd6e7839bcab2eb344e9041865f1` on `feature/nucytoseg-qt6-shell`. NuCytoSeg owns the Qt shell, with embedded napari 0.10.0 providing the image canvas and calibrated spatial interaction. [Phase 3E handoff](PHASE_3E_CONTEXTUAL_INTERFACE.md)

## Graphite, Teal & Orange

| Token | Dark | Light |
| --- | --- | --- |
| Window background | `#10161D` | `#F3F5F8` |
| Panel background | `#19232D` | `#FFFFFF` |
| Elevated surface | `#202D39` | `#F9FAFC` |
| Input background | `#25333F` | `#E9EEF3` |
| Border | `#344653` | `#CDD6DF` |
| Primary text | `#E8EEF4` | `#17232F` |
| Secondary text | `#A0B2C3` | `#526477` |
| Primary action and processing | `#22B8CF` | `#087F91` |
| Active workflow and inspection | `#FB923C` | `#C2410C` |
| Visualization and information | `#60A5FA` | `#2563EB` |
| Segmentation and specialized analysis | `#A78BFA` | `#7C3AED` |
| Measurements and completed results | `#34D399` | `#047857` |
| Warnings and outdated results | `#FDE047` | `#8A6508` |
| Errors and destructive actions | `#FB7185` | `#BE123C` |
| Neutral utility icons | `#94A3B8` | `#64748B` |
| Viewer | `#000000` | `#000000` |

`design_system.py` contains the window palette, interaction colors and Qt styles. Application controls derive their hover, pressed, disabled and selected surfaces from the palette. Input borders use a higher-contrast outline than passive dividers. Scientific classification colors, fluorescence colormaps and white/cyan/violet relationship outlines retain their own color definitions. The embedded QtViewer loads napari's stylesheet for its native controls.

NuCytoSeg uses Inter when installed and the Qt system UI font as the fallback. Base type defaults to 14 pt with a 13 pt option. Main headings use 18 pt, section headings 15 pt and short dashboard figures 24 pt. Regular spacing is 8 logical px. Related section groups use up to 16 logical px of separation. Buttons use 7 px rounded corners, 19 px icons and a font-aware minimum height of about 36 px. The viewer toolbar has larger icons. The SVG catalog in `ui_icons.py` reuses a 24 × 24 grid with consistent strokes. Qt widget indicators are installed as package resources.

Primary buttons use a filled teal surface with contrast-adjusted text and icons. Neutral outlined buttons open secondary controls. Orange outlines identify inspection and editing, violet identifies specialized analysis, and red identifies destructive actions. Workflow buttons communicate availability, progress or validity by name and retain the existing workflow entry points. Orange identifies the active stage. Inspection tables expose native sorting, column resizing, scrolling, numeric formats and cell tooltips.

## Dashboards and scientific sources

The responsive metric grid, status indicator, proportion bar, scale-independent swatches and navigation rows live in `visual_components.py`. Matching, mask review and quantification use those components alongside the existing details and results tables. Image preparation, normalization, Z correction, segmentation and exports present published status and metrics above their copyable details. Quality Control and orthogonal views use the shell's plot typography and surfaces. Scientific exports retain their dedicated figure rendering.

Matching Results uses the recorded class counts, retained population, reason counts, and multiple-association totals. It shows executed thresholds and differing pending thresholds. Select a card to scope the viewer and open Retained objects. The multiple-association card opens the cytoplasmic-first view. Matching graphs use the established Quality Control plot window. Reviewed status and published quantification are separate results. A missing retained candidate does not establish absence of marker expression.

Retained masks, excluded masks and spatially identifiable guard or sampling exclusions can be inspected from their cards. The layer uses the IDs in the current measurement publication and the original calibrated mask data. Clicking an active card restores the earlier display. Metrics with no spatial population presented remain informational. Pending, stale and unavailable results have their own status text, and recorded zero counts remain zero.

## Association Display and Explorer

Association Display is available in the viewer sidebar during Automatic Matching and Association Review. Select any combination of MATCH, AMBIGUOUS and NO_MATCH. Classes combine by OR. No-match reason, manual status and multiple-association criteria combine with the classes by AND. Ambiguous Only selects the automatic class. Manual Uncertain is a separate filter. Show All, Clear Selection and Ambiguous Only set an explicit class scope. Reset Display restores the layer and population defaults.

Hide makes out-of-scope labels transparent. Dim multiplies each background label's opacity by the displayed percentage, from 0% to 50% with a default of 12%. At 60% layer opacity, a 12% background appears at 7.2% effective opacity. The display summary reports the matching and dimmed counts and identifies the selected label. Visible dimmed objects can be explicitly picked and are marked as dimmed context. Transparent objects are skipped by the picker.

Nuclear and cytoplasmic layers have independent visibility, opacity and fill or outline controls. Related Candidates Only uses published sparse intersections and current accepted manual targets. It includes overlaps for nuclei with NO_MATCH. Cyan identifies accepted targets and violet identifies other candidates. The renderer uses the existing label arrays and changes the per-label color and alpha mapping. The outline buffer is reused while the source and displayed axes remain compatible.

Association Explorer has nuclear-first and cytoplasmic-first views. Open Objects Table and Open Candidates Table reveal the tables in Results / Preview at any panel width. The nuclear view shows manual status, automatic classification and accepted count. Candidate rows show exact IDs, intersection voxels and volume, fraction of the nucleus, cytoplasmic volume, accepted status and linked IDs. The Explorer filters are separate from viewer visibility and from scientific matching settings. Ordinary filter edits keep a valid selection or choose the first visible row. Selecting a visible mask directly opens the corresponding inspection row and clears any Explorer criterion that would specifically hide that row.

Follow centers the selected table object on an occupied optical plane. Focus centers it explicitly. Both preserve zoom. Direct viewer picks already occur at the user's current viewing location. Isolation temporarily overrides the broader display filter while retaining the previous scope for Restore Display. Cytoplasmic-first isolation temporarily reveals both populations, then restores the original visibility and opacity. Review Association, Edit Selected Geometry, Guided Merge and Nuclear-guided Watershed retain the established revision and scientific decision checks.

## Preferences and project compatibility

Tools → Preferences offers Dark or Light and 13 or 14 pt. Restore Default Appearance resets theme, font and Association Display defaults. Workspace → Reset Layout is the separate layout reset. QSettings stores global appearance defaults, splitter and panel sizes, visibility, selected collapsed sections and detached result window positions. Layer contrast and channel choices remain owned by the existing project display settings.

Checkpoints can retain a compatible Association Display filter scope. The optional display entry records the ordered session identities, source revisions, measurements, grid and matching settings. Restore validates them against the current result. Closing or replacing an incompatible project drops its transient object selection and display scope. Older checkpoints load with the visual defaults through the same project loader.

## Scientific integrity and performance

Presentation changes use published results and validated records. The association population index is sparse and reused across dashboard filtering, labels and picking. Dim dragging coalesces visual updates, and selected-layer opacity changes reuse the existing label mappings. Scientific revisions, pending computation inputs and native frame geometry are compared in the tests below.

Application-generated icons are kept separate from microscope channel colors. Evidence and scientific decisions remain owned by the original sessions and the ordered pair. The checkpoint and export regression compares identical input files and scientific settings across executable revisions.

## Validation

Validation used Qt Widgets with PyQt6 6.11.0, Qt runtime 6.11.2, napari 0.10.0, Python 3.12.14, NumPy 2.5.4 and pytest 9.2.0. Linux Xorg/xcb supported real windows and the embedded VisPy canvas using Mesa software OpenGL. [Regression-gate commands](PHASE_3_INTEGRATION.md#phase-3c-validation-evidence)

### Automated regression results

The starting commit passed 542 tests and 13 scientific subtests. Phase 3F passed 549 distinct tests and 13 scientific subtests across the following runs. No cases were skipped. The desktop shell cases ran in a fresh process to isolate native popup focus from earlier Qt windows.

| Test group | Phase 3F result |
| --- | --- |
| Early ordinary modules | 222 passed and 13 scientific subtests passed |
| Desktop shell | 31 passed |
| Late ordinary modules | 279 passed and one screen-size-dependent layout assertion failed |
| Workflow and workspace appearance | 12 passed |
| Live plots | 4 passed |
| Results workspace rerun at 1364×1024 | 8 passed, including the layout assertion |

The layout test creates a 1320×880 window and compares the splitter's exact pixel height after restore. On the 1280×800 Xorg screen, Qt fits the window to the available geometry. The initial layout assertion failed the same way on the starting commit. At 1364×1024 the complete Results workspace module passed.

An additional 150% native Qt run passed 11 tests covering popup sizing, calibrated scale, result and geometry disclosure, embedded matching input, and detachment. The focused appearance and scientific export run passed 13 tests. The normal launcher also opened a native demonstration window.

### Cross-revision scientific parity

Both revisions reopened the following shared, calibrated checkpoint inputs from the starting tree. The canonical SHA-256 includes scientific record values, table data, array contents, provenance, scientific revisions and recorded association history. Session display preferences are excluded from this comparison.

| Shared checkpoint | Arrays | SHA-256 at both revisions |
| --- | ---: | --- |
| Processed full-resolution mask and ROI checkpoint | 9 | `ec985f3655c7ed304dceabdb27041b57e9a9a0fc4a0962d55dabbc8234be4122` |
| Reviewed association checkpoint | 7 | `742a07eff991885bae8e7e9b2d3456b9df609a8c230db72dc969688a93a56cc2` |
| Calibrated sampling and reviewed association checkpoint | 7 | `2a845580f17f25a5cfcb5b5df4b6b48abfcde726ffb40489783f5f63d771507f` |

The reviewed checkpoints also had the same hashes after changing theme and type size, filtering to NO_MATCH, enabling Dim and related candidates, and opening Association Review. Six exported CSV files matched byte-for-byte. They covered automatic associations, sparse intersections, reviewed associations, nuclear and cytoplasmic associated measurements, and marker intensities. Three JSON files matched after excluding `analysis_date`, `provenance.captured_utc` and the compartment export's runtime `provenance.cytoplasmic_geometry.project_id`. Recorded manual event timestamps, counts, density denominators, marker values and source revisions matched.

### Linux window evidence

Screenshots use a two-channel synthetic stack with 24 retained nuclei. Its measured classes were six MATCH, six AMBIGUOUS and twelve NO_MATCH. Native Qt windows rendered at physical 1280×800, 1920×1080 and 2560×1440. The 2560×1440 runs used 125%, 150% and 200% Qt scaling, giving logical desktop sizes of 2048×1152, 1707×960 and 1280×720. Each capture exercised a real napari canvas, and Phase 3F runs detached and redocked the dashboard.

- [Phase 3E Automatic Matching at 1920×1080](docs/phase-3f/before-matching.png)
- [Phase 3F Matching Results in Dark at 14 pt and 1920×1080](docs/phase-3f/matching-dark.png)
- [Phase 3F Nuclear-first Explorer in Light at 13 pt and 1280×800](docs/phase-3f/explorer-light.png)
- [Phase 3F Explorer at 200% scaling and 2560×1440](docs/phase-3f/explorer-200-percent.png)

A local wheel build included all five packaged SVG indicator assets. The Qt SVG icon catalog renders from packaged Python source.

### Large-stack measurements

The workload used a 32 × 512 × 512 stack with two uint16 fluorescence channels and two int32 label arrays, 1,024 retained nuclei and 768 retained cytoplasmic objects. The runner exposed five Intel Xeon Platinum 8370C vCPUs and 17 GiB RAM. Mesa software OpenGL rendered the visible optical slice. Each timed interaction included Qt event processing and a canvas capture. Median timings reflect concurrent regression and rendering work on the runner.

| Measured interaction | Phase 3E median | Phase 3F median |
| --- | ---: | ---: |
| Theme switch | 1,596 ms | 1,449 ms |
| Layer opacity | 79 ms | 152 ms |
| Nuclear selection | 1,384 ms | 1,119 ms |
| Cytoplasmic selection | 1,764 ms | 1,521 ms |
| Initial outlines, one sample | 1,073 ms | 2,841 ms |
| Classification filters | | 244 ms |
| Hide/Dim switching | | 277 ms |
| Dimming percentage | | 309 ms |
| Matching dashboard selection | | 266 ms |
| Classification filters with an allocated outline buffer | | 1,912 ms |

The theme series used six samples, and the other repeated operations used ten. Phase 3F RSS was 694 MiB before the series and 774 MiB after it. A separate successful reopened 32 × 512 × 512 checkpoint took 10.224 s using a calibrated OME source. The outline-enabled timings include napari's colormap and slice redraw work. Additional isolated GPU timing is part of the native checklist.

### Native platform checklist

The Linux tests use a real Qt event loop and embedded canvas. Physical-GPU, macOS, Windows and mixed-monitor rendering remain manual checks. Use the same checkpoint and keep the display settings during the following checks.

1. Launch NuCytoSeg. At 1280×800, 1920×1080 and 2560×1440, switch both themes and both font sizes. Test native display scaling at 100%, 125%, 150% and 200% where available.
2. Visit image preparation, segmentation, mask review, matching, association review, quantification, QC and export. Inspect normal, hover, pressed, focus, pressed-toggle and disabled controls with the mouse and keyboard. Verify µm, µm² and µm³ in tables and plots.
3. Drag splitters to narrow and expand the side panels. Scroll to the last control. Detach, move across monitors, redock and reopen the dashboard, QC graphs and orthogonal views. Confirm saved workspace geometry opens on a visible screen.
4. In Matching, combine classes, reason filters and review state. Set base opacity, switch Hide/Dim, pick visible and dimmed objects, and isolate then restore an object. Repeat in 2D and 3D. Verify the viewer retains calibration, layer appearance and zoom while changing themes.
5. With a calibrated reviewed project, compare scientific records and exports before and after the appearance interactions. Inspect the existing sampling volume, retained mask IDs and review history.

[Earlier native validation and platform checklist](PHASE_3_NATIVE_VALIDATION.md)

## File inventory

- Added the implementation guide, four native screenshots in `docs/phase-3f/`, `association_display.py`, `visual_components.py`, five SVG indicator files and `tests/test_phase_3f_appearance.py`.
- Updated the shell and visual infrastructure in `design_system.py`, `desktop_window.py`, `napari_embedding.py`, `ui_icons.py`, `collapsible_section.py`, `context_panel.py`, `interface_profiles.py`, `workflow_navigation.py`, `workflow_progress.py`, `workspace_settings.py` and `pyproject.toml`.
- Updated the viewer, review and results UI in `layer_panel.py`, `viewer_toolbar.py`, `image_display_panel.py`, `matching_panel.py`, `matching_appearance.py`, `matching_inspection.py`, `matching_explorer.py`, `candidate_explorer.py`, `association_panel.py`, `session_display.py`, `results_workspace.py` and `results_panel.py`.
- Updated scientific result presentation in `preprocessing_panel.py`, `normalization_workspace.py`, `z_correction_panel.py`, `z_correction_workspace.py`, `image_preparation_panel.py`, `image_preparation_workspace.py`, `segmentation_panel.py`, `mask_review_panel.py`, `quantification_panel.py`, `quantification_dashboard.py`, `live_plots.py`, `counting_inspector.py`, `image_export_panel.py` and `image_export_workspace.py`.
- Updated `README.md` and the presentation expectations in `tests/test_association_checkpoint.py`, `tests/test_guided_merge.py` and `tests/test_integrated_matching.py`.
