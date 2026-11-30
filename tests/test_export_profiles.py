import json
import numpy as np
import tifffile
import pytest

from nuclear_segmentation import export_profiles
from test_quantification_gui import scientific_export, qapp
from test_native_project import _wait


def test_export_profile_roundtrip_and_exact_assets(scientific_export, qapp, tmp_path):
    window, measure = scientific_export
    measure(max_id=65536)
    panel = window.context_panel.export_page
    data = export_profiles.capture(window)
    data["outputs"] = ["original", "nuclear_labels"]
    export_profiles.apply(window, data)
    assert export_profiles.capture(window) == data
    with pytest.raises(ValueError):
        export_profiles.apply(window, dict(data, version=5))
    folder = tmp_path / "profile"
    assert window.image_export.export_scientific(folder)
    _wait(qapp, lambda: not window.image_export.busy)
    state = window.project_state
    for name, pixels in (("original_working", state.working_dataset.data_czyx),
                         ("nuclear_retained", state.filtering_result["filtered_masks"])):
        found = tifffile.imread(folder / (name + ".tif"))
        assert found.dtype == pixels.dtype
        np.testing.assert_array_equal(found, pixels)
    info = json.loads((folder / "export_assets.json").read_text())
    assert info["spacing_zyx_um"] == list(state.voxel_spacing_zyx_um)
    assert info["channels"] == [c.name for c in state.channels]
    state.invalidate_filtering()
    assert not window.image_export.export_scientific(tmp_path / "stale")
