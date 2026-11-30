import numpy as np
import pytest

from nuclear_segmentation.sampling_geometry import SamplingGeometry


@pytest.mark.parametrize("side,depth,planes", [
    ("none", 100, [2, 3, 4, 5, 6]), ("first", 0, [3, 4, 5, 6]),
    ("first", 1.99999, [3, 4, 5, 6]), ("first", 2, [4, 5, 6]),
    ("last", 2, [2, 3, 4]), ("both", 0, [3, 4, 5]), ("both", 2, [4]), ("both", 6, []),
])
def test_sampling_centres_and_volume_edges(side, depth, planes):
    g = SamplingGeometry.from_settings(dict(first_tissue_z=2, last_tissue_z=6,
                                           z_guard_mode=side, z_guard_um=depth), 8, 2)
    assert np.flatnonzero(g.effective).tolist() == planes
    assert np.flatnonzero(g.tissue).tolist() == [2, 3, 4, 5, 6]
    assert g.spans(g.tissue).tolist() == [[3, 13]]
    assert g.spans(g.effective).tolist() == ([[planes[0]*2-1, planes[-1]*2+1]] if planes else [])
    assert g.plane_description(1) == "outside tissue"
