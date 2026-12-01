# NuCytoSeg Phase 3 completion report


Phase 3E brings role-aware session workspaces, independent association and proofreading routes, the optional Workflow Assistant and a lower Quantification Dashboard. [Phase 3E implementation and validation](PHASE_3E_CONTEXTUAL_INTERFACE.md)
## Interactive sampling

Phase 3D adds live orthogonal fluorescence inspection to Preprocessing and ROI & Counting. The working grid, filtering controller, ROI review and density functions supply the scientific state. The native Qt type scale is shared by the shell and the compact parameter panel. The implementation report records the regression gate, scientific comparisons and rendered Linux evidence. [Phase 3D handoff](PHASE_3D_INTERACTIVE_SAMPLING.md)


The supported Phase 3 work is ready for consolidated native validation. The local panel controls, orthogonal counting workspace, two descriptive measurements, processing presets, portable checkpoints, export profiles and NGFF pyramids are implemented. The two scientific definitions awaiting approval, coarse-resolution brush geometry and native syGlass binding are listed with their evidence below. [Native macOS and Windows checklists](PHASE_3_NATIVE_VALIDATION.md)

## Revisions and implementation record

Development took place on `feature/nucytoseg-qt6-shell`. The starting worktree was clean. The feature started at `9ef61e79410a1e6ae16bfd78e1d75140a48ae232`. Its ancestry includes the native macOS-validated scientific baseline `0a5aa3d595fb573f9950bebcf6e80541c847676c`. The protected main reference at entry was `2fed532706aa56122fe7091586722d643fc189b7`. The final executable revision is **`57414254bff0c70100e071a67d11d870bcb27d4d`**. Its immediate successor, **Publish integrated Phase 3 evidence and consolidated native checklists**, contains the documentation handoff. Resolve that revision using `git log -1 --format=%H -- PHASE_3_NATIVE_VALIDATION.md` on the delivered branch. Each platform needs only the final checkout. [Handoff revision history](https://github.com/NikollasBenites/nuclear_segmentation/commits/feature/nucytoseg-qt6-shell/PHASE_3_NATIVE_VALIDATION.md)

Application filenames in the table are relative to `src/nuclear_segmentation/`. Test modules live under `tests/`.

| Phase | Commit | Changed implementation and focused coverage |
| --- | --- | --- |
| 3A.4 | `77e4ad5` | `desktop_window.py`, `workflow_navigation.py`, `workspace_settings.py` own layout and persistent controls. `test_results_workspace.py` exercises local mouse and keyboard restoration. |
| 3B.1 | `592d9f7` | `counting_inspector.py` reads the measured grid through `quantification_panel.py`. `test_counting_inspector.py` exercises physical coordinates and guard eligibility. |
| 3B.2 | `874888a` | `compartment_metrics.py` consumes published measurements. `analysis_objectives.py`, the quantification panel and scientific export panel/worker expose independent outputs. `test_compartment_metrics.py` checks independent reference values. |
| 3B.3 | `1058025` | `settings_documents.py` handles preview and portable JSON. `processing_presets.py` and `segmentation_panel.py` capture validated pending state. `test_processing_presets.py` covers compatibility, rejection and checkpoint retention. |
| 3B.4 | `963e878` | `native_project.py` and desktop File actions support relative sources and a portable copy. `test_project_portability.py` exercises relocation and exact IDs. |
| 3B.5 | `5f84932` | `export_profiles.py`, `image_export_panel.py` and `image_export_workspace.py` extend the existing scientific export. `test_export_profiles.py` checks independent selections and outputs. |
| 3B.6 | `26bf640` | `ngff_export.py` writes aligned pyramids. `core.py` extends cache validity and optional lazy access. `test_ngff_export.py` covers arrays, metadata and embedded rendering. |
| 3B.7 | `c36df87` | `geometry_panel.py` and `preview_history.py` enforce full-resolution ownership. `test_protected_brush.py` includes a multiscale reference. |
| 3B.8 | `b8ad3c4` | `syglass_files.py`, export controls and desktop Tools actions implement the TIFF exchange. `test_syglass_files.py` checks an unchanged return and a new ID. |
| 3C | `5741425` | Fixed the position of the three arrows and the 3D plot extent after screenshot review. Updated `interface_profiles.py` to guide occupancy through a measured pair, moved full-volume inspection to the existing project worker and included executed per-channel backgrounds in export. `image_import.py` and the project loader distinguish a relative-path fingerprint conflict so an available verified original can still reopen. Added integration assertions and two screenshots. |

## 3A.4 panel restoration

The three arrow buttons below the embedded viewer remain accessible when peripheral panels are hidden, including through a preset or Focus Mode. Qt supplies directional rendering, keyboard focus and Space activation. The left panel also retains its own collapsed rail. Expansion reuses the panel widgets and their models. Optional expanded widths extend the existing workspace/v1 settings. Results height accounts for the splitter handle.

Linux Xorg passed 62 workspace, scientific and rendered appearance tests. Mouse clicks closed and reopened every panel at 1024 × 680 in Dark and 1440 × 900 in Light. At 150% scale the interaction and embedded-canvas appearance tests passed again.

## 3B.1 orthogonal counting volume

Open **Quantification → Inspect counting volume** after accepting the nuclear ROI. Click any section or change an acquisition voxel coordinate. Physical axes incorporate anisotropy and the XY crop origin. Original working fluorescence, actual edited labels, retained masks and effective planes supply the three sections. The optional calibrated 3D point overview samples at most 36 positions per axis and can miss thin structures. Read full-resolution boundaries in the orthogonal planes. Edit tissue and guards in the existing ROI & Counting controls.

Segmentation detects objects. Morphology, channel filters, manual decisions and the established guard and counting-point tests determine eligibility. First/last guards use minimum/maximum object Z with XY centroid at the entry plane. Both/none use centroid sampling. The effective denominator sums reviewed ROI voxel counts on eligible planes times voxel volume. This descriptive retained-object density depends on segmentation and sampling design. Sterio's disector uses paired sections and a defined sampling design. Orthogonal rendering alone provides no unbiasedness guarantee. [Sterio (1984)](https://doi.org/10.1111/j.1365-2818.1984.tb02501.x)

The 38 existing quantification and boundary cases passed. The new anisotropic, offset, irregular-ROI and unilateral-guard test identified a missing fallback for legacy sessions without an explicit source channel. The corrected inspector passed its coordinate, inclusion, volume, 3D and invalidation checks.

## 3B.2 compartment metrics

| Output | Population, numerator and denominator | Interpretation and limitations |
| --- | --- | --- |
| Cytoplasmic volume fraction | On the reviewed nuclear ROI's effective planes, count voxels with any retained label in the compatible cytoplasmic session and divide by sampled ROI voxels. Multiply each count by voxel volume for µm³. Clip partial boundary objects voxel by voxel. | Dimensionless occupancy of segmented, retained cytoplasmic signal. Zero occupied voxels gives zero. A zero sampling denominator blocks execution. No intensity threshold or match classification enters this calculation. |
| Marker intensity | One row per retained nuclear ID and measured fluorescence channel. The existing measurement uses the sum over the complete object's voxels divided by its voxel count, optionally subtracting the executed background percentile. Excluded objects contribute no rows. A retained boundary object contributes its whole measured mask. | Acquisition intensity units. An empty population produces a header-only table. Intensity units depend on acquisition, channel routing, correction and background. Cellpose input normalization is a separate operation. Intensity alone does not establish biological positivity. |
| Cytoplasmic object density (deferred) | Would require an eligible cytoplasmic count divided by calibrated reference mm³. The current cytoplasmic filter only tests object properties. | Selecting a directional entry, centroid or other counting point for branching/truncated cytoplasmic objects requires a scientific decision. A segmented cytoplasmic object can span multiple cells or part of one. |
| Marker-positive fraction (deferred) | Would require eligible positive objects divided by the specified eligible population, with an undefined fraction for an empty population. | Requires a specified compartment, intensity source, control-based classifier, threshold and handling of indeterminate observations. Geometric association supplies none of these definitions. |

Quantification presents current measurements on demand. Independently opt in to either output in Scientific Export. The scientific worker writes compartment_metrics.json with the measured denominator, grid, ROI, filters, revisions and channel provenance. marker_intensities.csv retains exact object IDs and measured column names. Changes to the reviewed ROI, filters, segmentation, membership or measurement inputs require the normal controller recalculation. Every export captures fresh inputs. New exports leave historical files intact.

Linux passed the three metric tests, including the independent 5/11 occupancy, raw mean 8, background-corrected mean 6 and a real scientific export with stale-pair rejection. The existing 35 matched, quantification and profile cases passed across runs. The bulk-selection regression identified a change to the old export selection. The new metrics now require independent opt-in.

## 3B.3 portable processing presets

Tools saves versioned UTF-8 JSON and previews a field-level diff before Apply. A preset targets an ordered channel configuration and session role. It includes preparation routes/percentiles, per-channel correction, pending normalization, Cellpose controls, initial scalar filters and sampling, nominal thickness and overlap thresholds. Save captures reviewed scalar filters when available. These initial conditions are consumed by a future segmentation and initial measurement. Subsequent live filters, acquisition-specific ROIs, model files and reviewer decisions remain project-owned. Channel-specific intensity gates and marker shell definitions are outside this preset version. Preferences, presentation objectives and splitter layouts have independent storage.

Applying updates pending controls and ordinary preview validity. Scientific processing still requires its existing execution action. Executed segmentation and measurement provenance continue to belong to their results. Linux passed 29 preset, project and interface checks, including rejection before mutation and save/reopen of different executed and pending parameters. The preset round-trip passed again with preparation routes.

## 3B.4 project portability

Save As continues to create a new project identity and switch to that copy. File → Save Portable Project Copy writes a separate folder with the acquisition under assets, an independent native checkpoint and a verified SHA-256. Copying reads in 1 MiB blocks. The active project and its dirty state stay available. Move the whole folder. A conventional checkpoint records a POSIX relative path alongside its source path when the source and destination share a filesystem drive. Opening tries the relative file, the recorded location and the existing missing-source relink workflow. Explicit replacements still require the original digest, series, channels, grid and data type.

The optional source field fits the v2 reader. The v1 conversion uses Save As. If the relative file has the wrong fingerprint, the loader tests an available recorded original. Existing locking, temporary archive replacement and scientific validation remain active. Allow disk space for the acquisition plus a full checkpoint, and for the previous checkpoint during an ordinary save. Opening restores arrays into memory. Interruption can leave an unpublished temporary file or an incomplete new directory. Reopen the last complete checkpoint or create a fresh destination.

33 native-project, relocation, association and saved-geometry tests passed on Linux. An external acquisition and a self-contained Unicode-named bundle both reopened after moving, including exact uint32 ID 90000. Three Phase 3A checkpoints produced identical normalized scientific records and array hashes with the old and new desktop loaders.

## 3B.5 scientific export profiles

Under Tools, save or preview a versioned scientific export profile. Selections drive the existing scientific worker, destination protection, ROI verification, QC, matched evidence and preparation controller. Additional outputs include original working fluorescence in CZYX order, prepared fluorescence through the existing calibrated exporter and retained nuclear/cytoplasmic ZYX TIFFs in the original integer type. The working fluorescence retains acquired intensity values within the crop and the existing crop fill outside the selected polygon. export_assets.json records channel names, spacing, offset, source/series/time, session revisions and filter settings. Prepared channels retain their explicitly chosen order and intensity conversion sidecar. The original TIFF mask export retains its uint16 limits. An incompatible pair, obsolete preparation or stale measurements block the relevant component.

Exact fluorescence and retained-mask files keep their existing filenames. For OME-compatible pixel types, the TIFF embeds OME-XML with PhysicalSizeZ/Y/X in µm, ordered channel names and calibrated XYZ positions for each plane. Plane zero starts at the working crop origin. Higher planes advance by the recorded axial spacing.

For pixel types outside the OME schema, including int64, uint64 and float16, the TIFF retains the original samples in a tifffile-shaped series. Its first ImageDescription is UTF-8-compatible JSON (non-ASCII characters may be escaped) with the series shape and axes and a `nucytoseg` object. The object's `format` is `NuCytoSeg exact TIFF v1`. It contains `spacing_zyx_um` (three positive finite numbers), `translation_zyx_um` (three finite numbers) and `channels` (one ordered string per channel, or the mask name). NuCytoSeg validates these fields and reads the calibration and channels directly from the TIFF. Generic readers need support for this description to recover its axial calibration and registration. Both representations retain the adjacent export provenance. Opening a TIFF as a new acquisition uses its local voxel grid.

39 Linux tests passed for profiles, exact-array export, matched results, compartment metrics and existing image/scientific export. The profile round trip checked dtype, values, calibration and channel order and rejected a stale measurement.

## 3B.6 OME-Zarr

Scientific Export can write a chunked working.ome.zarr with acquired working CZYX fluorescence and retained nuclear ZYX labels. Selecting the cytoplasmic mask adds its labels to the same grid. Selecting prepared fluorescence adds a separate prepared.ome.zarr with the actual ordered processing routes and pre-TIFF intensities. Every level records physical scale and crop translation. Label groups point to their parent image. Integer types and IDs survive exactly at level zero. Coarser levels are nearest-neighbor XY samples anchored at voxel zero with full axial resolution. Small objects may disappear at coarse scales.

The writer uses Zarr v2, NGFF 0.4, existing optional Zarr/numcodecs dependencies, Zstd/bitshuffle and chunks up to 1 × 8 × 256 × 256. It slices the source directly per output chunk. open_levels returns read-only Zarr array handles. Dask can wrap these for lazy viewing. The legacy TIFF cache also supports an opt-in lazy handle and checks cached axes, calibration and time selection. Initial TIFF decoding and existing scientific execution still use in-memory data. Budget additional on-disk space for requested TIFFs, pyramids and preparation outputs. [OME-NGFF 0.4](https://ngff.openmicroscopy.org/0.4/)

The four NGFF tests passed across runs. They covered odd sizes, channel ordering, translation, anisotropic scale, exact uint64 ID above 2⁵³, lazy timepoint cache rejection, a real scientific export and a multiscale label/image pair on the embedded Qt/VisPy canvas. Six NGFF, profile and existing TIFF checks passed together before the final two cases were added.

## 3B.7 multiscale editing feasibility

A coarse XY pixel represents several level-zero voxels. Two neighboring full-resolution IDs, or one hidden excluded object and a retained object, can share that footprint. Decimation records only the upper-left sample. There is no inverse mapping that reconstructs the original labels. A paint transaction currently journals exact flattened level-zero indices with before/after integer values, identifies its owning session/revision and clips writes against protected level-zero voxels. Replaying downsampled coordinates through that journal could overwrite omitted objects.

Keep pyramids read-only. Geometry Editing allocates the existing canonical full-resolution preview, even with a multiscale reference open. Exported pyramids are immutable snapshots at their recorded revisions. After an edit, recalculate and export a new store. Future interactive pyramids would need a defined world-space brush rasterized at full resolution, per-voxel protection before journaling and revision-keyed regeneration of affected chunks on Apply, Undo, Redo and saved Undo. Validation must cover odd dimensions, crop offsets, anisotropy, hidden neighbors and interrupted writes.

61 Linux geometry, protected-brush and NGFF cases passed, including a real multiscale reference next to a single-resolution owned edit, protected paint/erase, exact Undo/Redo, saved history and embedded canvas interactions. Stroke hooks now reject a multiscale or foreign data buffer before installation.

## 3B.8 syGlass interoperability

The vendor documents project creation, TIFF conversion and mask block retrieval. The inspected PyPI release 0.87 distributes a Windows .pyd and DLLs. Its distribution metadata identifies Win32 and lists no redistribution license. No supported macOS/Linux binding or validated Python 3.12 Windows binary round trip was established here. No vendor binaries are included. Native SDK integration awaits a supported target environment, redistribution terms if bundling, and evidence that acquisition calibration and stable IDs survive both directions. [Official API examples](https://istovisio.github.io/examples.html) · [Package distribution](https://pypi.org/project/syglass/) · [Vendor format and API information](https://www.syglass.io/faqs-science)

Select **syGlass TIFF exchange** for the retained nuclear mask and aligned multichannel fluorescence. Use the image's OME-TIFF and conversion JSON, the calibrated uint16 mask and syglass_exchange.json. Open the fluorescence in syGlass, verify channel order, scale and landmarks, and import the mask on that grid. Preserve integer IDs and export full-resolution grayscale labels. Tools → Compare Returned syGlass Mask checks the exported reference fingerprint, stack geometry, changed voxel count and added/removed IDs plane by plane. This comparison cannot certify external orientation or calibration. Apply reviewed changes through the existing geometry transaction. IDs above 65535 require an exact-ID format outside this TIFF route. Tools can ask the OS to open an explicitly selected existing .syg file through its registered application.

Nine export and exchange tests passed. They included an unchanged TIFF return, a one-voxel new ID, the 16-bit limit and preservation of the current scientific labels. Actual vendor software and headset validation remain pending.


## Phase 3C validation evidence

Automated execution used Linux x86-64, Python 3.12.14, PyQt6 6.11.0, Qt 6.11.2, napari 0.10.0, VisPy 0.17.0, NumPy 2.5.4, pandas 3.1.1 and Zarr 2.18.7. Xorg with software OpenGL provided a display for the real embedded canvas. Baseline and final collection used the same installed environment. The historical launcher/workflow group and live plots ran in separate processes, following the Phase 3A regression procedure. The two other groups split test files alphabetically before `test_matching_explorer.py` and excluded those independently run groups. Each collected test occurs once in the full gate.

| Linux gate | Early files | Late files | Workflow and appearance | Live plots | Distinct results |
| --- | ---: | ---: | ---: | ---: | --- |
| Phase 3A at `9ef61e7` | 226 | 218 | 12 | 4 | 460 passed and 13 scientific subtests passed |
| Final executable tree at `5741425` | 231 | 228 | 12 | 4 | **475 passed and 13 scientific subtests passed** |

Final collection found 475 tests in 56 files. All ran. The 15 additional tests extend the baseline suite. There were zero failures or skips in the final grouped run. Shorter phase, offscreen, high-DPI and comparison runs overlap this total. The intermittent preprocessing timeout documented at entry did not recur in either complete gate.

| Evidence type | Coverage and scope |
| --- | --- |
| Scientific unit tests | Counting rules by guard side, filter eligibility, matched density with partial/empty populations, clipped occupancy and whole-mask intensity. The independent fixture gives 15 µm³ occupied out of 33 µm³ sampled, 5/11 by volume. Two marker voxel intensities 5 and 11 give a mean of 8 AU and a corrected mean of 6 AU with background 2. |
| Controller and persistence integration | Checkpoint versions, migration/Save As, wrong source identity, masks, reviewed decisions, actual scientific export workers, stale-input rejection, multiple sessions, invalid archives and save conflicts. Counts above include these tests. |
| Headless Qt | A separate Qt offscreen run passed six workspace, processing-preset and export-profile cases with test viewer widgets. These repeat cases in the full gate. |
| Embedded Qt/napari | Real QtViewer/VisPy coverage includes 2D and 3D picks, context menu dispatch, preview/protected paint, guided split/merge, theme/scene preservation and lazy NGFF image/label pyramids. A separate five-test 150% scale run included real embedded appearance and mouse/keyboard panel restoration. |
| Native macOS | Pending for this revision. The earlier developer-validated scientific baseline is the reference for native comparison. |
| Native Windows | Pending for this revision, including mixed DPI, GPU, locking, external application launch and inter-platform relocation. |

To repeat the full gate, install the project with GUI, Zarr and test extras in the supported environment, select PyQt6 and use a functioning OpenGL display. From the repository root, the following groups reproduce the file partition. Each pytest process must succeed.

```python
from pathlib import Path
import subprocess
import sys

files = sorted(Path("tests").glob("test_*.py"))
special = {"test_workflow.py", "test_workspace_appearance.py", "test_live_plots.py"}
ordinary = [p for p in files if p.name not in special]
groups = [
    [p for p in ordinary if p.name < "test_matching_explorer.py"],
    [p for p in ordinary if p.name >= "test_matching_explorer.py"],
    [Path("tests/test_workflow.py"), Path("tests/test_workspace_appearance.py")],
    [Path("tests/test_live_plots.py")],
]
for group in groups:
    subprocess.run([sys.executable, "-m", "pytest", "-q", *group], check=True)
```

### Cross-revision scientific comparison

The old branch generated three native project fixtures. The desktop loaders at 0a5aa3d (the scientific baseline), 9ef61e7 (Phase 3A) and 5741425 (the delivered implementation) opened the same files against the same acquisition paths. After reopening, the harness captured scientific state, normalized mapping order, and hashed each packed array's bytes and the canonical record. UUIDs, scientific IDs, dtypes, geometry, decisions, settings, and executed provenance remained part of the comparison.

| Phase 3A checkpoint | Packed arrays | SHA-256 of reopened record at all three revisions |
| --- | ---: | --- |
| Guided merge with saved geometry history | 10 | `15c3cf8ade88341cf5cac10dcba71ac8bb0250e6aa916e145d573fae37d0e83a` |
| Processed checkpoint | 9 | `8671c0393dbe5b31908dd52d0ded76582913279b0fe2c5fb63f31c261bee8d8d` |
| Reviewed associations | 7 | `a671ac5041d95a544b9e3c8158660e9e3ca671d1b967affe875e340af1853b64` |

The deterministic exact-ID export fixture produced six byte-identical files across revisions, including its automatic classifications, sparse intersections and high-ID measurement CSVs. Its review records and summary are intentionally empty. The complete reviewed sampling export test independently exercises both matched density denominators, partial manual review, explicit targets, timestamped history and the stale-export guard.

A fourth Phase 3A fixture was checkpointed with an accepted ROI and reviewed associations. After reopening on all three revisions under Linux, the scientific export workers produced five byte-identical CSVs. The two JSON files agreed on every field except the fresh export timestamps (`analysis_date` and `captured_utc`). All decision timestamps were preserved. The sample contained four eligible nuclei in 4.86 × 10⁻⁸ mm³, three automatic matches and two reviewed matches. This gives 61,728,395.06 and 41,152,263.37 nuclei/mm³, respectively. One nucleus fell below the overlap minimum, and two reviewed nuclei shared a target. These numbers describe a small synthetic grid.

### Representative interface captures

All captures use synthetic fluorescence and labels on the actual Linux desktop. In the first image the tools, results and context panels are collapsed at 1024 × 680. The three arrows below the image are still reachable.

![Dark workspace with collapsed panels and three restoration arrows](docs/phase-3/collapsed-workspace.png)

The Light counting inspector shows ten detected synthetic objects, eight eligible nuclei, a first-plane guard and the sampled 3D reference. Green and pink distinguish eligible and excluded labels. Cyan indicates the effective ROI, and amber indicates the guard.

![Calibrated orthogonal sections and 3D overview of the reviewed sampling ROI](docs/phase-3/counting-volume.png)

### Operational limits and dependencies

- There are no additions to the package requirements or redistributable binary payloads. NGFF uses the existing optional Zarr 2/numcodecs extra. The Qt GUI, Matplotlib, napari, tifffile, NumPy and pandas were already dependencies. syGlass is separately installed and licensed.
- The orthogonal inspector takes plane views of existing volumes and builds section-sized overlays. The 3D overview subsamples per axis. Voxel occupancy scans one plane at a time, and the GUI inspection runs in a worker. Measurements and original TIFF decoding still materialize data. The exporter can hold a per-object/per-channel table while writing it. Project compression, digest verification and save/open can consume substantial time and disk space. In a Linux process with a synthetic two-channel 32 × 384 × 320 uint16 stack, uint32 labels and a boolean ROI (33.75 MiB total), occupancy took 0.002 s. Writing three aligned levels took 0.196 s and 14.93 MiB on disk. Peak process RSS rose from 144.96 MiB after input creation to 154.96 MiB after writing and reading a label plane. Level zero preserved ID 90000. Production-scale latency, RAM, disk peaks and GPU/model throughput require recording on representative native hardware.
- Project/package and external comparison operations use the desktop worker and restore the UI on completion. The established filtering, matching, geometry and export controllers retain their own validity and transaction checks. Interrupted initial project creation can require a new destination. Coarse display can omit small labels. External TIFF comparison checks voxel indices and label values. Orientation and physical registration in the vendor application require checking landmarks.
- Linux coverage includes accessible button names, tooltips, focus, keyboard activation, table selection and mouse geometry. VoiceOver, Narrator, native menu placement, mixed-DPI picking, file associations, true cross-OS path handling, device-backed Cellpose and a real vendor round trip are pending. Historical Qt teardown sensitivity motivated the documented process grouping. Upstream deprecation warnings remain in the installed stack.

## Independent pre-validation audit

The development branch matched the independently reviewed revision `5962f0188f3ee98140d60208662ac1f400952da6`. The scientific reference was `0a5aa3d595fb573f9950bebcf6e80541c847676c`. The following reproductions and automated checks used Linux, Python 3.12.14, Qt 6.11.2/PyQt6 6.11.0, napari 0.10.0, tifffile 2026.11.16, Zarr 2.18.7 and Xorg with software OpenGL.

| Finding | Reproduction, correction and regression coverage | Changed implementation |
| --- | --- | --- |
| AUD-01 · confirmed defect | A cropped exact-value export had no OME-XML and NuCytoSeg could not recover axial calibration from its TIFF. The exact writer now uses OME where the sample dtype permits it and the versioned shaped-TIFF description above for other types. The export tests inspect OME-XML, physical plane positions, channel order and JSON within the TIFF. Both image and mask reimports compare values and dtype, including an unsigned label of 2⁶³ + 17. | `export_profiles.py`, `core.py`, `image_import.py` |
| AUD-02 · confirmed defect | The reviewed controls accepted 2D stitching at 0.00001, stored 0 and then failed scientific validation. Presets are checked against the actual control bounds and decimal precision before preview or application. Tests check the rejected preview, a successful preview and application at 0.0001, numeric boundaries, cross-field constraints, unchanged controls after rejection and retained executed segmentation. | `processing_presets.py`, `segmentation_panel.py`, `z_correction_panel.py` |
| AUD-03 · confirmed design limitation, corrected | A compatible fresh acquisition rejected a corrected-input preset before the user could calculate its first correction. The controls now retain desired routes. Preparation requires a calculated report matching the selected options. Normalization also requires that correction to be applied. Tests exercise a preset round trip across acquisitions, execution before and after each prerequisite, and an older report with different options. | `processing_presets.py`, `preprocessing_panel.py`, `image_preparation_panel.py`, `normalization_workspace.py`, `image_preparation_workspace.py`, `z_correction_panel.py`, `desktop_window.py` |
| AUD-04 · confirmed guard inconsistency | A paused automatic Matching worker allowed New Project to reach the image dialog. Close Project also allowed teardown while application shutdown was blocked. New, Open, Close Project, Save and shutdown now wait for completion. Tests use a real paused worker with a reviewed pair and persisted checkpoint, then compare masks, decisions and checkpoint bytes and reopen the project. Direct project replacement or invalidation still exercises rejection of obsolete publication independently of the UI guard. No cross-project scientific overwrite was reproduced. | `desktop_window.py` |
| AUD-05 · regression risk unconfirmed on Linux | Manually adjusted left and right widths and results height survived repeated local toggles and a restart with all panels collapsed. Focus Mode restored a mixed layout. All four Phase 3A visibility/collapse combinations migrated as expected, including the former 44-pixel rail. The original panel and QSettings code passed these checks. Phase 3A did not store the prior expanded width for a hidden or compact panel. | Tests in `test_desktop_shell.py` |
| AUD-06 · confirmed defect | Selecting NGFF without its optional dependency reached worker startup. Preflight now checks Zarr availability, legacy TIFF and syGlass label ranges, marker filename conflicts and prepared TIFF layout/conversion restrictions. Tests force an absent dependency, an out-of-range ID, a negative uint16 conversion input and an oversized ImageJ layout. Destination protection and cleanup after an actual write failure are exercised separately. | `export_profiles.py`, `image_export.py`, `image_export_workspace.py`, `syglass_files.py` |

Additional lifecycle tests canceled Save As and LIF series selection, rejected a damaged TIFF and tried both missing and wrong-digest replacement acquisitions. They compared the active scientific records, decisions and checkpoint bytes, then reopened the saved analysis. The interrupted-save regression also ran.

Two checkpoints were generated by the validated scientific revision and reopened through both desktop versions. The processed checkpoint contained an offset polygon crop, applied correction and normalization, reviewed ROI, density and uint32 ID 90000. Its normalized scientific records and nine serialized array hashes matched byte for byte. The reviewed-association checkpoint also matched, including both sessions, review history and seven array hashes.

The complete correction gate ran all 491 collected tests using the four process groups documented above. The first group passed 241 tests and 13 scientific subtests, the second passed 234 tests, workflow and workspace appearance passed 12, and live plots passed four. There were zero failures or skips. The focused tests additionally exercised the real preview dialog, a deliberately paused worker and simulated missing dependencies. During test development, a partial synthetic correction report caused a Qt abort when its channel was inspected. The preparation fixture now runs the actual correction worker, and its original scientific assertions passed in the focused and complete gates.

The consolidated native checklist includes the audit reproductions and evidence to record on macOS. Native macOS and Windows validation of these corrections remains pending. [Native validation checklist](PHASE_3_NATIVE_VALIDATION.md)

## Phase 4 entry criteria

1. Record both native sessions against the final feature revision, along with hardware, renderer, datasets, screenshots, elapsed time, RAM and disk peaks. Resolve or explicitly accept any platform-specific discrepancy.
2. Confirm exact geometry, retained IDs, ROI denominator, reviewed decisions and scientific outputs on representative native projects, including a project moved between platforms. Investigate any unexplained change before using the revision for production acquisition analysis.
3. For work on the two deferred metrics, obtain a written cytoplasmic object sampling rule and a control-based marker classifier with an eligible population, thresholds and indeterminate/empty policy. For coarse editing, agree a full-resolution stroke footprint and regeneration tests. For native syGlass, obtain supported SDK/platform/licensing information and validate a calibrated exact-ID round trip on the target installation.

[Consolidated native validation](PHASE_3_NATIVE_VALIDATION.md) · [Phase 3A handoff](PHASE_3A_IMPLEMENTATION.md) · [Native scientific reference](PHASE_2_COMPLETION_HANDOFF.md)
