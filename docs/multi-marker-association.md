# Common-reference multi-marker association

**Association Analysis → Multi-marker Association** combines independently segmented nuclear and cytoplasmic populations on a common calibrated reference. An associated mask is spatial evidence. Expression, cell type and biological identity require independent validation.

## Using the desktop

1. In **Association Setup**, choose **New Association** to select a common nuclear reference and check one or more nuclear or cytoplasmic target sessions. The readiness preview shows current, outdated and missing pairwise evidence, along with any input requirements. Check all targets, enter an optional custom name, and choose **Create Integrated Association**. **Cancel Configuration** discards your choices. If the same reference and targets already form an integrated association, **Open Equivalent Association** opens that record. Choose **View Integrated Results** when all components are current, or **Go to Automatic Matching** to resolve requirements and run pending components.
   - **Open Existing Association** lists the integrated records in the project. Select one to inspect its participants, component status and recorded review events. **Open** activates it. **Rename** changes its display name. **Use as New Configuration** copies its participants into the setup form so you can change them before creating a separate association. **Manage Associations** opens the project inventory and provides deletion.
2. In **Automatic Matching**, inspect each component's readiness and thresholds. **Settings** opens the existing matching controls for that ordered pair. **Run Matching** explicitly runs one component. **Run pending associations** skips current evidence and reports components that still need attention. Cancel withdraws pending work. Completed components remain available.
3. In **Association Review**, choose a reference nucleus, use Previous or Next, or pick from the viewer. Inspect target identities and candidates, then use the target's **Review … relationship** action to record a decision in the owning pair. **Return to Multi-marker** restores the originating configuration, stage, interpretation, conditions and compatible reference selection.
4. Set a display condition beside each target. **Any** leaves that target unrestricted. All specified conditions must hold for the same reference. The readout gives selected and retained counts. Changing Automatic / Reviewed clears the conditions. **Reset display filters** restores the full population. The viewer, manual review and counting each retain their own purpose.
5. **View Integrated Results** opens Quantification. Published component evidence updates the integrated view automatically. Overview cards can overlap. The per-marker table gives counts, fractions and eligible densities for each applicable state. The searchable combination table has a column per target and one row per observed pattern. Click a row to inspect its unique reference nuclei and linked targets. Filtering the table or viewer preserves the scientific denominator.
6. **Advanced Spatial Checks** is collapsed initially. Select the inner and expected containing target, then inspect the lower bound described below. To change mask geometry, **Edit selected session mask** opens its owning session in Proofreading. Commit edits and remeasure through the normal workflow.
7. **QC graphs** provides two graph tabs with independent controls and navigation toolbars. Each uses the published result and the selected interpretation. Expand **Figure export** to save that panel as PNG, SVG or PDF with its own resolution setting. The detached graph workspace uses the same controls. The first graph supplies the figure configuration for the integrated export. **Export integrated evidence** selects the association in the unified Project Export Workspace.

## Counting and interpretation

Each component's own engine supplies its automatic classifications, candidate identities and statistics. For nuclear targets, matched, unmatched, ambiguous and conflict follow the nuclear engine. For cytoplasmic targets, MATCH, NO_MATCH and AMBIGUOUS retain their original overlap criteria. The wide table includes the engine class and a common presentation term. One-to-many evidence remains in the relationships table, including multiple references sharing the same cytoplasmic object. A cytoplasmic manual link with no voxel intersection is represented explicitly.

An evaluable pattern contains only **Associated** or **Unmatched** states in the selected view. Other observed patterns retain Ambiguous, Conflict, Rejected, Unresolved, Requires review, Not reviewed, Unavailable or Outdated as applicable. Complete component evidence can still be ambiguous or unreviewed. Every reference contributes to precisely one observed pattern. Percentages use the stated reference denominator. A zero denominator produces an unavailable fraction.

The validated reference counting record supplies the eligible population, effective ROI volume, guard planes and counting rule. Only an exact match to the current measured reference population, geometry, filtering and counting provenance enables density. Each associated reference counts once within the reported target or pattern. Missing counting evidence leaves density empty.

The optional **Check expected containment** action applies only when the user specifies an inner target and a containing target, with an accepted link for both in the selected view. Inside the chosen reference mask, let A and B be the two intersection voxel counts. At least max(0, A − B) inner voxels lie outside the putative containing target. A positive bound prompts inspection. A zero bound is inconclusive. This check uses pairwise counts and changes no decisions.

## Graph populations

| Graph | Observations |
| --- | --- |
| Per-target outcomes | Stacked outcome fractions with the same reference denominator across targets. |
| Observed combinations | Counts over an observed-pattern matrix. The 20 most frequent patterns are visible at once. The title reports how many patterns and references are shown. Select any observed pattern for inspection, and use the export for all counts. |
| Volume histogram and ECDF | Calibrated reference nuclear volumes grouped by the observed pattern, with group sizes. Histogram options include common bins, within-group fractions and shared-axis panels. ECDF steps include ties. |
| Marker intensity distributions | Available measurement columns identified by owner, compartment, channel and processing. Target distributions count distinct accepted target masks within each group. Reference-mask measurements count distinct reference nuclei. |
| Paired reference-mask intensities | Two channels measured inside the same current reference mask in the same measurement run, with the same processing and compatible recorded Z-gain routes. Both axes identify the columns in arbitrary fluorescence units. |
| Component candidate metrics | Reference-normalized overlap fractions for an individual selected target, and IoU for nuclear targets. One point of evidence is one intersecting candidate pair. |
| Review completeness | Reviewed-state proportions, including unreviewed, stale and unresolved relationships. |

## Dependencies, native format and export

Integrated records identify the reference and target sessions and the stable pair IDs. Runtime validity checks cover the calibrated acquisition, reference and target input/geometry/measurement revisions, retained IDs, matching parameters and published label buffers. Nuclear candidates also carry geometry digests. The cytoplasmic archive stores sparse evidence for multiple ordered pairs. Pairwise engines retain separate thresholds and review definitions. The native project stores reviews in the existing authoritative histories. Integrated tables are reproducible projections of those records.

Saving integrated selections or an independent cytoplasmic archive uses native manifest **version 4** through the existing atomic save protocol. A standalone primary cytoplasmic pair stores its identity and optional display name in the existing primary checkpoint. It continues to use manifest v2, or v3 when the project also contains nuclear-pair information. Existing v1, v2 and v3 read paths remain available. Projects without these records keep the version appropriate to their contents. Readers supporting only formats through v3 reject v4. On open the worker validates component ownership and uses the pair checkpoint validators before binding live session buffers. Session and display choices survive reopening. An old or missing result retains its validity state.

The package contains the following files.

- `master_reference_objects.csv` with one row per retained reference, physical volume and target-specific outcomes, reasons and accepted IDs.
- `component_relationships.csv` with every available candidate or explicit nonintersecting link and its session-local IDs, metric units, source pair and acceptance flags.
- `intensity_measurements.csv` with measurement owner, label, channel, compartment, processing, units and value.
- `observed_combinations.csv`, `target_outcome_counts.csv` and `population_summaries.json` with denominators, evaluation status and eligible densities.
- `pair_<association-id>.json` with the available sparse scientific record and its validity. `provenance.json` names the reference, ordered targets, acquisition grid, revisions, settings, review history and plotted selection.
- A 300 dpi PNG and a vector SVG of the selected graph.

Join exported data by association identity, session identity and object ID. Empty numeric fields denote missing measurements or links. Import large integer IDs using exact integer or string types. Existing export directories are protected against replacement.
