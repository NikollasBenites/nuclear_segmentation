"""Filenames of fixed scientific bundles, including their conditional members."""
from .core import safe_filename
from .nuclear_matching_plots import OVERVIEW, PLOTS
from .nuclear_ratio_plots import PLOTS as RATIO_PLOTS


def scientific_files(kind, state, session):
    files = ["analysis_config.json"]
    markers = session.filtering_result["settings"].get("perinuclear_filters", {})
    if kind == "csv":
        files.extend(("all_mask_properties.csv", "manual_mask_review.csv", "retained_mask_properties.csv",
                      "excluded_mask_properties.csv", "z_guard_excluded_mask_properties.csv", "perinuclear_marker_metrics.csv",
                      "channel_background_estimates.csv", "filter_settings.csv", "analysis_summary.csv",
                      "mntb_density_summary.csv", "mntb_roi_by_z.csv", "mntb_density_summary.txt", "analysis_summary.txt"))
        if any(state.z_correction_reports.get(i, {}).get("gain") is not None and
               state.z_correction_reports[i].get("options") == state.z_correction_options.get(i)
               for i in state.z_correction_applied):
            files.append("z_correction_profiles.csv")
    elif kind == "png":
        files.extend(("qc_volume_distribution.png", "qc_volume_sphericity.png", "qc_exclusion_reasons.png"))
        if markers:
            files.append("qc_perinuclear_markers.png")
    elif kind == "pdf":
        files.append("analysis_report.pdf")
    elif kind == "tiff":
        files.extend(("cellpose_raw_masks.tif", "filtered_masks_syglass.tif", "mntb_roi.tif"))
        if markers:
            files.append("perinuclear_marker_associated_dapi_nuclei.tif")
            files.extend(safe_filename(m) + "_associated_dapi_nuclei.tif" for m in markers)
    return tuple(files)


def nuclear_graph(pair):
    kind = pair.display.get("qc_graph", OVERVIEW)
    if kind not in PLOTS:
        kind = pair.display.get("qc_matching_graph", OVERVIEW)
    return kind if kind in PLOTS else OVERVIEW


def nuclear_files(state, pair):
    prefix = "nuclear_nuclear_"
    files = ["provenance.json", "quantification.json", "review_history.json", "candidates.csv", "candidate_qc.png",
             "reference_objects.csv", "target_objects.csv", "graph_observations.csv"]
    names = []
    for side, key in zip(("reference", "target"), pair.sessions, strict=True):
        owner = state.sessions[key]
        names.append(safe_filename(owner.display_name)[:40])
        if owner.filtering_result.get("properties") is not None:
            files.append(side + "_measurements.csv")
    stem = "_".join([*names, "_".join(nuclear_graph(pair).lower().split())])
    files.extend([stem + ".png", stem + ".svg"])
    if pair.ratio_configuration is not None:
        files.extend(("fluorescence_ratios.csv", "fluorescence_ratio_summary.json"))
        files.extend(view + "_" + "_".join(plot.lower().split()) + ext for view in ("automatic", "reviewed")
                     for plot in RATIO_PLOTS for ext in (".png", ".svg"))
    return tuple(prefix + f for f in files)


MATCHED_FILES = ("automatic_associations.csv", "final_associations.csv", "association_intersections.csv",
                 "nuclear_association_measurements.csv", "cytoplasmic_association_measurements.csv",
                 "matched_quantification.json")


def integrated_files(selection, components, graph):
    files = ["master_reference_objects.csv", "component_relationships.csv", "intensity_measurements.csv",
             "provenance.json", "population_summaries.json", "observed_combinations.csv", "target_outcome_counts.csv"]
    files.extend("pair_" + c["association_id"] + ".json" for c in components if c["association_id"])
    stem = "multi_marker_" + selection.association_id + "_" + graph.lower().replace(" ", "_")
    return tuple([*files, stem + ".png", stem + ".svg"])
