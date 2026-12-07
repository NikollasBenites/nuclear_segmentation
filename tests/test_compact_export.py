"""Compare compact and complete project packages from the same published sources."""
import csv
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
from shutil import copytree
from urllib.parse import unquote, urlsplit

import numpy as np
import pytest
import tifffile

from nuclear_segmentation.export_plan import COMPACT_PRESET, capture
from nuclear_segmentation.export_profiles import apply_workspace_profile, workspace_profile
from nuclear_segmentation.syglass_files import EXCHANGE_FILES, EXCHANGE_KEY, MANIFEST, MASK, compare
from test_cellpose_execution import _fake_result
from test_integrated_matching import run_job
from test_matching_pair import qapp, select_pair, window_pair
from test_native_project import _wait
from test_nuclear_pairs import calculate
from test_session_validity import run_and_measure

BIG = 2**54 + 5


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


class IndexLinks(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.links = []
        self.feed(document)

    def handle_starttag(self, tag, attributes):
        if tag == "a":
            self.links.append(dict(attributes)["href"])


def package_paths(folder):
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


def test_compact_export_matches_complete_sources(window_pair, qapp, tmp_path, monkeypatch):
    window, _ = window_pair
    state = window.project_state
    working = state.apply_crop((1, 8, 1, 9), [(1, 1), (8, 9)])
    window._display_working_dataset(working)
    ref = state.active_session
    marker = state.create_session("Marker", channel_index=1)
    cyto = state.create_session("Cytoplasm", scientific_role="cytoplasmic", channel_index=1)
    def segment(scientific, progress):
        record = _fake_result(scientific)
        labels = np.zeros(record["mask_shape"], np.uint64)
        if state.active_session is ref:
            labels[1:, 1:3, 1:3] = 7
            labels[1:, 4:6, 1:3] = 9
            labels[1:, 1:3, 5:7] = 17
            labels[:1, 4:6, 5:7] = 49
        elif state.active_session is marker:
            labels[1:, 1:3, 1:3] = 101
            labels[1:, 4:6, 1:3] = 102
            labels[1:, 1:3, 5:7] = 103
        else:
            labels[:, 1:6, 1:3] = 1000
        return dict(record, masks=labels, object_count=len(np.unique(labels)) - 1,
                    maximum_label_id=int(labels.max()))

    window.segmentation.runner = segment
    for owner in (ref, marker, cyto):
        state.select_session(owner.session_id)
        run_and_measure(window, qapp)
        if owner is ref:
            # Scientific export accepts sparse IDs from an already measured session.
            # Remap a published ID after measurement to avoid dense label allocation in skimage.
            seg, measured = owner.segmentation_result, owner.filtering_result
            labels = np.where(seg["masks"] == 7, np.uint64(BIG), seg["masks"])
            retained = tuple(BIG if label == 7 else label for label in measured["retained_ids"])
            state.set_segmentation_result(dict(seg, masks=labels, maximum_label_id=BIG,
                                               geometry_revision=owner.geometry_revision + 1))
            window.filtering._calculated(dict(
                measured, geometry_revision=state.active_session.geometry_revision,
                properties=measured["properties"].rename(index={7: BIG}).sort_index(),
                retained_ids=retained, filtered_masks=np.where(np.isin(labels, retained), labels, 0)))
        controls = window.context_panel.mask_review_page
        controls.minimum_volume.setValue(0)
        controls.minimum_sphericity.setValue(0)
        if owner.scientific_role == "nuclear":
            controls.z_guard_mode.setCurrentText("first")
            controls.z_guard_um.setValue(1.25)
        _wait(qapp, lambda: not controls._filter_timer.isActive())
        window.filtering.apply_filters()
        if owner.scientific_role == "nuclear":
            window.filtering.accept_roi()
    assert ref.filtering_result["retained_ids"] == (9, 17, BIG)
    assert not all(ref.quantification_result["effective_sampling_planes"])
    reg = state.nuclear_pairs
    reg.select(ref.session_id, marker.session_id)
    nuclear_pair = calculate(reg)
    reg.decide(BIG, "Confirm", comment="Reference checked")
    context = select_pair(state, ref, cyto)
    result = run_job(context)
    context.review.decide(result, BIG, "Matched", 1000, comment="Shared target <checked>")
    context.review.decide(result, 17, "Uncertain")
    context.review.undo()
    cyt_pair = state.multi.cytoplasmic[context.selected_pair_ids]
    integrated = state.multi.select(ref.session_id, [marker.session_id, cyto.session_id])
    state.rename_session(marker.session_id, "Nuclear marker renamed")
    assert state.active_session is cyto
    window.open_project_export()
    panel = window.context_panel.export_page.workspace
    panel.parent_path.setText(str(tmp_path))
    panel.preset.setCurrentText("Complete Scientific Archive")
    panel.use_preset()
    broad = capture(panel.preview, tmp_path / "Broad", ready_only=True).write()
    panel.preset.setCurrentText(COMPACT_PRESET)
    panel.use_preset()
    profile = workspace_profile(panel)
    assert profile["preset"] == COMPACT_PRESET and not profile["simple"]
    assert all(key[2] not in {"raw", "png", "figures", "tiff", EXCHANGE_KEY, "image", "ngff"} for key in panel.selected)

    # New and historical keys resolve to the same source-bound exchange selection.
    key = ("session", cyto.session_id, EXCHANGE_KEY)
    panel.toggle(key, True)
    with_exchange = workspace_profile(panel)
    old_profile = dict(with_exchange, selections=[
        [*row[:2], "syglass"] if row[2] == EXCHANGE_KEY else row for row in with_exchange["selections"]
    ])
    apply_workspace_profile(window, old_profile)
    assert workspace_profile(panel) == with_exchange
    panel.toggle(key, False)
    assert workspace_profile(panel) == profile
    preview = panel.preview
    expected = {"export_manifest.json"}
    for item in preview.items:
        if item.option.bundle:
            expected.update((item.path / name).as_posix() for name in item.option.files)
        else:
            expected.add(item.path.as_posix())
    panel.package.setText("Compact")
    assert panel.execute(False), panel.message.text()
    _wait(qapp, lambda: not window.image_export.busy, timeout=45)
    folder = tmp_path / "Compact"
    manifest = json.loads((folder / "export_manifest.json").read_text())
    assert manifest["status"] == "completed", panel.message.text()
    assert package_paths(folder) == expected
    assert manifest["preset"] == COMPACT_PRESET
    checksums = [row for output in manifest["completed"] for row in output["files"]]
    assert {row["path"] for row in checksums} == expected - {"export_manifest.json"}
    for row in checksums:
        content = (folder / row["path"]).read_bytes()
        assert (row["bytes"], row["sha256"]) == (len(content), sha256(content).hexdigest())

    entries = {(i.option.key): i.path for i in preview.items}
    for owner in (ref, marker, cyto):
        sid = owner.session_id
        masks = folder / entries["session", sid, "retained"]
        np.testing.assert_array_equal(tifffile.imread(masks), owner.filtering_result["filtered_masks"])
        with tifffile.TiffFile(masks) as tiff:
            assert tiff.series[0].axes == "ZYX" and tiff.series[0].dtype == owner.filtering_result["filtered_masks"].dtype
            grid = json.loads(tiff.pages[0].description)["nucytoseg"]
            assert grid["spacing_zyx_um"] == list(state.voxel_spacing_zyx_um)
            assert grid["translation_zyx_um"] == list(preview.grid["translation_zyx_um"])
        measurements = read_csv(folder / entries["session", sid, "measurements"])
        assert [int(row["object_id"]) for row in measurements] == list(owner.filtering_result["properties"].index)
        assert [int(row["object_id"]) for row in measurements if row["retained"] == "True"] == list(
            owner.filtering_result["retained_ids"])
    table = entries["session", ref.session_id, "measurements"]
    legacy = next(broad.glob(f"01_Scientific_Results/{table.parent.name}/*/all_mask_properties.csv"))
    for new, old in zip(read_csv(folder / table), read_csv(legacy), strict=True):
        assert old.pop("label") == new["object_id"]
        assert old == {key: new[key] for key in old}
    legacy_planes = next(broad.glob(f"01_Scientific_Results/{table.parent.name}/*/mntb_roi_by_z.csv"))
    assert legacy_planes.read_bytes() == (folder / entries["session", ref.session_id, "csv"]).read_bytes()
    roi = folder / entries["session", ref.session_id, "counting_roi"]
    q = ref.quantification_result
    np.testing.assert_array_equal(tifffile.imread(roi), ref.scientific_roi & np.asarray(q["effective_sampling_planes"])[:, None, None])
    associations = manifest["scientific_associations"]
    assert set(associations) == {cyt_pair.association_id, nuclear_pair.association_id, integrated.association_id}
    path = entries["association", cyt_pair.association_id, "results"]
    assignments = {int(row["nuclear_id"]): row for row in read_csv(folder / path / "assignments.csv")}
    assert assignments[BIG]["final_target"] == assignments[BIG]["automatic_target"] == "1000"
    assert assignments[9]["automatic_target"] == "1000" and assignments[9]["final_target"] == ""
    assert assignments[17]["best_cytoplasmic_id"] == ""
    assert assignments[9]["automatic_multiple"] == "True" and assignments[BIG]["reviewed_multiple"] == "False"
    old_auto = next(broad.rglob("automatic_associations.csv"))
    for old in read_csv(old_auto):
        assert old == {col: assignments[int(old["nuclear_id"])][col] for col in old}
    old_final = next(broad.rglob("final_associations.csv"))
    for old in read_csv(old_final):
        assert old == {col: assignments[int(old["nuclear_id"])][col] for col in old}
    assert associations[cyt_pair.association_id]["provenance"]["review_history"][-1]["action"] == "undo"
    assert assignments[BIG]["review_decision"] == "Matched"
    integrated_record = associations[integrated.association_id]
    for pair in (cyt_pair, nuclear_pair):
        component = integrated_record["pair_" + pair.association_id]
        assert component["canonical_association"] == pair.association_id
        assert "tables" in component
        assert all((folder / component["canonical_directory"] / fields[0]).is_file()
                   for fields in component["tables"].values())

    rows = read_csv(folder / "01_Scientific_Results/density_summary.csv")
    volume = q["roi_effective_volume_mm3"]
    cyto_rows = [row for row in rows if row["association_id"] == cyt_pair.association_id]
    assert [int(row["count"]) for row in cyto_rows] == [2, 1, 1, 1]
    assert [float(row["density"]) for row in cyto_rows] == [2/volume, 1/volume, 1/volume, 1/volume]
    assert {row["review_coverage"] for row in cyto_rows} == {"1/3"}
    assert all(float(row["effective_volume_mm3"]) == volume for row in cyto_rows)
    assert len([row for row in rows if row["population"] == "Total eligible nuclei"]) == 2
    assert associations[cyt_pair.association_id]["cytoplasmic_volume_fraction"]["volume_fraction"] > 0
    index = (folder / "START_HERE.html").read_text()
    assert index.index("Density overview") < index.index("Sessions")
    assert "data:image/png;base64," in index and "1/3 Partial" in index
    assert "Nuclear marker renamed" in index
    for link in IndexLinks(index).links:
        reference = urlsplit(link)
        if reference.path:
            assert not reference.scheme and (folder / unquote(reference.path)).exists(), link
        elif reference.fragment:
            assert f'id="{reference.fragment}"' in index
    assert all(index.count(f"{float(row['density']):,.8g}") for row in cyto_rows)
    assert index.count('href="#association-') >= 7
    assert len(list(folder.rglob("*.pdf"))) == 1
    assert not list(folder.rglob("*.png"))
    assert not any("syglass" in path.casefold() for path in package_paths(folder))
    assert "syglass" not in (folder / "export_manifest.json").read_text().casefold()

    # Extra figure files and the four-file exchange are opt-in.
    panel.toggle(key, True)
    figure_key = ("association", nuclear_pair.association_id, "figures")
    panel.toggle(figure_key, True)
    extra = capture(panel.preview, tmp_path / "Extras").write()
    bundle = next(i.path for i in panel.preview.items if i.option.key == key)
    assert bundle.parts[:2] == ("08_External_Exchange", "TIFF_Exchange")
    assert {p.name for p in (extra / bundle).iterdir()} == set(EXCHANGE_FILES)
    assert compare(extra / bundle / MANIFEST, extra / bundle / MASK)["changed_voxels"] == 0
    assert list((extra / "06_Quality_Control").rglob("*.png"))
    panel.toggle(figure_key, False)
    panel.toggle(key, False)

    # A current pair can preserve evidence after editing the reference counting controls.
    state.select_session(ref.session_id)
    controls.minimum_volume.setValue(.1)
    assert ref.quantification_is_current  # The published result still exists.
    panel.refresh()
    assert any(i.option.reason for i in panel.preview.items)
    partial = capture(panel.preview, tmp_path / "Partial", ready_only=True).write()
    skipped = json.loads((partial / "export_manifest.json").read_text())
    assert skipped["status"] == "completed_with_skips"
    rows = read_csv(partial / "01_Scientific_Results/density_summary.csv")
    assert all(row["density"] == "" for row in rows if row["reference_session_id"] == ref.session_id)

    def fail_index(*args):
        raise OSError("Simulated index write failure")

    with monkeypatch.context() as patch:
        patch.setattr("nuclear_segmentation.compact_export.index_writer", fail_index)
        failed = capture(panel.preview, tmp_path / "Failed", ready_only=True)
        with pytest.raises(RuntimeError, match="Simulated index write failure"):
            failed.write()
    failed_record = json.loads((failed.destination / "export_manifest.json").read_text())
    assert failed_record["status"] == "failed"
    assert failed_record["failed"][0]["outputs"][0]["output"] == "index"
    assert failed_record["completed"] and failed_record["skipped"]
    assert not (failed.destination / "START_HERE.html").exists()

    deliver = os.environ.get("NUCYTOSEG_COMPACT_FIXTURE")
    if deliver:
        target = Path(deliver)
        copytree(folder, target)
        broad_manifest = json.loads((broad / "export_manifest.json").read_text())
        compact_keys = {tuple(row) for row in profile["selections"]}
        count = len(package_paths(broad))
        scope = 1  # Root manifest
        for output in broad_manifest["completed"]:
            if any((*row["source"], row["output"]) in compact_keys or row["output"] in {"counted", "occupancy"}
                   for row in output["outputs"]):
                # Raster figures contribute to the embedded index. Standalone SVGs are optional.
                scope += sum(f["file_type"] != "svg" for f in output["files"])
        print(f"Physical files: Complete Scientific Archive {count}, optional {count - scope}, "
              f"contributed to compact scope {scope}; compact {len(expected)}.")
        print("Broad skipped:", [(row["output"], row["reason"]) for row in broad_manifest["skipped"]])
