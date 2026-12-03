import numpy as np
import pytest

from nuclear_segmentation.nuclear_matching import NuclearSettings, match


def volume(values):
    return np.array(values, dtype=np.uint64).reshape(1, 1, -1)


def test_calibrated_partial_overlap_and_distinct_label_namespaces():
    r = volume([2**63+9, 2**63+9, 0, 17])
    t = volume([0, 17, 17, 0])
    result = match(r, t, (3, 2, .5), origin=(0, 4, 10))
    edge, = result["candidates"]
    assert (edge["reference_id"], edge["target_id"]) == (2**63+9, 17)
    assert edge["intersection_um3"] == 3 and edge["intersection_voxels"] == 1
    assert edge["reference_fraction"] == edge["target_fraction"] == edge["dice"] == .5
    assert edge["iou"] == pytest.approx(1/3)
    assert edge["distance_um"] == .5 and edge["volume_ratio"] == 1
    assert result["reference"][2**63+9] == dict(voxels=2, volume_um3=6, centroid_zyx_um=(0, 4, 10.25))
    assert result["automatic"][17]["reasons"] == ["no_spatial_overlap"]


def test_anisotropic_z_and_inclusive_thresholds():
    r = np.array([7, 7, 0]).reshape(3, 1, 1)
    t = np.array([0, 3, 3]).reshape(r.shape)
    settings = dict(min_reference=.5, min_target=.5, min_iou=1/3, max_distance_um=5, min_volume_similarity=1)
    result = match(r, t, (5, 1, 1), NuclearSettings(**settings))
    assert result["automatic"][7]["target_id"] == 3
    for name, value, reason in (("max_distance_um", 4.99, "excessive_centroid_distance"),
                                ("min_reference", .501, "below_overlap_threshold")):
        result = match(r, t, (5, 1, 1), NuclearSettings(**(settings | {name: value})))
        assert result["automatic"][7]["classification"] == "Unmatched"
        assert reason in result["candidates"][0]["reasons"]


@pytest.mark.parametrize("values,other,status,reason", [
    ([2, 2], [5, 6], "Ambiguous", "possible_target_oversegmentation"),
    ([2, 4], [5, 5], "Conflict", "possible_target_undersegmentation"),
])
def test_ties_and_competition(values, other, status, reason):
    for reverse in (False, True):
        a, b = (volume(list(reversed(v)) if reverse else v) for v in (values, other))
        result = match(a, b, (1, 1, 1), NuclearSettings(ambiguity_gap=0))
        assert len(result["candidates"]) == 2
        for row in result["automatic"].values():
            assert row["classification"] == status and reason in row["reasons"] and row["target_id"] is None


def test_many_to_one_opt_in_and_volume_rejection():
    a, b = volume([2, 4]), volume([5, 5])
    free = match(a, b, (1, 1, 1), NuclearSettings(one_to_one=False))
    assert [r["target_id"] for r in free["automatic"].values()] == [5, 5]
    limited = match(a, b, (1, 1, 1), NuclearSettings(min_volume_similarity=.51))
    assert all(e["reasons"] == ["dissimilar_volumes"] for e in limited["candidates"])


def test_perfect_empty_incompatible_and_cancelled():
    vol = volume([99, 0, 17])
    empty = np.zeros_like(vol)
    for a, b in ((empty, vol), (vol, empty), (empty, empty)):
        assert match(a, b, (1, 1, 1))["candidates"] == []
    assert all(edge["iou"] == edge["dice"] == 1 for edge in match(vol, vol, (1, 2, 3))["candidates"])
    with pytest.raises(ValueError):
        match(vol, vol[..., :2], (1, 1, 1))
    with pytest.raises(ValueError):
        match(vol, vol, (0, 1, 1))
    with pytest.raises(InterruptedError):
        match(vol, vol, (1, 1, 1), cancelled=lambda: True)
