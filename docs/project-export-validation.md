# Project Export implementation and validation

The implementation is on `feature/nucytoseg-qt6-shell` in `NikollasBenites/nuclear_segmentation`. The starting point was `7239e3a5569dc76c1ff632e4ba95cac67466eb6a`. The remote branch and the requested start agreed. The implementation began in a clean checkout. All implementation commits are local.

## Existing export mechanisms and disposition

| Starting mechanism | Existing products and dependencies | Project workspace |
| --- | --- | --- |
| Desktop scientific stage and report | CSV and TXT summaries, complete/retained/excluded/guard object tables, perinuclear tables, JSON analysis configuration, QC PNGs, scientific PDF and legacy mask TIFFs. Published nuclear measurements, accepted ROI and current valid quantification. | The adapter captures the named nuclear session and passes its namespace to the existing writers. CSV, TIFF, graphics and report bundles are individually selectable. |
| Cytoplasmic object-table export | Measured object CSV and JSON measurement provenance. | The same table writer accepts the requested role, including independent nuclear object tables. |
| Nuclear–cytoplasmic quantification | Automatic, final, intersection and both measurement tables plus JSON containing the validated reference density. | The matched-quantification writer accepts a named pair. Classes can be exported before the matched-density bundle is ready. |
| Nuclear–nuclear dashboard | Candidate/object tables, measurements, QC figures, JSON review history and quantification, optional configured ratio observations and graphs. | The pair snapshot and package writer retain the ordered reference and target and their existing review vocabulary. |
| Multi-marker dashboard | Integrated reference, relationship, intensity and observed-combination tables, summaries, component records and graphs. | Capture the named selection, its common reference, components and review evidence. Partial evidence is available as an explicitly labeled selection. |
| Association class masks | Per-side exact-ID TIFFs and a membership JSON for each automatic or reviewed decision set. | The existing membership rules accept an explicit pair. Select individual classes, an entire pair or omit empty classes explicitly. |
| Compartment metrics | Marker intensities, cytoplasmic occupancy and JSON describing the counting population. | The existing writers receive the requested reference and target. Occupancy uses the eligible reference ROI, counting planes and voxel spacing. |
| Multichannel image export and additional assets | Calibrated ImageJ/OME-TIFF, float32 or uint16 visualization, exact native TIFF, NGFF image and label pyramids. | Reuse prepared channel buffers, the exact-TIFF encoder and the existing pyramid writer. Original, corrected, session-normalized and prepared fluorescence have independent selection and channel order. |
| syGlass exchange and return | Fluorescence TIFF, reference label TIFF, exchange manifest and returned-mask comparison. | The existing exchange writer accepts the named fluorescence representation, ordered channels and one compatible mask. Its version-1 manifest retains the original comparison fields. |
| Native project save and settings transfer | Resumable analysis checkpoint and portable JSON controls. | Native checkpoints keep their previous schema. Settings transfer previews v1 migration and v2 configurations before applying them. |

## Ownership and package architecture

The workspace inventories acquisition representations, sessions, ordered pairs and integrated associations by stable IDs. Display names are labels. Previews bind output choices to those IDs, relevant revisions, acquisition grid, channel indices and expected relative files. Confirmation rechecks evidence and binds the worker to published buffers and captured tables or settings. The worker uses the application's existing thread and project lifecycle. Each specialized writer retains its own scientific metadata.

The numbered directory convention covers scientific results, fluorescence, masks, associations, ROIs, QC, reports and external exchange. Only selected groups are created. Simple export places standalone files at the root and preserves specialized bundles and stores. Paths use safe display names with disambiguating ID suffixes. Execution reserves a new root, atomically updates its JSON manifest, and records individual file sizes and SHA-256 digests. A file system or writer error can leave a recoverable partial directory. If the volume is completely full, the last successfully published manifest can still say `incomplete`.

The output-specific prerequisites, mask definitions, class denominators, channel storage choices, recovery routes, migration restrictions and manual acceptance procedure are in the [workspace guide](project-export.md).

## Files changed

The code revision validated for this report is `067428d3a13d8801e58c0513e84cd4455299bfa8`. Its documentation-only successor contains this report. The first adapter commit included generated interpreter caches. The following commit removed those additions, preserving the history. The final source diff contains no generated caches.

- **New export modules** — `export_plan.py`, `export_sources.py`, `export_images_project.py`, `export_members.py`, `project_export_panel.py`.
- **Modified scientific and format adapters** — `association_mask_export.py`, `association_review.py`, `core.py`, `export_profiles.py`, `image_export.py`, `image_export_workspace.py`, `matched_quantification.py`, `multi_quantification.py`, `scientific_input.py`, `stages/export.py`, `syglass_files.py`.
- **Modified published state and settings** — `project_state.py`, `native_project.py`, `normalization_workspace.py`, `image_preparation.py`, `image_preparation_workspace.py`, `settings_documents.py`.
- **Modified desktop and navigation** — `context_panel.py`, `desktop_window.py`, `image_export_panel.py`, `multi_panel.py`, `nuclear_dashboard.py`, `nuclear_panel.py`, `quantification_dashboard.py`, `workflow_navigation.py`, `workflow_progress.py`, `workflow_recovery.py`.
- **New tests** — `tests/test_project_export.py`, `tests/test_project_export_desktop.py`.
- **Adapted existing desktop tests** — `tests/test_association_mask_export.py`, `tests/test_desktop_shell.py`, `tests/test_multi_association.py`, `tests/test_nuclear_panel.py`, `tests/test_workflow_recovery.py`.
- **New documentation** — `docs/project-export.md`, `docs/project-export-validation.md`.
- **Updated documentation** — `README.md`, `PHASE_2B_4_MULTICHANNEL_EXPORT.md`, `docs/nuclear-association.md`, `docs/workflow-recovery.md`.

Module paths above are relative to `src/nuclear_segmentation/`.

## Observed export on Linux

The real-window test used Python 3.12, PyQt6, napari, X11 and software OpenGL. It loaded a synthetic two-channel calibrated OME-TIFF and supplied deterministic segmentation labels to the normal desktop measurement workflow. It created two nuclear and two cytoplasmic sessions, one pair of each modality and an integrated association. It entered Export from both scientific roles and all three association modes, checked preparation recovery, generated reordered prepared fluorescence, restored the selection and wrote three packages. A subsequent run also wrote the validated counting-eligible label population and compared it with the published nuclear population. A separate keyboard test filtered by acquisition source, checked an image, deselected its first channel and used the Export button. TIFF readback contained exactly the second channel. The package acceptance case exercised a 1024 × 680 light layout and a 1440 × 900 dark layout. Native 100% and 150% scaling were exercised. External syGlass and a GPU segmentation model were outside this test.

| Package | Actual contents |
| --- | --- |
| `Available` | Two requested representations. One working image written, one unprepared representation explicitly skipped with its reason. |
| `Example_Export` | 21 requested outputs from nine sources, 72 indexed files plus the root manifest, 915,992 indexed bytes. All 72 file hashes independently recomputed successfully. The manifest itself contains the integrity index. |
| `Simple_Export` | One raw TIFF from an inactive cytoplasmic session and the root manifest. |

Selected actual paths from the organized package follow. The pair and session directories in a different project will carry different suffixes.

```text
Example_Export/
  export_manifest.json
  01_Scientific_Results/Nuclear_901ad244ed/Nuclear_901ad244ed_csv/mntb_density_summary.csv
  02_Fluorescence_Images/Original_working_0682c5f207.tif
  02_Fluorescence_Images/Prepared_multichannel_b0f4b2e799.ome.tif
  02_Fluorescence_Images/Prepared_multichannel_b0f4b2e799.ome.tif.json
  03_Segmentation_Masks/Nuclear_901ad244ed/Nuclear_901ad244ed_excluded.tif
  04_Associations/Nuclear_Cytoplasmic/Nuclear_→_Cytoplasm_1f4885034a/Nuclear_→_Cytoplasm_1f4885034a_reviewed_masks/target_reviewed_matched.tif
  04_Associations/Multi_Marker/Nuclear_→_Nuclear_marker_→_Cytop_e1d91e2d6f/Automatic_Masks/Nuclear_→_Nuclear_marker_→_Cytop_e1d91e2d6f_automatic_81a883290c.tif
  05_Scientific_ROIs/Nuclear_901ad244ed/Nuclear_901ad244ed_tissue_roi.tif
  06_Quality_Control/Nuclear_901ad244ed/Nuclear_901ad244ed_png/qc_volume_distribution.png
  07_Reports/Nuclear_901ad244ed/Nuclear_901ad244ed_pdf/analysis_report.pdf
  08_External_Exchange/syGlass/Cytoplasm_b58f77f21c_syglass/syglass_exchange.json
```

This abridged excerpt preserves values from the actual root manifest. Only one completed output and file are shown.

```json
{
  "format": "NuCytoSeg project export",
  "version": 1,
  "export_id": "1cd662b0-790f-4b12-8067-a0a6b12deb23",
  "organization": "organized",
  "preset": "Custom Export",
  "status": "completed",
  "acquisition": {"working_shape_czyx": [2, 3, 8, 9], "spacing_zyx_um": [2.5, 0.6, 0.3], "series_index": 0, "time_index": 0},
  "completed": [{
    "outputs": [{"source": ["session", "nuclear"], "output": "csv", "geometry_revision": 1}],
    "files": [{
      "path": "01_Scientific_Results/Nuclear_901ad244ed/Nuclear_901ad244ed_csv/mntb_density_summary.csv",
      "file_type": "csv",
      "bytes": 1004,
      "sha256": "f4452ef5acd00b8d32245bea85922c054d2c6bd9a27da8d7b9b829def56156c5"
    }]
  }],
  "skipped": [],
  "failed": []
}
```

## Scientific equivalence

The starting revision independently processed the same source and deterministic nuclear segmentation with the same filtering and accepted ROI. Ten scientific CSVs matched the project package byte for byte, including all object properties, retained and excluded tables, perinuclear metrics, ROI by Z and the density summary. The eleventh CSV, `analysis_summary.csv`, matched in every field except its run timestamp. The original and retained label voxels matched exactly. The legacy uint16 ROI and the binary ROI had identical membership. On this fixture, both preparations counted one eligible nucleus in 97.2 µm³. This checks the export contract for a synthetic sample.

In the organized package both decision views contained one reference with the ordered pattern “Associated, Associated”. Both denominators were one. Its nuclear–nuclear automatic reference mask and the nuclear–cytoplasmic reviewed target mask each contained label 1. Each class sidecar specified the side and its pair identity.

The committed tests also compare channel values after reordering and conversion, integer IDs above 2⁶³, inactive-session masks and association membership after disk readback. Level-zero NGFF images and labels are checked against source pixels. Prepared syGlass fluorescence is compared to the original zero-anchored per-channel conversion, and the unchanged returned mask yields zero changed voxels. Native checkpoint, filtering, quantification, ratio, geometry and review suites provide separate algorithm and lifecycle coverage.

## Regression runs

All tests used the installed dependency versions. The full regression runs used the original development environment. The separate desktop runs used the same installed GUI and scientific libraries in an environment without torch or Cellpose. The segmentation fixture supplies deterministic labels.

| Run | Outcome |
| --- | --- |
| Original revision, entire suite, Qt offscreen | 624 passed, 29 skipped, 3 failed and 13 scientific subtests passed. |
| Final code, focused project export, v1/v2 profiles and Workflow Recovery, Qt offscreen | 31 passed, 3 skipped. |
| Final code, project export plus class masks, multichannel TIFF, NGFF and syGlass suites, native X11 at 150% | 26 passed. |
| File comparison with the actual starting-revision scientific writer | 1 passed, comparing 11 CSVs and three 3D volumes. |
| Final code, all 77 test modules in three disjoint Qt-offscreen runs | 638 passed, 29 skipped, 2 failed and 13 scientific subtests passed. |

The failing tests in the final complete collection were

- `tests/test_results_workspace.py::test_drag_layers_divider_and_restore_layout`
- `tests/test_sampling_controls.py::test_matching_type_and_slider_at_narrow_and_wide_sizes`

The original full run failed the live-plot debounce, layer-divider restore and sampling-control font-size tests. The Z-correction collapse test also failed when replaying the same first 63 tests against the starting revision. On X11 the final Z-correction collapse, live-plot and divider tests passed. The sampling editor reported 9 pt where its assertion expected 14 pt on both revisions. An intermediate unsharded development run also exceeded the existing five-second wait for the Z-correction worker in the multichannel-preparation test while other suites were running. The full preparation module subsequently passed in the focused run. These assertions remain active. The additional independent export tests include a simulated disk failure after two successful files, a committed deletion with a subsequent uncommitted edit preview, collision refusal, and rejection of profiles belonging to another timepoint.

To repeat the full regression run, execute `python -m pytest -q` from the repository root. To repeat the Linux desktop/format checks on an X11 display, run the following with the GUI and optional zarr dependencies installed.

```sh
QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1.5 LIBGL_ALWAYS_SOFTWARE=1 python -m pytest -q \
  tests/test_project_export.py tests/test_project_export_desktop.py \
  tests/test_association_mask_export.py tests/test_phase_2b4_export.py tests/test_ngff_export.py tests/test_syglass_files.py
```

## Remaining validation

The Linux test uses the actual desktop window and napari canvas on an X server with software rendering. Physical macOS and Windows displays, third-party NGFF viewers, a live syGlass import/proofreading/return, GPU execution and production-size acquisition throughput remain unverified. A fully validated external round trip requires opening the package in syGlass, preserving the calibrated grid and integer IDs, returning a full-resolution mask and checking the reported differences in NuCytoSeg.

An integrated combination represents unique reference objects for an observed ordered pattern. Component targets retain their pair-specific memberships. A version-1 combined NGFF profile that included a second label role or prepared store requires explicit reconfiguration. A checkpoint with processing settings alone requires current published pixels for the requested processed representation. Large compressed file sizes and generated Zarr chunk counts are known after writing. A started specialized writer runs to completion or failure without mid-file cancellation.
