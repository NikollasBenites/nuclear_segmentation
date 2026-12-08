"""Pending desktop science controls. No geometry or executed data in presets."""
from qtpy.QtCore import QSignalBlocker, Qt

from .automatic_matching import MatchingSettings
from .config import validate_config
from .image_preparation import validate_preparation_options
from .native_project import _validate_normalization_controls, _validate_segmentation_controls
from .settings_documents import formatted, transfer
from .z_correction import validate_options

INFERENCE = ("MODEL_NAME", "PROCESSING_DEVICE", "CELLPROB_THRESHOLD", "CELLPOSE_MIN_SIZE_VOXELS", "BATCH_SIZE",
             "FLOW3D_SMOOTH", "CELLPOSE_DO_3D", "CELLPOSE_STITCH_THRESHOLD", "CELLPOSE_RESAMPLE",
             "CELLPOSE_RESCALE", "DIAMETER_PIXELS")
INITIAL = ("INITIAL_MIN_VOLUME_UM3", "INITIAL_MIN_SPHERICITY", "INITIAL_FIRST_TISSUE_Z",
           "INITIAL_LAST_TISSUE_Z", "INITIAL_Z_GUARD_UM", "INITIAL_Z_GUARD_MODE", "NOMINAL_SECTION_THICKNESS_UM")


def capture(window):
    state, context = window.project_state, window.context_panel
    if not state.dataset_ready:
        raise ValueError("Open an image before capturing channel-dependent processing settings.")
    config = context.segmentation_page.pending_config()
    prep = context.preprocessing_page
    images = context.export_page.image_preparation_panel
    matching = state.matching_pair.pending_settings
    if matching is None:
        raise ValueError("Correct the pending matching thresholds.")
    return dict(format="NuCytoSeg processing preset", version=1, role=state.active_session.scientific_role,
                channels=[c.name for c in state.channels], segmentation={k: config[k] for k in INFERENCE},
                next_analysis={k: config[k] for k in INITIAL},
                normalization=prep.normalization_settings(include_override=False),
                preparation=images.options(),
                preparation_routes={str(i): route for i, route in images.selected_routes().items()},
                z_correction=[prep.z_correction_panel.options_for(c.index) for c in state.channels],
                matching={k: getattr(matching, k) for k in ("match_min", "second_max", "minimum_total_overlap_fraction")})


def _check_number(field, key, value):
    if (type(value) not in (int, float) or not field.minimum() <= value <= field.maximum()
            or float(f"{value:.{field.decimals()}f}") != value):
        raise ValueError(f"{key} must be within {field.minimum():g}…{field.maximum():g} "
                         f"and representable with {field.decimals()} decimal places.")


def validate(window, data):
    formatted(data)  # Reject NaN and infinity before changing a control.
    current = capture(window)
    if type(data.get("version")) != int or set(data) != set(current) or any(data[key] != current[key] for key in ("format", "version", "role", "channels")):
        raise ValueError("The preset requires version 1 and matching channel names, order and scientific role.")
    for key in ("segmentation", "next_analysis", "normalization", "matching", "preparation"):
        if set(data[key]) != set(current[key]):
            raise ValueError(f"Incomplete or unrecognized {key} settings.")
    if len(data["z_correction"]) != len(current["channels"]):
        raise ValueError("Missing channel correction settings.")
    ctx = window.context_panel
    seg, prep = ctx.segmentation_page, ctx.preprocessing_page
    images = ctx.export_page.image_preparation_panel
    for options in data["z_correction"]:
        if set(options) != set(current["z_correction"][0]):
            raise ValueError("Incomplete channel correction settings.")
        for key, field in prep.z_correction_panel.fields.items():
            _check_number(field, key, options[key])
        validate_options(options)
    _validate_segmentation_controls(data["segmentation"])
    cfg = window.context_panel.segmentation_page.pending_config() | data["segmentation"] | data["next_analysis"]
    for key, field in (("CELLPROB_THRESHOLD", seg.cellprob), ("CELLPOSE_STITCH_THRESHOLD", seg.stitch),
                       ("CELLPOSE_RESCALE", seg.rescale), ("DIAMETER_PIXELS", seg.diameter)):
        if cfg[key] is not None:
            _check_number(field, key, cfg[key])
    for field, value in zip(seg.flow_smooth, cfg["FLOW3D_SMOOTH"], strict=True):
        _check_number(field, "FLOW3D_SMOOTH", value)
    model = cfg["MODEL_NAME"]
    if not model.strip() or len(model.encode("utf-16-le")) // 2 > seg.model_name.maxLength():
        raise ValueError("Enter a model name that fits the model selector.")
    validate_config(cfg)
    for key in ("INITIAL_MIN_VOLUME_UM3", "INITIAL_MIN_SPHERICITY", "INITIAL_Z_GUARD_UM",
                "NOMINAL_SECTION_THICKNESS_UM"):
        if key == "INITIAL_MIN_VOLUME_UM3" and cfg[key] is None:
            continue
        if type(cfg[key]) not in (int, float):
            raise ValueError(f"{key} must be numeric.")
    first, last = cfg["INITIAL_FIRST_TISSUE_Z"], cfg["INITIAL_LAST_TISSUE_Z"]
    depth = window.project_state.working_dataset.standardized_shape[1]
    if (type(first) != int or not 0 <= first < depth or
            (last is not None and (type(last) != int or not first <= last < depth))
            or not 0 <= cfg["INITIAL_MIN_SPHERICITY"] <= 1 or not cfg["INITIAL_Z_GUARD_UM"] >= 0
            or (cfg["INITIAL_MIN_VOLUME_UM3"] is not None and not cfg["INITIAL_MIN_VOLUME_UM3"] >= 0)
            or cfg["INITIAL_Z_GUARD_MODE"] not in {"none", "first", "last", "both"}):
        raise ValueError("Invalid initial filters or sampling geometry for this image.")
    norm = data["normalization"]
    _validate_normalization_controls(norm, range(len(current["channels"])))
    if norm["lower"] >= norm["upper"]:
        raise ValueError("Normalization percentiles must increase.")
    if type(norm["channel_index"]) != int:
        raise ValueError("Expected an integer normalization channel.")
    for key, field in (("lower", prep.normalization_lower), ("upper", prep.normalization_upper)):
        _check_number(field, key, norm[key])
    for key, field in (("lower", images.lower), ("upper", images.upper)):
        _check_number(field, key, data["preparation"][key])
    if not isinstance(data["preparation_routes"], dict):
        raise ValueError("Expected preparation routes by channel.")
    for index, route in data["preparation_routes"].items():
        if index not in {str(c.index) for c in window.project_state.channels} or route not in (
                "original", "normalized", "z_corrected", "z_corrected_normalized"):
            raise ValueError("Unknown preparation channel or route.")
    if type(data["preparation"]["clip"]) != bool:
        raise ValueError("Preparation clipping must be true or false.")
    validate_preparation_options(data["preparation"])
    if any(type(v) not in (int, float) for v in data["matching"].values()):
        raise ValueError("Expected numeric matching fractions.")
    MatchingSettings(**data["matching"])


def apply(window, data):
    validate(window, data)
    previous = capture(window)
    state, ctx = window.project_state, window.context_panel
    seg, prep = ctx.segmentation_page, ctx.preprocessing_page
    seg.restore_settings(seg.pending_config() | data["segmentation"] | data["next_analysis"])
    window._load_initial_sampling()
    if previous["normalization"] != data["normalization"]:
        prep.restore_normalization_settings(data["normalization"])
        prep.normalization_settings_changed.emit()
    z = prep.z_correction_panel
    for channel, options, old in zip(state.channels, data["z_correction"], previous["z_correction"], strict=True):
        if old != options:
            z._settings[channel.index] = validate_options(options)
            z.settings_changed.emit(channel.index)
    z._load_current_settings()
    if any(previous[key] != data[key] for key in ("preparation", "preparation_routes")):
        panel, options = ctx.export_page.image_preparation_panel, data["preparation"]
        with QSignalBlocker(panel):
            panel.lower.setValue(options["lower"])
            panel.upper.setValue(options["upper"])
            panel.scope_combo.setCurrentIndex(panel.scope_combo.findData(options["scope"]))
            panel.clip.setChecked(options["clip"])
            routes = data["preparation_routes"]
            for row in range(panel.channel_list.count()):
                item = panel.channel_list.item(row)
                index = item.data(Qt.ItemDataRole.UserRole)
                item.setSelected(str(index) in routes)
                if str(index) in routes:
                    panel._routes[index] = routes[str(index)]
            panel.refresh_routes()
        panel.settings_changed.emit()
    matching = MatchingSettings(**data["matching"])
    ctx.matching_page.sync_thresholds(matching)
    state.matching_pair.set_settings(matching)
    window._mark_project_dirty()


def template(window):
    data = capture(window)
    state = window.project_state
    if state.filtering_is_current and state.active_session.scientific_role == "nuclear":
        filters = state.filtering_result["settings"]
        for key in INITIAL:
            source = key.removeprefix("INITIAL_").lower().replace("min_", "minimum_", 1)
            if source in filters:
                data["next_analysis"][key] = filters[source]
    return data


def dialog(window, save):
    if window._project_idle():
        transfer(window, "scientific processing preset", save, lambda: template(window) if save else capture(window),
                 lambda data: validate(window, data), lambda data: apply(window, data))
