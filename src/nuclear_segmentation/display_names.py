"""Human-readable labels. Ownership and lookups always use the original IDs."""
import unicodedata


def folded(name):
    return unicodedata.normalize("NFKC", name).strip().casefold()


def role_label(name, role):
    if folded(name) == folded(role) or " — " + role.title() in name:
        return name
    return f"{name} · {role.title()}"


def channel_name(state, session):
    return next((c.name for c in state.channels if c.index == session.source_channel_index), "")


def session_details(state, session):
    source = channel_name(state, session)
    channel = f"Ch {session.source_channel_index} · {source}" if source else "Source channel unavailable"
    return f"{session.scientific_role.title()} · {channel}"


def session_label(state, session, *, channel=False):
    name = session.display_name
    others = [s for s in state.sessions.values() if folded(s.display_name) == folded(name)]
    if len(others) > 1:
        name += " — " + session.scientific_role.title()
        same_role = [s for s in others if s.scientific_role == session.scientific_role]
        if len(same_role) > 1:
            idx = session.source_channel_index
            name += f", Ch {idx}" if idx is not None else ", no channel"
            peers = sorted(s.session_id for s in same_role if s.source_channel_index == idx)
            if len(peers) > 1:
                name += f" ({peers.index(session.session_id) + 1})"
    elif channel:
        source = channel_name(state, session)
        if source and folded(source) != folded(name):
            name += " · " + source
    return name


def participants(state, reference, targets):
    def label(key):
        return session_label(state, state.sessions[key]) if key in state.sessions else "Select session"
    return label(reference) + " → " + " + ".join(map(label, targets))


def association_label(state, record):
    if getattr(record, "custom_name", ""):
        return record.custom_name
    if hasattr(record, "targets"):
        return participants(state, record.reference, record.targets)
    reference, target = record.sessions
    return participants(state, reference, (target,))
