from copy import deepcopy
from dataclasses import replace
import json

import numpy as np
import pytest

from nuclear_segmentation import nuclear_checkpoint
from nuclear_segmentation.geometry_edit import GeometryEdit
from nuclear_segmentation.nuclear_quantification import export_snapshot, quantify, review_status, write_package
from test_cellpose_execution import _state
from test_matching_pair import publish, filter_labels


def calculate(registry):
    job = registry.begin()
    assert registry.finish(job, job.calculate(lambda percent: None))
    return registry.active


@pytest.fixture
def populations(tmp_path):
    state, _ = _state(tmp_path)
    dataset = state.working_dataset
    data = np.concatenate((dataset.data_czyx, dataset.data_czyx[:1]))
    channels = (*dataset.channels, replace(dataset.channels[1], index=2, name="Other", original_name="Other"))
    state.set_dataset(replace(dataset, data_czyx=data, standardized_shape=data.shape,
                              reported_shape=data.shape, channels=channels))
    owners = [state.create_session(f"Marker {i}", channel_index=i) for i in range(3)]
    for owner in owners:
        publish(state, owner)
    return state, [owner.session_id for owner in owners]


def test_pair_retention_review_and_selective_invalidation(populations):
    state, (a,b,c) = populations
    registry = state.nuclear_pairs
    pairs = []
    for source,target in ((a,b),(b,c),(a,c)):
        registry.select(source, target)
        pairs.append(calculate(registry))
        registry.decide(7, "Confirm", comment="Verified")
    assert len({p.association_id for p in pairs}) == 3
    assert state.matching_pair.selected_pair_ids == (None, None)
    registry.select(a,b)
    registry.configure(replace(pairs[0].settings, min_iou=.75))
    assert [registry.current(p) for p in pairs] == [False,True,True]
    old = pairs[0].reviews[-1]
    calculate(registry)
    assert review_status(old, pairs[0]) == "Requires review"
    registry.decide(7, "Reject")
    assert pairs[0].result["automatic"][7]["target_id"] == 7
    assert quantify(state,pairs[0])["reference"]["reviewed_matched"] == 0

    for pair in pairs:
        pair.display.update(reference_id=7, target_id=7)
    state.select_session(b)
    edit = GeometryEdit(state, filtered=True)
    edit.preview[0,1,1] = 0
    edit.commit()
    assert [registry.current(p) for p in pairs] == [False,False,True]
    filter_labels(state,(7,))
    calculate(registry)
    assert pairs[0].display["reference_id"] == 7 and pairs[0].display["target_id"] is None
    assert pairs[2].display["reference_id"] == pairs[2].display["target_id"] == 7
    assert review_status(pairs[0].reviews[-1],pairs[0]) == "Requires review"


def test_stale_cancel_grid_and_wrong_session(populations):
    state,(a,b,c) = populations
    registry = state.nuclear_pairs
    with pytest.raises(ValueError, match="distinct"):
        registry.select(a,a)
    with pytest.raises(ValueError, match="nuclear"):
        registry.select(a,state.create_session("Other", scientific_role="cytoplasmic").session_id)
    registry.select(a,b)
    original = state.sessions[b].filtering_result
    state.sessions[b].filtering_result = dict(original, raw_mask_shape=(1,2,3))
    with pytest.raises(ValueError, match="different inputs"):
        registry.begin()
    state.sessions[b].filtering_result = original
    job = registry.begin()
    result = job.calculate(lambda percent: None)
    state.select_session(b)
    state.invalidate_filtering()
    assert not registry.finish(job,result)
    filter_labels(state,(7,))
    job = registry.begin()
    registry.select(a,c)
    assert registry.finish(job,job.calculate(lambda percent: None))
    assert registry.active.result is None
    job = registry.begin()
    job.cancel.set()
    assert not registry.finish(job,result)
    job = registry.begin()
    state.clear_project()
    assert not registry.finish(job,result)
    assert not state.nuclear_pairs.records


def test_versioned_records_export_and_historical_evidence(populations,tmp_path):
    state,(a,b,c) = populations
    registry = state.nuclear_pairs
    registry.select(a,b)
    pair = calculate(registry)
    registry.decide(7,"Choose candidate",7,"Manual candidate")
    registry.select(b,c)
    calculate(registry)
    registry.select(a,b)
    rec = nuclear_checkpoint.snapshot(registry)
    state._replace_matching_pair()
    registry = state.nuclear_pairs
    nuclear_checkpoint.restore(registry,rec)
    assert len(registry.records) == 2 and registry.current(registry.active)
    assert registry.active.association_id == pair.association_id
    out = tmp_path/"Nuclear pair"
    write_package(out,export_snapshot(state,registry.active))
    q = json.loads((out/"nuclear_nuclear_quantification.json").read_text())
    assert q["reference"]["reviewed_fraction"] == q["target"]["automatic_fraction"] == 1
    assert q["reference_density"] is None
    assert (out/"nuclear_nuclear_candidate_qc.png").stat().st_size > 1000
    with pytest.raises(FileExistsError):
        write_package(out,export_snapshot(state,registry.active))
    broken = deepcopy(rec)
    broken["records"][0]["automatic"]["candidates"][0]["dice"] = .03
    state._replace_matching_pair()
    with pytest.raises(ValueError, match="saved geometry"):
        nuclear_checkpoint.restore(state.nuclear_pairs,broken)


def test_counting_population_intensities_and_density(populations):
    import pandas as pd
    state, (a,b,_) = populations
    registry = state.nuclear_pairs
    registry.select(a,b)
    pair = calculate(registry)
    owner = state.sessions[a]
    f = owner.filtering_result
    f["properties"] = pd.DataFrame({"mean_intensity_DNA": [14.5, 99.]}, index=[7,500])
    owner.scientific_roi_reviewed = owner.quantification_is_current = True
    owner.quantification_result = dict(
        session_id=a, geometry_revision=owner.geometry_revision, density_status="valid",
        retained_mask_ids=(7,), retained_nuclei_in_roi=1, filter_settings=f["settings"],
        source_identity=f["measurement_provenance"], roi_effective_volume_mm3=.002,
        counting_rule="Established reference counting rule", scientific_roi_sha256="a"*64,
        effective_sampling_planes=(False, True, False),
    )
    registry.decide(7, "Confirm")
    totals = quantify(state, pair)
    assert totals["reference"]["intensity_distributions"]["mean_intensity_DNA"]["median"] == 14.5
    assert totals["reference_density"]["reviewed_per_mm3"] == 500
    owner.quantification_result["retained_mask_ids"] = (500,)
    assert quantify(state, pair)["reference_density"] is None


def test_unknown_versions_and_failed_validation_preserve_existing_result(populations):
    state, (a,b,c) = populations
    registry = state.nuclear_pairs
    registry.select(a,b)
    pair = calculate(registry)
    with pytest.raises(ValueError, match="version"):
        nuclear_checkpoint.restore(registry, dict(version=99))
    registry.select(b,c)
    owner = state.sessions[b]
    invalid = owner.filtering_result["filtered_masks"].copy()
    invalid[0,0,0] = 66
    invalid.setflags(write=False)
    owner.filtering_result["filtered_masks"] = invalid
    job = registry.begin()
    with pytest.raises(ValueError, match="committed geometry"):
        job.calculate(lambda _: None)
    assert not registry.finish(job, error="Geometry validation failed")
    assert registry.active.error
    registry.select(a,b)
    assert registry.error is None and pair.result is not None and not registry.current(pair)


def test_crop_roi_transform_and_same_source_readiness(populations):
    state, (a,b,c) = populations
    registry = state.nuclear_pairs
    state.apply_crop((0,4,0,5), ((0,0),(4,5)))
    for owner in (a,b,c):
        publish(state, state.sessions[owner])
    registry.select(a,b)
    calculate(registry)
    state.sessions[b].segmentation_result["input_provenance"]["crop_mask_sha256"] = "0"*64
    assert not registry.current(registry.active)
    with pytest.raises(ValueError, match="Crop inclusion"):
        registry.begin()
    state.set_session_source_channel(c, state.sessions[a].source_channel_index)
    publish(state,state.sessions[c])
    registry.select(a,c)
    with pytest.raises(ValueError, match="different source channel"):
        registry.begin()


def test_manual_conflict_resolution_and_no_implicit_review_credit(populations):
    state, (a,b,_) = populations
    state.select_session(a)
    segmentation = state.segmentation_result
    raw = segmentation["masks"].copy()
    raw[:, 1:3, 2] = 500
    # Only these two split fragments enter the reference population.
    raw[:, 3, :] = 0
    state.set_segmentation_result(dict(segmentation, masks=raw))
    filter_labels(state, (7,500))
    registry = state.nuclear_pairs
    registry.select(a,b)
    pair = calculate(registry)
    assert pair.result["automatic"][7]["classification"] == pair.result["automatic"][500]["classification"] == "Conflict"
    assert quantify(state, pair)["target"]["automatic_counts"]["Conflict"] == 1
    registry.decide(7, "Choose candidate", 7)
    with pytest.raises(ValueError, match="already uses"):
        registry.decide(500, "Choose candidate", 7)
    registry.decide(7, "Unresolved")
    registry.decide(500, "Choose candidate", 7)
    totals = quantify(state, pair)
    assert totals["reference"]["reviewed_fraction"] == .5
    assert totals["target"]["reviewed_fraction"] == 1
    assert totals["review_counts_reference"] == {"Unresolved": 1, "Matched": 1}
    assert totals["reference"]["automatic_fraction"] == 0
    registry.decide(500, "Mark unmatched")
    assert quantify(state, pair)["review_counts_reference"] == {"Unresolved": 1, "Unmatched": 1}
