"""Sparse reference-object join with explicit component identity and review semantics."""

from collections import Counter
from dataclasses import asdict, dataclass, replace
from math import isfinite

from .association_review import AssociationReview, dependencies
from .matching_pair import matching_grid
from .nuclear_pairs import latest_reviews, pack_reviews
from .nuclear_quantification import eligible_counting_record, review_status

EVALUABLE = {"Associated", "Unmatched"}
AUTO = {"MATCH": "Associated", "Matched": "Associated", "NO_MATCH": "Unmatched", "AMBIGUOUS": "Ambiguous"}
MANUAL = {
    "Matched": "Associated",
    "Uncertain": "Unresolved",
    "Not Reviewed": "Not reviewed",
    "Requires Review": "Requires review",
}


@dataclass
class IntegratedResult:
    identity: str
    reference: str
    targets: tuple
    master: dict
    relationships: list
    provenance: dict
    intensity: list
    counting: dict | None
    evidence: dict

    def patterns(self, view):
        groups = {}
        for label, row in self.master.items():
            pattern = tuple(row[target][view] for target in self.targets)
            groups.setdefault(pattern, []).append(label)
        return groups

    def containment_bound(self, reference_id, inner, outer, view):
        """Lower bound on inner voxels outside outer, restricted to the reference mask."""
        if inner == outer or inner not in self.targets or outer not in self.targets:
            raise ValueError("Select two different target sessions.")
        row = self.master[reference_id]
        targets = {t: row[t][view + "_target"] for t in (inner, outer)}
        if None in targets.values():
            return None
        counts = {
            e["target_session_id"]: e["intersection_voxels"]
            for e in self.relationships
            if e["reference_id"] == reference_id and targets.get(e["target_session_id"]) == e["target_id"]
        }
        return max(0, counts[inner] - counts[outer])

    def summary(self, view):
        n = len(self.master)
        patterns = self.patterns(view)
        counts = {
            target: dict(Counter(row[target][view] for row in self.master.values())) for target in self.targets
        }

        def statistic(m):
            return dict(count=m, denominator=n, fraction=m / n if n else None)

        stats = []
        for pattern, labels in patterns.items():
            entry = dict(
                states=pattern, evaluable=all(s in EVALUABLE for s in pattern), **statistic(len(labels))
            )
            if self.counting and entry["evaluable"]:
                entry["eligible_density_per_mm3"] = len(labels) / self.counting["volume_mm3"]
            stats.append(entry)
        complete = sum(
            len(labels)
            for pattern, labels in patterns.items()
            if not any(s in {"Unavailable", "Outdated"} for s in pattern)
        )
        per_target = {}
        for target, observed in counts.items():
            info = self.provenance["targets"][target]
            if info["validity"] != "Current":
                classes = (info["validity"],)
            elif view == "automatic":
                classes = ("Associated", "Unmatched", "Ambiguous") + (
                    ("Conflict",) if info["role"] == "nuclear" else ()
                )
            else:
                classes = ("Associated", "Unmatched", "Unresolved", "Not reviewed", "Requires review")
                if info["role"] == "nuclear":
                    classes += ("Rejected",)
            per_target[target] = {
                s: statistic(observed.get(s, 0)) for s in dict.fromkeys((*classes, *observed))
            }

        if self.counting:
            for target, groups in per_target.items():
                if self.provenance["targets"][target]["validity"] == "Current":
                    item = groups.setdefault("Associated", statistic(0))
                    item["eligible_density_per_mm3"] = item["count"] / self.counting["volume_mm3"]
        return dict(
            view=view,
            denominator="All retained reference nuclei",
            retained=n,
            complete_evidence=complete,
            evaluable=sum(s["count"] for s in stats if s["evaluable"]),
            per_target=per_target,
            patterns=stats,
            counting=self.counting,
        )


def _intensities(owner, ids, compartment):
    f = owner.filtering_result
    frame = f.get("properties")
    if frame is None:
        return []
    rows = []
    definitions = f.get("intensity_definitions") or []
    if not definitions:
        from .core import safe_key

        channels = (owner.segmentation_result or {}).get("scientific_config", {}).get("CHANNELS", [])
        definitions = [
            dict(name=c["name"], index=c["index"], column=prefix + safe_key(c["name"]))
            for c in channels
            for prefix in ("mean_intensity_", "background_corrected_mean_")
            if "index" in c and "name" in c
        ]
    provenance = f.get("measurement_provenance") or {}
    gains = provenance.get("measurement_z_gain_sha256", {})
    for item in definitions:
        col = item["column"]
        if col not in frame:
            continue
        gain = gains.get(item["index"], gains.get(str(item["index"])))
        correction = provenance.get("z_corrections", {}).get(item["name"], {})
        corrected = bool(gain or correction.get("measurement"))
        processing = "background-corrected mean" if col.startswith("background_corrected") else "mean"
        processing += " · Z-corrected" if corrected else " · original measurement route"
        for label, value in frame[col].reindex(ids).dropna().items():
            if isfinite(value):
                rows.append(
                    dict(
                        session_id=owner.session_id,
                        label_id=int(label),
                        compartment=compartment,
                        column=col,
                        channel=item["name"],
                        channel_index=item["index"],
                        units="a.u.",
                        processing=processing,
                        z_gain_sha256=gain,
                        verified_route=not corrected or gain is not None,
                        value=float(value),
                    )
                )
    return rows


@dataclass
class IntegrationInputs:
    selection: object
    reference: object
    grid: object
    source: object
    components: list
    review: AssociationReview

    @property
    def size(self):
        return len(self.source.retained_ids) * (1 + len(self.components)) + sum(
            len(
                p.result["candidates"]
                if owner.scientific_role == "nuclear"
                else p.result.statistics.intersections
            )
            for owner, _, p, status in self.components
            if status == "Current"
        )


def capture(state, selection):
    """Freeze published records and review membership before leaving the UI thread."""
    registry = state.multi
    if (
        selection is None
        or registry.records.get((selection.reference, tuple(sorted(selection.targets)))) is not selection
    ):
        raise ValueError("Choose an integrated association in this project.")
    reference, targets = selection.reference, selection.targets
    owner = state.sessions[reference]
    grid = matching_grid(state)
    source = registry.source(reference, grid)
    if source is None:
        raise ValueError("Current reference geometry and measurements are required.")
    components = []
    for target in targets:
        session = state.sessions[target]
        target_source = registry.source(target, grid)
        pair, validity = registry.component(reference, target, (source, target_source))
        if not target_source and validity == "Current":
            validity = "Outdated"
        if pair:
            pair = (
                replace(pair, reviews=list(pair.reviews))
                if session.scientific_role == "nuclear"
                else replace(pair)
            )
        components.append((replace(session), target_source, pair, validity))
    review = AssociationReview(None)
    # Replay is unnecessary. The current records already include the effects of Undo.
    review.events = tuple(state.matching_pair.review.events)
    review.records = dict(state.matching_pair.review.records)
    return IntegrationInputs(selection, replace(owner), grid, source, components, review)


def integrate(state, selection):
    return project_evidence(capture(state, selection))


def component_observations(pair, role, review):
    """Yield the authoritative integrated interpretation of each common-reference object."""
    result = pair.result
    reference, target = pair.sessions
    if role == "nuclear":
        reviews = latest_reviews(pair)
        for label, auto in result["automatic"].items():
            event = reviews.get(label)
            status = review_status(event, pair)
            yield label, result["reference"][label]["volume_um3"], dict(
                automatic=AUTO.get(auto["classification"], auto["classification"]),
                reviewed=MANUAL.get(status, status),
                automatic_target=auto["target_id"],
                reviewed_target=event["target_id"] if status == "Matched" else None,
                automatic_class=auto["classification"],
                review_status=status,
                reasons=auto["reasons"],
            )
    else:
        for auto in result.nuclei:
            label = auto.nuclear_id
            key = (reference, target, label)
            status = review.component_status(result, label, key)
            yield label, auto.nuclear_volume_um3, dict(
                automatic=AUTO[auto.auto_class],
                reviewed=MANUAL.get(status, status),
                automatic_target=auto.accepted_cytoplasmic_id,
                reviewed_target=review.records[key]["cytoplasmic_id"] if status == "Matched" else None,
                automatic_class=auto.auto_class,
                review_status=status,
                reasons=[auto.classification_reason],
            )


def project_evidence(inputs):
    selection, owner, grid, source = inputs.selection, inputs.reference, inputs.grid, inputs.source
    reference, targets = selection.reference, selection.targets
    master = {i: dict(volume_um3=None) for i in source.retained_ids}
    frame = owner.filtering_result.get("properties")
    if frame is not None and "volume_um3" in frame:
        for label, value in frame["volume_um3"].reindex(source.retained_ids).dropna().items():
            if isfinite(value):
                master[label]["volume_um3"] = float(value)
    provenance = dict(
        association_id=selection.association_id,
        reference_session_id=reference,
        grid=asdict(grid),
        reference_revision=asdict(source.owner) | {"project_id": str(source.owner.project_id)},
        reference_measurement_revision=source.measurement_revision,
        retained_ids=source.retained_ids,
        reference_name=owner.display_name,
        reference_channel=source.source_channel_index,
        reference_measurement_input=owner.filtering_result["measurement_provenance"],
        targets={},
    )
    relationships = []
    evidence = {}
    intensity = _intensities(owner, source.retained_ids, "reference")
    for session, target_source, pair, validity in inputs.components:
        target = session.session_id
        role = session.scientific_role
        association_id = pair.association_id if pair else None
        info = dict(
            session_id=target,
            name=session.display_name,
            role=role,
            channel_index=session.source_channel_index,
            validity=validity,
            association_id=association_id,
            settings=asdict(pair.settings) if pair and pair.settings else None,
        )
        provenance["targets"][target] = info
        if pair and role == "nuclear":
            info.update(
                algorithm=pair.evidence["algorithm"] if pair.evidence else None,
                dependencies=pair.evidence,
                reviews=pack_reviews(pair.reviews),
            )
            evidence[target] = pair.result
        elif pair:
            info["reviews"] = [
                dict(e, event_index=i)
                for i, e in enumerate(inputs.review.events)
                if (e["nuclear_session"], e["cytoplasmic_session"]) == pair.sessions
            ]
            evidence[target] = pair.result if pair.result is not None else pair.historical
        for row in master.values():
            row[target] = dict(
                automatic=validity,
                reviewed=validity,
                automatic_target=None,
                reviewed_target=None,
                automatic_class=None,
                review_status=None,
            )
        if validity != "Current":
            continue
        info.update(
            measurement_revision=target_source.measurement_revision,
            source_revision=asdict(target_source.owner) | {"project_id": str(target_source.owner.project_id)},
            measurement_input=session.filtering_result["measurement_provenance"],
            retained_ids=target_source.retained_ids,
        )
        intensity.extend(_intensities(session, target_source.retained_ids, "target"))
        result = pair.result
        for label, volume, observation in component_observations(pair, role, inputs.review):
            master[label]["volume_um3"] = volume
            master[label][target] = observation
        if role == "nuclear":
            info["geometry_sha256"] = result["geometry_sha256"]
            edges = result["candidates"]
        else:
            info.update(algorithm=result.settings.method, dependencies=dependencies(result))
            stats = result.statistics
            edges = (
                dict(
                    reference_id=n,
                    target_id=c,
                    intersection_voxels=v,
                    intersection_um3=v * stats.voxel_volume_um3,
                    reference_fraction=v / stats.nuclear_voxels[n],
                )
                for (n, c), v in stats.intersections.items()
            )
        observed = set()
        for edge in edges:
            r, t = edge["reference_id"], edge["target_id"]
            observation = master[r][target]
            observed.add((r, t))
            relationships.append(
                dict(
                    edge,
                    target_session_id=target,
                    pair_id=association_id,
                    role=role,
                    automatic_accepted=t == observation["automatic_target"],
                    reviewed_accepted=t == observation["reviewed_target"],
                )
            )
        # Cytoplasmic review can explicitly link a retained object with no intersecting candidate.
        for r, row in master.items():
            t = row[target]["reviewed_target"]
            if t is not None and (r, t) not in observed:
                relationships.append(
                    dict(
                        reference_id=r,
                        target_id=t,
                        target_session_id=target,
                        pair_id=association_id,
                        role=role,
                        candidate_status="Manual link without intersection",
                        intersection_voxels=0,
                        intersection_um3=0.0,
                        reference_fraction=0.0,
                        automatic_accepted=False,
                        reviewed_accepted=True,
                    )
                )
    q = eligible_counting_record(owner, source.retained_ids)
    counting = (
        dict(
            volume_mm3=q["roi_effective_volume_mm3"],
            rule=q["counting_rule"],
            roi_sha256=q["scientific_roi_sha256"],
            eligible=len(master),
            effective_sampling_planes=list(map(bool, q["effective_sampling_planes"])),
        )
        if q
        else None
    )
    return IntegratedResult(
        selection.association_id,
        reference,
        targets,
        master,
        relationships,
        provenance,
        intensity,
        counting,
        evidence,
    )
