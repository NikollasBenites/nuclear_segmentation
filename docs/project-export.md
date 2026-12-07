# Project Export Workspace

Open **Export → Project Export Workspace** in either analysis mode. Four visible category controls show the number of selected outputs. Choose a category and source. Each output has a checkbox, a description and a readiness status. Select a checkbox with the mouse or focus it and press Space. **Select Ready** and **Clear Shown** apply to the displayed source and filters. Selections carry across categories and sources. Opening Export from a dashboard can add that dashboard’s results.

- **Scientific Results** lists segmentation sessions and stored associations. Choose the results, reports or figures supported by that source.
- **Fluorescence Images** shows original working, applied Z-corrected, session-normalized and prepared fluorescence. Choose a representation, then review its channel list and storage settings.
- **Segmentation & Association Masks** groups outputs under **Segmentation Sessions**, **Association Classifications** and **Scientific ROI and Sampling Masks**. Select sessions in turn to configure different geometry versions for each. For an association, choose its stored name, evidence and population. Integrated patterns apply to reference objects.
- **External Software Exchange** configures 3D Proofreading TIFF Exchange packages. Choose the fluorescence representation, channel order, mask session and geometry version. Readiness checks use the calibration and working grid of the chosen sources.

One project export can include inactive nuclear and cytoplasmic sessions, multiple ordered pairs and multiple integrated associations. The selectors use session or association IDs. Session names may be changed or duplicated. Channel order uses acquisition channel indexes. The summary shows the output and source counts, pending requirements, planned file count and package name. Hover to see the full destination path. The export button stays at the bottom of the workspace while you scroll.

## What each output requires

| Category and output | Published input and interpretation |
| --- | --- |
| Scientific Results · Object measurements | Current committed geometry, compatible measurements and the owning session’s object table. The CSV includes the published columns. Its sidecar identifies retained IDs and executed filters. |
| Scientific Results · Density and scientific tables | Current nuclear measurements, accepted compatible scientific ROI, valid counting configuration, calibrated positive effective volume and matching quantification. The bundle preserves the existing counts, denominators, filter decisions, perinuclear metrics and analysis summaries. |
| Scientific Results · Scientific PDF or QC PNGs | Uses the validated nuclear scientific report or figure writer with its analysis configuration. |
| Scientific Results · Marker intensities and cytoplasmic volume fraction | Uses the existing eligible nuclear counting population. Occupancy additionally uses the selected pair’s measured cytoplasmic labels and the reference sampling region. |
| Scientific Results · Nuclear–nuclear evidence | Current ordered pair. Includes object and candidate tables, reviews, QC, optional configured fluorescence ratio observations and available reference-based densities. Pairwise evidence can exist before a density is available. |
| Scientific Results · Nuclear–cytoplasmic evidence | Current pair and validated reference counting record matching exactly the retained nuclear population. This existing bundle includes matched densities. Its class masks are available independently. |
| Scientific Results · Multi-marker evidence | Current components with one common reference. Includes wide reference and relationship tables, component provenance, observed patterns, intensities and graph files. A separately labeled partial package can preserve an existing incomplete selection with its component validity states. |
| Fluorescence Images · Original working | Calibrated working acquisition. Includes the working crop, series, timepoint and selected channels. Native TIFF preserves original working intensities. |
| Fluorescence Images · Applied Z correction | Published corrected arrays from the selected channels on the current grid. A checkpoint containing only saved gains needs current pixels before this choice is available. |
| Fluorescence Images · Session-normalized | A current applied normalization and its published preview from the exact owning session and channel. Two sessions can expose different representations of the same channel. Preview provenance describes its intensity transform and ROI. |
| Fluorescence Images · Prepared multichannel | Current image preparation with all selected channels on the working grid. Preparation may mix routes, including tile normalization. Use **Prepare image channels** to generate missing pixels. |
| Segmentation & Association Masks · Raw and edited | Read-only original segmentation or committed effective geometry on the correct grid. Independent of measurements and ROI review. The edited option identifies an unchanged original when the session has no edits. |
| Segmentation & Association Masks · Retained and excluded | Current authoritative retained IDs and matching measured geometry. Excluded objects come from the effective geometry outside those IDs. Deleted objects have no geometry in this population. |
| Segmentation & Association Masks · Eligible counting nuclei | Requires the validated counting record for this exact retained population. Exports whole reference nuclei with their original IDs, the recorded sampling rule and the reviewed ROI identity. |
| Segmentation & Association Masks · Guard or marker populations | Published guard flags or executed individual and combined marker-filter definitions on current measured objects. The legacy scientific TIFF package retains its reviewed-counting and uint16 requirements. |
| Segmentation & Association Masks · Scientific tissue ROI | Compatible stored geometry, explicitly labeled provisional or reviewed. Exporting the ROI preserves its review state. The effective counting region also requires validated counting and uses the recorded eligible Z planes. |
| Segmentation & Association Masks · Pair classes | Current association evidence and compatible source populations. Filter by automatic or reviewed evidence and reference, target or both populations. Check individual classes or choose **Select Ready** to add all ready classes shown for the exact pair. |
| Segmentation & Association Masks · Integrated combinations | Current component evidence. Each observed ordered combination identifies unique reference nuclei for the automatic or reviewed view. The manifest records reference IDs, component order, evidence and review revisions. Target populations remain available through their individual pairs. |
| External Software Exchange · 3D Proofreading TIFF Exchange | An explicitly selected fluorescence representation and one compatible raw, edited or retained session label volume with IDs in 0–65535. One package per mask owner. |

### Class-mask interpretation

Nuclear–nuclear automatic classification uses each side’s matched, unmatched, ambiguous and conflict populations. Reviewed references can be matched, unmatched, rejected, unresolved, not reviewed or require review. Reviewed targets have a current reviewed link or no reviewed link.

Nuclear–cytoplasmic reference classes follow the automatic or reviewed nuclear decisions. Matched target membership uses the accepted partner. Other target classes include every cytoplasmic object intersecting a reference in that class. One target can participate in multiple classes. **No participation** covers the remaining retained targets. Object classifications, unique participating objects and accepted relationships have distinct denominators.

Class files preserve whole objects, background zero and original integer identities. A nonempty class with IDs above 65535 retains its wider label representation. Each class bundle includes its own membership and spatial metadata. Empty selected classes produce zero stacks unless **Skip empty classifications** is enabled. The root manifest records explicitly omitted empty classes.

### Fluorescence storage and exchange

Under **Fluorescence Images**, choose a representation, check channels and drag them into output order or use **Move Up** and **Move Down**. Each representation remembers its order and storage settings. **External Software Exchange** has its own fluorescence selector. Channel selections are shared when both categories use the same representation. Selecting an exchange package includes its fluorescence and mask.

OME-TIFF uses calibrated CZYX. ImageJ TIFF uses ZCYX and carries ImageJ stack calibration. Native exact TIFF supports common native channel dtypes and uses NuCytoSeg’s embedded exact-TIFF metadata for dtypes outside OME. Float32 preserves the processed intensity scale within its numeric range. Visualization uint16 independently maps each channel from zero to its whole-volume maximum, retains zero-only channels and rejects negative values. Use native intensity data and executed measurements for scientific fluorescence ratios. Display settings never enter the TIFF conversion.

OME-Zarr uses the existing NGFF 0.4 image pyramid writer. The session label-pyramid option includes selected original working fluorescence with its exact retained label pyramid. Install the existing **zarr** optional dependency for this format. Level zero preserves the working grid. Coarser levels are for inspection.

The 3D Proofreading TIFF Exchange writes one bundle per mask owner under `08_External_Exchange/TIFF_Exchange/<session>/`. It contains `fluorescence.ome.tif`, `fluorescence.ome.tif.json`, `reference_mask.tif` and `exchange_manifest.json`. The manifest identifies the selected fluorescence and mask source. The comparison and profile readers also accept historical exchange manifests and profile keys. **Tools → Compare Returned Mask** verifies the original reference checksum and checks the returned stack, changed voxels and added or removed IDs. The comparison reports differences for inspection. Use the NuCytoSeg proofreading workflow to make changes to committed geometry. Validate the full-resolution round trip with the external application used for proofreading.

## Preview, recovery and execution

Expand **Preview Files and Requirements** before exporting. The tree uses the same source IDs and relative paths as the worker. Expand a bundle to inspect known members. Zarr chunk counts depend on the store writer. Source revisions, scientific validity and the grid are checked again at capture. Changed evidence requires a fresh preview. Workers receive captured buffers, tables, scientific settings and metadata.

Use the existing Workflow Recovery controls to address a selected output’s requirement. A repair can navigate to a specific session, counting panel, association or preparation page. **Return to Export Workspace** restores the pending selection and original analysis context. You can also remove unavailable selections, or explicitly choose **Export Ready Outputs Only**. The manifest records each omitted selection and its reason.

Choose an existing parent directory and edit the suggested package name. The worker exclusively creates a new package and rejects an existing destination. Organized export creates only the required scientific, image, mask, association, ROI, QC, report and exchange directories. Source folders and standalone filenames use readable names such as `Sox`, `Nuclear_to_Sox_and_gfp` and `Original_working.tif`. The full project inventory determines names across categories. Case, Unicode, unsafe characters and truncation can cause collisions. Stable source order assigns numeric suffixes such as `Sox_02` only when needed. Renaming a source changes future paths. Manifests preserve full source identities and SHA-256 checksums. Specialized scientific bundles keep their own member names. **Simple export** puts standalone outputs at the package root and keeps TIFF sidecars, association bundles, stores and exchange packages together.

The root `export_manifest.json` version 1 records the acquisition and calibrated grid, requested outputs, layout, preset, ownership, revisions, validity, completed jobs, skipped selections and failures. Each completed file has a relative path, byte count and SHA-256. For directory stores this includes metadata and individual chunks. Specialized scientific provenance and exchange manifests remain beside their files. During execution the manifest reports incomplete. A writer error leaves successful earlier outputs and a failed manifest. Choose a fresh package name for a retry. A process interruption can leave an incomplete manifest. Writers run in the existing desktop worker lifecycle and finish the current operation before project replacement or shutdown.

## Presets and profiles

**Compact Scientific Export** selects the compact package described below. **Scientific Analysis** selects available measured results and scientific packages. **3D Proofreading** selects ready exchange packages. **Image Processing** selects available images. **Segmentation Masks** selects current scientific mask populations. **Complete Scientific Archive** combines available categories. **Custom Export** keeps an explicit selection. Inspect and adjust the choices before exporting.

Use **Load Profile** or **Save Profile** for JSON configurations. Version 2 stores source IDs, per-representation channel order, format and intensity settings, exchange mask version, skips and layout. Saved source-bound profiles identify the acquisition, series and timepoint. Built-in presets can be applied across acquisitions. Missing IDs within the recorded acquisition stay visible as pending in the preview. For a saved profile that references a deleted session or association, inspect the pending entries and choose **Remove Unavailable Outputs**. Loading a legacy version-1 profile resolves its implicit nuclear ownership against the session used to apply it. Legacy prepared channel names must resolve uniquely. The preview names the resolved selections before applying them. A legacy combined NGFF store containing prepared data or an additional cytoplasmic label cannot migrate exactly to separate source-owned stores. The profile dialog reports that selection for explicit reconfiguration. The original profile document and legacy export adapters remain available.

## Compact Scientific Export

Choose **Compact Scientific Export** under **Selection preset**. It selects the ready measured sessions, retained masks, effective counting regions and current source-bound associations. Inactive sessions are eligible. Edit the selection to choose additional images, standalone figures, mask populations, pyramids or TIFF exchange bundles. Compact packages use the folder layout shown in the file preview.

Open `START_HERE.html` in a browser to view the density overview, per-session links, association evidence and embedded QC figures. `01_Scientific_Results/density_summary.csv` contains the same measured densities. Under each session, `object_measurements.csv` preserves exact IDs, published object measurements and executed filter outcomes. Read the object ID as an integer or string in tools that otherwise round integers above 2⁵³. Sampling planes and intensity tables are included where applicable. The combined `07_Reports/scientific_report.pdf` opens with the project overview and includes existing nuclear report sections and figures.

For each current nuclear–cytoplasmic association, automatic and reviewed results separately count matched nuclei and distinct matched cytoplasmic masks. Two eligible nuclei linked to the same cytoplasmic mask contribute two nuclei and one mask. The denominator is the reference session’s measured effective sampling volume after the executed ROI, counting rule and Z guards. Review coverage counts eligible nuclei with a current explicit decision. It is reported as a count over all eligible reference nuclei. Invalid or stale counting leaves density unavailable. Zero eligible nuclei with positive sampling volume produces zero total density. The combined report preserves the existing nominal-thickness-adjusted nuclear results. Cytoplasmic volume fraction remains a separate result.

The root manifest records exact source identities, executed settings, review history, file checksums, and source mappings for consolidated tables. Optional outputs outside the selected scope are listed separately. When a selected association needs a measurement table whose owning session table is unselected, the association includes its retained measurement subset.

## Example and acceptance checks

1. Load a calibrated acquisition, prepare its working channels, and publish two measured nuclear sessions and a measured cytoplasmic session. Accept the reference ROI after inspection. Run the nuclear–nuclear and nuclear–cytoplasmic pairs and choose the common-reference integrated association.
2. Open **Export** from each session and association mode. Inspect the same project inventory. Select scientific CSVs and PDF for the reference, individual source masks, automatic and reviewed pair classes, and an observed integrated reference combination.
3. Under **Fluorescence Images**, select original working and prepared output. Configure the original as native TIFF, then reorder the prepared channels and select float32. Under **External Software Exchange**, select the cytoplasmic session and prepared fluorescence.
4. Inspect the actual files, ROI status, channel order and source identities. To exercise recovery, select prepared fluorescence before preparing its channels. Follow the recovery action, generate the pixels and return. Alternatively export ready outputs to a new package and inspect the skipped record.
5. Export the complete organized selection. Open the manifest, read the tables and open the TIFFs at level zero. Compare original/edited geometry with the owning session, inspect nonzero IDs and verify calibrated placement. Compare the unchanged exchange reference to itself and expect zero changed voxels.
6. Select one inactive session’s raw masks, enable **Simple export** and write a second package. Verify the TIFF and manifest at its root. Confirm the active session, association selection, viewer selection and committed geometry after both operations.

Save a native NuCytoSeg project checkpoint to resume editing and analysis. An exported scientific archive contains the results and provenance selected for downstream use. The [implementation and validation record](project-export-validation.md) includes an actual directory excerpt, manifest example and platform coverage.

### Repeat the desktop checks on macOS or Windows

From an environment with the repository's GUI and test dependencies, launch `nucytoseg` and follow the six steps above. The automated acceptance case uses an actual embedded viewer when the selected Qt backend supports a native window. On macOS, run the following from the repository root.

```sh
QT_QPA_PLATFORM=cocoa python -m pytest -q tests/test_project_export_desktop.py
```

In Windows PowerShell use the native Windows backend.

```powershell
$env:QT_QPA_PLATFORM = 'windows'
python -m pytest -q tests/test_project_export_desktop.py
```

For an external proofreading acceptance check, import the exchange fluorescence and integer reference mask into the installed application. Inspect their alignment on several planes, make a known local edit on a copy and export a full-resolution integer mask on the original grid. In NuCytoSeg, select **Tools → Compare Returned Mask**, open the original exchange manifest and choose the returned file. Check changed voxels and label IDs against the deliberate edit and verify that the session's geometry revision is still the original one.
