from copy import deepcopy
import json
import pytest

from nuclear_segmentation.processing_presets import apply, capture
from test_native_project import project, save, open_saved, _segment


def test_preset_pending_controls_round_trip_and_validation(project, tmp_path):
    window, app, _, _, warnings = project
    _segment(window)
    state = window.project_state
    executed = deepcopy(state.segmentation_result["scientific_config"])
    data = json.loads(json.dumps(capture(window)))
    data["segmentation"]["BATCH_SIZE"] = 5
    data["next_analysis"]["INITIAL_Z_GUARD_UM"] = 1.5
    data["next_analysis"]["NOMINAL_SECTION_THICKNESS_UM"] = 32.
    data["matching"]["match_min"] = .9
    bad = deepcopy(data)
    bad["next_analysis"]["INITIAL_LAST_TISSUE_Z"] = 9000
    before = capture(window)
    with pytest.raises(ValueError):
        apply(window, bad)
    assert capture(window) == before
    apply(window, data)
    assert capture(window) == data
    assert state.segmentation_result["scientific_config"] == executed
    destination = tmp_path / "pending"
    save(window, app, destination)
    open_saved(window, app, destination)
    assert capture(window) == data and state.segmentation_result["scientific_config"] == executed
    assert not warnings
