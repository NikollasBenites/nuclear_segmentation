# Independent nuclear–nuclear association

Use **Association Analysis → Nuclear–Nuclear Association** to compare two independent nuclear segmentations of different fluorescence channels. The question is whether two retained objects could represent the same nucleus. The nuclear–cytoplasmic workflow continues to measure nuclear overlap with a cytoplasmic population using its own thresholds and review records. Session roles and IDs determine eligibility throughout the application.

## Working through a pair

1. In Project, create two nuclear sessions on distinct source channels. Run or restore segmentation, measure the committed masks and apply filtering in each session. Use a calibrated working image. Each session owns its preprocessing, filtering, edits and measurements.
2. Open **Association Analysis → Session Pair** and choose the nuclear–nuclear modality. Select a reference and target by session name and channel. Read the readiness message for each side. Both populations must belong to the same acquisition, series, timepoint, calibrated ZYX grid, physical crop offset and crop inclusion geometry. The application expects coordinates in the imported project's frame. Registration, resampling and per-channel drift correction are outside this workflow.
3. Open **Automatic Matching**. Adjust thresholds and run. The worker verifies the retained IDs and voxels against the committed masks, then scans the two label volumes. Cancel stops publication. An empty measured population is a valid input.
4. In the **Nuclear association explorer**, choose reference-first or target-first navigation. Click a visible mask of that population in the viewer or use the object selector. Inspect overlapping candidates, including candidates that failed a threshold. **Go to selected nucleus** centers on an occupied voxel. **Inspect opposite candidate** changes the navigation direction. Use the class, reference review status and minimum displayed metric to restrict the population. Isolation shows the current object and its visible candidates. Opacity, color and visibility belong to each side of each pair.
5. Open **Association Review**. Confirm or reject an automatic link, choose another intersecting candidate, mark the reference unmatched, or record an unresolved decision. Review accepts a comment. Every action retains the original automatic decision, timestamp and source evidence. An explicit rejection leaves the biological correspondence open. Only a current confirmation or candidate choice contributes a reviewed link. With one-to-one enabled, release a reviewed target before assigning it to another reference.
6. **Edit selected nucleus** hands the selected object's session and label to the existing Proofreading workspace. Check the active session and selected label before starting a protected paint, erase, delete, split or merge. Saving uses the existing edit transaction. Use Mask Review to refresh measurements and retained masks, then return to Association Analysis and rerun. The nuclear–cytoplasmic guided correction tools retain their original scientific scope.
7. Inspect **Quantification** and **Quality Control**. Use **Export → Project Export Workspace → Scientific Results** and select the ordered pair for an auditable package. Native Save preserves the selected pair and other stored pairs. Selecting the same sessions in reverse creates an independent record with its own denominators and review history.

## Computation and units

Let R and T be the two object voxel counts, I the shared voxel count and v the product of the Z, Y and X spacings in µm. Each individual volume is Rv or Tv. Intersection volume is Iv. The two overlap fractions are I/R and I/T. IoU is I/(R+T−I) and Dice is 2I/(R+T). Reference-to-target volume ratio is R/T. Volume similarity is min(R,T)/max(R,T). The algorithm converts mean voxel indices into physical centroids using each axis spacing and the project crop translation. Distance is the Euclidean separation of those centroids in µm.

Candidate generation requires at least one shared voxel. A sparse table stores each observed reference/target ID pair. Zero is background. Label numbers are local to each session. Accumulation needs plane-sized temporary arrays and storage proportional to the number of objects and observed intersections. Large unsigned and non-contiguous IDs retain their identities.

| Control | Starting value | Interpretation |
| --- | ---: | --- |
| Minimum reference overlap | 0 | Inclusive lower bound on I/R |
| Minimum target overlap | 0 | Inclusive lower bound on I/T |
| Minimum IoU | 0.25 | Inclusive lower bound on IoU. Dice is available for display and export. |
| Maximum centroid distance | Disabled | Optional inclusive upper bound in µm |
| Minimum smaller / larger volume | 0 | Optional inclusive similarity bound |
| Plausible IoU gap from best | 1 | Keep qualifying candidates whose IoU is within this absolute gap of the best qualifying IoU for that reference |
| Enforce one-to-one | On | Withhold assignment when references compete for the same plausible target |

These values are starting points for inspection. Validate thresholds for the channels, segmentation method, labeling pattern and acquisition used. Proximity alone cannot produce a candidate. Display thresholds take effect immediately. Scientific threshold changes require an explicit run to produce a result for new settings.

## Reading the dashboard

The center overview card counts accepted reference–target relationships. Click it to inspect the two sets of accepted masks together. The surrounding cards show the complete retained reference and target populations. Each percentage uses unique associated nuclei on the named side and shows its denominator. For example, 234 one-to-one relationships among 326 reference nuclei and 385 target nuclei give **234/326 (71.8%)** and **234/385 (60.8%)**. With one-to-one enforcement disabled, several accepted reference nuclei can share a target.

**Reviewed** uses explicit current review decisions. The classification table retains the other review and automatic states for inspection. A segmentation object without an accepted counterpart can have several explanations. Interpretation of marker expression requires additional evidence. Associated density uses the verified reference counting population and its effective sampling volume.

## Classification and provenance

* **Matched** means the reference has one plausible target and satisfies the configured competition rule.
* **Unmatched** means it has zero plausible targets. Reasons distinguish zero overlap, insufficient overlap, excessive distance and dissimilar volumes.
* **Ambiguous** means multiple plausible targets remain. Fragmentation of the target segmentation is one possible interpretation.
* **Conflict** means multiple references contend for a plausible target with one-to-one enforcement enabled. A merged target mask is one possible interpretation. Conflict takes precedence when both forms of ambiguity occur. Candidate evidence retains both reasons.

Equal scores remain tied at every ambiguity-gap setting. ID ordering only stabilizes presentation. The engine retains thresholds, per-edge metrics, rejection reasons, centroids, object volumes and candidate counts. It never edits a mask. Overlap alone cannot establish expression, biological identity or a positive or negative immunoreactivity classification.

Pairs depend on session IDs, input, geometry and measurement revisions, retained IDs, source channels, calibrated acquisition and crop, algorithm version and matching parameters. The running application also checks the identities of the captured label arrays. Geometry changes on either side make the pair outdated. A change to a third session leaves the pair available. Reviews from superseded evidence remain in history and require re-review. Revisiting an earlier setting can recover an existing calculation when its complete evidence still agrees. Worker completion checks project, pair, source buffers, revision and settings ownership before publishing.

## Quantification and export

Automatic and explicitly reviewed fractions are reported separately for each population. The numerator is the associated reference count or the number of distinct associated targets, and the denominator is all retained objects on that side. A zero denominator yields an unavailable fraction. Target classes reflect incident plausible reference decisions in precedence order Matched, Conflict, Ambiguous, Unmatched. Review counts distinguish rejected, unresolved, unmatched, unreviewed and stale decisions. Unreviewed objects do not receive a final reviewed target.

The summary contains quartiles, extrema, medians and sample sizes for both volume distributions, available per-channel mean intensity measurements, and overlap and distance metrics over **all intersecting pairs**, including rejected candidates. The reference density uses the existing current, reviewed stereological count only when its exact eligible IDs, session, geometry, filter settings, measurement source and positive effective sampling volume agree with the matching reference population. The counting rule, ROI digest and effective planes accompany valid densities. A missing or incompatible counting record yields an unavailable density. The target population's sampling volume does not enter this calculation.

The export worker creates a new folder, with a suggested name derived from both session names. It includes separate reference and target object tables, a candidate table, available session measurement tables, review history, quantification, provenance JSON and a candidate QC histogram. Object rows contain both the automatic and explicit reviewed target where applicable. Every CSV row carries the association type, association ID and both source session IDs. Label IDs can be joined to candidate and intensity tables through the side and source session ID. The provenance includes retained geometry signatures. The source acquisition digest is available after native source verification. CSV volumes use µm³ and distances use µm.

## Native format and module boundaries

Projects with nuclear association state use native manifest version 3 and a version 1 nuclear association record inside the atomic checkpoint. Save promotes an existing v2 project under its existing lock. Older v2 readers reject the promoted manifest, protecting pair evidence from being dropped on a subsequent save. The v3 reader accepts the previous archive if the process stops between manifest promotion and checkpoint replacement. Projects without nuclear association state can still be written in v2. Existing v1 and v2 checkpoints open through their established session and nuclear–cytoplasmic validation paths. Unsupported nuclear record or algorithm versions produce an open error. Opening a current nuclear record verifies retained geometry signatures and replays overlap evidence on the project I/O worker. Historical evidence stays attached to its original revisions.

* `nuclear_matching.py` implements the NumPy engine and thresholds independently of Qt, napari, Cellpose and PyTorch.
* `nuclear_pairs.py` owns the registry, ordered session pairs, job captures and review events. `ProjectState` creates a fresh registry at project boundaries. `matching_pair.py` supplies common grid and retained-input checks. `label_geometry.py` supplies exact sparse intersection counting.
* `nuclear_panel.py` and `nuclear_explorer.py` provide modality-specific controls and temporary read-only layers. They reuse the desktop navigation, scientific worker, viewer selection and geometry transaction facilities.
* `nuclear_quantification.py` provides population summaries and export snapshots. `nuclear_checkpoint.py` handles versioned records and restore validation.

For a future multi-marker analysis, join pair records by common reference session ID, reference label ID and compatible source revisions. Use the association ID, algorithm version and decision provenance to identify each input. Independently verify counting eligibility for the combined population. Phase 1 exports pairwise evidence only.

## Association dashboards

Choose the ordered association pair in **Pair Selection**. The Results dashboard shows
the selected sessions and acquisition channels, the state of the association result,
the two retained populations, and the outcome proportions. Each outcome count is an
inspection control that displays the corresponding masks and their counterparts.
**Reset** restores the full display. These controls affect only the viewer.

Automatic shows the published classifications. Reviewed shows explicit current
decisions for reference nuclei, including rejection, unresolved, stale and unreviewed
states. The target column reports matched targets and targets with no reviewed link.
Each column uses its own retained population as denominator. A count of zero is a
measured result. An em dash denotes an inapplicable cell or an undefined percentage.
Review progress counts explicit current decisions, including unresolved decisions.

The Nuclear–Cytoplasmic dashboard uses classified nuclei for its outcome percentages.
Multiple associations report shared cytoplasmic objects and the nuclei involved as
a diagnostic observation. They do not establish segmentation error. Inspect No-match
Reasons in **Quality Control** and open **Compartment Measurements** from Results.
Sampling Details lists the eligible counting population, effective sampling volume
and counting provenance. Matched fraction and density use the existing verified
counting population.

## Fluorescence ratio measurements

Open **Fluorescence Ratio** from the Nuclear–Nuclear dashboard and choose numerator
and denominator acquisition channels independently of the ordered pair. The default
uses the published mean intensities from the original acquisition and the same
reference nuclear mask. Select **Apply ratio** to use the definition.

- **Same-mask** divides the channel means calculated within one retained reference
  or target nucleus. Both channel means use identical voxels.
- **Paired-mask** divides the channel means from independent reference and target
  masks in an accepted assignment. Either side can supply the numerator. Mask
  geometry can affect the quotient, especially when intensities vary within nuclei.

The measurement tables use the calibrated acquisition grid and the published nuclear
object labels. The calculation does not use viewer contrast or RGB values, alter the
masks, or run segmentation. If both selected measurements were published from
Z-corrected fluorescence, select **Z-corrected** deliberately. The correction gain
identity is recorded for each channel. The ratio is unavailable when a required
published column or route identity cannot be verified, or when the two measurements
use different acquisition bases. Cellpose normalization settings describe inference,
which is separate from the desktop measurement preparation route.

**Background-corrected mean** uses the existing mean minus the global background
percentile value estimated for that channel during measurement publication.
The estimate uses voxels outside the committed masks, with the existing whole-volume
fallback when there are no outside voxels. Paired masks can have different estimated
background offsets. Both estimates must have the same documented percentile.

Automatic ratios include accepted automatic assignments only. Reviewed ratios include
current explicit manual acceptances. Each accepted reference assignment contributes
one observation. With one-to-one matching disabled, references can share a target,
which introduces dependence between observations. The table and export report target
multiplicity and the summary gives unique reference and target counts, as well as the
repeated target IDs.

Ratios are calculated individually before summarizing. A valid observation requires
two finite measurements, a positive denominator, a non-negative numerator and a
finite quotient. A zero numerator is valid when the denominator is positive. Invalid
rows retain association identifiers and available finite measurements, with a missing
ratio and an explicit reason. Means and quartiles use the valid individual ratios.
Quartiles use linear interpolation at zero-based rank `(n - 1) × p`. Standard deviation
uses the sample definition when at least two valid ratios are available.

The primary dashboard reports median, the first-to-third-quartile interval and
valid count. Measurements shows the observation table and full descriptive summary.
Rows can be selected to inspect their masks. Quality Control includes a configurable
histogram, ECDF, component scatter plot, and ratio versus IoU or centroid distance.
Select a plotted observation or histogram bin to inspect the associated masks.
Plots indicate the number omitted. Fluorescence ratios are dimensionless relative
imaging measurements. They do not establish absolute protein abundance or molecular
phosphorylation stoichiometry.

Native projects store the definition by ordered session pair and channel indices.
Channel display-name changes update ratio labels and preserve the published measurement.
Published column names record the labels at the time of measurement. A later measurement
publication uses the new names and transfers active thresholds by channel index.
Current geometry, filtering,
published intensity routes, association evidence and review evidence determine whether
a ratio is available. Association, density and ratio availability can differ.

## Ratio export

The existing Nuclear–Nuclear scientific package also includes these files when the
ratio is configured.

- `nuclear_nuclear_fluorescence_ratios.csv` records both Automatic and Reviewed
  assignments, component intensities, geometry metrics when available, and invalidity
  reasons. A blank numeric field means missing. Zero is retained as a numeric value.
- `nuclear_nuclear_fluorescence_ratio_summary.json` records the definition, channel and
  mask identities, measurement and geometry provenance, validity at capture and
  descriptive statistics for each outcome view.
- Each QC plot is exported as PNG and SVG for both outcome views.

Association-class TIFF exports continue to use the original class memberships and
instance labels.
