from types import SimpleNamespace

import numpy as np

from nuclear_segmentation.counting_inspector import CountingInspector, SECTIONS, section
from nuclear_segmentation.quantification_panel import QuantificationPanel
from test_quantification_gui import _project, qapp


def test_orthogonal_measured_grid_and_directional_guard(qapp, tmp_path):
    state, roi, _ = _project(tmp_path, mode="last", guard=2)
    roi[:, 0, 3] = False  # irregular cross-section, 15 voxels rather than 16
    state.set_scientific_roi(roi, state.scientific_roi_provenance, reviewed=True)
    state.update_filtering_roi_state(roi, True)
    state.working_offset_yx = (7, 11)
    panel = QuantificationPanel(state)
    view = CountingInspector(state)
    assert view.q["roi_effective_volume_um3"] == 4 * 15 * 2
    assert view.planes.tolist() == [True] * 4 + [False] * 2
    assert "maximum object Z" in view.q["counting_rule"]
    for axes in SECTIONS.values():
        assert np.shares_memory(section(view.image, axes, (1, 2, 3)), state.dataset.data_czyx)
    xy, xz, yz = view.views
    view.pick(SimpleNamespace(inaxes=xy, xdata=11, ydata=7))
    view.fields[0].setValue(0)
    assert "ID 1 · included" in view.info.text()
    view.fields[0].setValue(5)
    view.pick(SimpleNamespace(inaxes=next(iter(view.views)), xdata=14, ydata=10))
    assert "ID 4 · excluded" in view.info.text()
    view.cloud.setChecked(True)
    assert len(view.figure.axes) == 4
    view.show()
    state.invalidate_filtering()
    assert not view.isVisible()
    panel.dispose()
