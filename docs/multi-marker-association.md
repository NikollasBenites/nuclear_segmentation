# Common-reference multi-marker association

**Association Analysis → Multi-marker Association** combines independently segmented nuclear and cytoplasmic populations on a common calibrated reference. An associated mask is spatial evidence. Expression, cell type and biological identity require independent validation.

## Using the desktop

1. Measure and retain the objects in each session. In **Session Pair**, select a nuclear reference. Add one or more distinct nuclear or cytoplasmic targets. Names, roles, source channels, the current component settings and readiness appear beside the selection. The stored-association selector reopens a previously configured set. Different references have independent identities even if their labels have the same numbers.
2. Use **Open component matching** to set scientific thresholds in the corresponding pair workflow. **Run missing or outdated pairs** runs the existing workers sequentially. Components lacking compatible inputs report the reason. Cancel stops remaining work. A cytoplasmic scan already in progress may finish its scan before the thread exits. Cancel withdraws its publication token.
3. Choose **Generate integrated results**. The dashboard shows one retained nuclear reference per observation. Automatic and Reviewed select independent views. Click a card to display its reference objects and intersecting or explicitly linked counterparts. To define a combination, choose a component and state, apply the condition, then repeat for another target. Conditions are combined with AND. Reset the display filter to restore the full population.
4. Use **Matching** or **Association Review** for reference-first inspection. Select a reference nucleus, choose a population to pick from the canvas, and choose an intersecting or explicitly linked object. Each temporary layer has its own visibility, color and opacity. Isolation shows the selected reference and its component candidates. The component-target selector identifies the pair opened by **Review component relationship**. Record the decision there. Integrated results read that authoritative history.
5. **Edit selected session mask** opens the selected mask's owning session in Proofreading. Commit edits and remeasure through the normal workflow. Only dependent components need recalculation. A changed reference can affect every component in that integrated set. Historical decisions remain attached to their original evidence.
6. Inspect **Integrated measurements** for the wide reference table and the normalized candidate table. **Quality Control** opens a single selected graph in Results / Preview and supports the standard toolbar and detached graph window. **Export** captures the current tables, figures and evidence in a new directory.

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

Integrated selections or independent archived cytoplasmic pairs promote the native manifest to **version 4** through the existing atomic save protocol. Existing v1, v2 and v3 read paths remain available. Projects using only the previous pair formats can continue to save at v2 or v3. Readers supporting only formats through v3 reject v4. On open the worker validates component ownership and uses the pair checkpoint validators before binding live session buffers. Session and display choices survive reopening. An old or missing result retains its validity state.

The package contains the following files.

- `master_reference_objects.csv` with one row per retained reference, physical volume and target-specific outcomes, reasons and accepted IDs.
- `component_relationships.csv` with every available candidate or explicit nonintersecting link and its session-local IDs, metric units, source pair and acceptance flags.
- `intensity_measurements.csv` with measurement owner, label, channel, compartment, processing, units and value.
- `observed_combinations.csv`, `target_outcome_counts.csv` and `population_summaries.json` with denominators, evaluation status and eligible densities.
- `pair_<association-id>.json` with the available sparse scientific record and its validity. `provenance.json` names the reference, ordered targets, acquisition grid, revisions, settings, review history and plotted selection.
- A 300 dpi PNG and a vector SVG of the selected graph.

Join exported data by association identity, session identity and object ID. Empty numeric fields denote missing measurements or links. Import large integer IDs using exact integer or string types. Existing export directories are protected against replacement.
