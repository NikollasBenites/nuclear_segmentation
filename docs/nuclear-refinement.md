# Nuclear association quality control and dashboard

Use **New Session** beside the header session selector to create a named population, choose its scientific role and select its segmentation channel. Both creation buttons use the Project dialog. Successful creation activates the new session in Segmentation.

Open **Association Analysis → Nuclear–Nuclear Association**, select the ordered pair and run Automatic Matching. The reference and target overlap thresholds use the intersection divided by the respective object's volume. IoU divides by the union. Maximum centroid distance uses physical ZYX calibration. The volume similarity threshold divides the smaller volume by the larger. The maximum IoU difference keeps candidates within an absolute gap of the best qualifying candidate. Zero retains ties at the top and one retains all qualifying candidates. One-to-one enforcement withholds a contested match. The engine defaults and comparison rules are described in [the pair workflow](nuclear-association.md).

## Graphs

Open **Quality Control**. Select one graph in the sidebar and use the QC graphs tab for pan, zoom, resize, detach and figure export. Display settings belong to the ordered pair and survive a native save. Changing a scientific threshold makes the result outdated until the matching settings and inputs agree with the executed result. Changing a display setting only redraws the selected plot.

| Graph | Observations and interpretation |
| --- | --- |
| Classification proportions | One observation per retained nucleus of each indicated side. Each bar labels count and percentage. A target with no explicitly accepted link has its own reviewed category. |
| Nuclear volume histogram and ECDF | Physical volume of each nucleus in the selected class. Histograms share bin edges and axes. Relative frequencies sum to one within each visible nonempty group. ECDF steps use observed values, including ties. |
| Relationships per nucleus | Count plausible or accepted incident edges for every retained reference or target, including zero. Multiple edges can prompt inspection of competing explanations. |
| Best and second-best IoU | Rank candidates separately for each reference. Initial qualifiers pass overlap, distance and volume criteria before the ambiguity gap. Missing ranks have separate counts. |
| Classification decision space | Two qualifying scores are required for a plotted point. Colors show published automatic decisions. The equality line and the executed absolute gap show how scores relate. Competition with other references can determine the final class. |
| Accepted nuclear volumes | Reference and target volumes for automatic or explicitly accepted pairs with equal axis scales and an identity line. |
| Reciprocal overlap | Each point describes one intersecting pair. Its two coordinates use different denominators. |
| IoU versus centroid distance | Pair-level IoU versus calibrated distance in µm with executed thresholds. |
| Candidate metrics | Pair-level histograms of IoU, Dice, reciprocal overlaps, centroid distance, volume ratio or intersection volume. The overview shows IoU and distance together. |

## Quantification and export

**Quantification → Nuclear association dashboard** shows the selected sessions and channels. Select Automatic or Reviewed. Click a card to inspect the population and its intersecting counterparts in the viewer. Reset display filter restores the ordinary view. Inspection layers share the session label buffers and leave scientific membership intact. Measurements opens the object table. Other actions open QC, the pair explorer, manual review and scientific export.

Volumes are in µm³. Accepted-pair summaries identify the outcome view and sample size. Intensity columns retain their measurement names and mask compartment. Associated density requires the established eligible reference population, verified counting provenance and positive effective reference sampling volume. An absent association alone does not establish biological negativity.

**Export nuclear association** writes a new package with the selected graph in 300 dpi PNG and vector SVG, observation-level CSV, executed settings, visualization configuration, full object and edge tables, review history and quantification. Missing ranked observations have empty numeric cells. Source session and association identifiers accompany each observation. The existing native v3 pair record stores the additional display preferences without changing the matching schema.

## Manual acceptance

At the minimum window size create and cancel a session from the header. Use different nuclear sessions with unequal group sizes, a tie and a reference with zero intersections. Compare automatic and reviewed graphs, switch ordered pairs, record a review and change a scientific setting. Check that an outdated figure clears, that dashboard inspection leaves the retained masks unchanged, and that SVG, CSV and native checkpoint agree after reopening.


The Linux Phase 1B gate ran 77 existing matching, review, quantification, persistence, export and plotting tests successfully. A separate environment with neither Cellpose nor PyTorch installed passed all 13 nuclear pair, desktop and refinement tests in the final focused run. These overlapping runs include synthetic numerical checks, cancellation and successful creation from the header, dashboard selection/reset, pair switching, stale graph withdrawal, native restore and an embedded napari canvas. Native macOS and Windows were outside the test environment.
