from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from nuclear_segmentation.core import calculate_mask_properties
from nuclear_segmentation.nuclear_fluorescence_ratio import (
    RatioConfiguration, accepted_assignments, current_result, observations, summarize,
)
from nuclear_segmentation.nuclear_matching import NuclearSettings, match
from nuclear_segmentation.nuclear_pairs import NuclearPair
from nuclear_segmentation.nuclear_ratio_plots import ECDF, IOU, draw
from test_nuclear_pairs import calculate, populations


@pytest.mark.parametrize("numerator,denominator,expected,reason", (
    (100, 50, 2, None), (50, 100, .5, None), (0, 50, 0, None),
    (100, 0, None, "Denominator must be positive"),
    (100, -50, None, "Denominator must be positive"),
    (-100, 50, None, "Numerator is negative"),
    (None, 50, None, "Numerator measurement unavailable"),
    (100, None, None, "Denominator measurement unavailable"),
    (np.nan, 50, None, "Numerator measurement non-finite"),
    (100, np.inf, None, "Denominator measurement non-finite"),
    (1e308, 1e-308, None, "Ratio non-finite"),
))
def test_numeric_validity(numerator, denominator, expected, reason):
    pair = NuclearPair(("ref", "target"))
    pair.result = dict(automatic={3: dict(classification="Matched", target_id=4)}, candidates=[])
    num, den = (pd.Series({3: value}) if value is not None else pd.Series(dtype=float)
                for value in (numerator, denominator))
    row, = observations(pair, "Automatic", RatioConfiguration(0, 1), num, den)
    assert row["reference_label_id"] == 3 and row["target_label_id"] == 4
    assert row["ratio"] == expected
    assert row["invalidity_reason"] == (reason or "")
    if numerator is not None and np.isfinite(numerator):
        assert row["numerator_intensity"] == numerator
    assert row["validity"] == ("Invalid" if reason else "Valid")


def test_mask_geometry_and_independent_channel_order():
    reference = np.zeros((2, 4, 5), dtype=np.int32)
    target = reference.copy()
    reference[:, 1, 1:3] = 7
    target[:, 1, 2:4] = 8
    volumes = {name: np.zeros(reference.shape) for name in ("A", "B")}
    volumes["A"][:, 1, 1:4] = (100, 100, 0)
    volumes["B"][:, 1, 1:4] = (25, 75, 125)
    channels = [{"name": name} for name in volumes]
    ref, _ = calculate_mask_properties(reference, volumes, channels, (1, 1, 1))
    tgt, _ = calculate_mask_properties(target, volumes, channels, (1, 1, 1))
    pair = NuclearPair(("reference", "target"))
    pair.result = match(reference, target, (1, 1, 1), NuclearSettings())
    assert accepted_assignments(pair, "Automatic") == [(7, 8, "Matched")]
    cases = (
        (RatioConfiguration(0, 1), ref.mean_intensity_A, ref.mean_intensity_B, 2),
        (RatioConfiguration(0, 1, numerator_mask="target", denominator_mask="target"),
         tgt.mean_intensity_A, tgt.mean_intensity_B, .5),
        (RatioConfiguration(0, 1, "Paired-mask", "reference", "target"), ref.mean_intensity_A, tgt.mean_intensity_B, 1),
        (RatioConfiguration(1, 0, "Paired-mask", "reference", "target"), ref.mean_intensity_B, tgt.mean_intensity_A, 1),
        (RatioConfiguration(1, 0), ref.mean_intensity_B, ref.mean_intensity_A, .5),
    )
    for config, numerator, denominator, expected in cases:
        row, = observations(pair, "Automatic", config, numerator, denominator)
        assert row["ratio"] == pytest.approx(expected)


def test_observation_weighting_repeated_targets_review_and_plot_omissions():
    pair = NuclearPair(("ref", "target"))
    pair.evidence = {"settings": "current"}
    pair.result = dict(reference={1: {}, 2: {}, 3: {}, 4: {}, 5: {}}, target={11: {}, 12: {}},
                       automatic={1: dict(classification="Matched", target_id=11),
                                  2: dict(classification="Matched", target_id=11),
                                  3: dict(classification="Ambiguous", target_id=None),
                                  4: dict(classification="Conflict", target_id=None),
                                  5: dict(classification="Unmatched", target_id=None)},
                       candidates=[dict(reference_id=1, target_id=11, iou=.5)], geometry_sha256=("a", "b"))
    for label, action, target, stale in ((1, "Confirm", 11, True), (2, "Reject", None, False),
                                         (3, "Unresolved", None, False), (5, "Choose candidate", 12, False)):
        pair.reviews.append(dict(reference_id=label, target_id=target, action=action,
                                 evidence={} if stale else pair.evidence, geometry_sha256=("a", "b")))
    num = pd.Series({1: 100, 2: 100, 5: 10})
    den = pd.Series({1: 50, 2: 100, 5: 20})
    config = RatioConfiguration(0, 1)
    auto = observations(pair, "Automatic", config, num, den)
    reviewed = observations(pair, "Reviewed", config, num, den)
    assert summarize(auto)["mean"] == 1.5
    assert summarize(auto)["sample_standard_deviation"] == pytest.approx(.5 ** .5)
    assert summarize(auto)["q1"] == 1.25
    assert summarize(auto)["unique_target"] == 1
    assert summarize(auto)["repeated_target_ids"] == [11]
    assert len(reviewed) == 1 and reviewed[0]["reference_label_id"] == 5
    assert reviewed[0]["ratio"] == .5 and reviewed[0]["iou"] is None
    figure = Figure()
    assert not draw(figure, IOU, reviewed, "A / B", "Reviewed", {})
    assert "Omitted: 1" in figure.axes[0].texts[-1].get_text()
    picks = draw(figure, ECDF, [{**row, "ratio": .5} for row in auto], "A / B", "Automatic", {})
    groups, = picks.values()
    assert len(groups) == 1 and len(groups[0]) == 2
    assert summarize([])["median"] is None


def test_provenance_route_cache_and_invalidation(populations, monkeypatch):
    state, (a, b, _) = populations
    registry = state.nuclear_pairs
    registry.select(a, b)
    for owner in (a, b):
        f = state.sessions[owner].filtering_result
        f["properties"] = pd.DataFrame({"mean_intensity_A": [100], "mean_intensity_B": [50]}, index=[7])
        f["measurement_provenance"] = dict(f["measurement_provenance"], measurement_z_gain_sha256={0: None, 1: None})
        f["intensity_definitions"] = [{"index": 0, "name": "A"}, {"index": 1, "name": "B"}]
    pair = calculate(registry)
    pair.ratio_configuration = RatioConfiguration(0, 1)
    measured = current_result(state, pair)
    assert measured.summaries["Automatic"]["mean"] == 2
    state.update_channel(1, name="Renamed B")
    assert current_result(state, pair) is measured
    assert measured.rows("Automatic", state.channels)[0]["denominator_channel_name"] == "Renamed B"
    registry.decide(7, "Confirm")
    assert current_result(state, pair).summaries["Reviewed"]["valid"] == 1
    monkeypatch.setattr(state, "measurement_z_gain_sha256", lambda index: "b" if index == 1 else None)
    assert "outdated" in current_result(state, pair).unavailable
    registry.configure(replace(pair.settings, min_iou=.75))
    assert current_result(state, pair) is None


def test_published_background_correction_and_deliberate_z_basis(populations, monkeypatch):
    state, (reference, target, _) = populations
    registry = state.nuclear_pairs
    registry.select(reference, target)
    for owner in (reference, target):
        filtering = state.sessions[owner].filtering_result
        filtering["properties"] = pd.DataFrame({
            "mean_intensity_A": [100.0], "mean_intensity_B": [50.0],
            "background_corrected_mean_A": [-10.0], "background_corrected_mean_B": [25.0],
        }, index=[7])
        filtering["background_table"] = pd.DataFrame({
            "channel": ["A", "B"], "background_percentile": [50.0, 50.0],
            "background_intensity": [110.0, 25.0],
        })
        filtering["measurement_provenance"] = dict(filtering["measurement_provenance"],
                                                  measurement_z_gain_sha256={0: "digest-a", 1: "digest-b"})
        filtering["intensity_definitions"] = [{"index": 0, "name": "A"}, {"index": 1, "name": "B"}]
    monkeypatch.setattr(state, "measurement_z_gain_sha256", lambda index: ("digest-a", "digest-b")[index])
    pair = calculate(registry)
    pair.ratio_configuration = RatioConfiguration(0, 1)
    assert "z-corrected" in current_result(state, pair).unavailable
    pair.ratio_configuration = replace(pair.ratio_configuration, basis="Z-corrected")
    assert current_result(state, pair).summaries["Automatic"]["median"] == 2
    pair.ratio_configuration = replace(pair.ratio_configuration, intensity="Background-corrected mean")
    result = current_result(state, pair)
    row, = result.observations["Automatic"]
    assert row["numerator_intensity"] == -10 and row["denominator_intensity"] == 25
    assert row["ratio"] is None and row["invalidity_reason"] == "Numerator is negative"
    assert result.measurements["numerator"]["background_intensity"] == 110
