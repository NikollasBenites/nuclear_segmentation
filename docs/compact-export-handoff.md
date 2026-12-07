# Compact Scientific Export handoff

December 7, 2026

The implementation is at `5eb342ef25b50ba0d046976de3006874242ae14f` on the local `codex/compact-scientific-export` branch. It is based on `d76880c2c4b0f5a9796a3083361870242b72fa7d`, the fetched head of `feature/nucytoseg-qt6-shell`. The development worktree is `/workspace/work/compact-scientific-export`.

In NuCytoSeg, open **Export → Project Export Workspace** and choose **Compact Scientific Export**. Review the source-bound selections and expand **Preview Files and Requirements**. In the finished package, open `START_HERE.html` to read the density overview and follow links to session files or association evidence. The [Project Export Workspace guide](project-export.md) documents the preset and the 3D Proofreading TIFF Exchange.

## Representative package

The fixture uses two nuclear sessions, one cytoplasmic session, one pair of each modality and one integrated association. It includes a renamed inactive session, a calibrated crop, a first-plane Z guard, an excluded object, partially reviewed associations and a published label ID of `18014398509481989`. The accompanying numerical regression uses a separate denominator of 0.002 mm³.

| Physical files | Count |
| --- | ---: |
| Complete Scientific Archive, including the root manifest | 204 |
| Broad files corresponding to optional outputs | 126 |
| Broad files contributing to the compact scope | 78 |
| Compact package, including the root manifest | 28 |

The comparison assigns broad files to the compact scope when their evidence is carried into a canonical table, the consolidated report, the index or the manifest. Standalone SVGs count as optional. The supplied prototype reported 224 broad files and 28 compact files. The fixture available here generated fewer broad files, with 126 optional and 78 in scope. The archive run exported ready outputs and skipped one legacy uint16 TIFF bundle because the reference has a wider label ID. This fixture also used its own graph, ratio, fluorescence and Zarr selections. Physical counts depend on the selected sources, which scientific results are available and how many chunks a store emits.

| Population | Count | Density | Units |
| --- | ---: | ---: | --- |
| Total eligible nuclei | 3 | 1,500 | nuclei/mm³ |
| Automatic matched nuclei | 2 | 1,000 | nuclei/mm³ |
| Automatic unique matched cytoplasmic masks | 1 | 500 | masks/mm³ |
| Reviewed matched nuclei | 1 | 500 | nuclei/mm³ |
| Reviewed unique matched cytoplasmic masks | 1 | 500 | masks/mm³ |

The numerical regression verifies partial review coverage of 1/3. The representative export uses a small synthetic sampling volume of approximately `5.04e-08 mm³`. Counts and source IDs remain exact. The CSV preserves available floating-point precision and the HTML and PDF use the same eight-significant-digit display format.

The deliverables are under `/workspace/output`. The projectless output mount was unavailable in this execution environment.

- `compact-example.zip` contains the complete offline package and its relative links.
- `compact-export-tree.txt` lists all 28 physical files.
- `compact-index.png` renders the offline density overview.
- `compact-export-handoff.md` is a workspace copy of this handoff.

## Validation

| Environment and scope | Result |
| --- | --- |
| Linux, Qt offscreen, export and scientific regression gate | 153 passed and 2 display-dependent skips |
| Linux, Qt offscreen, final implementation and representative package | 6 passed |
| Linux, Qt xcb and software OpenGL, final desktop and compact tests | 2 passed |
| Linux, Qt xcb and software OpenGL, the two canvas cases skipped offscreen | 2 passed |
| Native macOS and Windows | Validation remains open |

The representative export compared broad and compact measurement columns, filter flags, retained IDs, sparse intersections and joined automatic and reviewed records. It verified a reported undo, TIFF voxels, dtypes, axes, spacing and crop origin. It checked optional figure output, both exchange manifest formats, migrated selections, unchanged returned masks, ready-only export and partial-failure reporting. Separate readback checked all 12 density rows against the HTML and PDF, both nuclear report page links, relative HTML links and all 27 SHA-256 entries. The ZIP contents passed integrity verification.

Large-ID acceptance starts with published measurements. Attempting to measure the synthetic sparse raw label directly exceeded the existing measurement routine's dense allocation. The fixture remaps a published label and its measurement index together before running counting, matching and both export paths.

The environment used Python 3.12.14, PyQt6 6.11.0 and napari 0.10.0. Commands below assume that `python` points to the prepared environment. Use a fresh destination for fixture generation.

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
QT_QPA_PLATFORM=offscreen python -m pytest -q \
  tests/test_compact_export.py tests/test_project_export.py tests/test_project_export_desktop.py \
  tests/test_matched_quantification.py tests/test_export_profiles.py tests/test_export_naming.py \
  tests/test_association_mask_export.py tests/test_syglass_files.py tests/test_quantification_gui.py \
  tests/test_nuclear_pairs.py tests/test_multi_association.py tests/test_nuclear_fluorescence_ratio.py \
  tests/test_integrated_matching.py tests/test_phase_2b4_export.py tests/test_ngff_export.py \
  tests/test_manual_review.py tests/test_native_project.py --tb=short

QT_QPA_PLATFORM=offscreen NUCYTOSEG_COMPACT_FIXTURE=/path/to/new/compact-example \
  python -m pytest -s -q tests/test_compact_export.py tests/test_matched_quantification.py --tb=short

DISPLAY=:94 LIBGL_ALWAYS_SOFTWARE=1 QT_QPA_PLATFORM=xcb python -m pytest -q \
  tests/test_project_export_desktop.py tests/test_compact_export.py --tb=short

DISPLAY=:94 LIBGL_ALWAYS_SOFTWARE=1 QT_QPA_PLATFORM=xcb python -m pytest -q \
  tests/test_multi_association.py::test_real_canvas_component_pick_and_geometry_handoff \
  tests/test_ngff_export.py::test_exported_pyramid_renders_in_embedded_canvas --tb=short

pdftotext -layout compact-example/07_Reports/scientific_report.pdf scientific-report.txt
```

The 153-test gate preceded the final display formatting and worker adjustments. The focused offscreen and X11 commands exercised the implementation commit, including the simulated late index-write failure. Native macOS and Windows acceptance can use the desktop test commands in the project export guide. A round trip in a third-party proofreading application also remains open.
