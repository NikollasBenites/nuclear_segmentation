from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pytest
from matplotlib.colors import to_rgba
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QApplication, QDialog, QLineEdit

from nuclear_segmentation import nuclear_matching_plots as qc
from nuclear_segmentation.nuclear_matching import NuclearSettings, match
from nuclear_segmentation.nuclear_quantification import object_rows
from test_native_project import project
from test_nuclear_panel import select, run
from test_matching_pair import publish


def projection(empty=False):
    # Ref 1 has a unique best and one eligible runner-up outside the gap.
    # Ref 2 has no intersection. IDs belong to different segmentations.
    a = np.array([[[1, 1, 1, 2, 0]]], dtype=np.uint32)
    b = np.array([[[7, 7, 8, 0, 9]]], dtype=np.uint32)
    if empty:
        a.fill(0)
        b.fill(0)
    settings = NuclearSettings(min_iou=.25, ambiguity_gap=.1)
    result = match(a, b, (4, 2, 1), settings)
    pair = SimpleNamespace(result=result, reviews=[])
    return qc.NuclearMatchingPlotData(object_rows(pair), result["candidates"], asdict(settings))


@pytest.mark.parametrize("empty", (False, True))
def test_all_graphs_render(empty):
    data = projection(empty)
    for kind in qc.PLOTS:
        f = Figure()
        data.draw(f, kind)
        FigureCanvasAgg(f).draw()
        assert f.axes
    if not empty:
        assert data.ranked() == {1: (2/3, 1/3), 2: (None, None)}
        assert data.ranked("Plausible")[1] == (2/3, None)
        assert data.multiplicities("target", "Accepted", "Automatic") == [1, 0, 0]
        assert data.multiplicities("reference", "Accepted", "Reviewed") == [0, 0]
        assert len(data.groups("reference", "Reviewed")["Not reviewed"]) == 2
        assert data.accepted["Automatic"] == {(1, 7)}
        assert data.groups("reference", "Automatic")["Matched"][0]["volume_um3"] == 24
        f = Figure()
        data.draw(f, qc.DECISION)
        assert tuple(f.axes[0].collections[0].get_offsets()[0]) == (2/3, 1/3)
        assert f.axes[0].collections[0].get_facecolors()[0].tolist() == pytest.approx(
            to_rgba(qc.COLORS["Matched"]))
        data.draw(f, qc.PROPORTIONS, side="both")
        assert [len(ax.patches) for ax in f.axes] == [4, 4]
        assert sum(p.get_height() for p in f.axes[1].patches) == pytest.approx(1)
        for relative in (True, False):
            data.draw(f, qc.HISTOGRAM, side="target", relative=relative, separate=True, bins=3)
            a, b = f.axes
            assert a.get_xlim() == b.get_xlim() and a.get_ylim() == b.get_ylim()
            assert a.get_ylim()[1] == pytest.approx(1.05 if relative else 2.1)
        data.draw(f, qc.ECDF)
        assert list(f.axes[0].lines[0].get_ydata()) == [0, 1]


def test_header_cards_and_graph_switching(project):
    window, app, *_ = project
    state = window.project_state
    ref = state.active_session
    target = state.create_session("Target", channel_index=1)
    for owner in (ref, target):
        publish(state, owner, window=window)
    panel = select(window, ref, target)
    run(window, app)
    pair = state.nuclear_pairs.active
    before = tuple(state.sessions)
    QTimer.singleShot(0, lambda: QApplication.activeModalWidget().reject())
    window.new_session_button.click()
    assert tuple(state.sessions) == before
    def accept():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        dialog.findChild(QLineEdit).setText("Additional")
        dialog.accept()
    QTimer.singleShot(0, accept)
    window.new_session_button.click()
    assert state.active_session.display_name == "Additional"
    assert window.navigation.current_workflow == "segmentation"
    assert state.nuclear_pairs.current(pair)
    window.set_workflow("matching")
    window.set_workflow("quantification")
    window._show_dashboard()
    assert window.results.currentWidget() is window.results.nuclear_dashboard_page
    panel.dashboard.detach.click()
    assert window.results.dashboard_window.isVisible()
    panel.dashboard.navigate("ratio")
    assert window.results.currentWidget() is window.results.ratio_page
    assert not window.results.dashboard_window.isVisible()
    window._show_dashboard()
    panel.dashboard.cards.cards[1].click()
    assert panel.explorer.shown["reference"] == {7}
    assert "Display filter" in panel.dashboard.status.text()
    panel.dashboard.reset.click()
    assert panel.explorer.shown == {"reference": {7}, "target": {7}}
    window.set_workflow("quality_control")
    panel.qc.kind.setCurrentText(qc.DECISION)
    assert "missing best 0, second 1" in panel.qc_canvas.figure.axes[0].get_title()
    assert state.nuclear_pairs.current(pair)
    state.nuclear_pairs.select(target.session_id, ref.session_id)
    assert not panel.qc_canvas.figure.axes
    state.nuclear_pairs.select(*pair.sessions)
    assert panel.qc.kind.currentText() == qc.DECISION
    panel.fields["min_iou"].setValue(.87)
    assert not panel.qc_canvas.figure.axes
