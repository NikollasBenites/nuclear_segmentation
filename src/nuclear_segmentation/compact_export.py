"""Canonical compact package built from the same published project export inputs."""

from base64 import b64encode
from copy import deepcopy
import csv
from dataclasses import replace
from functools import partial
from html import escape
from io import BytesIO
from math import isfinite
from pathlib import Path
from urllib.parse import quote

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from . import compartment_metrics, export_members, matched_quantification, multi_export, multi_plots
from . import multi_quantification, nuclear_quantification as nuclear
from .export_plan import Item, Option
from .export_sources import QC, REPORT, RESULTS, SCI, _scientific_inputs, session_metadata
from .filtering import calculate_perinuclear_filter_keep
from .stages.export import _write_summary_pages, object_results, sampling_by_z

DENSITY_PATH = SCI / "density_summary.csv"
REPORT_PATH = REPORT / "scientific_report.pdf"
INDEX_PATH = Path("START_HERE.html")
SESSION_CORE = {"measurements", "retained", "counting_roi"}
SESSION_CONSOLIDATED = {"csv", "pdf", "intensity"}
INTEGRATED_TABLES = (
    "master_reference_objects.csv", "component_relationships.csv", "intensity_measurements.csv",
    "observed_combinations.csv", "target_outcome_counts.csv",
)
DENSITY_COLUMNS = (
    "reference_session_id", "reference_session", "association_id", "association", "population",
    "evidence_view", "count", "effective_sampling_mm3", "density", "units", "counting_rule",
    "roi_sha256", "eligible_reference_count", "reviewed_reference_count", "review_coverage",
    "review_status", "counting_status",
)


def preset_keys(inventory):
    return {key for key, option in options(inventory, ()).items() if not option.reason and (
        key[0] == "session" and key[2] in SESSION_CORE
        or key[0] in {"association", "integrated"} and key[2] == "results"
        or key[0] == "association" and key[2] == "occupancy"
    )}


def options(inventory, keys):
    """Use existing selectors and reasons with the compact members shown in the preview."""
    options = dict(inventory.options)
    measurements = {owner for kind, owner, output in keys
                    if kind == "session" and output == "measurements"
                    and (option := options.get((kind, owner, output))) is not None and not option.reason}
    counting = {}
    for sid, owner in inventory.state.sessions.items():
        region = options.get(("session", sid, "counting_roi"))
        if region is None:
            continue
        q = owner.quantification_result if not region.reason else {}
        counting[sid] = dict(requirement=region.reason, volume_mm3=q.get("roi_effective_volume_mm3"),
                             eligible=q.get("retained_nuclei_in_roi"), roi=q.get("scientific_roi_sha256"))
    for key, o in list(options.items()):
        kind, identity, output = key
        if kind == "session" and identity in counting:
            o = options[key] = replace(o, metadata=dict(o.metadata, counting=counting[identity]))
        elif kind in {"association", "integrated"} and o.category == RESULTS:
            ref = next((owner["session_id"] for owner in o.metadata.get("sessions", ())), None)
            o = options[key] = replace(o, metadata=dict(o.metadata, reference_counting=counting.get(ref)))
        if kind == "session":
            if output in SESSION_CONSOLIDATED:
                options.pop(key)
            elif output == "measurements":
                session = inventory.state.sessions[identity]
                filtering = session.filtering_result or {}
                region = options.get(("session", identity, "counting_roi"))
                files = []
                if region and not region.reason:
                    files.append("sampling_by_z.csv")
                if filtering.get("intensity_definitions"):
                    files.append("marker_intensities.csv")
                options[key] = replace(o, name="object_measurements.csv", files=tuple(files), bundle=False)
            elif output == "retained":
                options[key] = replace(o, name="retained.tif")
            elif output == "counting_roi":
                options[key] = replace(o, name="counting_region.tif")
        elif kind == "association" and output == "results":
            is_nuclear = o.metadata["modality"] == "Nuclear_Nuclear"
            if is_nuclear:
                excluded = {"nuclear_nuclear_provenance.json", "nuclear_nuclear_quantification.json",
                            "nuclear_nuclear_review_history.json", "nuclear_nuclear_fluorescence_ratio_summary.json"}
                for side, session in zip(("reference", "target"), o.metadata["sessions"]):
                    if session["session_id"] in measurements:
                        excluded.add(f"nuclear_nuclear_{side}_measurements.csv")
                files = tuple(f for f in o.files if f.endswith(".csv") and f not in excluded)
            else:
                files = ["assignments.csv", "association_intersections.csv"]
                files.extend(f"{session['scientific_role']}_association_measurements.csv"
                             for session in o.metadata["sessions"] if session["session_id"] not in measurements)
            options[key] = replace(o, name=output,
                                   files=tuple(files),
                                   reason="" if o.metadata["evidence_current"] else o.reason,
                                   recovery="pair")
            figures = tuple(f for f in o.files if f.endswith(".png")) if is_nuclear else ("automatic_matching_qc.png",)
            _figure_option(options, options[key], figures, inventory.names[kind, identity])
        elif kind == "integrated" and output in {"results", "partial_results"}:
            options[key] = replace(o, name=output, files=INTEGRATED_TABLES)
            if output == "results":
                figures = tuple(f for f in o.files if f.endswith(".png"))
                _figure_option(options, o, figures, inventory.names[kind, identity])
    return options


def _figure_option(options, base, figures, name):
    key = (*base.key[:2], "figures")
    options[key] = replace(base, key=key, title="Standalone association figures",
                           description="Raster QC figures for use outside the offline index.",
                           folder=QC / "Associations", name=name, files=figures, recovery_owner=None)


def add_package_documents(items):
    if not any(not i.option.reason and not i.omitted for i in items):
        return items
    for key, path, title in (
        ("density", DENSITY_PATH, "Project density summary"),
        ("report", REPORT_PATH, "Combined scientific report"),
        ("index", INDEX_PATH, "Offline scientific index"),
    ):
        option = Option(("project", "compact", key), "Project", RESULTS, title, "", path.parent,
                        path.name, "", {}, (), None)
        items.append(Item(option, path))
    return items


def density_row(session, population, view, count, q, *, association=None, reviewed=None,
                units="nuclei/mm³", density=None):
    eligible = q.get("retained_nuclei_in_roi") if q else None
    identity, name = association or (None, None)
    return dict(
        reference_session_id=session["session_id"], reference_session=session["session_name"],
        association_id=identity, association=name, population=population, evidence_view=view,
        count=count if q else None, effective_sampling_mm3=q.get("roi_effective_volume_mm3") if q else None,
        density=density, units=units, counting_rule=q.get("counting_rule") if q else None,
        roi_sha256=q.get("scientific_roi_sha256") if q else None, eligible_reference_count=eligible,
        reviewed_reference_count=reviewed if q else None,
        review_coverage=f"{reviewed}/{eligible}" if eligible is not None and reviewed is not None else None,
        review_status=(matched_quantification.review_status(reviewed, eligible) if q and reviewed is not None
                       else "Not applicable" if identity is None else "Unavailable"),
        counting_status="Validated" if q else "Unavailable",
    )


def _manifest_value(value):
    """Preserve exact integers and represent missing numeric measurements as JSON null."""
    if isinstance(value, np.ndarray):
        return _manifest_value(value.tolist())
    if isinstance(value, np.generic):
        return _manifest_value(value.item())
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {_manifest_value(k): _manifest_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_manifest_value(v) for v in value]
    return value


def _session_record(session):
    f, seg = session.filtering_result or {}, session.segmentation_result or {}
    props = f.get("properties")
    retained = f.get("retained_ids", ())
    return _manifest_value(deepcopy(dict(
        session_metadata(session), measured=len(props) if props is not None else None,
        retained=len(retained) if props is not None else None,
        excluded=len(props) - len(retained) if props is not None else None,
        retained_ids=list(map(int, retained)), measurement_input=f.get("measurement_provenance"),
        published_measurement_columns=list(props.columns) if props is not None else [],
        published_id_column=props.index.name if props is not None else None,
        executed_filter_settings=f.get("settings"), intensity_definitions=f.get("intensity_definitions"),
        background_measurements=f["background_table"].to_dict("records") if f.get("background_table") is not None else [],
        perinuclear_definitions=f.get("perinuclear_definitions"), segmentation_input=seg.get("input_provenance"),
        executed_segmentation_settings=seg.get("scientific_config"), segmentation_parameters=seg.get("parameters"),
        normalization=session.normalization_configuration, geometry_review=seg.get("manual_review"),
        roi_provenance=session.scientific_roi_provenance, roi_source=f.get("roi_source"),
    )))


def _session_tables(path, frame, table, planes):
    frame.to_csv(path, index_label="object_id")
    files = [path]
    if planes is not None:
        files.append(path.with_name("sampling_by_z.csv"))
        planes.to_csv(files[-1], index=False)
    if table is not None:
        files.append(path.with_name("marker_intensities.csv"))
        table.to_csv(files[-1], index=False)
    return files


class CapturedPackage:
    """Bind canonical outputs on the UI thread and collect report artifacts on the export worker."""

    def __init__(self, inventory, items):
        self.inventory = inventory
        self.sample = inventory.record.get("sample_name")
        self.ready = {i.option.key: i for i in items if not i.option.reason and not i.omitted}
        self.measurements = {key[1]: item.path.as_posix() for key, item in self.ready.items()
                             if key[0] == "session" and key[2] == "measurements"}
        self.sessions, self.associations = {}, {}
        self.occupancy = {}
        self.densities, self.reports, self.images = [], [], {}
        self.metadata = dict(sessions=self.sessions, associations=self.associations, component_evidence={},
                             consolidated=[], optional_outputs_not_selected=[])
        selected = {i.option.key for i in items}
        for key, o in options(inventory, selected).items():
            canonical = (key[0] == "session" and key[2] in SESSION_CORE
                         or key[0] in {"association", "integrated"} and key[2] in {"results", "occupancy"})
            if key not in selected and not canonical:
                self.metadata["optional_outputs_not_selected"].append(
                    dict(source=list(key[:2]), output=key[2], title=o.title, readiness=o.reason or "Ready")
                )
        session_ids = {key[1] for key in self.ready if key[0] == "session"}
        for item in self.ready.values():
            session_ids.update(s["session_id"] for s in item.option.metadata.get("sessions", ()))
        self.q = {}
        for sid in sorted(session_ids):
            session = inventory.state.sessions[sid]
            entry = self.sessions[sid] = _session_record(session)
            entry["files"] = {key[2]: item.path.as_posix() for key, item in self.ready.items()
                              if key[:2] == ("session", sid) and key[2] in SESSION_CORE}
            if session.scientific_role != "nuclear":
                continue
            counted = inventory.options.get(("session", sid, "counting_roi"))
            q = None if counted.reason else session.quantification_result
            self.q[sid] = q
            if sid not in self.measurements and not any(k[:2] == ("session", sid) for k in self.ready):
                continue
            if q is None:
                self.densities.append(density_row(entry, "Total eligible nuclei", "Total", None, None))
                entry["counting_unavailable"] = counted.reason
                continue
            volume_count = q["retained_nuclei_in_roi"]
            self.densities.append(density_row(entry, "Total eligible nuclei", "Total", volume_count, q,
                                              density=nuclear.reference_density(volume_count, q)))
            entry["counting"] = _manifest_value(deepcopy(q))
            ns = _scientific_inputs(inventory.state, session, ("pdf",), inventory.filtering)
            self.reports.append((entry, ns))

        self.canonical_pairs = {}

    def bind(self, item):
        kind, owner, output = item.option.key
        if kind == "project":
            return {"density": self.write_density, "report": self.write_report, "index": self.write_index}[output]
        if kind == "association" and output == "occupancy":
            self.occupancy[owner] = (item.option.owner, (item.path / "compartment_metrics.json").as_posix())
        if kind == "session" and output == "measurements":
            return self.bind_measurements(owner, item)
        if kind in {"association", "integrated"} and output == "figures":
            return self.bind_figures(kind, owner, item)
        if kind in {"association", "integrated"} and output in {"results", "partial_results"}:
            return self.bind_association(kind, owner, item)
        return item.option.bind()

    def finish_capture(self):
        self.inventory = None
        self.ready.clear()
        self.q = {sid: deepcopy(q) for sid, q in self.q.items()}

    def consolidate(self, members, source):
        self.metadata["consolidated"].append(dict(members=list(members), source=source))

    def bind_measurements(self, sid, item):
        owner = self.inventory.state.sessions[sid]
        entry = self.sessions[sid]
        f = owner.filtering_result
        frame = f["properties"].copy()
        keep = frame.index.to_series().isin(f["retained_ids"])
        if owner.scientific_role == "nuclear":
            settings = f["settings"]
            markers = {name: frame[rule["column"]].fillna(0) >= rule["minimum_positive_fraction"]
                       for name, rule in settings["perinuclear_filters"].items()}
            frame, _ = object_results(frame, keep, settings, markers, calculate_perinuclear_filter_keep(frame, settings))
        else:
            frame["retained"] = keep
            frame["excluded_by_final_filter"] = ~keep
            reasons = frame["automatic_failure_reasons"].fillna("") if "automatic_failure_reasons" in frame else ""
            frame["exclusion_reasons"] = (reasons if isinstance(reasons, str) else
                                          reasons.mask(reasons.eq(""), "excluded by combined rule"))
            frame.loc[keep, "exclusion_reasons"] = "retained"
            frame["exclusion_reasons"] = frame["exclusion_reasons"].replace("", "excluded by combined rule")
        frame.insert(0, "scientific_role", owner.scientific_role)
        frame.insert(0, "session_id", sid)
        self.consolidate([f"{owner.scientific_role}_measurements.csv", "measurement_provenance.json"],
                         dict(session_id=sid, table=item.path.as_posix(), metadata=["sessions", sid]))
        if self.q.get(sid):
            self.consolidate(["all_mask_properties.csv", "retained_mask_properties.csv", "excluded_mask_properties.csv",
                              "z_guard_excluded_mask_properties.csv", "manual_mask_review.csv",
                              "perinuclear_marker_metrics.csv"],
                             dict(session_id=sid, table=item.path.as_posix(),
                                  row_filters={"retained": "retained == True", "excluded": "retained == False",
                                               "guard": "excluded_by_z_guard == True"},
                                  manual_mask_review_columns=["manual_decision", "manual_reason", "automatic_keep",
                                                              "automatic_failure_reasons", "excluded_by_z_guard",
                                                              "excluded_by_sampling_roi", "retained"],
                                  perinuclear_marker_columns="Headers containing _ring_",
                                  legacy_id_column=entry["published_id_column"]))
            self.consolidate(["analysis_config.json", "analysis_summary.csv", "analysis_summary.txt",
                              "mntb_density_summary.csv", "mntb_density_summary.txt", "filter_settings.csv",
                              "channel_background_estimates.csv"], dict(session_id=sid, metadata=["sessions", sid]))
            self.consolidate(["analysis_report.pdf"], dict(session_id=sid, report=REPORT_PATH.as_posix(),
                                                           metadata_field="report_page"))
            if "z_correction_profiles.csv" in self.inventory.options["session", sid, "csv"].files:
                self.consolidate(["z_correction_profiles.csv"], dict(session_id=sid, metadata=[
                    "sessions", sid, "analysis_config", "z_correction_reports"
                ]))
        q = self.q.get(sid)
        planes = sampling_by_z(q["roi_plane_counts"], q["voxel_spacing_zyx_um"],
                              q["effective_sampling_planes"]) if "sampling_by_z.csv" in item.option.files else None
        table = (compartment_metrics.intensity_table(f).rename(columns={"nuclear_id": "object_id"})
                 if "marker_intensities.csv" in item.option.files else None)
        for name in item.option.files:
            entry["files"][name] = item.path.with_name(name).as_posix()
        if planes is not None:
            self.consolidate(["mntb_roi_by_z.csv"], dict(session_id=sid, table=entry["files"]["sampling_by_z.csv"]))
        return partial(_session_tables, frame=frame, table=table, planes=planes)

    def integrated_inputs(self, identity):
        state = self.inventory.state
        selection = next(r for r in state.multi.records.values() if r.association_id == identity)
        inputs = multi_quantification.capture(state, selection)
        options = {k: deepcopy(v) for k, v in selection.display.items() if k in
                   {"view", "target", "bins", "intensity", "other", "metric", "pattern", "relative", "separate"}}
        options["view"] = options.get("view", "automatic").lower()
        graph = selection.display.get("graph", multi_plots.RATES)
        return inputs, graph, options

    def bind_figures(self, kind, identity, item):
        state = self.inventory.state
        if kind == "integrated":
            inputs, graph, options = self.integrated_inputs(identity)

            def draw(save):
                multi_export.draw_package_figure(multi_quantification.project_evidence(inputs), graph, options, save)
        elif item.option.metadata["modality"] == "Nuclear_Nuclear":
            pair = next(r for r in state.nuclear_pairs.records.values() if r.association_id == identity)
            snapshot = nuclear.export_snapshot(state, pair, canonical_measurement_sessions=pair.sessions)
            draw = partial(nuclear.draw_package_figures, snapshot)
        else:
            pair = next(r for r in state.multi.cytoplasmic.values() if r.association_id == identity)
            draw = partial(draw_matched_figure, pair.result)

        def write(path):
            path.mkdir()

            def save(stem, figure, **_):
                figure.savefig(path / (stem + ".png"), dpi=300)

            draw(save)
            return sorted(path.iterdir())

        return write

    def bind_association(self, kind, identity, item):
        o = item.option
        path = item.path
        state = self.inventory.state
        entry = dict(name=o.owner, sessions=[s["session_id"] for s in o.metadata["sessions"]],
                     folder=path.as_posix(), files=[(path / f).as_posix() for f in o.files])
        self.associations[identity] = entry
        source = (identity, o.owner)
        if kind == "integrated":
            inputs, graph, options = self.integrated_inputs(identity)
            return partial(self.write_integrated, inputs=inputs, entry=entry, source=source, graph=graph, options=options)

        is_nuclear = o.metadata["modality"] == "Nuclear_Nuclear"
        registry = state.nuclear_pairs.records if is_nuclear else state.multi.cytoplasmic
        pair = next(r for r in registry.values() if r.association_id == identity)
        ref = self.sessions[pair.sessions[0]]
        entry.update(modality=o.metadata["modality"], reference_session_id=pair.sessions[0])
        q = self.q.get(pair.sessions[0])
        evidence = {}
        if is_nuclear:
            snapshot = nuclear.export_snapshot(state, pair, canonical_measurement_sessions=self.measurements)
            provenance, rows, _, _, summary, _, _ = snapshot
            explicit = sum(r["review_status"] not in {"Not reviewed", "Requires review"} for r in rows["reference"])
            densities = summary["reference_density"] or {}
            counts = (summary["reference"]["automatic_counts"]["Matched"], summary["reference"]["reviewed_matched"])
            for view, count in zip(("Automatic", "Reviewed"), counts, strict=True):
                self.densities.append(density_row(ref, "Matched reference nuclei", view, count,
                                                  q if densities else None, association=source, reviewed=explicit,
                                                  density=densities.get(view.lower() + "_per_mm3") if q else None))
            for side, owner in provenance["sessions"].items():
                sid = owner["id"]
                if sid in self.measurements:
                    self.map_measurements(f"nuclear_nuclear_{side}_measurements.csv", identity, sid,
                                          [r["label_id"] for r in rows[side]], "label_id",
                                          constants=dict(association_type="nuclear_nuclear", association_id=identity,
                                                         reference_session_id=pair.sessions[0], target_session_id=pair.sessions[1]))
            writer = partial(nuclear.write_package, snapshot=snapshot, figures=partial(self.embed, identity),
                             metadata=evidence)
            evidence_mapping = dict(format="Nuclear–nuclear pair result", files=dict(
                reference="nuclear_nuclear_reference_objects.csv", target="nuclear_nuclear_target_objects.csv",
                automatic="nuclear_nuclear_reference_objects.csv", candidates="nuclear_nuclear_candidates.csv"),
                metadata_fields=["provenance.algorithm", "provenance.retained_geometry_sha256"])
            members = [f for f in o.files if f.endswith("_objects.csv") or f.endswith("_candidates.csv")]
        else:
            snapshot = matched_quantification.export_snapshot(
                state, pair, allow_unavailable_counting=True, canonical_measurement_sessions=self.measurements
            )
            result, _, _, provenance, totals = snapshot
            evidence.update(provenance=provenance, quantification=totals,
                            retained_voxels=dict(nuclear=dict(result.statistics.nuclear_voxels),
                                                 cytoplasmic=dict(result.statistics.cytoplasmic_voxels)))
            for role, sid in provenance["source_sessions"].items():
                if sid in self.measurements:
                    self.map_measurements(f"{role}_association_measurements.csv", identity, sid,
                                          evidence["retained_voxels"][role], f"{role}_id")
            validated = q if totals["effective_sampling_mm3"] is not None else None
            for view in ("Automatic", "Reviewed"):
                for field, population, units in (
                    ("matched_nuclei", "Matched nuclei", "nuclei/mm³"),
                    ("matched_cytoplasmic_objects", "Unique matched cytoplasmic masks", "masks/mm³"),
                ):
                    key = f"{view.lower()}_{field}"
                    self.densities.append(density_row(ref, population, view, totals[key], validated, association=source,
                                                      reviewed=totals["explicit_reviewed_nuclei"], units=units,
                                                      density=totals[key + "_per_mm3"] if validated else None))
            writer = partial(self.write_matched, snapshot=snapshot, identity=identity)
            self.consolidate(["automatic_associations.csv", "final_associations.csv", "matched_quantification.json"],
                             dict(association_id=identity, table=(path / "assignments.csv").as_posix(),
                                  metadata=["associations", identity, "evidence"],
                                  join_key="nuclear_id", automatic_columns=matched_quantification.AUTOMATIC_COLUMNS,
                                  reviewed_columns=matched_quantification.REVIEW_COLUMNS))
            evidence_mapping = dict(format="Nuclear–cytoplasmic pair result", files=dict(
                rows="assignments.csv", intersections="association_intersections.csv"),
                metadata_fields=["provenance.dependencies", "provenance.executed_measurement_revisions",
                                 "provenance.settings", "provenance.voxel_volume_um3", "retained_voxels"],
                reconstructed="Accepted counts group automatic_target by target ID and include zero for remaining IDs.")
            members = ["assignments.csv", "association_intersections.csv"]
        self.canonical_pairs[identity] = dict(association_id=identity, folder=path.as_posix(), **evidence_mapping)
        entry.update(evidence=_manifest_value(evidence), canonical_evidence=members)
        return partial(self.write_association, writer=writer, entry=entry, evidence=evidence)

    def map_measurements(self, filename, association, session, ids, legacy_id, *, constants=None):
        self.consolidate([filename], dict(association_id=association, session_id=session,
                                         table=self.measurements[session], row_ids=list(map(int, ids)),
                                         published_columns=self.sessions[session]["published_measurement_columns"],
                                         legacy_id_column=legacy_id, constant_columns=constants or {}))

    def embed(self, identity, label, figure):
        stream = BytesIO()
        figure.savefig(stream, format="png", dpi=135)
        self.images.setdefault(identity, []).append((label, b64encode(stream.getbuffer()).decode("ascii")))

    def write_matched(self, path, snapshot, identity):
        path.mkdir()
        matched_quantification.write_package(path, snapshot, compact=True)
        draw_matched_figure(snapshot[0], partial(self.embed, identity))

    @staticmethod
    def write_association(path, writer, entry, evidence):
        writer(path)
        entry["evidence"] = _manifest_value(evidence)
        return sorted(path.iterdir())

    def write_integrated(self, path, inputs, entry, source, graph, options):
        result = multi_quantification.project_evidence(inputs)
        metadata = {}
        multi_export.write_package(path, result, graph, options, figures=partial(self.embed, source[0]),
                                  metadata=metadata, canonical_pairs=self.canonical_pairs)
        for key, component in metadata.items():
            if key.startswith("pair_") and "evidence" in component:
                identity = key.removeprefix("pair_")
                self.metadata["component_evidence"][identity] = _manifest_value(component.pop("evidence"))
                self.canonical_pairs[identity] = component["evidence_source"] = {
                    "metadata": ["component_evidence", identity]
                }
        entry["evidence"] = _manifest_value(metadata)
        entry["modality"] = "Multi-marker"
        ref = self.sessions[result.reference]
        q = self.q.get(result.reference)
        for view, summary in metadata["population_summaries"].items():
            reviewed = sum(all(row[t]["review_status"] not in
                               {None, "Not Reviewed", "Not reviewed", "Requires Review", "Requires review"}
                               for t in result.targets) for row in result.master.values())
            for pattern in summary["patterns"]:
                label = "Integrated pattern · " + " / ".join(pattern["states"])
                self.densities.append(density_row(
                    ref, label, view.title(), pattern["count"], q, association=source, reviewed=reviewed,
                    density=pattern.get("eligible_density_per_mm3") if q else None,
                ))
        return sorted(path.iterdir())

    def write_density(self, path):
        with path.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=DENSITY_COLUMNS)
            writer.writeheader()
            writer.writerows(self.densities)
        return [path]

    def write_report(self, path):
        from .image_export_workspace import _write_scientific_package

        sections = [("Density overview", [
            "The denominator is the reference session’s measured effective sampling volume after ROI, "
            "counting rule and physical Z guards. Review coverage counts current explicit decisions.",
            "Cytoplasmic volume fraction is reported separately in the association results.",
        ])]
        for row in self.densities:
            name = row["reference_session"]
            if row["association"]:
                name += " · " + row["association"]
            sections.append((name, [row["population"] + " · " + row["evidence_view"], density_text(row)]))
        if not self.densities:
            sections[0][1].append("Density is unavailable for the selected outputs.")
        with PdfPages(path, metadata={"Title": "NuCytoSeg compact scientific report"}) as pdf:
            _write_summary_pages(pdf, sections)
            for entry, ns in self.reports:
                entry["report_page"] = pdf.get_pagecount() + 1
                details = {}
                ns["desktop_export"].update(destination=path.parent,
                                            compact_report=(pdf, entry["session_name"], details))
                _write_scientific_package(ns, planned=True)
                entry.update(_manifest_value(details))
        return [path]

    def write_index(self, path):
        path.write_text(render_index(self), encoding="utf-8")
        return [path]


def draw_matched_figure(result, save):
    from .matching_plots import LINK_COUNTS, MatchingPlotData, PROPORTIONS

    figure = Figure(figsize=(10, 4), layout="constrained")
    data = MatchingPlotData(result)
    for axes, graph in zip(figure.subplots(1, 2), (PROPORTIONS, LINK_COUNTS), strict=True):
        data.draw(axes, graph)
    save("automatic_matching_qc", figure)


def density_text(row):
    if row["density"] is None:
        text = "Density unavailable"
    else:
        volume = str(row["effective_sampling_mm3"]).removesuffix(".0")
        density = str(row["density"]).removesuffix(".0")
        text = f"{row['count']} / {volume} mm³ = {density} {row['units']}"
    if row["review_coverage"] is not None:
        text += f" · review {row['review_coverage']} ({row['review_status']})"
    return text


def _link(path, label, fragment=""):
    return f'<a href="{quote(str(path), safe="/")}{fragment}">{escape(str(label))}</a>'


def render_index(package):
    names = {sid: s["session_name"] for sid, s in package.sessions.items()}
    anchors = {identity: f"association-{i}" for i, identity in enumerate(package.associations, 1)}
    entries = []
    for row in package.densities:
        identity = row["association_id"]
        association = (f'<a href="#{anchors[identity]}">{escape(row["association"])}</a>' if identity else "")
        entries.append("<tr>" + "".join(f"<td>{value}</td>" for value in (
            escape(row["reference_session"]), association, escape(row["population"]),
            escape(row["evidence_view"]), escape(density_text(row)),
        )) + "</tr>")
    if not entries:
        entries.append('<tr><td colspan="5">Density is unavailable for the selected outputs.</td></tr>')
    sessions = []
    file_labels = {
        "measurements": "Object measurements", "retained": "Retained labels",
        "counting_roi": "Counting region", "sampling_by_z.csv": "Sampling by Z",
        "marker_intensities.csv": "Marker intensities",
    }
    for sid, session in package.sessions.items():
        counts = " · ".join(f"{session[key]:,} {key}" for key in ("measured", "retained", "excluded")
                            if session[key] is not None)
        links = [_link(path, file_labels[key]) for key, path in session["files"].items()]
        page = session.get("report_page")
        if page:
            links.append(_link(REPORT_PATH, f"Report · page {page}", f"#page={page}"))
        for identity, association in package.associations.items():
            if sid in association["sessions"]:
                links.append(f'<a href="#{anchors[identity]}">{escape(association["name"])}</a>')
        sessions.append(f'<article><h3>{escape(names[sid])}</h3><p class="muted">{escape(session["scientific_role"].title())}'
                        f'{(" · " + counts) if counts else ""}</p><p class="links">{"".join(links)}</p></article>')

    associations = []
    for identity, info in package.associations.items():
        captions = "".join(f'<figure><img loading="lazy" src="data:image/png;base64,{data}" alt="{escape(label)}">'
                           f'<figcaption>{escape(label.replace("_", " "))}</figcaption></figure>'
                           for label, data in package.images.get(identity, ()))
        files = "".join(_link(path, Path(path).name) for path in info["files"])
        if identity in package.occupancy:
            files += _link(package.occupancy[identity][1], "Cytoplasmic volume fraction")
        associations.append(f'<article id="{anchors[identity]}"><h3>{escape(info["name"])}</h3>'
                            f'<p class="links">{files}</p>{captions}</article>')

    for identity, (name, path) in package.occupancy.items():
        if identity not in package.associations:
            associations.append(f'<article><h3>{escape(name)}</h3>'
                                f'<p>{_link(path, "Cytoplasmic volume fraction")}</p></article>')

    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NuCytoSeg · Compact Scientific Export</title>
<style>
:root {{ color: #182c37; background: #f2f6f7; font: 16px system-ui, sans-serif; }}
body {{ margin: 0; }}
header {{ background: #173947; color: #fff; padding: 26px max(4vw, calc((100vw - 1280px)/2)); }}
header h1 {{ margin: 0 0 9px; font-size: clamp(1.55rem, 3vw, 2.25rem); }}
header nav {{ display: flex; gap: 20px; flex-wrap: wrap; }}
header a {{ color: #d1f5ef; }}
main {{ max-width: 1280px; margin: auto; padding: 8px 4vw 48px; }}
h2 {{ margin: 28px 0 10px; }} h3 {{ margin: 0; overflow-wrap: anywhere; }}
p {{ margin: 8px 0 12px; }} p:last-child {{ margin-bottom: 0; }}
a {{ color: #075664; text-underline-offset: .15em; }}
.table {{ overflow-x: auto; border: 1px solid #c9d8db; border-radius: 8px; }}
table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: .9rem; }}
th, td {{ padding: .58rem .7rem; text-align: left; vertical-align: top; }}
th {{ background: #deecee; white-space: nowrap; }}
tr + tr {{ border-top: 1px solid #e1eaec; }}
td:last-child {{ font-variant-numeric: tabular-nums; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 14px; }}
article {{ background: #fff; border: 1px solid #c9d8db; border-radius: 8px; padding: 14px; margin-bottom: 12px; }}
.muted, figcaption {{ color: #465e68; }}
.links {{ display: flex; flex-wrap: wrap; gap: 7px 16px; }}
figure {{ display: inline-block; width: min(100%, 760px); margin: 12px 0 4px; }}
img {{ display: block; width: 100%; height: auto; }}
</style>
<header>
<h1>Compact Scientific Export</h1>
{f"<p>{escape(package.sample)}</p>" if package.sample else ""}
<nav aria-label="Package files">{_link(DENSITY_PATH, "Density CSV")} {_link(REPORT_PATH, "Scientific PDF")}
{_link("export_manifest.json", "Manifest and checksums")}</nav>
</header>
<main>
<section aria-labelledby="density"><h2 id="density">Density overview</h2>
<p>Each density uses the reference session’s measured effective sampling volume. Review coverage counts current explicit decisions.</p>
<div class="table"><table><thead><tr><th>Reference session</th><th>Association</th><th>Population</th>
<th>Evidence</th><th>Count, volume and density</th></tr></thead><tbody>{"".join(entries)}</tbody></table></div>
</section>
{"<section><h2>Sessions</h2><div class='cards'>" + "".join(sessions) + "</div></section>" if sessions else ""}
{"<section><h2>Associations</h2>" + "".join(associations) + "</section>" if associations else ""}
</main>
</html>
"""
