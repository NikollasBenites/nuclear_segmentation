# NuCytoSeg Phase 3 integration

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

The optional source field fits the v2 reader. The v1 conversion uses Save As. Existing locking, temporary archive replacement and scientific validation remain active. Allow disk space for the acquisition plus a full checkpoint, and for the previous checkpoint during an ordinary save. Opening restores arrays into memory. Interruption can leave an unpublished temporary file or an incomplete new directory. Reopen the last complete checkpoint or create a fresh destination.

33 native-project, relocation, association and saved-geometry tests passed on Linux. An external acquisition and a self-contained Unicode-named bundle both reopened after moving, including exact uint32 ID 90000. Three Phase 3A checkpoints produced identical normalized scientific records and array hashes with the old and new desktop loaders.

## 3B.5 scientific export profiles

Under Tools, save or preview a versioned scientific export profile. Selections drive the existing scientific worker, destination protection, ROI verification, QC, matched evidence and preparation controller. Additional outputs include original working fluorescence in CZYX order, prepared fluorescence through the existing calibrated exporter and retained nuclear/cytoplasmic ZYX TIFFs in the original integer type. The working fluorescence retains acquired intensity values within the crop and the existing crop fill outside the selected polygon. export_assets.json records channel names, spacing, offset, source/series/time, session revisions and filter settings. Prepared channels retain their explicitly chosen order and intensity conversion sidecar. The original TIFF mask export retains its uint16 limits. An incompatible pair, obsolete preparation or stale measurements block the relevant component.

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
