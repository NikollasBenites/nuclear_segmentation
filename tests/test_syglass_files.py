import json
import numpy as np
import pytest
import tifffile

from nuclear_segmentation.syglass_files import compare, MANIFEST, MASK, write_exchange
from test_quantification_gui import scientific_export, qapp
from test_native_project import _wait


def test_exchange_export_and_read_only_return(scientific_export, qapp, tmp_path):
    window, measure = scientific_export
    state, _ = measure(max_id=511)
    panel = window.context_panel.export_page
    panel._check_scientific_options(False)
    panel.asset_options["syglass"].setChecked(True)
    folder = tmp_path / "exchange"
    assert window.image_export.export_scientific(folder)
    _wait(qapp, lambda: not window.image_export.busy)
    manifest = folder / MANIFEST
    record = json.loads(manifest.read_text())
    assert record["grid"]["channels"] == [c.name for c in state.channels]
    assert (folder / record["fluorescence"]).is_file()
    assert compare(manifest, folder / MASK) == dict(changed_voxels=0, added_ids=[], removed_ids=[])
    changed = tifffile.imread(folder / MASK)
    changed[0, 0, 0] = 65535
    returned = tmp_path / "returned.tif"
    tifffile.imwrite(returned, changed, metadata={"axes":"ZYX"}, photometric="minisblack")
    assert compare(manifest, returned) == dict(changed_voxels=1, added_ids=[65535], removed_ids=[])
    assert int(state.filtering_result["filtered_masks"].max()) < 65535
    with pytest.raises(ValueError, match="IDs"):
        write_exchange(tmp_path, [], np.array([[[65536]]], np.uint64), {})
