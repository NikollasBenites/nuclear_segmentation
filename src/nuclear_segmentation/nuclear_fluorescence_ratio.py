"""Per-assignment fluorescence ratios from revision-bound object measurements."""
from collections import Counter
from dataclasses import asdict, dataclass
from math import isfinite

import numpy as np

from .core import safe_key
from .nuclear_pairs import SIDES, latest_reviews
from .nuclear_quantification import review_status

VIEWS = ("Automatic", "Reviewed")
METHODS = ("Same-mask", "Paired-mask")
BASES = ("Original acquisition", "Z-corrected")
INTENSITIES = {"Mean intensity": "mean_intensity_", "Background-corrected mean": "background_corrected_mean_"}
QUANTILES = "Linear interpolation at (n − 1) × p on the sorted valid ratios"
VALIDITY = ("Both intensities must be available and finite. The denominator must be strictly positive, "
            "the numerator non-negative, and the quotient finite.")
QUALITY = ("iou", "dice", "distance_um", "reference_fraction", "target_fraction", "volume_ratio")
FIELDS = (
    "association_id", "observation_id", "reference_session_id", "target_session_id", "reference_label_id",
    "target_label_id", "outcome_view", "outcome", "target_observation_count",
    "numerator_channel_index", "numerator_channel_name", "denominator_channel_index", "denominator_channel_name",
    "numerator_mask_session", "denominator_mask_session", "method", "intensity_type", "basis",
    "numerator_intensity", "denominator_intensity", "ratio", "validity", "invalidity_reason", *QUALITY,
)


@dataclass(frozen=True)
class RatioConfiguration:
    numerator: int
    denominator: int
    method: str = METHODS[0]
    numerator_mask: str = "reference"
    denominator_mask: str = "reference"
    intensity: str = "Mean intensity"
    basis: str = BASES[0]

    def __post_init__(self):
        if (any(type(index) is not int or index < 0 for index in (self.numerator, self.denominator))
                or self.method not in METHODS or self.intensity not in INTENSITIES or self.basis not in BASES
                or self.numerator_mask not in SIDES or self.denominator_mask not in SIDES
                or (self.numerator_mask == self.denominator_mask) != (self.method == METHODS[0])):
            raise ValueError("Choose compatible channels, measurements and mask sources.")


@dataclass
class RatioResult:
    configuration: RatioConfiguration
    measurements: dict
    observations: dict
    summaries: dict
    unavailable: str = ""

    def rows(self, view, channels):
        names = {channel.index: channel.name for channel in channels}
        return [row | {"numerator_channel_name": names.get(self.configuration.numerator, "Unavailable"),
                       "denominator_channel_name": names.get(self.configuration.denominator, "Unavailable")}
                for row in self.observations[view]]

    def name(self, channels):
        names = {channel.index: channel.name for channel in channels}
        return " / ".join(names.get(idx, f"Channel {idx}") for idx in
                          (self.configuration.numerator, self.configuration.denominator))


def accepted_assignments(pair, view):
    if view == "Automatic":
        return [(label, row["target_id"], "Matched") for label, row in pair.result["automatic"].items()
                if row["classification"] == "Matched" and row["target_id"] is not None]
    if view == "Reviewed":
        return [(label, event["target_id"], event["action"]) for label, event in latest_reviews(pair).items()
                if label in pair.result["reference"] and event["target_id"] in pair.result["target"]
                and review_status(event, pair) == "Matched"]
    raise ValueError("Unknown outcome interpretation.")


def measurement_source(state, pair, channel_index, side, config):
    session = state.sessions[pair.sessions[SIDES.index(side)]]
    filtering = session.filtering_result
    frame = filtering.get("properties")
    provenance = filtering.get("measurement_provenance", {})
    definitions = [entry for entry in filtering.get("intensity_definitions", ()) if entry["index"] == channel_index]
    details = dict(session_id=session.session_id, mask_source=side, channel_index=channel_index,
                   measurement_revision=session.measurement_revision, geometry_revision=session.geometry_revision,
                   measurement_provenance=provenance)
    if channel_index not in {channel.index for channel in state.channels}:
        return None, details, f"Acquisition channel {channel_index} is unavailable."
    if frame is None or len(definitions) != 1:
        return None, details, "Published channel measurements are unavailable."
    published_name = definitions[0]["name"]
    key = safe_key(published_name)
    column = INTENSITIES[config.intensity] + key
    route = provenance.get("measurement_z_gain_sha256", {})
    if channel_index not in route and str(channel_index) not in route:
        return None, details, "The published intensity route could not be verified."
    gain = route.get(channel_index, route.get(str(channel_index)))
    source_basis = BASES[1] if gain is not None else BASES[0]
    details.update(column=column, published_channel_name=published_name, basis=source_basis, z_gain_sha256=gain)
    if gain != state.measurement_z_gain_sha256(channel_index):
        return None, details, "The published intensity route is outdated."
    if source_basis != config.basis:
        return None, details, f"The published measurements use {source_basis.lower()} intensity."
    if column not in frame or not frame.index.is_unique:
        return None, details, "The selected published intensity column is unavailable."
    if config.intensity == "Background-corrected mean":
        background = filtering.get("background_table")
        if background is None or not {"channel", "background_percentile", "background_intensity"} <= set(background.columns):
            return None, details, "Background correction provenance is unavailable."
        match = background.loc[background["channel"] == published_name]
        if len(match) != 1 or not np.isfinite(match[["background_percentile", "background_intensity"]]).all().all():
            return None, details, "Background correction provenance is unavailable."
        details.update(background_percentile=float(match["background_percentile"].iloc[0]),
                       background_intensity=float(match["background_intensity"].iloc[0]))
    return frame[column], details, ""


def summarize(rows):
    ratios = np.array([row["ratio"] for row in rows if row["ratio"] is not None], dtype=float)
    targets = Counter(row["target_label_id"] for row in rows)
    size = len(ratios)
    summary = dict(accepted=len(rows), valid=size, invalid=len(rows) - size,
                   unique_reference=len({r["reference_label_id"] for r in rows}), unique_target=len(targets),
                   repeated_target_ids=[label for label, count in sorted(targets.items()) if count > 1],
                   mean=None, sample_standard_deviation=None, minimum=None, q1=None, median=None, q3=None, maximum=None)
    if size:
        lo, q1, median, q3, hi = np.percentile(ratios, (0, 25, 50, 75, 100), method="linear")
        # Scaling avoids intermediate overflow for large, finite ratios.
        scaled = ratios / hi if hi else ratios
        with np.errstate(over="ignore"):
            mean = float(scaled.mean() * hi)
            sd = float(scaled.std(ddof=1) * hi) if size > 1 else None
        summary.update(mean=mean, sample_standard_deviation=sd if sd is not None and isfinite(sd) else None,
                       minimum=float(lo), q1=float(q1), median=float(median), q3=float(q3), maximum=float(hi))
    return summary


def observations(pair, view, config, numerator, denominator):
    assignments = accepted_assignments(pair, view)
    targets = Counter(target for _, target, _ in assignments)
    edges = {(edge["reference_id"], edge["target_id"]): edge for edge in pair.result["candidates"]}
    if not assignments:
        return []
    values = []
    for side, series in ((config.numerator_mask, numerator), (config.denominator_mask, denominator)):
        labels = [row[SIDES.index(side)] for row in assignments]
        raw = series.reindex(labels).to_numpy(dtype=float, na_value=np.nan) if series is not None else np.full(len(labels), np.nan)
        present = np.isin(labels, series.index) if series is not None else np.zeros(len(labels), dtype=bool)
        values.append((raw, present))
    (num, num_present), (den, den_present) = values
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        ratios = num / den
    rows = []
    for i, (reference, target, outcome) in enumerate(assignments):
        reason = []
        for component, value, present in (("Numerator", num[i], num_present[i]),
                                          ("Denominator", den[i], den_present[i])):
            if not present:
                reason.append(f"{component} measurement unavailable")
            elif not isfinite(value):
                reason.append(f"{component} measurement non-finite")
            elif component == "Denominator" and value <= 0:
                reason.append("Denominator must be positive")
            elif component == "Numerator" and value < 0:
                reason.append("Numerator is negative")
        if not reason and not isfinite(ratios[i]):
            reason.append("Ratio non-finite")
        geometry = edges.get((reference, target), {})
        rows.append(dict(
            association_id=pair.association_id, observation_id=f"{pair.association_id}:{view}:{reference}:{target}",
            reference_session_id=pair.sessions[0], target_session_id=pair.sessions[1],
            reference_label_id=reference, target_label_id=target, outcome_view=view, outcome=outcome,
            target_observation_count=targets[target],
            numerator_channel_index=config.numerator, denominator_channel_index=config.denominator,
            numerator_mask_session=pair.sessions[SIDES.index(config.numerator_mask)],
            denominator_mask_session=pair.sessions[SIDES.index(config.denominator_mask)],
            method=config.method, intensity_type=config.intensity, basis=config.basis,
            numerator_intensity=float(num[i]) if isfinite(num[i]) else None,
            denominator_intensity=float(den[i]) if isfinite(den[i]) else None,
            ratio=float(ratios[i]) if not reason else None, validity="Invalid" if reason else "Valid",
            invalidity_reason="; ".join(reason), **{key: geometry.get(key) for key in QUALITY},
        ))
    return rows


def current_result(state, pair):
    if pair is None or pair.ratio_configuration is None:
        return None
    if not state.nuclear_pairs.current(pair):
        pair.ratio_cache = None
        return None
    config = pair.ratio_configuration
    owners = [state.sessions[owner] for owner in pair.sessions]
    gains = tuple(state.measurement_z_gain_sha256(index) for index in (config.numerator, config.denominator))
    key = (config, id(pair.result), len(pair.reviews), gains, tuple(
        (id(owner.filtering_result), id(owner.filtering_result.get("properties")),
         owner.measurement_revision, owner.geometry_revision) for owner in owners))
    if pair.ratio_cache is not None and pair.ratio_cache[0] == key:
        return pair.ratio_cache[1]
    numerator, num_details, num_error = measurement_source(state, pair, config.numerator, config.numerator_mask, config)
    denominator, den_details, den_error = measurement_source(state, pair, config.denominator, config.denominator_mask, config)
    error = " ".join(dict.fromkeys(message for message in (num_error, den_error) if message))
    if not error and num_details.get("background_percentile") != den_details.get("background_percentile"):
        error = "Published background correction percentiles differ."
    rows = {view: observations(pair, view, config, numerator, denominator) for view in VIEWS}
    if error and numerator is not None and denominator is not None:
        for row in (row for records in rows.values() for row in records):
            row.update(ratio=None, validity="Invalid", invalidity_reason="Published background correction percentiles differ")
    result = RatioResult(config, dict(numerator=num_details, denominator=den_details), rows,
                         {view: summarize(records) for view, records in rows.items()}, error)
    pair.ratio_cache = key, result
    return result


def export_capture(state, pair):
    result = current_result(state, pair)
    if result is None:
        return None
    channels = state.channels
    return dict(
        ratio_definition=result.name(channels), configuration=asdict(result.configuration),
        channel_names={c.index: c.name for c in channels if c.index in (
            result.configuration.numerator, result.configuration.denominator)},
        measurement_provenance=result.measurements, association_id=pair.association_id,
        reference_session_id=pair.sessions[0], target_session_id=pair.sessions[1],
        relative_units="Dimensionless", association_validity="Current at capture",
        ratio_validity="Unavailable" if result.unavailable else "Current at capture",
        matching_algorithm=pair.result["algorithm"], matching_dependencies=pair.evidence,
        retained_geometry_sha256=dict(zip(SIDES, pair.result["geometry_sha256"], strict=True)),
        source_sha256=state.original_dataset.source_sha256,
        unavailable_reason=result.unavailable, invalidity_rules=VALIDITY, percentile_convention=QUANTILES,
        standard_deviation="Sample standard deviation (ddof=1), available for at least two valid observations",
        repeated_targets="One observation per accepted reference assignment. Shared targets create statistical dependence.",
        summaries=result.summaries,
        plot_preferences={kind: dict(options) for kind, options in pair.display.get("qc_options", {}).items()},
    ), {view: result.rows(view, channels) for view in VIEWS}
