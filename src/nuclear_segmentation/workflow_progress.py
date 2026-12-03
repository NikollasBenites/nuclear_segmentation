"""Present workflow evidence from the active session and ordered matching pair."""

def validity(current, result):
    if current:
        return "Complete"
    return "Outdated" if result is not None else "Pending"


def statuses(window):
    s = window.project_state
    pair = s.matching_pair
    preparation = "Optional"
    if s.crop_provenance or s.z_correction_applied or s.normalization_is_current:
        preparation = "Complete"
    normalization_mode = (s.normalization_configuration or {}).get("mode", "cellpose_default")
    if normalization_mode not in {"cellpose_default", "disabled"} and not s.normalization_is_current:
        preparation = "Outdated"
    context = window.interface.presentation
    matching = pair.current_result
    values = {
        "project": "Complete" if s.dataset_ready else "Pending",
        "preprocessing": preparation,
        "segmentation": validity(s.segmentation_is_current, s.segmentation_result),
        "mask_review": validity(s.filtering_is_current, s.filtering_result),
        "proofreading": "Optional" if s.segmentation_is_current else "Pending",
        "pair_selection": "Complete" if all(pair.session_id(role) for role in ("nuclear", "cytoplasmic")) else "Pending",
        "matching": validity(matching is not None, True if pair.attempted_for_selected_pair else None),
        "association_review": "Available" if matching is not None else "Pending",
        "quantification": validity(s.quantification_is_current and (s.quantification_result or {}).get("density_status") == "valid",
                                   s.quantification_result if not s.quantification_is_current else None),
        "quality_control": "Available" if s.filtering_is_current else "Pending",
        "export": "Available" if s.dataset_ready else "Pending",
    }
    if context.association:
        values["quantification"] = "Available" if matching is not None else "Pending"
        values["quality_control"] = values["quantification"]
    elif not context.nuclear:
        values["quantification"] = values["mask_review"]
    if not s.dataset_ready:
        values.update({key: "Unavailable" for key in values if key not in {"project", "preprocessing"}})
    elif context.nuclear and s.quantification_is_current and (s.quantification_result or {}).get("density_status") != "valid":
        values["quantification"] = "Requires attention"
    if s.active_session.measurement_error and not s.filtering_is_current:
        values["mask_review"] = "Failed"
        if not context.association:
            values["quantification"] = "Failed"
    if window.context_panel.segmentation_page.execution_summary.text().startswith("Segmentation failed"):
        values["segmentation"] = "Failed"
    if pair.error:
        values["matching"] = "Failed"
    for key, busy in (
        ("project", window._import_thread is not None),
        ("preprocessing", any(c.busy for c in (window.normalization, window.z_correction, window.crop_workspace))),
        ("segmentation", window.segmentation.busy), ("mask_review", window.filtering.busy),
        ("matching", window.matching_display.execution.busy or pair.job is not None),
        ("export", window.image_export.busy),
    ):
        if busy:
            values[key] = "Running"
    if context.association and s.nuclear_pairs.modality and s.dataset_ready:
        registry = s.nuclear_pairs
        active = registry.active
        current = registry.current(active)
        values["pair_selection"] = "Complete" if active and all(c.input for c in registry.inspect(active.sessions)[1]) else "Pending"
        values["matching"] = ("Running" if registry.job else "Failed" if registry.error else
                              validity(current, active.result if active else None))
        for stage in ("association_review", "quantification", "quality_control", "export"):
            values[stage] = "Available" if current else "Pending"
        if window.image_export.busy:
            values["export"] = "Running"
    if context.association and s.multi.modality and s.dataset_ready:
        selection = s.multi.active
        valid = bool(selection and all(s.multi.component(selection.reference, t)[1] == "Current" for t in selection.targets))
        values["pair_selection"] = "Complete" if selection else "Pending"
        values["matching"] = "Running" if window.multi_panel.queue else "Complete" if valid else "Pending"
        for stage in ("association_review", "quantification", "quality_control", "export"):
            values[stage] = "Available" if selection else "Pending"
    return values
