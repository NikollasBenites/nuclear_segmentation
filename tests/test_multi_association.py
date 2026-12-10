import csv
import json
from dataclasses import replace

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLabel

from nuclear_segmentation import multi_plots
from nuclear_segmentation.automatic_matching import MatchingSettings
from nuclear_segmentation.geometry_edit import GeometryEdit
from nuclear_segmentation.multi_export import write_package
from nuclear_segmentation.multi_quantification import integrate
from nuclear_segmentation.multi_setup import ITEM_ID
from test_cellpose_execution import _fake_result
from test_integrated_matching import run_job
from test_matching_explorer import inspection_pair
from test_matching_pair import publish, select_pair, qapp
from test_native_project import project, save, open_saved, _wait
from test_nuclear_pairs import populations, calculate
from test_session_validity import run_and_measure


def test_mixed_join_and_selective_invalidation(populations, tmp_path):
    state, (a, b, c) = populations
    d, e = [state.create_session(f"Cell {i}", scientific_role="cytoplasmic", channel_index=1) for i in (1, 2)]
    for owner in (d, e):
        publish(state, owner)
    registry = state.nuclear_pairs
    registry.select(a, b)
    calculate(registry)
    registry.decide(7, "Reject")
    for owner in (d, e):
        context = select_pair(state, state.sessions[a], owner)
        run_job(context)
    multi = state.multi
    selection = multi.select(a, (b, c, d.session_id, e.session_id))
    assert multi.select(a, tuple(reversed(selection.targets))) is selection
    result = integrate(state, selection)
    assert list(result.master) == [7]
    assert result.summary("automatic")["complete_evidence"] == 0
    assert result.master[7][b]["reviewed"] == "Rejected"
    assert result.master[7][c]["automatic"] == "Unavailable"
    assert result.master[7][d.session_id]["reviewed"] == "Not reviewed"
    assert len(result.relationships) == 3
    multi.open_component(a, d.session_id)
    current = context.current_result
    assert current is not None
    context.review.decide(current, 7, "Matched", 7, "Reviewed cell")
    registry.select(a, c)
    calculate(registry)
    result = integrate(state, selection)
    assert result.patterns("automatic") == {("Associated",) * 4: [7]}
    assert result.summary("reviewed")["evaluable"] == 0
    assert result.master[7][d.session_id]["reviewed_target"] == 7
    assert result.master[7][e.session_id]["reviewed_target"] is None
    folder = tmp_path / "export"
    write_package(folder, result, multi_plots.COMBINATIONS, dict(view="automatic"))
    assert json.loads((folder / "provenance.json").read_text())["association_id"] == selection.association_id
    with (folder / "component_relationships.csv").open() as stream:
        assert len({r["pair_id"] for r in csv.DictReader(stream)}) == 4
    with (folder / "master_reference_objects.csv").open() as stream:
        assert len(list(csv.DictReader(stream))) == 1
    with pytest.raises(FileExistsError):
        write_package(folder, result, multi_plots.RATES, {})
    for kind in multi_plots.PLOTS:
        figure = Figure()
        multi_plots.draw(figure, result, kind)
        FigureCanvasAgg(figure).draw()
    state.select_session(d.session_id)
    edit = GeometryEdit(state, filtered=True)
    edit.preview[0, 1, 1] = 0
    edit.commit()
    later = integrate(state, selection)
    assert later.master[7][d.session_id]["automatic"] == "Outdated"
    assert later.master[7][e.session_id]["automatic"] == "Associated"
    assert later.master[7][b]["reviewed"] == "Rejected"
    for targets in ((a,), (b, b), (), ("absent",)):
        with pytest.raises(ValueError):
            multi.select(a, targets)
    with pytest.raises(ValueError):
        multi.select(d.session_id, (b,))
    state.clear_project()
    with pytest.raises(ValueError):
        integrate(state, selection)


def test_incompatible_buffers_revisions_and_empty_population(populations):
    state, (a, b, c) = populations
    cyto = state.create_session("Cell", scientific_role="cytoplasmic", channel_index=1)
    publish(state, cyto)
    run_job(select_pair(state, state.sessions[a], cyto))
    selection = state.multi.select(a, [cyto.session_id])
    state.sessions[cyto.session_id].measurement_revision += 1
    assert integrate(state, selection).master[7][cyto.session_id]["automatic"] == "Outdated"
    state.sessions[cyto.session_id].measurement_revision -= 1
    f = state.sessions[a].filtering_result
    replacement = f["filtered_masks"].copy()
    replacement.setflags(write=False)
    f["filtered_masks"] = replacement
    assert state.multi.component(a, cyto.session_id)[1] == "Outdated"
    for owner in (state.sessions[a], state.sessions[b]):
        publish(state, owner, retained=())
    state.nuclear_pairs.select(a, b)
    calculate(state.nuclear_pairs)
    result = integrate(state, state.multi.select(a, [b]))
    assert not result.master and result.summary("automatic")["retained"] == 0


def test_recover_archived_cytoplasmic_component(project, tmp_path):
    window, app, _, _, warnings = project
    state = window.project_state
    reference, target = inspection_pair(window)
    owners = reference.session_id, target.session_id
    context = select_pair(state, reference, target)
    executed = MatchingSettings(.7, .2, .1)
    configured = MatchingSettings(.8, .3, .15)
    context.set_settings(executed)
    run_job(context)
    state.multi.select(reference.session_id, [target.session_id])
    context.set_settings(configured)
    state.select_session(target.session_id)
    window.filtering.apply_filters()
    window.show_association_stage(2, "pair_selection")

    folder = tmp_path / "archived-component"
    save(window, app, folder)
    assert window.close_project(confirm=False)
    open_saved(window, app, folder)
    assert not warnings
    archived, status = state.multi.component(*owners)
    assert status == "Outdated" and archived.result is None
    assert archived.historical["settings"] == [.7, .2, .1]

    window.show_association_stage(2, "pair_selection")
    notice = window.recovery_notice
    assert notice.current().action == "components"
    notice.go.click()
    panel = window.multi_panel
    assert panel.stage == "matching"
    assert any("Executed thresholds · match min 0.7, second max 0.2, minimum total overlap fraction 0.1\n"
               "Configured thresholds · match min 0.8, second max 0.3, minimum total overlap fraction 0.15"
               in label.text() for label in panel.components.findChildren(QLabel))
    _wait(app, lambda: panel.queue is None)
    recovered, status = state.multi.component(*owners)
    assert status == "Current" and recovered.result.settings == configured
    assert "Configured thresholds" not in panel.component_message(*owners)


def test_integrated_desktop_queue_review_dashboard_and_restore(project, tmp_path, monkeypatch):
    window, app, source, _, warnings = project
    state = window.project_state
    reference = state.active_session
    targets = [
        state.create_session(name, scientific_role=role, channel_index=1)
        for name, role in (("Marker", "nuclear"), ("Cell A", "cytoplasmic"), ("Cell B", "cytoplasmic"))
    ]
    window.segmentation.runner = lambda scientific, progress: _fake_result(scientific)
    for owner in [reference, *targets]:
        state.select_session(owner.session_id)
        run_and_measure(window, app)
        controls = window.context_panel.mask_review_page
        controls.minimum_volume.setValue(0)
        controls.minimum_sphericity.setValue(0)
        controls.z_guard_mode.setCurrentText("none")
        _wait(app, lambda: not controls._filter_timer.isActive())
        window.filtering.apply_filters()
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    panel = window.multi_panel
    setup = panel.setup
    setup.ref.setCurrentIndex(setup.ref.findData(reference.session_id))
    for item in setup.items(setup.targets):
        if item.data(ITEM_ID) in {t.session_id for t in targets}:
            item.setCheckState(Qt.CheckState.Checked)
    assert not state.multi.records and not state.multi.cytoplasmic and not state.nuclear_pairs.records
    setup.create.click()
    selection = state.multi.active
    assert selection.targets == tuple(t.session_id for t in targets)
    assert len(state.multi.records) == 1
    assert all(state.multi.component(reference.session_id, t.session_id)[0].result is None for t in targets)
    assert setup.next.text() == "Go to Automatic Matching"
    setup.next.click()
    assert not panel.run.isHidden() and panel.setup.isHidden()
    panel.open_pair("matching", target=targets[0].session_id)
    assert state.nuclear_pairs.active.sessions == (reference.session_id, targets[0].session_id)
    window.return_to_multi.click()
    assert state.multi.active is selection and panel.stage == "matching"
    panel.run.click()
    _wait(app, lambda: panel.queue is None, timeout=15)
    assert all(state.multi.component(reference.session_id, t.session_id)[1] == "Current" for t in targets), (
        panel.progress.text()
    )
    window.set_workflow("quantification")
    assert window.results.currentWidget() is panel.dashboard
    assert panel.result.patterns("automatic") == {("Associated",) * 3: [1]}
    assert panel.tables.patterns.topLevelItemCount() == 1
    panel.tables.inspect_row(panel.tables.patterns.topLevelItem(0))
    assert panel.scope == {1}
    window.set_workflow("association_review")
    evidence = panel.result
    for target in targets[:2]:
        panel.components.conditions[target.session_id].setCurrentText("Associated")
    assert len(panel.criteria) == 2 and panel.scope == {1}
    assert panel.result is evidence and not panel.advanced.expanded
    panel.advanced.set_expanded(True)
    panel.check.click()
    assert panel.check_note.text()
    panel.open_pair("association_review", target=targets[0].session_id)
    assert state.nuclear_pairs.selected == (reference.session_id, targets[0].session_id)
    window.return_to_multi.click()
    assert panel.stage == "association_review" and len(panel.criteria) == 2
    assert panel.explorer.reference.currentData() == 1
    panel.view.setCurrentText("Reviewed")
    assert not panel.criteria and panel.result.master[1][targets[0].session_id]["reviewed"] == "Not reviewed"
    panel.view.setCurrentText("Automatic")
    from qtpy.QtWidgets import QInputDialog
    from nuclear_segmentation import association_management as management
    state.select_session(reference.session_id)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Nuclear reference", True))
    before = panel.result
    window.rename_session_button.click()
    panel.refresh()
    assert state.sessions[reference.session_id].display_name == "Nuclear reference"
    assert panel.result is before and panel.result.provenance["reference_name"].startswith("Nuclear reference")
    management.rename(state, selection.association_id, "Marker survey")
    window.set_workflow("quantification")
    panel.cards.cards[0].click()
    assert len(panel.explorer.layers) == 4 and panel.explorer.shown[reference.session_id] == {1}
    assert all(
        np.shares_memory(layer.data, state.sessions[k].filtering_result["filtered_masks"])
        and not layer.editable
        for k, layer in panel.explorer.layers.items()
    )
    component = state.matching_pair
    assert component.selected_pair_ids == (reference.session_id, targets[-1].session_id)
    component.review.decide(component.current_result, 1, "Matched", 1, "Confirmed in component review")
    state.association_review_changed.emit()
    window.set_workflow("quality_control")
    assert not panel.explorer.layers
    panel.graph.setCurrentText(multi_plots.COMBINATIONS)
    assert panel.canvas.figure.axes
    panel.graph_widget.setCurrentIndex(1)
    second = panel.graphs[1]
    second.graph.setCurrentText(multi_plots.VOLUME)
    second.bins.setValue(13)
    second.file_format.setCurrentText("SVG")
    second.dpi.setValue(180)
    assert panel.graphs[0].file_format.currentText() == "PNG" and panel.graphs[0].dpi.value() == 300
    from qtpy.QtWidgets import QFileDialog
    with monkeypatch.context() as patch:
        figure_path = tmp_path / "comparison.svg"
        patch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(figure_path), "SVG"))
        second.save.click()
        assert "<svg" in figure_path.read_text()
    assert second.canvas.figure.axes and panel.graph.currentText() == multi_plots.COMBINATIONS
    window.set_workflow("export")
    out = tmp_path / "integrated export"
    panel.export.click()
    workspace = window.context_panel.export_page.workspace
    workspace.parent_path.setText(str(tmp_path))
    workspace.package.setText(out.name)
    assert workspace.execute(False)
    _wait(app, lambda: not window.image_export.busy)
    out = next(out.rglob("master_reference_objects.csv")).parent
    assert len(list(out.glob("pair_*.json"))) == 3
    assert (out / "observed_combinations.csv").exists()
    assert "completed" in workspace.message.text().lower()
    folder = tmp_path / "mixed"
    save(window, app, folder)
    assert json.loads((folder / "project.json").read_text())["version"] == 4
    assert window.close_project(confirm=False)
    relocated = source.with_name("renamed multi-marker source.tif")
    source.rename(relocated)
    open_saved(window, app, folder, replacement=relocated)
    assert not warnings
    reopened = state.multi.active
    assert reopened.custom_name == "Marker survey"
    assert reopened.display["comparison_graph"]["bins"] == 13
    assert reopened.display["comparison_graph"]["figure_export"] == {"format": "SVG", "dpi": 180}
    assert reopened.association_id == selection.association_id
    window.set_workflow("pair_selection")
    assert setup.saved.count() == 1 and setup.saved_identity() == selection.association_id
    assert "1 recorded event" in setup.saved_details.text()
    again = integrate(state, reopened)
    assert again.patterns("automatic") == {("Associated",) * 3: [1]}
    assert again.master[1][targets[-1].session_id]["reviewed_target"] == 1
    assert reopened.display["graph"] == multi_plots.COMBINATIONS
    window.set_workflow("matching")
    window.set_workflow("association_review")
    from qtpy.QtWidgets import QPushButton
    review_button = next(b for b in panel.components.findChildren(QPushButton)
                         if b.isVisibleTo(panel.components) and b.accessibleName() == f"Review {panel.label(targets[1].session_id)} relationship")
    review_button.click()
    assert window.association_modality.currentIndex() == 0
    assert state.matching_pair.current_result is not None

    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication, QMessageBox
    from nuclear_segmentation.association_manager_dialog import AssociationManager
    manager = AssociationManager(window)
    pair = state.nuclear_pairs.records[reference.session_id, targets[0].session_id]
    manager.refresh(pair.association_id)
    def confirm(proceed):
        box = QApplication.activeModalWidget()
        button = (next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.DestructiveRole)
                  if proceed else box.button(QMessageBox.StandardButton.Cancel))
        button.click()
    QTimer.singleShot(0, lambda: confirm(False))
    manager.delete_record()
    assert state.nuclear_pairs.records[pair.sessions] is pair
    QTimer.singleShot(0, lambda: confirm(True))
    manager.delete_record()
    assert state.multi.component(*pair.sessions) == (None, "Unavailable")
    assert all(state.sessions[k].filtering_is_current for k in (reference.session_id, *reopened.targets))
    manager.close()
    save(window, app)
    assert window.close_project(confirm=False)
    open_saved(window, app, folder)
    assert state.multi.component(*pair.sessions) == (None, "Unavailable")
    surviving = state.multi.active
    assert surviving.custom_name == "Marker survey" and surviving.targets == selection.targets
    window.set_workflow("pair_selection")
    window.association_modality.setCurrentIndex(2)
    assert setup.saved.count() == 1 and setup.saved_identity() == surviving.association_id
    assert "Incomplete (2 current)" in setup.saved_details.text()
    management.delete(state, management.impact(state, surviving.association_id))
    assert state.multi.component(reference.session_id, targets[-1].session_id)[1] == "Current"
    assert not warnings


def test_four_evaluable_combinations_and_intensity_provenance(populations):
    import pandas as pd
    from test_integrated_matching import install_labels

    state, (a, b, _) = populations
    cyto = state.create_session("Cell bodies", scientific_role="cytoplasmic", channel_index=1)
    shape = state.working_dataset.standardized_shape[1:]

    def masks(values):
        image = np.zeros(shape, dtype=np.int32)
        image[0, 1, :4] = values
        return image

    for owner, values in (
        (state.sessions[a], [101, 202, 303, 404]),
        (state.sessions[b], [9, 8, 0, 0]),
        (cyto, [9, 0, 9, 0]),
    ):
        install_labels(state, owner, masks(values))
    registry = state.nuclear_pairs
    registry.select(a, b)
    calculate(registry)
    run_job(select_pair(state, state.sessions[a], cyto))
    ref = state.sessions[a]
    f = ref.filtering_result
    f["properties"] = pd.DataFrame(
        {"mean_intensity_A": [1.0, 2.0, 3.0, 4.0], "mean_intensity_B": [2.0, 4.0, 6.0, 8.0]},
        index=[101, 202, 303, 404],
    )
    f["intensity_definitions"] = [
        dict(index=i, name=x, column="mean_intensity_" + x) for i, x in enumerate("AB")
    ]
    ref.scientific_roi_reviewed = ref.quantification_is_current = True
    ref.quantification_result = dict(
        session_id=a,
        geometry_revision=ref.geometry_revision,
        density_status="valid",
        retained_mask_ids=(101, 202, 303, 404),
        retained_nuclei_in_roi=4,
        filter_settings=f["settings"],
        source_identity=f["measurement_provenance"],
        roi_effective_volume_mm3=0.002,
        counting_rule="Eligible references",
        scientific_roi_sha256="a" * 64,
        effective_sampling_planes=[True, False, False],
    )
    selection = state.multi.select(a, (b, cyto.session_id))
    result = integrate(state, selection)
    patterns = result.patterns("automatic")
    assert patterns == {
        ("Associated", "Associated"): [101],
        ("Associated", "Unmatched"): [202],
        ("Unmatched", "Associated"): [303],
        ("Unmatched", "Unmatched"): [404],
    }
    summary = result.summary("automatic")
    assert summary["evaluable"] == 4
    assert all(e["fraction"] == 0.25 and e["eligible_density_per_mm3"] == 500 for e in summary["patterns"])
    assert result.summary("reviewed")["patterns"][0]["states"] == ("Not reviewed", "Not reviewed")
    assert summary["per_target"][b]["Ambiguous"] == {"count": 0, "denominator": 4, "fraction": 0.0}
    assert result.containment_bound(101, b, cyto.session_id, "automatic") == 0
    assert result.containment_bound(202, b, cyto.session_id, "automatic") is None
    assert multi_plots.paired_values(result, "mean_intensity_A", "mean_intensity_B", {202, 303}) == [
        (2.0, 4.0),
        (3.0, 6.0),
    ]
    ref.quantification_result["retained_mask_ids"] = (101,)
    assert integrate(state, selection).counting is None


def test_conflict_ambiguity_and_reviewed_alternative(populations):
    from test_integrated_matching import install_labels

    state, (a, b, c) = populations
    shape = state.working_dataset.standardized_shape[1:]
    for k, values in ((a, [1, 1, 2, 2]), (b, [8, 8, 8, 8]), (c, [9, 10, 0, 0])):
        image = np.zeros(shape, dtype=np.uint32)
        image[1, 2, :4] = values
        install_labels(state, state.sessions[k], image)
    registry = state.nuclear_pairs
    selection = state.multi.select(a, (b, c))
    for t in (b, c):
        registry.select(a, t)
        calculate(registry)
    registry.decide(1, "Choose candidate", 10)
    result = integrate(state, selection)
    assert result.master[1][b]["automatic"] == "Conflict"
    assert result.master[1][c]["automatic"] == "Ambiguous"
    assert result.master[1][c]["reviewed_target"] == 10
    assert result.master[2][c]["automatic"] == "Unmatched"
    assert len(result.relationships) == 4
    assert result.summary("automatic")["evaluable"] == 0
    registry.configure(replace(registry.active.settings, ambiguity_gap=0))
    assert integrate(state, selection).master[1][c]["reviewed"] == "Outdated"
    calculate(registry)
    assert integrate(state, selection).master[1][c]["reviewed"] == "Requires review"


def test_stale_component_worker_and_cancelled_queue(project, monkeypatch):
    from threading import Event
    from nuclear_segmentation.nuclear_pairs import NuclearJob

    window, app, *_ = project
    state = window.project_state
    a = state.active_session
    b, c = [state.create_session(name, channel_index=1) for name in ("B", "C")]
    for owner in (a, b, c):
        publish(state, owner, window=window)
    state.multi.select(a.session_id, (b.session_id, c.session_id))
    window.set_workflow("matching")
    window.association_modality.setCurrentIndex(2)
    started, release = Event(), Event()
    calculate_original = NuclearJob.calculate

    def delay(job, progress):
        started.set()
        assert release.wait(10)
        return calculate_original(job, progress)

    monkeypatch.setattr(NuclearJob, "calculate", delay)
    panel = window.multi_panel
    try:
        panel.run.click()
        _wait(app, started.is_set)
        assert not window.close_project(confirm=False)
        panel.cancel.click()
        assert not panel.queue
    finally:
        release.set()
        _wait(app, lambda: not window.nuclear_panel.execution.busy)
    assert all(state.multi.component(a.session_id, t.session_id)[1] == "Unavailable" for t in (b, c))
    assert not panel.explorer.shown.get(b.session_id)


def test_delayed_projection_cannot_replace_another_selection(project, monkeypatch):
    from threading import Event
    from nuclear_segmentation import multi_panel

    window, app, *_ = project
    state = window.project_state
    ref = state.active_session
    b, c = [state.create_session(name, channel_index=1) for name in ("B", "C")]
    for owner in (ref, b, c):
        publish(state, owner, window=window)
    for t in (b, c):
        state.nuclear_pairs.select(ref.session_id, t.session_id)
        calculate(state.nuclear_pairs)
    first = state.multi.select(ref.session_id, [b.session_id])
    entered, release = Event(), Event()
    original = multi_panel.project_evidence

    def slow(inputs):
        if inputs.selection is first:
            entered.set()
            assert release.wait(10)
        return original(inputs)

    monkeypatch.setattr(multi_panel, "project_evidence", slow)
    monkeypatch.setattr(multi_panel, "ASYNC_OBSERVATIONS", 0)
    window.set_workflow("quantification")
    window.set_workflow("matching")
    window.association_modality.setCurrentIndex(2)
    try:
        _wait(app, entered.is_set)
        other = state.multi.select(ref.session_id, [c.session_id])
        app.processEvents()
    finally:
        release.set()
    panel = window.multi_panel
    _wait(app, lambda: panel.result is not None)
    assert panel.result.identity == other.association_id
    assert set(panel.explorer.layers) == {ref.session_id, c.session_id}
    window.set_workflow("project")
    assert not panel.explorer.layers and not panel.result


def test_real_canvas_component_pick_and_geometry_handoff(qapp, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from qtpy.QtCore import QSettings
    from qtpy.QtTest import QTest
    from nuclear_segmentation.desktop_window import DesktopWindow
    from test_desktop_normalization import _dataset

    if qapp.platformName() in {"offscreen", "minimal"}:
        pytest.skip("Rendered canvas requires a window surface")
    w = DesktopWindow(
        settings=QSettings(str(tmp_path / "multi.ini"), QSettings.Format.IniFormat), restore_workspace=False
    )
    try:
        w.resize(1024, 680)
        w.show()
        w._apply_imported_dataset(_dataset(tmp_path / "image.tif"))
        state = w.project_state
        a = state.active_session
        b = state.create_session("Target nucleus", channel_index=1)
        c = state.create_session("Target cell", channel_index=1, scientific_role="cytoplasmic")
        for owner in (a, b, c):
            publish(state, owner, retained=(7, 500), window=w)
        from qtpy.QtWidgets import QInputDialog
        state.select_session(a.session_id)
        monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: (b.display_name, True))
        previous = a.filtering_result
        w.rename_session_button.click()
        assert a.display_name == b.display_name and a.filtering_result is previous
        state.nuclear_pairs.select(b.session_id, a.session_id)
        reverse = calculate(state.nuclear_pairs)
        state.nuclear_pairs.select(a.session_id, b.session_id)
        calculate(state.nuclear_pairs)
        run_job(select_pair(state, a, c))
        state.multi.select(a.session_id, (b.session_id, c.session_id))
        w.set_workflow("matching")
        w.association_modality.setCurrentIndex(2)
        panel = w.multi_panel
        original = state.multi.active
        from nuclear_segmentation.association_manager_dialog import AssociationManager
        manager = AssociationManager(w)
        manager.refresh(reverse.association_id)
        manager.rename_record()
        assert reverse.custom_name == b.display_name and state.nuclear_pairs.current(reverse)
        manager.open_record()
        assert state.nuclear_pairs.active is reverse and w.association_modality.currentIndex() == 1
        manager = AssociationManager(w)
        manager.refresh(original.association_id)
        manager.open_record()
        assert state.multi.active is original and w.association_modality.currentIndex() == 2
        w.set_workflow("association_review")
        for size, theme in (((1024, 680), "Light"), ((1440, 900), "Dark")):
            w.resize(*size)
            w.set_theme(theme)
            qapp.processEvents()
            assert set(panel.components.conditions) == {b.session_id, c.session_id}
        panel.components.conditions[b.session_id].setCurrentText("Associated")
        panel.components.conditions[c.session_id].setCurrentText("Associated")
        assert panel.scope == {7, 500} and panel.summary["retained"] == 2
        panel.open_pair("association_review", target=c.session_id)
        assert state.matching_pair.selected_pair_ids == (a.session_id, c.session_id)
        w.return_to_multi.click()
        assert panel.stage == "association_review" and panel.scope == {7, 500}
        w.set_workflow("quantification")
        panel.tables.inspect_row(panel.tables.patterns.topLevelItem(0))
        qapp.processEvents()
        assert panel.width() <= w.multi_page.viewport().width()
        assert panel.scope == {7, 500}
        w.set_workflow("matching")
        ex = w.multi_panel.explorer
        ex.population.setCurrentIndex(ex.population.findData(b.session_id))
        layer = ex.layers[b.session_id]
        ex.color.setCurrentText("yellow")
        ex.opacity.setValue(0.4)
        assert layer.opacity == 0.4
        ex.visible.click()
        assert not layer.visible and ex.layers[a.session_id].visible
        ex.visible.click()
        event = SimpleNamespace(
            button=1,
            modifiers=[],
            position=layer.data_to_world((1, 3, 1)),
            dims_displayed=(1, 2),
            view_direction=None,
        )
        ex.pick(w.embedding.viewer, event)
        assert ex.reference.currentData() == ex.objects.currentData() == 500
        ex.isolate.click()
        assert ex.shown[b.session_id] == {500}
        w.embedding.viewer.reset_view()
        QTest.qWait(80)
        assert w.new_session_button.isVisible()
        assert w.new_session_button.width() >= w.new_session_button.sizeHint().width()
        assert w.new_session_button.geometry().right() < w.interface.context_selector.geometry().left()
        assert not w.embedding.qt_viewer.canvas.screenshot().isNull()
        ex.edit.click()
        assert state.active_session is b and w.mask_selection.selected_mask_id == 500
        assert w.navigation.current_workflow == "proofreading"
        assert not ex.layers and ex.pick not in w.embedding.viewer.mouse_drag_callbacks
    finally:
        w.close()
        qapp.processEvents()


def test_containment_bound_and_checkpoint_component_ownership(populations):
    from copy import deepcopy
    from nuclear_segmentation import multi_checkpoint, nuclear_checkpoint
    from test_integrated_matching import install_labels

    state, (a, b, c) = populations
    for k, values in ((a, [1, 1, 1, 1]), (b, [7, 7, 7, 7]), (c, [7, 0, 0, 0])):
        volume = np.zeros(state.working_dataset.standardized_shape[1:], dtype=np.int32)
        volume[0, 1, :4] = values
        install_labels(state, state.sessions[k], volume)
    selection = state.multi.select(a, (b, c))
    for t in (b, c):
        state.nuclear_pairs.select(a, t)
        calculate(state.nuclear_pairs)
    result = integrate(state, selection)
    assert result.containment_bound(1, b, c, "automatic") == 3
    assert result.containment_bound(1, c, b, "automatic") == 0
    assert result.patterns("automatic") == {("Associated", "Associated"): [1]}
    native = nuclear_checkpoint.snapshot(state.nuclear_pairs)
    saved = multi_checkpoint.snapshot(state)
    state._replace_matching_pair()
    nuclear_checkpoint.restore(state.nuclear_pairs, native)
    corrupt = deepcopy(saved)
    corrupt["selections"][0]["component_ids"][b] = saved["selections"][0]["component_ids"][c]
    with pytest.raises(ValueError, match="dependency"):
        multi_checkpoint.validate(state, corrupt, None)


def test_replacing_buffers_forces_fresh_cytoplasmic_intersections(populations):
    state, (a, _, _) = populations
    cell = state.create_session("Cell", scientific_role="cytoplasmic", channel_index=1)
    publish(state, cell)
    ctx = select_pair(state, state.sessions[a], cell)
    run_job(ctx)
    old = ctx.begin()
    f = cell.filtering_result
    new = f["filtered_masks"].copy()
    new.setflags(write=False)
    f["filtered_masks"] = new
    assert not ctx.publish(old, ctx._result)
    job = ctx.begin()
    assert job.cache is None
