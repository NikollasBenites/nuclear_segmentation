import json
from pathlib import Path

import numpy as np
import pytest
import tifffile

from nuclear_segmentation.export_images_project import ImageSettings
from nuclear_segmentation.export_plan import capture, plan
from nuclear_segmentation.export_sources import Inventory
from nuclear_segmentation.syglass_files import compare
from test_nuclear_pairs import populations, calculate
from test_matching_pair import inputs, publish


def select(inv, keys, **options):
    return plan(inv.options, keys, inv.project, inv.record, **options)


def read_manifest(folder):
    return json.loads((folder / "export_manifest.json").read_text())


@pytest.mark.parametrize("simple", [True, False])
def test_project_ownership_and_class_selection(populations, tmp_path, simple):
    state, (a, b, c) = populations
    reg = state.nuclear_pairs
    reg.select(a, b)
    first = calculate(reg)
    reg.decide(7, "Confirm")
    reg.select(a, c)
    second = calculate(reg)
    state.rename_session(b, state.sessions[a].display_name)
    active = state.active_session_id, reg.selected, reg.modality
    inv = Inventory(state, settings=ImageSettings(pixel_type="native"))
    keys = [("session", a, "raw"), ("session", b, "retained"), ("session", c, "excluded"),
            ("association", first.association_id, "reviewed/target/Matched"),
            ("association", second.association_id, "automatic/reference/Unmatched"), ("image", "original", "image")]
    preview = select(inv, keys, simple=simple, skip_empty=True)
    folder = capture(preview, tmp_path / "sample").write()
    assert (state.active_session_id, reg.selected, reg.modality) == active
    manifest = read_manifest(folder)
    assert manifest["status"] == "completed_with_skips"
    assert len(manifest["skipped"]) == 1 and manifest["skipped"][0]["reason"] == "Empty classification"
    for item in preview.items:
        if item.omitted:
            assert not (folder / item.path).exists()
            continue
        array = tifffile.imread(folder / item.path)
        kind, owner_id, output = item.option.key
        if kind == "image":
            expected = state.working_dataset.data_czyx
        else:
            owner = state.sessions[b if kind == "association" else owner_id]
            raw = owner.segmentation_result["masks"]
            expected = {"raw": raw, "retained": owner.filtering_result["filtered_masks"],
                        "excluded": np.where(raw == 500, raw, 0),
                        "reviewed/target/Matched": np.where(raw == 7, raw, 0)}[output]
        np.testing.assert_array_equal(array, expected)
    with pytest.raises(ValueError, match="already exists"):
        capture(preview, folder)


def test_independent_readiness_and_explicit_skipping(inputs, tmp_path):
    state, owner, _, _ = inputs
    publish(state, owner)
    state.invalidate_filtering()
    inv = Inventory(state)
    keys = [("session", owner.session_id, kind) for kind in ("raw", "edited", "retained", "csv")]
    keys.append(("image", "original", "image"))
    preview = select(inv, keys)
    assert [i.option.key[-1] for i in preview.items if i.option.reason] == ["csv", "retained"]
    with pytest.raises(ValueError):
        capture(preview, tmp_path / "package")
    data = read_manifest(capture(preview, tmp_path / "package", ready_only=True).write())
    assert len(data["skipped"]) == 2
    assert len(data["completed"]) == 3


def test_prepared_exchange_reorders_pixels_and_preserves_reference(inputs, tmp_path):
    state, owner, _, _ = inputs
    publish(state, owner)
    class Preparation:
        prepared_channels = {i: np.arange(105, dtype=np.float32).reshape(3, 5, 7) + i * 40 for i in (0, 1)}
        provenance = {i: dict(channel_index=i, route_label="Normalized") for i in (0, 1)}

        def is_current(self):
            return True
    prep = Preparation()
    inv = Inventory(state, prep, ImageSettings(source="prepared", order=(1, 0)))
    key = ("session", owner.session_id, "syglass")
    folder = capture(select(inv, [key]), tmp_path / "syg").write()
    exchange = next(folder.rglob("syglass_exchange.json"))
    record = json.loads(exchange.read_text())
    assert record["fluorescence_source"] == "prepared"
    assert [r["channel_index"] for r in record["processing"]] == [1, 0]
    pixels = tifffile.imread(exchange.parent / record["fluorescence"])
    for idx, array in zip((1, 0), pixels):
        src = prep.prepared_channels[idx]
        np.testing.assert_array_equal(array, np.rint(src.astype(float) * 65535 / src.max()).astype("uint16"))
    assert compare(exchange, exchange.parent / record["mask"])["changed_voxels"] == 0
    prep.is_current = lambda: False
    assert Inventory(state, prep, ImageSettings(source="prepared")).options[key].reason


def test_no_segmentation_native_order_and_failure(inputs, tmp_path, monkeypatch):
    state, _, _, _ = inputs
    inv = Inventory(state, settings=ImageSettings(pixel_type="native", order=(1, 0)))
    key = ("image", "original", "image")
    job = capture(select(inv, [key]), tmp_path / "reordered")
    folder = job.write()
    saved = next(folder.rglob("*.tif"))
    np.testing.assert_array_equal(tifffile.imread(saved), state.working_dataset.data_czyx[[1, 0]])
    def fail(*args):
        raise OSError("Simulated disk error")
    monkeypatch.setattr("nuclear_segmentation.export_images_project._write_exact_tiff", fail)
    job = capture(select(inv, [key]), tmp_path / "failed")
    with pytest.raises(RuntimeError, match="disk error"):
        job.write()
    record = read_manifest(job.destination)
    assert record["status"] == "failed" and record["failed"] and not record["completed"]


def test_workspace_worker_and_inactive_owner(window_pair, qapp, tmp_path):
    from test_native_project import _wait
    window, _ = window_pair
    state = window.project_state
    owner = state.create_session("Inactive", channel_index=1)
    publish(state, owner, window=window)
    state.select_session("nuclear")
    window.open_project_export(("session", owner.session_id, "raw"), 2)
    panel = window.context_panel.export_page.workspace
    panel.parent_path.setText(str(tmp_path))
    panel.package.setText("workspace")
    assert panel.export.isEnabled() and panel.execute(False)
    _wait(qapp, lambda: not window.image_export.busy)
    data = read_manifest(tmp_path / "workspace")
    assert data["completed"][0]["outputs"][0]["session_id"] == owner.session_id
    assert state.active_session_id == "nuclear"


from test_matching_pair import window_pair, qapp
