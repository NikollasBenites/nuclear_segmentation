# Phase 3 session isolation and scientific invalidation audit

The development branch started at `b7a988e5ccdb73d8a62ebf00749b122dba811c9b`, verified against the remote before implementation. The scientific reference is `0a5aa3d595fb573f9950bebcf6e80541c847676c`. The starting `main` ref was `2fed532706aa56122fe7091586722d643fc189b7`.

The final verified implementation revision is `dfe3cf8f1b0f50158d684ba55c39b77618ff58f7`. This report is committed on top of that revision.

## Reproduction and root causes

The native macOS report included a recalled change to the working crop. The precise sequence and affected checkpoint were unavailable. A changed crop legitimately makes completed masks and downstream results stale across the project. The Linux reproduction isolated two additional paths on the starting revision.

| First operation that changed validity | Owning and affected sessions | Observed reason and revisions | Call path |
| --- | --- | --- | --- |
| Assign MAP2 the project segmentation role after completing DAPI segmentation, measuring and accepting the nuclear ROI, saving, then creating and activating a MAP2 session | Initiator MAP2. Affected inactive nuclear session. Creation and activation left the nuclear record current. | `segmentation source channel changed`. Input, geometry and measurement revisions changed from `(2, 2, 7)` to `(3, 2, 8)`. The masks remained stored. Segmentation, measurements, filtering and density became stale. | Channel role control → `DesktopWindow._update_channel_configuration` → `ProjectState.update_channel` → implicit global channel fallback → `ProjectState._invalidate_session(masks=True)` |
| Recalculate a MAP2 preview after applying MAP2 for measurements, updating the nuclear measurements and returning to the MAP2 session | Initiator MAP2 (`3c002949b8184a86980450d5f9e3370c`). Affected inactive `nuclear` consumer. | `calculate Z preview on measurement channel 2`. Nuclear changed from `(2, 2, 9)` to `(2, 2, 10)`. Segmentation stayed current. Measurements, filtering and density became stale. | `ZCorrectionController._calculation_succeeded` → `ProjectState.set_z_correction_preview` → discard applied channel and corrected volume → `_invalidate_changed_routes` → `_invalidate_session(masks=False)` |
| Change working crop or physical calibration | Initiator active session. All sessions on the previous project grid are affected. | `working crop changed` or `voxel calibration changed`. Input and measurement revisions advance. The geometry revision continues to identify the historical mask. | Crop controller or manual calibration control → `ProjectState.apply_crop`, `reset_crop`, or `set_calibration` → `invalidate_segmentation` → `_invalidate_session`. Applied preprocessing for the prior grid is invalidated. |

The baseline reproduction and dedicated regressions use calibrated DAPI, MAP2 and Marker fluorescence and the Qt desktop. The dedicated regressions also use the embedded napari viewer. Segmentation inference uses a deterministic mask fixture in the workflow tests. Measurement, filtering, ROI acceptance, density, Z correction, matching, mask editing, and checkpoint I/O use the application paths. The separate native macOS checklist below covers physical interaction and an actual Cellpose model.

## Dependency ownership

| Classification | Operations and downstream dependencies |
| --- | --- |
| Session-specific | Source selection, applied normalization and its reset affect the owning segmentation input. A new segmentation publishes its own masks and replaces its own derived records. Committed brush, merge, split and undo operations change the owning geometry revision and require its measurements to be recalculated. Perinuclear measurement settings affect the owning nuclear measurements. Filters and sampling update the owning retained population or density. Pending Cellpose settings preserve the executed masks, model and configuration. |
| Channel-specific shared input | Applying or resetting a Z route compares the previous and next consumer settings separately. Segmentation listens to its source channel. Measurements listen to the measured channel indexes and enabled perinuclear markers. Replacing measurement pixels also checks the applied float32 gain profile. Channel names are display metadata for source routing. Renaming a measured channel requires recalculation of name-keyed measurement columns and filters. |
| Project-wide spatial input | Crop bounds, inclusion mask and physical calibration define the calibrated grid for all sessions. An identical crop or calibration leaves revisions and applied inputs intact. The shared-change dialog lists current affected session records, applied preprocessing and any current matching result. Cancel leaves scientific state intact. |
| Pair-specific association input | Matching captures two session revisions, retained labels, the calibrated grid and matching settings. Geometry and retained-population changes affect the selected pair. Stale measurements block current matching while the underlying population can still be verified. If identical populations return, matching can reuse their geometric result under the established contract. A stale pair retains manual association history under the existing checkpoint rules. A third session is outside the selected pair. |
| Presentation-only | Active-session switching, layer visibility and selection, orthogonal navigation, colormap and contrast, theme, profiles, objectives and section expansion. Widget restoration is guarded. Draft filter timers capture the session and project revision and are canceled on transition. Segmentation and measurement workers validate captured ownership on publication. Normalization captures its inputs on the GUI thread and checks ownership on publication. Shared projection, Z preview and preparation workers validate project and grid identity. |

Project channel roles select the default source of future sessions. The session's configured channel index identifies its own source. The explicit **Change Source Channel…** control describes the consequence of changing a completed session. The immutable acquisition channel index remains the identity across metadata renames.

## Pending and applied preprocessing

The Z settings widgets hold pending options. A valid preview calculated on an already corrected channel is a separate candidate, with its own report and calculated layer. **Discard Selected Previews** leaves the applied correction in use. Applying a replacement publishes its report, routes and derived measurement cache together. A segmentation-only correction on MAP2 leaves DAPI masks current. Adding a MAP2 measurement route can invalidate DAPI measurements, filters and density while leaving DAPI segmentation, geometry and reviewed ROI intact.

Native format 2 now carries a versioned Z preview record. Applied options and plane gains certify the applied correction. Applied and replacement preview arrays are stored under separate keys. They are presentation data. An older build cannot use replacement pixels as evidence of an applied route. The float32 measurement cache is derived from the gain profile and the verified working image. Older checkpoints retain their existing applied-preview validation rule, including legacy exports with recorded gains. The executed segmentation and measurement configuration still record their own routes. New measurement provenance records gain digests by channel index. New cropped science records include the inclusion-mask digest. Executed normalization keeps its report and limits when the reference ROI changes for a future preview.

The Cellpose inference, measurement definitions, geometry editing, normalization and Z-correction equations, directional counting rules, Z guard criteria, ROI eligibility, density equations, and matching thresholds retain their existing algorithms.

## Historical project compatibility and recovery

An older completed session without a configured source is migrated from the unique channel index linked by its executed channel map, segmentation configuration and input provenance. An empty old session can take the saved default. A completed session with conflicting or insufficient records opens with an unresolved source and stale status. Its mask and edit record remain available, and the user must explicitly select a source before new processing. This also applies when the global default was changed after the recorded run.

Opening a checkpoint never promotes a saved stale result. For an affected historical project, preserve a copy before recovery. If only measurement inputs changed and the mask remains current, recalculate measurements, review incompatible filters and check density or matching as needed. When the old crop or calibration differs, preserve the historical geometry and decisions. Scientific reuse requires evidence of the acquisition, channel and applied correction, exact grid and calibration, mask geometry and executed provenance. The application has no automatic equivalence-based recovery for a previously invalidated mask and does not overwrite it on open.

## Automated regression gate

Dedicated regressions cover both session orders, three source channels, exact arrays and tables, accepted ROI and density, saved edits and manual decisions, pending versus applied Z settings, checkpoint migration, Qt confirmation and cancellation, idempotent spatial operations, and queued work ownership. The established matching suite also covers geometry, retained population, measurement-only recovery, pair selection and manual review.

The gate uses Python 3.12.14, PyQt6 6.11.0, Qt 6.11.2, qtpy 2.4.3, napari 0.10.0 and pytest 9.2.0 on Linux with Xorg, xcb and Mesa software OpenGL. All four fresh pytest processes follow the partition in [Phase 3 Integration](PHASE_3_INTEGRATION.md), including the new test file.

| Process group | Result |
| --- | --- |
| Files before `test_matching_explorer.py` in the ordinary partition | 247 passed and 13 scientific subtests passed |
| Files from `test_matching_explorer.py` in the ordinary partition | 273 passed |
| Workflow and workspace appearance | 12 passed |
| Live plots | 4 passed |
| **Complete gate** | **536 passed and 13 scientific subtests passed, with zero failures or skips** |

The separate focused run passed 20 session isolation and validity tests. The three-channel baseline reproduction passed its assertions confirming both unwanted invalidation paths. Existing scientific assertions were retained. Regression cases that used the project role to change an existing session source now exercise the explicit source command, and checkpoint cases verify that pending replacement previews preserve the applied correction.

## Remaining verification

Native macOS hardware and the developer’s original checkpoint were unavailable. The automated workflow exercises the Cellpose worker boundary with deterministic masks. Native model discovery, GPU execution, and physical controls remain on the checklist. An older build may show an applied correction as unavailable if it encounters a replacement preview without a legacy applied display array. The updated build restores the applied route from its own versioned gains and preserves the candidate separately.

## Native macOS validation checklist

1. Open a calibrated DAPI, MAP2 and marker acquisition. Set the working crop. Run a real Cellpose nuclear model, accept the ROI, measure and filter, record density, edit and commit a mask, and save a checkpoint.
2. Create a MAP2 cytoplasmic session. Switch to it, explicitly change its source, select a pending Cellpose model, adjust parameters, and calculate and apply normalization. Verify the inactive nuclear mask and downstream records at each step.
3. Calculate a replacement Z preview and discard it. Verify that the previous applied route and results remain current. Apply MAP2 for segmentation only, then for measurements. Verify the result-specific changes and recalculate only affected measurements.
4. Complete and edit MAP2. Run matching, review an association, then process an unrelated third session. Verify that the selected pair and its manual decisions remain available. Edit one selected population and verify the matching status and recovery instructions.
5. Reapply the identical crop and calibration. Confirm the absence of invalidation. Change the crop and cancel in the confirmation dialog, then repeat and apply. Repeat for calibration. Verify the affected session list, visible stale reasons, retained historical masks, reviewed ROI, edit history and provenance.
6. Repeat in reverse session order. During filter updates and measurements, try switching sessions. Exercise layer selection and visibility, orthogonal views, contrast and colormaps, light and dark themes, Basic and Advanced, objectives, and collapsed panels.
7. Save and reopen with both current and stale results. Confirm that pending and executed model choices, applied and pending correction settings, calibrated masks, scientific tables, and manual records retain their original owners. Open a known older implicit-channel checkpoint with a different saved default.

No Phase 4 work was started.
