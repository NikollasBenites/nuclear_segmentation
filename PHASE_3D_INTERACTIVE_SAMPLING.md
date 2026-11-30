# Interactive sampling in NuCytoSeg

Development started at `3d7e646` on `feature/nucytoseg-qt6-shell`. The native scientific reference is `0a5aa3d`.

## Counting controls

Each tissue slider and its integer editor share the same optical-plane range. Either boundary may meet the other. Editing one never moves the other. The guard retains its micrometre editor and a 1000-interval drag scale. Labels and values share the upper row, leaving the full row below for the slider. A native combo exposes the four guard modes in narrow panels. Follow boundary position is opt-in and changes only the viewer's Z coordinate.

The initial control gate passed all 43 tests in the slider, quantification and mask review groups on Linux.

## Orthogonal workspace

Mask Review → ROI & Counting opens Orthogonal Views in Results / Preview. The same tab is available in Preprocessing. Select working fluorescence, a calculated Z correction or a compatible prepared channel. Coordinate editors use acquisition indices including the crop offset. Click a section to navigate, then use the View menu to assign its Z. The menu also enables XY alongside XZ and YZ. Detach and Redock move the existing widget, preserving its selection and crosshair. Initial sampling uses the session's existing segmentation configuration. Measurement runs continue through the original filtering controller.

The workspace, results and processing-preset group passed 12 Linux tests.

## Sampling geometry

Both inspectors use the authoritative `density_z_planes` function. Solid orange and dashed violet mark optical-plane centres. Amber spans cover the complete excluded voxels. Dotted teal lines mark the outer effective voxel edges. The strict guard comparison excludes an active surface even at zero guard depth. The interactive view draws these artists above section-sized mask overlays. Excluded objects use a striped fill and the crosshair readout names their classification. Eligibility is withheld while pending controls differ from the measured settings.

The optional 3D overview shows the bounding planes, guard slabs and a labelled subsample of the reviewed ROI. The optional main-viewer display adds a 2D status readout or noninteractive VisPy line segments in 3D. The line visual is outside the napari layer list and scientific export path.

## Z profiles

All four correction diagnostics retain their original curves and share physical Z annotations. A checkbox hides the guard and effective overlays. The QC graph labels each boundary separately, reuses the cached percentile series, and retains compatible pan/zoom when just the sampling settings change. The correction, gain and source channel stay under their existing controllers.

## Typography and slider audit

The desktop launcher established an 11 pt minimum, while the theme forced 13 pt body text and the narrow parameter panel overrode it to 11 pt. Body text now uses the platform preference with an 11 pt floor throughout the shell. Resizing changes the margins and layout. Panel headings, branding and the welcome title retain their hierarchy. Plot titles use the body size and axis, tick and legend labels are one point smaller with a 10 pt floor. Both appearance profiles use the same roles.

The volume, sphericity, channel intensity and perinuclear thresholds use the full-width slider layout. Both normalization percentile workflows retain 0–100 exact three-decimal editors and add sliders. Layer opacity and protected brush size already have sliders with numerical editors. The review also covered exact association cutoffs and Z-correction gain/smoothing settings. These remain numerical editors because changing them configures a later execution. Stored guard depths above the ordinary six decimal places expand the editor precision when reopened.

The filtering, desktop-shell, appearance, preset and orthogonal group passed 48 tests. Separate tests check the rendered point sizes at two widths, mouse-track and typed plane selection, explicit pending settings across sessions and disk reopen, and suppression of scientific filtering during dragging.

## Implementation revisions

| Revision | Change |
| --- | --- |
| `78e5c62` | Integer tissue controls, guard layout and explicit viewer navigation |
| `d644b25` | Persistent orthogonal workspace, fluorescence sources and pending project settings |
| `6df79fc` | Shared boundary geometry, eligibility overlays and calibrated 3D display |
| `8edb0e0` | Z-correction diagnostics and cached QC annotations |
| `a1be7ef` | Platform-relative typography and application-wide slider audit |
| `b4909bb4623ffafba43095646d943eb95c45a229` | Final application revision, including session and in-flight measurement fixes |

The subsequent handoff commit contains the evidence and documentation. The feature-branch history records its delivery SHA.

## Architecture and state

- `numeric_controls.py`, `mask_review_panel.py`, `preprocessing_panel.py` and `image_preparation_panel.py` own the editors. Spin boxes preserve exact values between slider stops. The working stack supplies the plane range, including the one-plane case. Slider press suspends the filter timer and release resumes the existing 120 ms debounce. Keyboard and typed edits use the same controller.
- `design_system.py`, `context_panel.py` and `workflow_navigation.py` own the point-size hierarchy, compact margins and short navigation labels. Accessible stage names and tooltips retain the full titles.
- `orthogonal_workspace.py` and `results_workspace.py` retain the channel, section artists and coordinates. The View menu can expand the lower splitter and restore its preceding dimensions. The detached window contains the same widget. Source selection only changes displayed section pixels. The optional XY, 3D overview and overlay switches are presentation choices.
- `sampling_geometry.py`, `sampling_scene.py` and `counting_inspector.py` share calibrated semantics. Plane centres are at `z × dz`. The edges of a run of planes `[a, b]` are `(a − 0.5) × dz` and `(b + 0.5) × dz`. X and Y include the working crop offset. The 3D wireframe uses displayed-axis order and is independent of layer visibility, selection and exports. Sampled ROI points illustrate its shape. Scientific measurements use the full-resolution ROI.
- `desktop_window.py`, `segmentation_panel.py`, `processing_presets.py` and `filtering_workspace.py` route explicit boundary placement through existing session-owned initial settings. A guard edit alone leaves an unconfigured acquisition range unannotated. Measured sessions continue through filtering and quantification. Editing after a saved geometry operation retains that session’s filter draft. A worker publishes the latest compatible sampling settings when it completes. Older checkpoints use their existing schema.
- `z_correction_panel.py` and `live_plots.py` update the graphical annotations. Z-corrected orthogonal sections can use stored plane gains without materializing another corrected volume. The four diagnostic curves use their original report values. The QC profile retains its percentile cache between boundary edits.

## Scientific parity

Three projects written by `0a5aa3d` were reopened from the same source paths in the Phase 2 desktop, the starting Phase 3 desktop and the delivered implementation. The comparison covered native scientific state, including geometry history, segmentation and filtering records, table columns and dtypes, acquired and reviewed parameters, ROI, quantification, matching evidence and manual history. The comparison included the corrected preview pixels. It normalized dictionary ordering and replaced each serialized NumPy array with its SHA-256 digest.

| Native project | Arrays | Identical canonical record SHA-256 at all three revisions |
| --- | ---: | --- |
| Processed offset crop, reviewed ROI, high label ID and Z correction | 10 | `a956988940ac1db197647e0aa0843f1259d96c90ad9212f152abd2ba6f06edf4` |
| Reviewed associations | 7 | `06f9d85da5c198e451f549b5c26ecabfd14f5f96b465b9cc113e8535ce88840c` |
| Saved guided merge and geometry history | 10 | `61809c8cbeab9e9ec31b6d233d3153d5bb812839951249d9d0b15b45b289ec1b` |

A separate execution of the reviewed-sampling export fixture at each revision produced four eligible nuclei, three automatic matches, two reviewed matches and the same effective volume of 4.86 × 10⁻⁸ mm³. Automatic and reviewed matched densities were 61,728,395.0617284 and 41,152,263.374485604 nuclei/mm³. The complete matched-summary JSON compared byte for byte across revisions.

## Rendered Linux evidence

The real embedded Qt/napari canvas was exercised with two fluorescence channels, synthetic labels and anisotropic voxels. The normal workflow used a 24 × 100 × 132 ZYX grid and 1.6 × 0.45 × 0.45 µm spacing. A separate OpenGL test permutes the displayed axes on an offset crop and checks a 3D outline vertex against its independently calculated physical position. It also checks the active layer, layer collection and camera.

| View | Evidence |
| --- | --- |
| Early fluorescence and pending boundaries | [Dark appearance](docs/phase-3d/pending-dark.png) |
| Exact tissue controls at minimum width | [1024 × 680](docs/phase-3d/narrow-counting.png) · [150% display scaling](docs/phase-3d/narrow-counting-150.png) |
| Calculated geometry with masks | [First guard](docs/phase-3d/guard-first.png) · [Last guard](docs/phase-3d/guard-last.png) · [Bilateral guards](docs/phase-3d/guard-both.png) |
| Expanded XY, XZ and YZ | [All three sections](docs/phase-3d/expanded-sections.png) |
| Calibrated 3D overlays | [Rotated main viewer and sampled ROI overview](docs/phase-3d/sampling-3d.png) |
| Workspace appearance | [Light appearance](docs/phase-3d/counting-light.png) · [Collapsed peripheral panels](docs/phase-3d/collapsed.png) |
| Calibrated profiles | [Four Z-correction diagnostics](docs/phase-3d/correction-profiles.png) · [QC Z profile](docs/phase-3d/qc-profile.png) |

At the 1024 × 680 logical window size, the tested first-plane slider was 280 logical pixels wide. Its editor measured 11 pt at both 100% and 150% scaling.

## Performance observations

Measurements used PyQt6/Qt 6.11.0, napari 0.10.0, Matplotlib 3.11.2, NumPy 2.5.4 and Xorg with software OpenGL. The initial measurement of the three synthetic labels took 1.19 seconds. The next filter publication, including the debounce, took 216 ms. Each interaction below is the median of six actions on the shared Linux runner. The first five include an explicit QtAgg draw. The last two also process queued widget events before the draw.

| Interaction | Median elapsed |
| --- | ---: |
| Move the orthogonal crosshair | 99 ms |
| Switch fluorescence source | 95 ms |
| Toggle a mask overlay | 81 ms |
| Drag a tissue boundary with filtering suspended | 115 ms |
| Detach or redock | 102 ms |
| Expand or restore the lower splitter | 396 ms |
| Toggle the guard annotation and repaint | 290 ms |

Crosshair updates reuse each unchanged section. Simple planar boundaries need only a depth-sized Boolean mask and small line arrays. Showing the optional 3D ROI samples at most 36 positions per axis. The measurement and filter controllers continue to allocate their existing scientific working arrays when a calculation runs.

## Automated coverage

The separately checked-out starting revision passed 493 tests and 13 scientific subtests. Focused regressions in `test_sampling_controls.py`, `test_sampling_geometry.py` and `test_orthogonal_workspace.py` cover typed and mouse-based edits, keyboard increments, a single-plane grid, linked bounds, display scaling, strict guard thresholds, empty sampling, crop translation, permuted 3D axes, display-only channel selection, pending save/reopen, session transfer, worker completion, delayed filtering and redocking. The quantification export regression still injects an invalid range directly at the controller boundary, in addition to exercising the new ordered editors.

An intermediate run exposed a dependency on the pending segmentation-model editor during cytoplasmic measurement. The filtering controller now requests just the initial nuclear sampling parameters. Both session-ownership regressions passed after that correction.

The complete Linux gate at `b4909bb` passed **510 distinct tests and 13 scientific subtests**, with zero failures and zero skips. The four fresh pytest processes used the file partition in the integration report. The separate 150% pass repeats cases from the full suite. [Regression commands](PHASE_3_INTEGRATION.md)

| Group | Tests passed | Scientific subtests |
| --- | ---: | ---: |
| Ordinary modules before `test_matching_explorer.py` | 241 | 13 |
| Remaining ordinary modules | 253 | 0 |
| Legacy workflow and workspace appearance | 12 | 0 |
| Live plots | 4 | 0 |
| Separate 150% sampling controls, orthogonal workspace and embedded appearance | 10 | 0 |

## Validation scope

The interactive workspace uses explicit placement buttons and menu actions. Clicking a section navigates the crosshair. The sampled 3D ROI and rectangular plane outlines are inspection aids. The acquisition and project supply the scientific geometry. Presentation selections survive docking and panel changes within a running workspace. A new desktop session restores scientific boundaries from the project.

Linux timing covers the synthetic stack on a shared software renderer. Native macOS GPU, Retina and mixed-monitor behavior, native Windows GPU and mixed-DPI behavior, and large real-acquisition performance still require the platform sessions. [Consolidated native checks](PHASE_3_NATIVE_VALIDATION.md)

## Native GUI audit after bidirectional mask highlighting

The audit started at `a394f18544a911117287a33de49617f43a6bae6e` on `feature/nucytoseg-qt6-shell`. The macOS tester reported clipped dropdowns and confirmed bidirectional spatial navigation. The measurements and screenshots below come from the embedded Linux desktop using Qt/PyQt 6.11.0, napari 0.10.0, Xorg and software OpenGL.

| Finding | Cause and affected files | Correction and verification |
| --- | --- | --- |
| Bug reported on macOS · clipped popup rows | Header controls had compact widths. Popup sizing in `ui_layout.py` covered selected controls and did not consistently account for the item's display font, decoration, checkmark and scroll area. | `combo_popup.py`, `desktop_window.py` and `ui_layout.py` size app-owned Qt popups when opened. The original combo, model and keyboard handling are retained. A Qt-managed list makes its geometry measurable on Cocoa, and the current Qt style draws the check in a separate column. The popup stays on its screen and wraps identifiers longer than the screen. At 100%, the opened Appearance, Profile and Objective viewports measured 60, 93 and 240 logical pixels. Their closed controls measured 56, 88 and 178. Mouse-opened rows, custom fonts, icons, scrollbars, long channel/session names and Preferences passed at both scales. Cocoa appearance still needs a native run. |
| Bug · clipped project filename | The subtitle was shortened for a fixed width before the header layout assigned its actual width. | `desktop_window.py` and `ui_layout.py` now middle-elide the filename at paint time. The full name remains available to Qt and in the tooltip. The minimum-width screenshots show the result. |
| Usability · blank Results tabs and excessive initial height | The tables exposed zero model rows for several different scientific states. A fixed 380-pixel height request consumed 349 pixels in the minimum-size test window. | `results_workspace.py`, `matching_panel.py`, `workspace_settings.py` and `desktop_window.py` use controller status, model rows and a font-relative first-open height. Empty history took 134 pixels on the same fixture. Tests cover missing, failed, outdated and valid empty results, candidate filters, unchanged source tables, and explicit splitter restoration. |
| Usability · orthogonal inspection lost when switching stages | The Orthogonal Views tab was registered in two stages. Redraws reset axis limits even on the same calibrated grid. | `results_workspace.py` and `orthogonal_workspace.py` reuse the docked or detached widget across preprocessing, segmentation, mask review, geometry editing and association review. The selected channel, crosshair, overlays and per-section pan/zoom persist on a compatible grid. Matching and manual association review retain their own selection rules. Embedded mouse tests cover exact IDs, hidden layers, translated crops, session and geometry changes, and protected editing. |
| Bug · clipped and overlapping axis labels | In the detached three-section view, fixed subplot margins put the left label 14.6 physical pixels beyond the canvas at 150% in the regression fixture. Labels between adjacent sections also overlapped the images. | `orthogonal_workspace.py` uses Matplotlib's constrained layout to size gutters from the rendered axes, ticks and titles. The regression measures each section's full decorated bounds against the figure edges and its neighbors. |
| Intentional behavior and usability · Geometry Editing controls | Selection and Geometry Editing were already expanded on a fresh layout. Secondary details and the large Results pane pushed the editing action down the page. | `mask_review_panel.py` initially collapses Selected Mask Information, Visualization and Review Status. Start Editing is visible at 1024 × 680. An explicit section preference wins on subsequent visits. Advanced and history controls remain available. |
| Bug · physical unit disappeared from the scale bar | The calibrated image had physical units. Raw and derived mask or helper layers omitted units, which made the combined napari world units indeterminate. The rendered label changed from **1 μm** at import to **1** on adding raw masks. | Calibrated mask and ROI layers receive grid units in `segmentation_execution.py` and `filtering_workspace.py`. Comparison, selection, crop, normalization, edit and seed layers inherit units in those modules and `mask_selection.py`, `crop_workspace.py`, `normalization_workspace.py`, `geometry_panel.py` and `guided_panel.py`. The same fixture now displays **1 μm** with masks. The canvas regression reads the rendered label across a translated crop, session and theme changes, 2D/3D and checkpoint reopen. It also checks a unitless image. |

### Profiles, objectives and type

Basic uses the objective route, prerequisites, explicit optional skips and progressive disclosure. Advanced exposes the supported navigation and remembers expanded advanced sections. A measured pair with a recorded manual decision was switched through every objective in both profiles. The tests compared the active session revision and role, pending settings, mask values, measurement table, matching result, review events and project dirty flag.

| Objective | Guided route and prerequisite checked |
| --- | --- |
| Nuclear Segmentation | Requires selecting a nuclear session and segmentation channel. Current masks enable review. Matching is optional. |
| Cytoplasmic Segmentation | Requires selecting a cytoplasmic session. Changing the objective leaves the existing session's role intact. Matching is optional. |
| Density & Quantification | Requires nuclear measurements and a reviewed ROI. Matched nuclear density adds an ordered measured pair and automatic matching. Cytoplasmic volume fraction requires a compatible measured pair with the active nuclear session. Cytoplasmic object density and marker-positive fraction remain disabled and marked as planned. |
| Nuclear–Cytoplasmic Matching | Requires compatible measured sessions and a current automatic result to complete matching. Quantification is optional. |
| Custom Analysis | Matching is optional. The quantification stage is available for a nuclear session. |

All five routes include Project, optional Preprocessing, Segmentation, Mask Review, optional QC and Export. Opening a stage in Advanced retains its existing scientific execution prerequisites.

Images without usable spacing go through the existing calibration prompt before entering the project. A separate canvas check displays an uncalibrated napari layer and reads its unitless scale bar. The display fixes use the project's validated spacing and the originating layers' units.

The existing design system uses the desktop body font with an 11-point floor, panel headings four points larger, and plot ticks, legends and axis labels one point smaller with a 10-point floor. Popup rows now measure the rendered font, including an item-specific 19-point font in the regression. The layout inspection covered menus, tooltips, contextual and Results tabs, tables, scroll areas, splitters, Preferences, detached sections and plots, layers and the status bar. At 1280 × 900 all 13 inspected workflow/subpage combinations had zero horizontal overflow in their visible context scroll areas. The narrowest visible numeric editor was 63 logical pixels and visible sliders spanned 310–324 logical pixels in this fixture.

At each scale the audit found the shared popup configuration on all 70 combo boxes constructed in the sample workspace and its Preferences dialog. Walking the workflows, expanding sections and visiting Results tabs exposed 40 enabled, populated selectors. All 119 rows across those opened popups fit the rendered font, indicator and decoration, and every opened frame stayed within its screen.

### Rendered evidence and regressions

| Linux surface | Capture |
| --- | --- |
| Dark, 100%, minimum window · opened objective with selected check | [Objective popup](docs/phase-3d/audit-objective-dark.png) |
| Dark, 100%, 1024 × 680 · essential geometry controls and empty Edit history | [Geometry Editing](docs/phase-3d/audit-geometry-dark.png) |
| Light, 150%, minimum logical window · opened long session name | [Session popup](docs/phase-3d/audit-session-light-150.png) |
| Light, 150% · detached calibrated sections | [Orthogonal Views](docs/phase-3d/audit-detached-light-150.png) |

The GUI coverage uses actual popup mouse presses and reads rendered row rectangles. The orthogonal-selection and protected-brush tests also send mouse events to the Qt canvases. Scientific tests cover import, segmentation execution, measurements, filtering, counting geometry, Z correction, matching and manual review, quantification, geometry edits and project persistence. Run the groups from a configured Qt display with the repository's dependencies installed.

| Regression group | Linux outcome |
| --- | --- |
| Focused GUI and protected mouse interactions at 100% | 86 passed |
| Repeated audit, Results and interface-profile cases at 150% | 20 passed |
| Scientific regression group | 192 passed |

The zero-row GUI case removes the last object in a disposable session, commits the edit and recalculates measurements. It checks the displayed history entry, current empty scientific table and subsequent invalidation message.

```bash
python -m pytest -q tests/test_{native_gui_audit,results_workspace,interface_profiles,orthogonal_workspace,orthogonal_mask_selection,desktop_shell,workspace_appearance,protected_brush,mask_review_gui}.py
QT_SCALE_FACTOR=1.5 python -m pytest -q tests/test_{native_gui_audit,interface_profiles,results_workspace}.py
python -m pytest -q tests/test_{scientific_input,cellpose_execution,automatic_matching,matched_quantification,manual_review,sampling_geometry,z_correction,filtering_gui,quantification_gui,geometry_edit,native_project,matching_navigation,integrated_matching,desktop_normalization}.py
```

Native macOS and Windows sign-off includes mixed-monitor movement, OS fonts, popup style, keyboard behavior and hardware rendering. [Native validation checklist, section M](PHASE_3_NATIVE_VALIDATION.md#m-native-gui-audit)
