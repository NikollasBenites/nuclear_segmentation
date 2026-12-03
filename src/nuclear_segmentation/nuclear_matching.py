"""Calibrated overlap matching of two independently labeled nuclear populations."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import dist, isfinite, prod

import numpy as np

from .label_geometry import count_intersections

ALGORITHM = "nuclear-overlap/1"
CLASSES = ("Matched", "Unmatched", "Ambiguous", "Conflict")


@dataclass(frozen=True)
class NuclearSettings:
    min_reference: float = 0.0
    min_target: float = 0.0
    min_iou: float = 0.25
    max_distance_um: float | None = None
    min_volume_similarity: float = 0.0
    ambiguity_gap: float = 1.0
    one_to_one: bool = True

    def __post_init__(self):
        for value in (self.min_reference, self.min_target, self.min_iou,
                      self.min_volume_similarity, self.ambiguity_gap):
            if not 0 <= value <= 1:
                raise ValueError("Fraction thresholds must be between zero and one.")
        if self.max_distance_um is not None and not (
            isfinite(self.max_distance_um) and self.max_distance_um >= 0
        ):
            raise ValueError("Maximum distance must be finite and nonnegative.")
        if type(self.one_to_one) is not bool:
            raise ValueError("Invalid one-to-one setting.")


def _accumulate(plane, z, totals):
    y, x = np.nonzero(plane)
    labels, indices, counts = np.unique(plane[y, x], return_inverse=True, return_counts=True)
    sy, sx = (np.bincount(indices, weights=v) for v in (y, x))
    for label, count, sum_y, sum_x in zip(labels, counts, sy, sx, strict=True):
        entry = totals[int(label)]
        entry[0] += int(count)
        entry[1] += int(count) * z
        entry[2] += int(sum_y)
        entry[3] += int(sum_x)


def _objects(totals, spacing, origin):
    return {
        label: dict(voxels=count, volume_um3=count * prod(spacing),
                    centroid_zyx_um=tuple(offset + scale * value / count for value, scale, offset
                                          in zip(sums, spacing, origin, strict=True)))
        for label, (count, *sums) in sorted(totals.items())
    }


def match(reference, target, spacing, settings=NuclearSettings(), *, origin=(0., 0., 0.),
          progress=lambda value: None, cancelled=lambda: False):
    """Use one plane of temporary arrays and one edge per observed label intersection."""
    if (reference.ndim != 3 or reference.shape != target.shape or min(reference.shape) <= 0
            or any(a.dtype.kind not in "iu" for a in (reference, target))):
        raise ValueError("Expected two integer label volumes on the same ZYX grid.")
    if (len(spacing) != 3 or not all(isfinite(v) and v > 0 for v in spacing)
            or len(origin) != 3 or not all(isfinite(v) for v in origin)):
        raise ValueError("Invalid physical ZYX grid.")
    totals = [defaultdict(lambda: [0, 0, 0, 0]) for _ in range(2)]
    edges = Counter()
    for z, (a, b) in enumerate(zip(reference, target, strict=True)):
        if cancelled():
            raise InterruptedError("Nuclear matching cancelled.")
        for plane, counts in zip((a, b), totals, strict=True):
            if plane.dtype.kind == "i" and plane.min() < 0:
                raise ValueError("Labels must be nonnegative.")
            _accumulate(plane, z, counts)
        count_intersections(edges, a, b)
        progress((z + 1) * 85 // reference.shape[0])
    refs, targets = (_objects(c, spacing, origin) for c in totals)
    candidates = []
    ranked = defaultdict(list)
    by_ref = defaultdict(list)
    for (r, t), n in sorted(edges.items()):
        if cancelled():
            raise InterruptedError("Nuclear matching cancelled.")
        a, b = refs[r], targets[t]
        nr, nt = a["voxels"], b["voxels"]
        iou = n / (nr + nt - n)
        distance = dist(a["centroid_zyx_um"], b["centroid_zyx_um"])
        reasons = []
        if n / nr < settings.min_reference or n / nt < settings.min_target or iou < settings.min_iou:
            reasons.append("below_overlap_threshold")
        if settings.max_distance_um is not None and distance > settings.max_distance_um:
            reasons.append("excessive_centroid_distance")
        if min(nr, nt) / max(nr, nt) < settings.min_volume_similarity:
            reasons.append("dissimilar_volumes")
        edge = dict(reference_id=r, target_id=t, intersection_voxels=n,
                    intersection_um3=n * prod(spacing), reference_fraction=n/nr,
                    target_fraction=n/nt, iou=iou, dice=2*n/(nr+nt), distance_um=distance,
                    volume_ratio=nr/nt, reasons=reasons)
        candidates.append(edge)
        by_ref[r].append(edge)
        if not reasons:
            ranked[r].append(edge)
    contenders = defaultdict(list)
    for r, edges_for_ref in ranked.items():
        best = max(e["iou"] for e in edges_for_ref)
        for e in edges_for_ref:
            if best - e["iou"] <= settings.ambiguity_gap:
                contenders[e["target_id"]].append(r)
            else:
                e["reasons"].append("outside_ambiguity_gap")
    decisions = {}
    for r in refs:
        edges_for_ref = by_ref[r]
        plausible = [e["target_id"] for e in edges_for_ref if not e["reasons"]]
        reasons = []
        competing = any(len(contenders[t]) > 1 for t in plausible)
        if len(plausible) > 1:
            reasons.extend(("multiple_plausible_targets", "possible_target_oversegmentation"))
        if competing:
            reasons.extend(("competing_references", "possible_target_undersegmentation"))
        if competing and settings.one_to_one:
            status = "Conflict"
        elif len(plausible) > 1:
            status = "Ambiguous"
        elif plausible:
            status = "Matched"
        else:
            status = "Unmatched"
            reasons = sorted({reason for e in edges_for_ref for reason in e["reasons"]}) or ["no_spatial_overlap"]
        decisions[r] = dict(classification=status, target_id=plausible[0] if status == "Matched" else None,
                            reasons=reasons, candidate_count=len(edges_for_ref))
    for edge in candidates:
        row = decisions[edge["reference_id"]]
        edge["candidate_status"] = ("Rejected" if edge["reasons"] else
                                    "Assigned" if row["target_id"] == edge["target_id"] else "Plausible")
    progress(100)
    return dict(algorithm=ALGORITHM, reference=refs, target=targets, candidates=candidates, automatic=decisions)
