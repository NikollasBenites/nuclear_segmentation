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
from test_native_project import project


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
    assert next(i.path for i in preview.items if i.option.key[0] == "image").name == "Original_working.tif"
    raw_key = ("session", a, "raw")
    assert select(inv, [raw_key], simple=simple).items[0].path == next(
        i.path for i in preview.items if i.option.key == raw_key)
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
    key = ("session", owner.session_id, "tiff_exchange")
    folder = capture(select(inv, [key]), tmp_path / "syg").write()
    exchange = next(folder.rglob("exchange_manifest.json"))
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


def test_stale_plan_and_deleted_source(populations, tmp_path):
    state, (a, b, c) = populations
    inv = Inventory(state)
    key = ("session", a, "retained")
    confirmed = select(inv, [key])
    state.rename_session(a, "New name")
    with pytest.raises(ValueError, match="changed"):
        capture(confirmed, tmp_path / "stale")
    confirmed = select(Inventory(state), [("session", "missing-session", "raw"), ("session", b, "raw")])
    with pytest.raises(ValueError, match="unavailable"):
        capture(confirmed, tmp_path / "missing")
    data = read_manifest(capture(confirmed, tmp_path / "missing", ready_only=True).write())
    assert data["skipped"][0]["source"] == ["session", "missing-session"]
    assert data["completed"][0]["outputs"][0]["session_id"] == b


def test_label_width_and_dependency_specific_readiness(inputs, tmp_path, monkeypatch):
    state, owner, _, _ = inputs
    publish(state, owner)
    raw = owner.segmentation_result["masks"].astype("uint64")
    raw[raw == 7] = 2**63 + 19
    state.set_segmentation_result(dict(owner.segmentation_result, masks=raw))
    from test_matching_pair import filter_labels
    filter_labels(state, (2**63 + 19,))
    inv = Inventory(state, settings=ImageSettings(mask_version="raw"), selected=[("session", owner.session_id, "tiff_exchange")])
    wide = ("session", owner.session_id, "retained")
    assert not inv.options[wide].reason
    assert "exact-ID" in inv.options["session", owner.session_id, "tiff_exchange"].reason
    folder = capture(select(inv, [wide]), tmp_path / "wide").write()
    result = tifffile.imread(next(folder.rglob("*.tif")))
    assert result.dtype == np.uint64 and int(result.max()) == 2**63 + 19
    def missing():
        raise ImportError("Unavailable")
    monkeypatch.setattr("nuclear_segmentation.export_images_project.require_ome_zarr_packages", missing)
    inv = Inventory(state, settings=ImageSettings(format="zarr"))
    assert "zarr extra" in inv.options["image", "original", "image"].reason
    assert not inv.options[wide].reason


def test_scoped_normalization_and_z_correction(inputs, tmp_path):
    from nuclear_segmentation.normalization_workspace import calculate_normalization, cellpose_configuration
    state, a, b, _ = inputs
    keys, expected = [], {}
    for owner, upper in ((a, 92.), (b, 70.)):
        state.select_session(owner.session_id)
        options = dict(channel_index=1, mode="percentile", lower=1., upper=upper, norm3D=True)
        report, pixels = calculate_normalization(state, options)
        state.apply_normalization(cellpose_configuration(report))
        owner.normalized_volume = report, pixels
        key = ("image", "normalized/" + owner.session_id, "image")
        keys.append(key)
        expected[key] = pixels
    state.set_z_correction_preview(0, {"measurement": True, "segmentation": False},
                                   {"gain": [2.] * 3}, pixels=state.working_dataset.data_czyx[0].astype("float32") * 2)
    state.apply_z_corrections([0])
    corrected = ("image", "corrected", "image")
    keys.append(corrected)
    expected[corrected] = state.working_dataset.data_czyx[0].astype("float32") * 2
    state.select_session("nuclear")
    inv = Inventory(state)
    preview = select(inv, keys)
    folder = capture(preview, tmp_path / "images").write()
    for entry in preview.items:
        np.testing.assert_array_equal(tifffile.imread(folder / entry.path), expected[entry.option.key])
    assert state.active_session_id == "nuclear"
    a.normalization_is_current = False
    assert Inventory(state).options[keys[0]].reason
    assert not Inventory(state).options[keys[1]].reason


def test_applied_z_export_uses_saved_correction_after_reopen(project, tmp_path):
    from test_native_project import _wait, open_saved, save
    from test_session_isolation import _z_preview

    window, app, source, _, warnings = project
    state = window.project_state
    key = ("image", "corrected", "image")
    z = _z_preview(window, app, 1, segmentation=True, measurement=False)
    window.open_project_export(key)
    export = window.context_panel.export_page.workspace
    assert export.channel_list.count() == 0
    assert "Apply a Z correction" in export.image_details.text()
    assert not export.export.isEnabled()
    window.recovery_notice.go.click()
    assert window.navigation.current_subpage == "z_correction"
    z.apply_button.click()
    assert state.z_correction_applied == {1}
    expected = window.z_correction.preview_layers[1].data.copy()
    applied_gain = state.z_correction_reports[1]["gain"]
    assert not state.corrected_measurement_volumes()

    _z_preview(window, app, 0, segmentation=False, measurement=True)
    _z_preview(window, app, 1, segmentation=True, measurement=False, percentile=61)
    assert 1 in state.z_correction_pending
    assert not np.array_equal(window.z_correction.preview_layers[1].data, expected)

    def export_corrected(package):
        window.open_project_export(category=1)
        export.image_source.setCurrentIndex(export.image_source.findData("corrected"))
        assert export.channel_list.count() == 1
        if key not in export.selected:
            export.output_rows[key].check.click()
        export.parent_path.setText(str(tmp_path))
        export.package.setText(package)
        assert export.export.isEnabled()
        export.export.click()
        _wait(app, lambda: not window.image_export.busy)
        folder = tmp_path / package
        output = read_manifest(folder)["completed"][0]["outputs"][0]
        assert output["channels"] == [1]
        assert output["processing"][0]["correction"]["gain"] == applied_gain
        np.testing.assert_array_equal(tifffile.imread(folder / output["path"]), expected)

    export_corrected("Before_reopen")
    checkpoint = tmp_path / "corrected_project"
    save(window, app, checkpoint)
    assert window.close_project(confirm=False)
    relocated = source.with_name("relocated.ome.tif")
    source.rename(relocated)
    open_saved(window, app, checkpoint, replacement=relocated)
    assert state.z_correction_applied == {1} and 1 in state.z_correction_pending
    assert not state.corrected_measurement_volumes() and not warnings
    export_corrected("After_reopen")
    z.discard_preview_button.click()
    assert 1 not in state.z_correction_pending
    assert 0 in state.z_correction_reports and 0 not in state.z_correction_applied
    export_corrected("After_discard")
    _z_preview(window, app, 0, segmentation=False, measurement=True)
    z.discard_preview_button.click()
    assert 0 not in state.z_correction_reports and 0 not in window.z_correction.preview_layers
    assert state.z_correction_applied == {1}

    owner = state.nuclear_session
    publish(state, owner, window=window)
    exchange_key = ("session", owner.session_id, "tiff_exchange")
    window.open_project_export(exchange_key)
    export.representation.setCurrentIndex(export.representation.findData("corrected"))
    assert export.channel_list.count() == 1
    export.package.setText("Corrected_Exchange")
    assert export.export.isEnabled()
    export.export.click()
    _wait(app, lambda: not window.image_export.busy)
    manifest = next((tmp_path / "Corrected_Exchange").rglob("exchange_manifest.json"))
    exchange = json.loads(manifest.read_text())
    assert exchange["fluorescence_source"] == "corrected"
    assert exchange["processing"][0]["correction"]["gain"] == applied_gain
    pixels = tifffile.imread(manifest.parent / exchange["fluorescence"])
    np.testing.assert_array_equal(pixels, np.rint((expected.astype(float) / expected.max()) * 65535).astype("uint16"))


def test_ready_only_and_preparation_recovery(window_pair, qapp, tmp_path):
    from test_native_project import _wait
    window, _ = window_pair
    window.open_project_export(("image", "prepared", "image"), 1)
    panel = window.context_panel.export_page.workspace
    panel.selected.add(("image", "original", "image"))
    panel.show_options()
    notice = window.recovery_notice
    assert notice.current().action == "prepare"
    notice.go.click()
    assert window.navigation.current_subpage == "multichannel_images"
    window.return_to_association.click()
    assert window.navigation.current_subpage == "scientific_results"
    assert len(panel.selected) == 2 and not panel.export.isEnabled() and panel.ready.isEnabled()
    panel.parent_path.setText(str(tmp_path))
    panel.package.setText("ready")
    assert panel.execute(True)
    _wait(qapp, lambda: not window.image_export.busy)
    data = read_manifest(tmp_path / "ready")
    assert data["status"] == "completed_with_skips"
    assert data["skipped"][0]["source"] == ["image", "prepared"]


def test_source_profile_migration_and_ngff(window_pair, qapp, tmp_path):
    from nuclear_segmentation.export_profiles import apply_workspace_profile, migrate_workspace_profile, workspace_profile
    from nuclear_segmentation.ngff_export import open_levels
    pytest.importorskip("zarr")
    window, _ = window_pair
    state = window.project_state
    owner = state.active_session
    publish(state, owner, window=window)
    window.open_project_export()
    p = window.context_panel.export_page.workspace
    legacy = dict(format="NuCytoSeg export profile", version=1, outputs=["original", "nuclear_labels", "ngff"],
                  prepared_channels=[], pixel_type="uint16", image_format="ome")
    apply_workspace_profile(window, legacy)
    profile = workspace_profile(p)
    assert p.formats["original"] == ["ome", "native"]
    state.rename_session(owner.session_id, "Renamed")
    state.update_channel(0, name="Renamed fluorescence")
    apply_workspace_profile(window, profile)
    assert p.selected == {("session", owner.session_id, "ngff"), ("session", owner.session_id, "retained"),
                          ("image", "original", "image")}
    job = capture(p.preview, tmp_path / "ngff")
    folder = job.write()
    store = next(folder.rglob("*.ome.zarr"))
    members = [f for group in read_manifest(folder)["completed"] for f in group["files"]
               if ".ome.zarr/" in f["path"]]
    assert {f["file_type"] for f in members} == {"Zarr metadata", "Zarr chunk"}
    assert all((f["file_type"] == "Zarr metadata") == Path(f["path"]).name.startswith(".") for f in members)
    images, _ = open_levels(store)
    labels, _ = open_levels(store, "labels/nuclear")
    np.testing.assert_array_equal(images[0][:], state.working_dataset.data_czyx)
    np.testing.assert_array_equal(labels[0][:], owner.filtering_result["filtered_masks"])
    with pytest.raises(ValueError, match="combined OME-Zarr"):
        migrate_workspace_profile(window, dict(legacy, outputs=["ngff", "prepared"]))
    other_timepoint = dict(profile["acquisition"], time_index=profile["acquisition"]["time_index"] + 1)
    with pytest.raises(ValueError, match="another acquisition, series or timepoint"):
        apply_workspace_profile(window, dict(profile, acquisition=other_timepoint))


def test_export_uses_committed_geometry_and_keeps_completed_outputs(inputs, tmp_path, monkeypatch):
    from nuclear_segmentation.geometry_edit import GeometryEdit
    from test_matching_pair import filter_labels
    state, owner, _, _ = inputs
    publish(state, owner)
    raw = owner.segmentation_result["masks"].copy()
    edit = GeometryEdit(state)
    edit.remove(500)
    edit.commit()
    filter_labels(state, (7,))
    preview_edit = GeometryEdit(state)
    preview_edit.remove(7)
    inv = Inventory(state)
    keys = [("session", owner.session_id, k) for k in ("raw", "edited", "excluded")]
    preview = select(inv, keys)
    folder = capture(preview, tmp_path / "geometry").write()
    expected = {"raw": raw, "edited": np.where(raw == 7, raw, 0), "excluded": np.zeros_like(raw)}
    for item in preview.items:
        np.testing.assert_array_equal(tifffile.imread(folder / item.path), expected[item.option.key[-1]])

    from nuclear_segmentation import export_sources
    write_mask = export_sources._write_exact_tiff
    def full_disk(path, *args):
        if path.name.endswith("_raw.tif"):
            raise OSError("Disk full")
        return write_mask(path, *args)

    monkeypatch.setattr(export_sources, "_write_exact_tiff", full_disk)
    job = capture(preview, tmp_path / "partial")
    with pytest.raises(RuntimeError, match="Disk full"):
        job.write()
    manifest = read_manifest(job.destination)
    assert manifest["status"] == "failed"
    assert [group["outputs"][0]["output"] for group in manifest["completed"]] == ["edited", "excluded"]
    assert [group["outputs"][0]["output"] for group in manifest["failed"]] == ["raw"]
    assert all((job.destination / f["path"]).is_file() for group in manifest["completed"] for f in group["files"])
