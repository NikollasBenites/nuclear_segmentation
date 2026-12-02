# Phase 3F.1 native validation refinements

Implementation starts from `aae550d216b6bfa92f6465ff38f79c02d11d3507` on `feature/nucytoseg-qt6-shell`.

## Corrections

| ID | User-reported behavior | Implementation |
| --- | --- | --- |
| 3F-01 | Viewer Tools had an uneven layout. | The first row holds 2D, 3D, and Fit. The second holds Pan, Review, and Pick. Paint and Erase form a third row for editing previews. |
| 3F-02 | Total Masks showed a count only. | The card shows the entire current segmentation before or after filtering. It uses complete committed geometry after edits. A second click restores the preceding mask presentation and selection. |
| 3F-03 | The Selected Pair summary required a trip to Matching to inspect populations. | Automatic classes, no-match reasons, review outcomes, multiple associations, and population totals drive the embedded viewer and Association Explorer directly from Quantification. |
| 3F-04 | Classification and reason counts were condensed into text. | Responsive cards and stacked bars show exact classification counts and percentages. The reasons use the NO_MATCH denominator. Wide layouts place the quantification group alongside the classification breakdown. |
| 3F-05 | Pair labels looked detached from their session controls. | Nuclear and Cytoplasmic session labels sit above their controls, with keyboard buddies, middle elision, full tooltips, and an expandable popup. |
| 3F-06 | Successful compartment calculation displayed a redundant modal. | A worker publishes separate results to the dashboard and reports progress in the status bar. |
| 3F-07 | Compartment measurements were shown as a plain-text readout. | Occupancy has calibrated volumes, voxel counts, and a proportion bar. Intensity has channel swatches, measurement definitions, record and finite-value counts, and existing table and export actions. |
| 3F-08 | Show Graphs opened a detached window by default. | Show Graphs and View Matching Graphs reveal the docked Results / Preview tab or raise the existing detached window. |
| 3F-09 | Graphs lacked explicit expansion and docking controls. | The graph header offers Expand, Restore, Detach, and Redock. Closing the separate window redocks the same content. |
| 3F-10 | Low mask opacity made 3D highlights hard to find. | Selected, accepted, and candidate outlines have independent opacity controls. In 3D, interrupted contours leave the object surface visible. |
| 3F-11 | Secondary controls blended into the interface. | Interactive Blue Surface tokens distinguish controls in both themes. Inspection controls, active cards, and selected association table rows use orange accents. |
| 3F-12 | Graph layout transitions needed to preserve inspection state. | Docking moves the same two plot widgets and toolbars. Plot selections and axis limits stay in place through expansion, detachment, and redocking. |

## Inspecting populations and measurements

- In **Session Analysis → Quantification**, click **Total masks** to show the current geometry. Click it again to restore the preceding mask visibility, opacity, colormap, and selection. Retained, excluded, and sampling-exclusion cards use the current filtering and counting records.
- In **Association Analysis → Quantification**, choose **Selected Pair**, then **Automatic** or **Reviewed**. The eligible nuclear card uses validated counting IDs. Automatic match classes use all classified nuclei as the denominator. Reviewed outcomes use validated manual records and keep Not Reviewed and Requires Review visible. The multiple-association summary uses the active interpretation's links and opens cytoplasmic-first inspection. The Matched nuclei card and its classification card share the same display state.
- The active display section shows the scope and population count and shares Hide and Dim with **Association Display**. A repeated click restores the preceding compatible scope. **Reset** clears display criteria and restores all cytoplasmic masks. Session and geometry changes invalidate temporary scopes. Selection of a dimmed object can add one contextual Explorer row while the active count and scientific memberships stay fixed. Follow Selected Object and the existing isolation controls remain available.
- Click **Inspect compartment measurements** for the current published inputs. Statuses distinguish Not calculated, Running, Current, Partial, Outdated, Unavailable, and Failed. The accepted nuclear ROI and eligible Z planes, including the guard, define the occupancy denominator. The numerator counts retained cytoplasmic voxels inside it. **Inspect Cytoplasmic Occupancy** builds the exact read-only, calibrated overlay on request and **Restore previous display** restores mask visibility and selection.
- The intensity section reports unique eligible nuclei represented in the executed table, measured channel count, object/channel rows, and finite values per channel. Values use acquisition intensity units. **View Measurements** scrolls to the first executed intensity column. **Export Intensities** uses the existing scientific export and provenance files and restores prior export checkboxes.

## Appearance and presentation choices

| Interactive Blue Surface token | Dark | Light |
| --- | --- | --- |
| Surface | `#29465D` | `#DFEAF4` |
| Hover | `#365A74` | `#CCDFF0` |
| Pressed | `#20394D` | `#B9D0E4` |
| Border | `#527C9B` | `#789AB6` |

The default button foreground has contrast ratios of **8.44:1 / 6.26:1 / 10.24:1** on Dark surface, hover, and pressed states and **13.06:1 / 11.67:1 / 10.02:1** on the respective Light states. These are palette calculations for standard button text. The Graphite shell, Teal primary controls, orange inspection and selection cues, violet analysis roles, scientific colors, black viewer canvas, and 13/14 pt preferences carry through the refinement.

**Highlight Appearance** in the viewer sidebar has white selected highlights at 90%, cyan accepted highlights at 80%, and violet candidate highlights at 70%. These presentation preferences live in QSettings. The 3D renderer uses three intersecting contours on each selected object's bounded shell. Layer visibility, zero opacity, and Hide still suppress those overlays. Dim lets a directly selected contextual object receive an outline. Reviewed inspection uses valid manual targets for relationship marks, and the scientific automatic table remains available for reference.

The dashboard uses two section columns beginning at 910 logical pixels of content width. Dashboard Reset retains the Hide/Dim preference, background dim percentage, independent mask opacity, and mask styles. Active scopes are temporary. The occupancy overlay uses a one-byte bounding crop and existing worker infrastructure. Graphs use a minimum 410 × 260 logical-pixel canvas and scroll when space is limited. The initial detached window is 1060 × 660 logical pixels, bounded by the available screen. The Layers panel records its absolute height alongside the existing splitter state so that conditional toolbar rows preserve the user's divider position.

## Automated and scientific validation

The native Linux suite covered **549 tests and 13 subtests** at baseline and **555 tests and 13 subtests** for Phase 3F.1. The suite used a 1364 × 1024 virtual display. The counts include the corrected early-group failure-message assertion after its targeted rerun. The initial assertion omitted the exception type that the existing worker adds to failure messages.

| Pytest group | Baseline passed | Phase 3F.1 passed |
| --- | ---: | ---: |
| Early files | 222 and 13 subtests | 223 and 13 subtests |
| Late files | 280 | 285 |
| Desktop shell | 31 | 31 |
| Workflow and workspace appearance | 12 | 12 |
| Live plots | 4 | 4 |

The focused acceptance run passed 24 tests. The final targeted compartment run passed five tests. The final graph and Results / Preview rerun passed 11 tests. Coverage exercises toolbar geometry and palette states, raw and edited mask ownership, exact pair populations and restoration, graph reparenting and axis limits, and bounded highlight geometry and preferences. The compartment tests cover a genuine worker error, partial availability, exact clipped occupancy, the nonmodal result, table navigation, and the existing scientific export.

Scientific parity was checked against the starting revision using identical edited/processed, reviewed, and calibrated saved checkpoints. Canonical state digests match after resolving array references to content hashes and removing visual display preferences. They include scientific arrays, IDs, measurement tables, automatic and manual relationships, counting eligibility, sampling geometry, and density results. The calibrated digest also stayed identical after using automatic and reviewed cards, displaying and clearing the occupancy overlay, and moving the graph workspace. Six scientific CSV files were byte-identical. The three JSON exports only differed in `analysis_config.json` → `analysis_date`, `matched_quantification.json` → `provenance.captured_utc`, and `compartment_metrics.json` → the runtime `provenance.cytoplasmic_geometry.project_id`. Occupancy and marker intensity values, scientific definitions, and review-event timestamps matched.

## Native Linux evidence

The screenshots use the actual PyQt6 Qt Widgets and embedded napari/VisPy view under Linux X11. The rendered scene is deterministic synthetic fluorescence with calibrated masks and explicit review decisions. The test environment used Python 3.12.14, PyQt6 6.11.0, Qt 6.11.2, napari 0.10.0, and pytest 9.2.0.

| Capture | Evidence |
| --- | --- |
| 01 | [Viewer Tools in the normal 3 × 2 layout](docs/phase-3f-1/01-viewer-tools.png) |
| 02 | [Viewer Tools with an editing preview](docs/phase-3f-1/02-edit-tools.png) |
| 03–04 | [Dark interactive controls](docs/phase-3f-1/03-dark-blue.png) · [Light interactive controls](docs/phase-3f-1/04-light-blue.png) |
| 05 | [Active Total Masks card](docs/phase-3f-1/05-total-masks.png) |
| 06–07 | [Automatic pair dashboard](docs/phase-3f-1/06-automatic-dashboard.png) · [Reviewed pair dashboard](docs/phase-3f-1/07-reviewed-dashboard.png) |
| 08 | [Compartment measurements](docs/phase-3f-1/08-compartment-measurements.png) · [Occupancy overlay](docs/phase-3f-1/occupancy-overlay.png) |
| 09–10 | [Docked graphs](docs/phase-3f-1/09-docked-graphs.png) · [Expanded graphs](docs/phase-3f-1/graphs-expanded.png) · [Detached graphs](docs/phase-3f-1/10-detached-graphs.png) |
| 11 | [Selected 3D nucleus and its accepted cytoplasmic object](docs/phase-3f-1/11-3d-highlight.png) · [Rotated view](docs/phase-3f-1/3d-rotated.png) |
| 12 | [Orange selected row in Automatic Associations](docs/phase-3f-1/12-selected-row.png) |

Layout captures include [1280 × 800 at 13 pt](docs/phase-3f-1/layout-narrow-13.png), [1280 × 800 at 14 pt](docs/phase-3f-1/layout-narrow-14.png), [1920 × 1080 at 13 pt](docs/phase-3f-1/layout-wide-13.png), and [125% at 14 pt on a 1920 × 1080 virtual screen](docs/phase-3f-1/layout-scale125.png). Narrow graph layouts retain scrolling for the axes and legends. Linux used Mesa software rendering on a virtual display. Native macOS and Windows, physical GPU rendering, mixed-monitor DPI, and platform accessibility services still need verification. On each native platform, check keyboard focus and tooltip elision, test moving the main and detached graph windows between monitors, and repeat the 3D rotation and occupancy restoration flows.

## Large-stack performance

The native benchmark reopens a calibrated 32 × 512 × 512 project with 1,024 nuclei and 768 cytoplasmic objects. Timings include a real canvas capture after an interaction. Software rendering and concurrent load influence these measurements. The occupancy worker timing excludes the canvas repaint. The scientific operations do the same work at both revisions. Scope changes use sparse IDs and existing source arrays, while 3D highlights allocate only bounded object crops.

| Operation | Starting revision | Phase 3F.1 |
| --- | ---: | ---: |
| Reopen calibrated project | 4.18 s | 5.29 s |
| Shared class filters, median of six | 57.9 ms | 96.2 ms |
| Hide/Dim, median of six | 68.5 ms | 98.8 ms |
| 3D selection, median of five | 724.4 ms | 941.7 ms |
| Quantification card changes, median of six | — | 860.9 ms |
| Occupancy crop computation, one full-grid synthetic sample | — | 13.7 ms and a 5.68 MiB overlay |
| Resident memory after the scripted interactions | 777 MiB | 789 MiB |

This smoke benchmark identifies visible latency during redraws in the software renderer. The application has no measured physical-GPU performance result.

## Changed files and reusable components

Source files are under `src/nuclear_segmentation/`.

- Shell and presentation changes are in `design_system.py`, `ui_layout.py`, `visual_components.py`, `viewer_toolbar.py`, `desktop_window.py`, `results_workspace.py`, and `workspace_settings.py`. They add centralized blue tokens, an eliding combo box, card inspection affordances, and persistent graph reparenting controls.
- Population inspection changes are in `session_display.py`, `quantification_dashboard.py`, `association_display.py`, `association_panel.py`, `matching_panel.py`, `matching_explorer.py`, `candidate_explorer.py`, and `matching_appearance.py`. They extend the existing population controller, renderers, and temporary display restoration.
- `compartment_metrics.py` publishes structured in-memory readouts, and the new `compartment_dashboard.py` presents them using the shared components.
- `tests/test_phase_3f1_refinements.py` is new. `tests/test_compartment_metrics.py`, `tests/test_desktop_shell.py`, and `tests/test_matching_explorer.py` exercise the new interactions and intentional presentation changes. `README.md`, this report, and `docs/phase-3f-1/` document the changes.

## Verify on your machine

Open a terminal in the repository and use an existing environment with Python 3.12 or newer. For a fresh environment, install with `python -m pip install -e '.[gui,test]'`. Add the `segmentation` extra if you plan to run Cellpose on a new image.

```sh
git fetch origin
git switch feature/nucytoseg-qt6-shell
git pull --ff-only origin feature/nucytoseg-qt6-shell
python -m pip install -e . --no-deps
python -m pip install pytest
python -m pytest -q tests/test_phase_3f1_refinements.py tests/test_compartment_metrics.py tests/test_results_workspace.py
nucytoseg
```

Open a calibrated OME-TIFF or a saved measured project and use **Quantification → Active Session** and **Selected Pair** to try the cards. Take a checkpoint before visual testing if you want to compare scientific outputs later. Run the GUI tests with a desktop display available to exercise the embedded OpenGL canvas.
