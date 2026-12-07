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
    panel.asset_options["tiff_exchange"].setChecked(True)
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


def test_legacy_exchange_manifest_and_filenames_are_read(tmp_path):
    from nuclear_segmentation.core import file_sha256
    from nuclear_segmentation.syglass_files import LEGACY_FORMAT

    labels = np.zeros((2, 3, 4), np.uint16)
    old_reference = tmp_path / "syglass_reference_mask.tif"
    tifffile.imwrite(old_reference, labels, metadata={"axes": "ZYX"}, photometric="minisblack")
    old_manifest = tmp_path / "syglass_exchange.json"
    old_manifest.write_text(json.dumps(dict(format=LEGACY_FORMAT, version=1, mask=old_reference.name,
                                             mask_sha256=file_sha256(old_reference), shape_zyx=labels.shape)))
    assert compare(old_manifest, old_reference)["changed_voxels"] == 0
    old_manifest.write_text(old_manifest.read_text().replace(old_reference.name, "../reference_mask.tif"))
    with pytest.raises(ValueError, match="Select the exchange manifest"):
        compare(old_manifest, old_reference)
