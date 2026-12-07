"""Compare the compact package with the broad writers on one captured project."""

import csv
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np
import pytest
from qtpy.QtCore import QSettings
import tifffile

from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.export_plan import COMPACT, PRESETS, capture, plan
from nuclear_segmentation.export_profiles import apply_workspace_profile, workspace_profile
from nuclear_segmentation.export_sources import ImageSettings, Inventory
from test_cellpose_execution import _fake_result
from test_desktop_normalization import FakeQtViewer
from test_integrated_matching import run_job
from test_matching_pair import qapp, select_pair
from test_native_project import _wait
from test_nuclear_pairs import calculate
from test_session_validity import run_and_measure

THIRD_NUCLEUS = 17
TARGET = 31


@pytest.fixture
def compact_project(qapp, tmp_path):
    acquisition = tmp_path / "Sample.ome.tif"
    image = np.arange(2 * 3 * 5 * 6, dtype=np.uint16).reshape(2, 3, 5, 6)
    tifffile.imwrite(acquisition, image, ome=True, metadata={
        "axes": "CZYX", "Channel": {"Name": ["DNA", "Marker"]},
        "PhysicalSizeZ": 10., "PhysicalSizeY": 100., "PhysicalSizeX": 100.,
    })
    native = qapp.platformName() not in {"minimal", "offscreen"}
    window = DesktopWindow(settings=QSettings(str(tmp_path / "shell.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False, **({} if native else {"qt_viewer_factory": FakeQtViewer}))
    try:
        window.show()
        assert window.prepare_image_import(acquisition, confirm_replacement=False)
        _wait(qapp, lambda: window._import_thread is None)
        state = window.project_state
        window._display_working_dataset(state.apply_crop((1, 5, 1, 6), [(1, 1), (5, 6)]))
        reference = state.active_session
        marker = state.create_session("Marker nuclei", channel_index=1)
        cyto = state.create_session("Cytoplasm", scientific_role="cytoplasmic", channel_index=1)

        def segment(scientific, progress):
            result = _fake_result(scientific)
            owner = state.active_session
            labels = np.zeros((3, 4, 5), dtype=np.uint32 if owner is cyto else np.uint16)
            if owner is cyto:
                labels[1, 0, :4] = TARGET
            else:
                labels[1, 0, :2] = 7
                labels[1, 0, 2:4] = 9 if owner is marker else THIRD_NUCLEUS
                labels[1, 2, :2] = 11
                labels[0, 2, :2] = 13
            return dict(result, masks=labels, object_count=len(np.unique(labels)) - 1,
                        maximum_label_id=int(labels.max()))

        window.segmentation.runner = segment
        for owner in (reference, marker, cyto):
            state.select_session(owner.session_id)
            run_and_measure(window, qapp)
            controls = window.context_panel.mask_review_page
            controls.minimum_volume.setValue(0)
            controls.minimum_sphericity.setValue(0)
            controls.z_guard_um.setValue(0)
            controls.z_guard_mode.setCurrentText("both")
            _wait(qapp, lambda: not controls._filter_timer.isActive())
            window.filtering.apply_filters()
            if owner is not cyto:
                window.filtering.accept_roi()
                assert owner.quantification_result["effective_sampling_planes"] == (False, True, False)
                assert owner.quantification_result["roi_effective_volume_mm3"] == .002
                assert owner.filtering_result["retained_ids"] == ((7, 9, 11) if owner is marker else (7, 11, THIRD_NUCLEUS))
        state.rename_session(marker.session_id, "Marker & nuclei")
        state.nuclear_pairs.select(reference.session_id, marker.session_id)
        nn = calculate(state.nuclear_pairs)
        state.nuclear_pairs.decide(7, "Confirm", comment="Reference marker")
        pair = select_pair(state, reference, cyto)
        result = run_job(pair)
        pair.review.decide(result, THIRD_NUCLEUS, "Matched", TARGET, comment="Confirmed on slice")
        pair.review.decide(result, 11, "Uncertain")
        pair.review.undo()
        nc = state.multi.cytoplasmic[pair.selected_pair_ids]
        integrated = state.multi.select(reference.session_id, [marker.session_id, cyto.session_id])
        state.select_session(cyto.session_id)
        yield window, reference, marker, cyto, nn, nc, integrated
    finally:
        window.close()


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader)


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links, self.ids = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.links.append(attrs["href"])
        if "id" in attrs:
            self.ids.append(attrs["id"])


def check_package(folder):
    manifest = json.loads((folder / "export_manifest.json").read_text())
    seen = set()
    for job in manifest["completed"]:
        for f in job["files"]:
            path = folder / f["path"]
            assert path.stat().st_size == f["bytes"]
            assert sha256(path.read_bytes()).hexdigest() == f["sha256"]
            seen.add(f["path"])
    assert seen | {"export_manifest.json"} == {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()}
    return manifest


def test_compact_desktop_matches_broad_outputs(compact_project, qapp, tmp_path):
    window, ref, marker, cyto, nn, nc, integrated = compact_project
    state = window.project_state
    window.open_project_export()
    panel = window.context_panel.export_page.workspace
    panel.preset.setCurrentText(COMPACT)
    panel.use_preset()
    assert not panel.simple.isEnabled()
    assert all(("session", item.session_id, "measurements") in panel.selected for item in (ref, marker, cyto))
    assert ("session", marker.session_id, "tiff_exchange") not in panel.selected
    profile = workspace_profile(panel)
    apply_workspace_profile(window, profile)
    assert workspace_profile(panel) == profile
    panel.parent_path.setText(str(tmp_path))
    panel.package.setText("Compact")
    assert panel.export.isEnabled(), panel.summary.text()
    assert panel.execute(False), panel.message.text()
    _wait(qapp, lambda: not window.image_export.busy, timeout=30)
    folder = tmp_path / "Compact"
    manifest = check_package(folder)
    assert manifest["status"] == "completed", manifest["failed"]
    assert "syglass" not in (folder / "export_manifest.json").read_text().lower()
    assert state.active_session_id == cyto.session_id
    science = manifest["compact_science"]

    # Compare the same capture's outputs from the existing writers, including optional outputs.
    inv = Inventory(state, window.image_preparation, ImageSettings(), selected=panel.inventory.options)
    broad_keys = {k for k, o in inv.options.items() if not o.reason and k[2] != "partial_results"}
    broad_folder = capture(plan(inv.options, broad_keys, inv.project, inv.record, preset=PRESETS[5]),
                           tmp_path / "Broad").write()
    broad = check_package(broad_folder)
    broad_outputs = {(*o["source"], o["output"]): broad_folder / o["path"]
                     for job in broad["completed"] for o in job["outputs"]}
    for owner in (ref, marker, cyto):
        session = science["sessions"][owner.session_id]
        files = session["files"]
        wide = read_csv(broad_outputs["session", owner.session_id, "measurements"] /
                        f"{owner.scientific_role}_measurements.csv")
        compact = read_csv(folder / files["measurements"])
        assert [{k: row[k] for k in wide[0]} for row in compact] == wide
        expected = owner.filtering_result["filtered_masks"]
        with tifffile.TiffFile(folder / files["retained"]) as tif:
            np.testing.assert_array_equal(tif.asarray(), expected)
            assert tif.series[0].axes == "ZYX" and tif.series[0].dtype == expected.dtype
            if tif.ome_metadata is None:
                meta = json.loads(tif.pages[0].description)["nucytoseg"]
                assert meta["spacing_zyx_um"] == [10, 100, 100]
                assert meta["translation_zyx_um"] == [0, 100, 100]
        np.testing.assert_array_equal(tifffile.imread(broad_outputs["session", owner.session_id, "retained"]), expected)
        if owner is not cyto:
            broad_csvs = broad_outputs["session", owner.session_id, "csv"]
            baseline = read_csv(broad_csvs / "all_mask_properties.csv")
            assert [{k: row["object_id" if k == session["published_id_column"] else k] for k in baseline[0]}
                    for row in compact] == baseline
            assert read_csv(folder / files["sampling_by_z.csv"]) == read_csv(broad_csvs / "mntb_roi_by_z.csv")
            np.testing.assert_array_equal(tifffile.imread(folder / files["counting_roi"]),
                                          tifffile.imread(broad_outputs["session", owner.session_id, "counting_roi"]))
    nc_folder = folder / science["associations"][nc.association_id]["folder"]
    baseline = broad_outputs["association", nc.association_id, "results"]
    assignments = read_csv(nc_folder / "assignments.csv")
    for name in ("automatic_associations.csv", "final_associations.csv"):
        evidence = read_csv(baseline / name)
        by_id = {r["nuclear_id"]: r for r in evidence}
        assert all({k: row[k] for k in by_id[row["nuclear_id"]]} == by_id[row["nuclear_id"]] for row in assignments)
    large = next(row for row in assignments if row["nuclear_id"] == str(THIRD_NUCLEUS))
    assert large["automatic_target"] == large["final_target"] == str(TARGET)
    assert large["automatic_multiple"] == "True" and large["reviewed_multiple"] == "False"
    assert large["comment"] == "Confirmed on slice" and large["decision_timestamp"]
    assert next(row for row in assignments if row["nuclear_id"] == "7")["final_target"] == ""
    assert (nc_folder / "association_intersections.csv").read_bytes() == (baseline / "association_intersections.csv").read_bytes()
    old = json.loads((baseline / "matched_quantification.json").read_text())
    assert science["associations"][nc.association_id]["evidence"]["provenance"]["review_history"] == old["provenance"]["review_history"]
    for kind, record in (("association", nn), ("integrated", integrated)):
        entry = science["associations"][record.association_id]
        baseline = broad_outputs[kind, record.association_id, "results"]
        for name in entry["files"]:
            file = folder / name
            assert file.read_bytes() == (baseline / file.name).read_bytes()
    totals = read_csv(folder / "01_Scientific_Results/density_summary.csv")
    total = next(r for r in totals if r["reference_session_id"] == ref.session_id and not r["association_id"])
    assert (int(total["count"]), float(total["effective_sampling_mm3"]), float(total["density"])) == (3, .002, 1500)
    matched = [r for r in totals if r["association_id"] == nc.association_id]
    assert [(int(r["count"]), float(r["density"]), r["units"], r["review_coverage"], r["review_status"])
            for r in matched] == [(2, 1000, "nuclei/mm³", "1/3", "Partial"), (1, 500, "masks/mm³", "1/3", "Partial"),
                                  (1, 500, "nuclei/mm³", "1/3", "Partial"), (1, 500, "masks/mm³", "1/3", "Partial")]
    html = (folder / "START_HERE.html").read_text()
    links = Links(html)
    for href in links.links:
        link = urlsplit(href)
        assert not link.scheme and not link.netloc
        if link.path:
            assert (folder / unquote(link.path)).is_file(), href
        else:
            assert link.fragment in links.ids
    assert "1000 nuclei/mm³" in html and "500 masks/mm³" in html and "review 1/3 (Partial)" in html
    assert html.count("data:image/png;base64,") >= 4
    assert html.count(">Marker &amp; nuclei</h3>") == 1
    assert (folder / "07_Reports/scientific_report.pdf").read_bytes().startswith(b"%PDF")
    (tmp_path / "physical-file-counts.json").write_text(json.dumps({
        "compact": sum(1 for f in folder.rglob("*") if f.is_file()),
        "broad": sum(1 for f in broad_folder.rglob("*") if f.is_file()),
    }))


def test_selected_pairs_invalid_counting_and_ready_only(compact_project, tmp_path, monkeypatch):
    from nuclear_segmentation import compact_export

    window, ref, marker, cyto, nn, nc, _ = compact_project
    state = window.project_state
    other = select_pair(state, marker, cyto)
    run_job(other)
    second = state.multi.cytoplasmic[other.selected_pair_ids]
    state.nuclear_pairs.select(marker.session_id, ref.session_id)
    reversed_pair = calculate(state.nuclear_pairs)
    stale = Inventory(state)
    first = ("association", nc.association_id, "results")
    second_key = ("association", second.association_id, "results")
    preview = plan(stale.options, (first, second_key), stale.project, stale.record, preset=COMPACT)
    ref.quantification_is_current = False
    with pytest.raises(ValueError, match="fresh preview"):
        capture(preview, tmp_path / "stale")

    ref.quantification_is_current = True
    ref.quantification_result = dict(ref.quantification_result, roi_effective_volume_mm3=0)
    inv = Inventory(state)
    pending = ("session", ref.session_id, "counting_roi")
    optional_figure = ("association", nn.association_id, "figures")
    preview = plan(inv.options, (first, second_key, pending, optional_figure, ("session", ref.session_id, "measurements")),
                   inv.project, inv.record, preset=COMPACT)
    with pytest.raises(ValueError, match="positive effective"):
        capture(preview, tmp_path / "blocked")
    export = capture(preview, tmp_path / "Selected", ready_only=True).write()
    manifest = check_package(export)
    assert manifest["status"] == "completed_with_skips" and manifest["skipped"][0]["output"] == "counting_roi"
    science = manifest["compact_science"]
    assert set(science["associations"]) == {nc.association_id, second.association_id}
    assert reversed_pair.association_id not in science["associations"]
    assert list((export / "06_Quality_Control").rglob("*.png"))
    density = read_csv(export / compact_export.DENSITY_PATH)
    assert all(r["density"] == r["effective_sampling_mm3"] == "" for r in density
               if r["association_id"] == nc.association_id)
    assert any(r["review_status"] == "Absent" and r["review_coverage"] == "0/3" for r in density
               if r["association_id"] == second.association_id)
    for identity in (nc.association_id, second.association_id):
        result = science["associations"][identity]
        assert "assignments.csv" in result["canonical_evidence"]
        assert (export / result["folder"] / "cytoplasmic_association_measurements.csv").is_file()

    def fail(*_):
        raise OSError("Simulated index write error")

    monkeypatch.setattr(compact_export, "render_index", fail)
    job = capture(preview, tmp_path / "Failed", ready_only=True)
    with pytest.raises(RuntimeError, match="Simulated index write error"):
        job.write()
    manifest = check_package(job.destination)
    assert manifest["status"] == "failed" and manifest["failed"][0]["outputs"][0]["path"] == "START_HERE.html"
    assert (job.destination / compact_export.DENSITY_PATH).is_file()


def test_compact_members_keep_exact_sparse_ids(tmp_path):
    import pandas as pd

    from nuclear_segmentation import matched_quantification
    from nuclear_segmentation.association_review import AssociationReview, reviewed_outcomes
    from test_matching_explorer import BIG, CYTO, population

    result = population()
    outcomes = list(reviewed_outcomes(result, AssociationReview(None), ("ref", "target")))
    records = [dict(nuclear_id=r.nuclear_id, automatic_target=r.accepted_cytoplasmic_id,
                    final_target=None, review_status=status) for r, status, _ in outcomes]
    tables = {"nuclear": pd.DataFrame({"volume_um3": [15.]}, index=pd.Index([BIG], dtype="uint64"))}
    matched_quantification.write_package(tmp_path, (result, records, tables, {}, {}), compact=True)
    rows = {r["nuclear_id"]: r for r in read_csv(tmp_path / "assignments.csv")}
    assert rows[str(BIG)]["automatic_target"] == str(CYTO) and rows[str(BIG)]["final_target"] == ""
    assert rows["15"]["automatic_target"] == ""
    assert read_csv(tmp_path / "nuclear_association_measurements.csv")[0]["nuclear_id"] == str(BIG)
    assert any(r["nuclear_id"] == str(BIG) and r["cytoplasmic_id"] == str(CYTO)
               for r in read_csv(tmp_path / "association_intersections.csv"))


def test_empty_current_population_exports_zero(compact_project, qapp, tmp_path):
    window, ref, *_ = compact_project
    state = window.project_state
    state.select_session(ref.session_id)
    controls = window.context_panel.mask_review_page
    controls.minimum_volume.setRange(0, 1_000_000)
    controls.minimum_volume.setValue(1_000_000)
    _wait(qapp, lambda: not controls._filter_timer.isActive())
    window.filtering.apply_filters()
    window.filtering.accept_roi()
    assert ref.filtering_result["retained_ids"] == ()
    inv = Inventory(state, filtering=window.filtering)
    preview = plan(inv.options, [("session", ref.session_id, "measurements")],
                   inv.project, inv.record, preset=COMPACT)
    folder = capture(preview, tmp_path / "Empty").write()
    totals = read_csv(folder / "01_Scientific_Results" / "density_summary.csv")
    assert len(totals) == 1
    assert (int(totals[0]["count"]), float(totals[0]["effective_sampling_mm3"]),
            float(totals[0]["density"])) == (0, .002, 0.)
