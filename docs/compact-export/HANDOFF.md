# Compact Scientific Export handoff

December 7, 2026

Implementation commit `cff7e7dce7566389719fc642cdef3d1fb75fb171` on `feature/nucytoseg-qt6-shell`. The remote branch matched the supplied baseline `d76880c2c4b0f5a9796a3083361870242b72fa7d`. The workspace’s earlier checkout was on `work` at `2fed532706aa56122fe7091586722d643fc189b7`, so development used a separate checkout of the feature branch.

Choose **Export → Project Export Workspace → Compact Scientific Export**. The preview and worker share one plan. The planner resolves session and association identities, rechecks revisions at capture and verifies the worker’s file inventory before saving checksums. Compact provenance in the root manifest records canonical table locations and legacy row and column mappings. Standalone QC figures, fluorescence, additional masks, pyramids and proofreading exchange bundles are available through their checkboxes.

## Representative package

- [Actual directory tree](representative-tree.txt)
- [Rendered offline index](compact-index.png)

The fixture used two nuclear sessions, one cytoplasmic session, one ordered pair of each modality and one integrated association. It used a cropped acquisition with calibrated spacing of 10 × 100 × 100 µm, a 100 µm XY origin and an active two-sided Z guard. The effective counting region covered one plane and 0.002 mm³. The reference session had three eligible nuclei and one excluded nucleus. The target session for the nuclear pair was renamed and both nuclear sessions were inactive when the export ran.

| Reference population | View | Count | Density |
| --- | --- | ---: | ---: |
| Total eligible nuclei | Total | 3 | 1,500 nuclei/mm³ |
| Matched nuclei | Automatic | 2 | 1,000 nuclei/mm³ |
| Unique matched cytoplasmic masks | Automatic | 1 | 500 masks/mm³ |
| Matched nuclei | Reviewed | 1 | 500 nuclei/mm³ |
| Unique matched cytoplasmic masks | Reviewed | 1 | 500 masks/mm³ |

The two automatic links shared a cytoplasmic target. Current explicit review coverage was **1/3, partial**. The matched readout uses the same calculation as the export. Cytoplasmic volume fraction has its own result and uses its established voxel-based calculation.

The broad all-ready selection produced **214 physical files**. Its root manifest, scientific tables and reports, retained and counting-region TIFFs, association evidence bundles and occupancy were **78 files** within compact scope. The other **136 files** were ancillary selections such as extra mask populations, standalone figures, fluorescence, TIFF exchange and Zarr chunks. The compact preset produced **29 files**, including the root manifest. This fixture exercised an additional cytoplasmic marker-intensity table. The supplied prototype figures were 28 compact, 224 broad, 90 in scope and 134 optional. The prototype’s full inventory was unavailable for item-by-item comparison. Counts vary with configured ratios, intensity measurements, available representations and selected outputs.

Compared the broad and compact exports from the same captured state. Checks covered the published and derived measurement columns, exact IDs and null targets, review and Undo history, sampled Z planes, label and counting-mask voxels, relative index links, and byte counts and SHA-256 checksums for every indexed file. Independently read the PDF with `pdftotext -layout` and matched all ten numerical rows against the CSV and HTML. The other three rows had unavailable integrated reviewed density. Headless Chromium rendered the actual index HTML and loaded four embedded association figures.

## Automated runs

| Environment | Scope | Result |
| --- | --- | --- |
| Linux Qt offscreen | Export, quantification, profiles, exchange, naming, masks, association science, session management and native project round trips | 136 passed, 2 skipped |
| Linux X11 at 100% with software OpenGL | Compact cases and full Project Export Workspace | 5 passed |
| Linux X11 at 150% with software OpenGL | Compact parity fixture and full Project Export Workspace | 2 passed |
| Linux X11 at 100% with software OpenGL | The NGFF display and integrated association canvas cases skipped offscreen | 2 passed |
| Linux Qt offscreen | Configured nuclear fluorescence ratio, standalone association figures and an optional TIFF exchange in one compact package | 1 passed |

The two offscreen skips passed on a rendered X11 canvas. The compact tests also cover an empty eligible population with positive volume, stale preview rejection, invalid volume, multiple source-bound pairs, ready-only skips and simulated writer failure. Sparse IDs above 2⁵³ were verified at export, including CSV IDs, target joins and nulls. The live measurement backend allocates by label range on this fixture, so the representative acquisition used small labels and the separate sparse-ID export check supplied already-published measurements.

Commands from the feature checkout used Python 3.12, PyQt6 6.11.0, napari 0.10.0, tifffile 2026.11.16 and zarr 2.18.7. The run used `/workspace/scratch/nuclear-segmentation-venv/bin/python` and set `PYTHONPATH=src` and `PYTHONDONTWRITEBYTECODE=1`.

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q \
  --basetemp /workspace/work/compact-final-offscreen \
  tests/test_compact_export.py tests/test_project_export.py tests/test_export_profiles.py \
  tests/test_syglass_files.py tests/test_matched_quantification.py tests/test_quantification_gui.py \
  tests/test_project_export_desktop.py tests/test_export_naming.py tests/test_association_mask_export.py \
  tests/test_phase_2b4_export.py tests/test_ngff_export.py tests/test_nuclear_pairs.py \
  tests/test_multi_association.py tests/test_nuclear_fluorescence_ratio.py tests/test_manual_review.py \
  tests/test_session_management.py tests/test_native_project.py

DISPLAY=:96 QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1 LIBGL_ALWAYS_SOFTWARE=1 \
  python -m pytest -q --basetemp /workspace/work/compact-final-x11 \
  tests/test_compact_export.py tests/test_project_export_desktop.py

DISPLAY=:96 QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1.5 LIBGL_ALWAYS_SOFTWARE=1 \
  python -m pytest -q --basetemp /workspace/work/compact-scaled \
  tests/test_compact_export.py::test_compact_desktop_matches_broad_outputs tests/test_project_export_desktop.py

DISPLAY=:96 QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1 LIBGL_ALWAYS_SOFTWARE=1 \
  python -m pytest -q --basetemp /workspace/work/compact-native-skips \
  tests/test_ngff_export.py::test_exported_pyramid_renders_in_embedded_canvas \
  tests/test_multi_association.py::test_real_canvas_component_pick_and_geometry_handoff

QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests python -m pytest -p conftest -q \
  --basetemp /workspace/work/compact-optional-verified /workspace/work/check_compact_optional.py
```

## Native acceptance pending

macOS and Windows were outside the available execution environment. On those platforms, use the native Qt backend to run `tests/test_compact_export.py` and `tests/test_project_export_desktop.py`. Open the rendered package in a local browser and verify the PDF page links, including paths containing spaces and renamed sessions. A real external-editor TIFF round trip remains pending. The automated comparator verified historical and current manifests, the reference checksum, and added, removed and changed labels through its read-only workflow.
