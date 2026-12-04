from nuclear_segmentation.display_names import association_label, session_label
from test_nuclear_pairs import calculate, populations


def test_names_preserve_direction_and_scientific_evidence(populations):
    state, (a, b, _) = populations
    state.nuclear_pairs.select(a, b)
    pair = calculate(state.nuclear_pairs)
    state.nuclear_pairs.decide(7, "Reject")
    owner = state.sessions[a]
    before = state.session_revision(a), owner.measurement_revision, owner.filtering_result, pair.result, pair.reviews
    channel = next(c.name for c in state.channels if c.index == owner.source_channel_index)
    state.rename_session(a, channel.swapcase())
    assert session_label(state, owner, channel=True) == channel.swapcase()
    state.rename_session(b, channel)
    assert session_label(state, owner) != session_label(state, state.sessions[b])
    assert association_label(state, pair) == session_label(state, owner) + " → " + session_label(state, state.sessions[b])
    assert state.nuclear_pairs.current(pair)
    assert (state.session_revision(a), owner.measurement_revision) == before[:2]
    assert owner.filtering_result is before[2] and pair.result is before[3] and pair.reviews is before[4]
