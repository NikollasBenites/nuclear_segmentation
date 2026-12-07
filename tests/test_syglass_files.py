import json
import numpy as np
import pytest
import tifffile

from nuclear_segmentation.syglass_files import (
    compare, FILES, FORMAT, LEGACY_FORMAT, LEGACY_MASK, MANIFEST, MASK, write_exchange,
)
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
    manifest = next(folder.rglob(MANIFEST))
    exchange = folder / "08_External_Exchange" / "TIFF_Exchange" / state.active_session_id
    assert manifest.parent == exchange and {p.name for p in exchange.iterdir()} == set(FILES)
    record = json.loads(manifest.read_text())
    assert record["format"] == FORMAT and "syglass" not in manifest.read_text().lower()
    assert record["grid"]["channels"] == [c.name for c in state.channels]
    assert (exchange / record["fluorescence"]).is_file()
    assert compare(manifest, exchange / MASK) == dict(changed_voxels=0, added_ids=[], removed_ids=[])
    changed = tifffile.imread(exchange / MASK)
    changed[0, 0, 0] = 65535
    returned = tmp_path / "returned.tif"
    tifffile.imwrite(returned, changed, metadata={"axes":"ZYX"}, photometric="minisblack")
    assert compare(manifest, returned) == dict(changed_voxels=1, added_ids=[65535], removed_ids=[])
    assert int(state.filtering_result["filtered_masks"].max()) < 65535
    with pytest.raises(ValueError, match="IDs"):
        write_exchange(tmp_path, [], np.array([[[65536]]], np.uint64), {})


def test_historical_manifest_remains_readable(tmp_path):
    from nuclear_segmentation.core import file_sha256

    old_mask = tmp_path / LEGACY_MASK
    pixels = np.array([[[0, 7], [9, 0]], [[7, 7], [0, 0]]], dtype=np.uint16)
    tifffile.imwrite(old_mask, pixels, metadata={"axes": "ZYX"}, photometric="minisblack")
    old = tmp_path / "syglass_exchange.json"
    record = dict(format=LEGACY_FORMAT, version=1, mask=LEGACY_MASK, mask_sha256=file_sha256(old_mask),
                  shape_zyx=list(pixels.shape), fluorescence="syglass_fluorescence.ome.tif")
    old.write_text(json.dumps(record))
    assert compare(old, old_mask) == dict(changed_voxels=0, added_ids=[], removed_ids=[])
    record["mask"] = "../reference_mask.tif"
    old.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="original TIFF export"):
        compare(old, old_mask)
