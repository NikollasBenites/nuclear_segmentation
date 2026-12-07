"""Plan and write the compact scientific package from published project evidence."""
from base64 import b64encode
from copy import deepcopy
import csv
from dataclasses import replace
from html import escape
from io import BytesIO
from math import isfinite
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from . import compartment_metrics, matched_quantification, multi_export, multi_plots
from . import multi_quantification, nuclear_quantification
from .core import safe_key
from .export_plan import Item, Option
from .filtering import calculate_perinuclear_filter_keep
from .image_export_workspace import _write_scientific_package, scientific_namespace
from .stages.export import _write_summary_pages, export_filter_details

SESSION_DEFAULTS = {"measurements", "retained", "counting_roi", "csv", "intensity", "pdf"}
DENSITY_FIELDS = (
    "reference_session_id", "reference_session", "association_id", "association", "population",
    "evidence_view", "count", "effective_volume_mm3", "density", "units", "counting_rule",
    "roi_sha256", "eligible_reference_count", "reviewed_reference_count", "review_coverage",
    "review_status", "counting_status",
)
DENSITY_PATH = Path("01_Scientific_Results/density_summary.csv")
REPORT_PATH = Path("07_Reports/scientific_report.pdf")
INDEX_PATH = Path("START_HERE.html")


def default_selection(options):
    return {
        key for key, option in options.items() if not option.reason and
        ((key[0] == "session" and key[2] in SESSION_DEFAULTS)
         or (key[0] in {"association", "integrated"} and key[2] == "results"))
    }


def csv_rows(path, columns, rows):
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return [path]


def frame_writer(frame, **options):
    def write(path):
        frame.to_csv(path, mode="x", **options)
        return [path]
    return write


def json_values(value):
    if isinstance(value, dict):
        return {k: json_values(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_values(v) for v in value]
    if isinstance(value, (np.ndarray, np.generic)):
        return json_values(value.tolist())
    if isinstance(value, float) and not isfinite(value):
        return None
    return value


def measurement_data(owner):
    f = owner.filtering_result
    properties, settings = f["properties"], f["settings"]
    ids = tuple(map(int, f["retained_ids"]))
    keep = properties.index.to_series().isin(ids)
    if not properties.index.is_unique or int(keep.sum()) != len(ids):
        raise ValueError("The retained object IDs do not match the measurement table.")
    markers = settings.get("perinuclear_filters", {})
    marker_keep = {name: properties[rule["column"]].fillna(0) >= rule["minimum_positive_fraction"]
                   for name, rule in markers.items()}
    combined = (calculate_perinuclear_filter_keep(properties, settings) if markers
                else pd.Series(True, index=properties.index))
    frame, _ = export_filter_details(properties, keep, settings, marker_keep, combined,
                                     safe_key, role=owner.scientific_role)
    common = ["scientific_role", "retained", "exclusion_reasons", "automatic_keep",
              "automatic_failure_reasons", "manual_decision", "manual_reason"]
    frame["scientific_role"] = owner.scientific_role
    columns = [*common, *(column for column in frame if column not in common)]
    frame = frame.reindex(columns=columns)
    background = f.get("background_table")
    record = dict(measured=len(frame), retained=len(ids), excluded=len(frame) - len(ids),
                  retained_ids=ids, published_columns=list(properties.columns),
                  measurement_input=f["measurement_provenance"], filter_settings=settings,
                  segmentation_input=f.get("input_segmentation_provenance"),
                  executed_segmentation=(owner.segmentation_result or {}).get("parameters"),
                  normalization=owner.normalization_configuration,
                  intensity_definitions=f.get("intensity_definitions", ()),
                  perinuclear_definitions=f.get("perinuclear_definitions", ()),
                  background_columns=list(background.columns) if background is not None else [],
                  background_measurements=background.to_dict("records") if background is not None else [],
                  mask_review=(owner.segmentation_result or {}).get("manual_review"))
    return frame, json_values(deepcopy(record))


def sampling_table(q):
    counts = np.asarray(q["roi_plane_counts"])
    _, y, x = q["voxel_spacing_zyx_um"]
    return pd.DataFrame(dict(z_index=np.arange(len(counts)), roi_voxels=counts,
                             area_um2=counts * y * x,
                             included_in_density=q["effective_sampling_planes"]))


def density_row(owner, q, *, population, evidence, count, units="nuclei/mm³", option=None,
                reviewed=None, density=None):
    eligible = q["retained_nuclei_in_roi"] if q else None
    volume = q["roi_effective_volume_mm3"] if q else None
    coverage = None
    if option is None:
        status = "Not applicable"
    elif reviewed is None or eligible is None:
        status = "Unavailable"
    else:
        coverage = f"{reviewed}/{eligible}"
        status = ("No eligible nuclei" if not eligible else "Absent" if not reviewed
                  else "Partial" if reviewed < eligible else "Complete")
    return dict(reference_session_id=owner.session_id, reference_session=owner.display_name,
                association_id=option.metadata["association_id"] if option else None,
                association=option.owner if option else None, population=population, evidence_view=evidence,
                count=count if q else None, effective_volume_mm3=volume, density=density if q else None,
                units=units, counting_rule=q["counting_rule"] if q else None,
                roi_sha256=q["scientific_roi_sha256"] if q else None, eligible_reference_count=eligible,
                reviewed_reference_count=reviewed if q else None, review_coverage=coverage,
                review_status=status, counting_status="Current" if q else "Unavailable")


def matched_rows(owner, q, option, totals):
    return [density_row(owner, q, population=population, evidence=view.title(),
                        count=totals[f"{view}_{key}"], units=units, option=option,
                        reviewed=totals["current_explicit_reviews"], density=totals[f"{view}_{key}_per_mm3"])
            for view in ("automatic", "reviewed")
            for key, population, units in (
                ("matched_nuclei", "Matched nuclei", "nuclei/mm³"),
                ("matched_cytoplasmic_masks", "Unique matched cytoplasmic masks", "masks/mm³"),
            )]


class AssociationArtifacts:
    def __init__(self, standalone):
        self.standalone = standalone
        self.metadata = {}
        self.rasters = []
        self.figure_files = {}

    def figure(self, stem, label, figure, *, vector=True):
        png = BytesIO()
        figure.savefig(png, format="png", dpi=150)
        raw = png.getvalue()
        self.rasters.append((label, b64encode(raw).decode("ascii")))
        if self.standalone:
            self.figure_files[stem + ".png"] = raw
            if vector:
                svg = BytesIO()
                figure.savefig(svg, format="svg")
                self.figure_files[stem + ".svg"] = svg.getvalue()


def association_members(option, canonical_measurements):
    if option.key[0] == "association" and option.metadata["modality"] == "Nuclear_Cytoplasmic":
        return ("assignments.csv", "association_intersections.csv", *(
            f"{role}_association_measurements.csv"
            for role, session in zip(("nuclear", "cytoplasmic"), option.metadata["sessions"], strict=True)
            if session["session_id"] not in canonical_measurements
        ))
    omitted = set()
    if option.key[0] == "association":
        omitted = {f"nuclear_nuclear_{side}_measurements.csv"
                   for side, session in zip(("reference", "target"), option.metadata["sessions"], strict=True)
                   if session["session_id"] in canonical_measurements}
    return tuple(name for name in option.files if name.endswith(".csv") and name not in omitted)


def figure_members(option):
    if option.metadata.get("modality") == "Nuclear_Cytoplasmic":
        return ("classification_proportions.png", "classification_proportions.svg")
    return tuple(name for name in option.files if name.endswith((".png", ".svg")))


def association_writer(inventory, option, q, canonical, pairs, artifacts, rows, manifest):
    state, (_, aid, _) = inventory.state, option.key
    owners = [session["session_id"] for session in option.metadata["sessions"]]
    owner = replace(state.sessions[owners[0]])
    mapping = dict(zip(
        ("reference", "targets") if option.key[0] == "integrated" else
        ("nuclear", "cytoplasmic") if option.metadata["modality"] == "Nuclear_Cytoplasmic" else
        ("reference", "target"),
        (owners[0], owners[1:] if option.key[0] == "integrated" else owners[1]),
        strict=True,
    ))
    entry = dict(option.metadata, source_sessions=mapping)
    manifest[aid] = entry

    if option.key[0] == "integrated":
        selection = state.multi.records[owners[0], tuple(sorted(owners[1:]))]
        inputs = multi_quantification.capture(state, selection)
        graph = selection.display.get("graph", multi_plots.RATES)
        options = {k: deepcopy(v) for k, v in selection.display.items() if k in
                   {"view", "target", "bins", "intensity", "other", "metric", "pattern", "relative", "separate"}}
        options["view"] = options.get("view", "automatic").lower()

        def write(path):
            result = multi_quantification.project_evidence(inputs)
            if not q:
                result.counting = None
            explicit = sum(all(row[target]["review_status"] not in
                               (None, "Not Reviewed", "Not reviewed", "Requires Review", "Requires review")
                               for target in result.targets) for row in result.master.values())
            for view in ("automatic", "reviewed"):
                for pattern in result.summary(view)["patterns"]:
                    rows.append(density_row(owner, q, population=" / ".join(pattern["states"]),
                                            evidence=view.title(), count=pattern["count"], option=option,
                                            reviewed=explicit, density=pattern.get("eligible_density_per_mm3")))
            multi_export.write_package(path, result, graph, options, artifacts=artifacts, component_sources=pairs)
    elif option.metadata["modality"] == "Nuclear_Nuclear":
        pair = state.nuclear_pairs.records[tuple(owners)]
        snapshot = nuclear_quantification.export_snapshot(state, pair, canonical_measurements=canonical)
        _, _, _, _, summary, _, _ = snapshot
        verified = nuclear_quantification.eligible_counting_record(owner, pair.result["reference"]) if q else None
        if not verified:
            summary["reference_density"] = None
        denominator = summary["reference_density"] or {}
        ref = summary["reference"]
        explicit = sum(count for status, count in summary["review_counts_reference"].items()
                       if status not in ("Not reviewed", "Requires review"))
        rows.extend(density_row(owner, verified, population="Matched reference nuclei", evidence=view,
                                count=count, option=option, reviewed=explicit, density=denominator.get(key))
                    for view, count, key in (
                        ("Automatic", ref["automatic_counts"]["Matched"], "automatic_per_mm3"),
                        ("Reviewed", ref["reviewed_matched"], "reviewed_per_mm3")))
        def write(path):
            nuclear_quantification.write_package(path, snapshot, artifacts=artifacts)
    else:
        pair = state.multi.cytoplasmic[tuple(owners)]
        result, decisions, tables, provenance, totals = matched_quantification.export_snapshot(
            state, pair, require_counting=False, canonical_measurements=canonical)
        verified = q if totals["effective_sampling_mm3"] is not None else None
        if not verified:
            provenance.update(counting_rule=None, roi_sha256=None, effective_sampling_planes=[])
            totals = dict(totals, effective_sampling_mm3=None)
            for key in totals:
                if key.endswith("_per_mm3"):
                    totals[key] = None
        entry.update(provenance=provenance, quantification=totals)
        rows.extend(matched_rows(owner, verified, option, totals))
        geometry = None
        if verified:
            target = state.multi.source(owners[1])
            geometry = (target.labels, owner.scientific_roi.copy(), tuple(verified["effective_sampling_planes"]),
                        verified["voxel_spacing_zyx_um"])
        def write(path):
            from .matching_plots import MatchingPlotData, PROPORTIONS
            if geometry is not None:
                entry["cytoplasmic_volume_fraction"] = compartment_metrics.volume_fraction(*geometry)
            path.mkdir()
            matched_quantification.write_package(path, (result, decisions, tables, provenance, totals), compact=True)
            figure = Figure(figsize=(8, 3.5), layout="constrained")
            MatchingPlotData(result).draw(figure.subplots(), PROPORTIONS)
            artifacts.figure("classification_proportions", PROPORTIONS, figure)

    if option.key[0] != "integrated":
        entry["measurement_sources"] = {
            role: dict(path=canonical[sid], session_id=sid, id_column="object_id",
                       select="retained", columns="published_columns",
                       row_order="association object order" if role in ("reference", "target") else "session table order")
            for role, sid in mapping.items() if sid in canonical
        }

    def publish(path):
        write(path)
        entry.update(json_values(artifacts.metadata))
        return sorted(path.iterdir())

    return publish


def density_display(row):
    count = row["count"] if row["count"] is not None else "Unavailable"
    volume = f"{row['effective_volume_mm3']:.8g}" if row["effective_volume_mm3"] is not None else "Unavailable"
    density = (f"{row['density']:,.8g} {row['units']}" if row["density"] is not None else "Unavailable")
    review = " ".join(filter(None, (row["review_coverage"], row["review_status"])))
    return str(count), volume, density, review


def report_writer(path, rows, reports, sessions):
    with PdfPages(path, metadata={"Title": "NuCytoSeg compact scientific report"}) as pdf:
        sections = []
        for row in rows:
            count, volume, density, review = density_display(row)
            source = row["association"] or row["reference_session"]
            sections.append((source, [
                f"{row['evidence_view']} · {row['population']}",
                f"Count {count} | Effective volume (mm³) {volume} | Density {density}",
                f"Review {review} | Counting {row['counting_status']}",
            ]))
        _write_summary_pages(pdf, sections or [("Density", ["No nuclear counting results selected."])],
                             "Density overview")
        for sid, title, namespace in reports:
            session = sessions.setdefault(sid, {})
            if title:
                session["report"] = dict(path=REPORT_PATH.as_posix(), first_page=pdf.get_pagecount() + 1)
            details = {}
            export = namespace["desktop_export"]
            export.update(destination=path.parent, compact=dict(title=title, pdf=pdf, record=details))
            _write_scientific_package(namespace, planned=True)
            session.update(json_values(details))
    return [path]


def index_writer(path, sample, rows, items, owners, sessions, associations, association_records, artifacts):
    def link(relative, title, fragment=""):
        return f'<a href="{quote(str(relative), safe="/")}{fragment}">{escape(title)}</a>'

    def links(entries):
        return "<ul>" + "".join(f"<li>{entry}</li>" for entry in entries) + "</ul>" if entries else ""

    html = ['''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NuCytoSeg · Compact Scientific Export</title>
<style>
:root{color-scheme:light;--ink:#172942;--dim:#4a6073;--line:#d7e2e8;--pale:#edf5f6;--accent:#006861}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f4f7f8;font:16px/1.5 system-ui,sans-serif}
main{max-width:1240px;margin:auto;padding:36px 28px 60px}header{padding:2px 0 16px}
h1,h2,h3,p{margin:0 0 .65rem}h1{font-size:2.35rem;line-height:1.15;color:#102a43}
h2{font-size:1.55rem}h3{font-size:1.12rem}a{color:var(--accent);text-underline-offset:3px}
section{margin:0 0 22px;background:white;padding:22px;border:1px solid var(--line);border-radius:12px}
table{width:100%;border-collapse:collapse;font-size:.9rem}th,td{text-align:left;padding:9px;vertical-align:top}
th{background:var(--pale)}td{border-bottom:1px solid var(--line)}td:nth-child(n+4){font-variant-numeric:tabular-nums}td:nth-child(6){white-space:nowrap}
.scroll{overflow-x:auto;margin-top:16px}ul{margin:.4rem 0 0;padding-left:1.3rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
article{border:1px solid var(--line);padding:16px;border-radius:8px;overflow-wrap:anywhere}
small,.quiet{color:var(--dim)}details{margin-top:.7rem}summary{cursor:pointer}figure{margin:14px 0}
img{max-width:100%;height:auto}.assoc{margin-top:14px}footer{color:var(--dim)}
</style></head><body><main><header><h1>Compact Scientific Export</h1>''',
            f"<p>{escape(sample or 'NuCytoSeg project')}</p></header>",
            "<section><h2>Density overview</h2><p>",
            link(DENSITY_PATH, "Density summary CSV"), " · ", link(REPORT_PATH, "Scientific report PDF"), "</p>"]
    if rows:
        labels = ("Reference / association", "Population", "Evidence", "Count", "Effective volume (mm³)",
                  "Density", "Review coverage")
        html.extend(["<div class=scroll><table><thead><tr>", "".join(f"<th scope=col>{label}</th>" for label in labels),
                     "</tr></thead><tbody>"])
        for row in rows:
            reference = row["association"] or row["reference_session"]
            cells = (reference, row["population"], row["evidence_view"], *density_display(row))
            html.append("<tr>" + "".join(f"<td>{escape(value)}</td>" for value in cells) + "</tr>")
        html.append("</tbody></table></div>")
    else:
        html.append('<p class=quiet>No nuclear counting results selected.</p>')
    html.append("</section>")
    if owners:
        html.append("<section><h2>Sessions</h2><div class=grid>")
        for sid, owner in owners.items():
            session = sessions.get(sid, {})
            counts = (f"{session['measured']} measured · {session['retained']} retained · {session['excluded']} excluded"
                      if "measured" in session else "Measurements unavailable")
            html.append(f"<article><h3>{escape(owner.display_name)}</h3><p><small>"
                        f"{escape(owner.scientific_role.title())} · {counts}</small></p>")
            entries = [link(item.path, item.option.title) for item in items if item.option.key[:2] == ("session", sid)]
            report = session.get("report")
            entries.append(link(REPORT_PATH, "Report section", f"#page={report['first_page']}") if report
                           else link(REPORT_PATH, "Report density overview"))
            entries.extend(f'<a href="#association-{anchor}">{escape(item.option.owner)}</a>'
                           for anchor, item in associations if sid in {
                               source["session_id"] for source in item.option.metadata["sessions"]})
            html.extend([links(entries), "</article>"])
        html.append("</div></section>")
    if associations:
        html.append("<section><h2>Associations</h2>")
        for anchor, item in associations:
            o = item.option
            aid = o.metadata["association_id"]
            html.append(f'<article class=assoc id="association-{anchor}"><h3>{escape(o.owner)}</h3>')
            fraction = association_records[aid].get("cytoplasmic_volume_fraction")
            if fraction:
                html.append(f"<p>Cytoplasmic volume fraction {fraction['volume_fraction']:.6g} · "
                            f"{fraction['occupied_voxels']} occupied voxels / {fraction['sampling_voxels']} sampling voxels</p>")
            html.append(links([link(item.path / member, member) for member in o.files]))
            if artifacts[aid].rasters:
                html.append("<details><summary>Association figures</summary>")
                for label, raster in artifacts[aid].rasters:
                    html.append(f'<figure><img loading="lazy" alt="{escape(label)}" src="data:image/png;base64,{raster}">'
                                f"<figcaption>{escape(label)}</figcaption></figure>")
                html.append("</details>")
            html.append("</article>")
        html.append("</section>")
    html.extend(["<footer>", link("export_manifest.json", "Export manifest and checksums"), "</footer></main></body></html>"])
    path.write_text("".join(html), encoding="utf-8")
    return [path]


def changed_item(item, path, *, title=None, files=(), bundle=False, bind=None):
    option = replace(item.option, folder=path.parent, name=path.name, bundle=bundle, files=files,
                     title=title or item.option.title, bind=bind or item.option.bind)
    return replace(item, option=option, path=path)


def build_items(inventory, items):
    """Resolve the same relative paths and output prerequisites for preview and capture."""
    state = inventory.state
    ready = [item for item in items if not (item.option.reason or item.omitted)]
    if not ready:
        return items, {}
    catalog = inventory.options
    selections = {item.option.key for item in items}
    companions = [catalog["session", i.option.key[1], "measurements"] for i in ready
                  if i.option.key[::2] == ("session", "csv")
                  and ("session", i.option.key[1], "measurements") not in selections]
    companions = [Item(o, o.folder / o.name) for o in companions]
    items = [*items, *companions]
    ready.extend(item for item in companions if not item.option.reason)
    canonical = {item.option.key[1]: (item.path.parent / "object_measurements.csv").as_posix()
                 for item in ready if item.option.key[::2] == ("session", "measurements")}
    all_pairs = {item.option.key[1]: (item.path.parent / "evidence").as_posix()
                 for item in ready if item.option.key[::2] == ("association", "results")}
    selected = {item.option.key for item in items}
    ready_keys = {item.option.key for item in ready}
    owners = {sid: replace(state.sessions[sid]) for sid in state.sessions
              if any(item.option.key[:2] == ("session", sid) for item in ready)}
    verified = {sid: owner.quantification_result for sid, owner in owners.items()
                if owner.scientific_role == "nuclear" and not catalog["session", sid, "csv"].reason}
    session_records, association_records = {}, {}
    manifest = dict(scientific_sessions=session_records, scientific_associations=association_records,
                    consolidated=[], optional_not_selected=[])
    density_rows, pair_rows, reports, artifacts = [], [], [], {}
    compact, extra_figures, association_items = [], [], []
    sampling_sessions = set()

    for item in items:
        option = item.option
        kind, sid, key = option.key
        if option.reason or item.omitted:
            compact.append(item)
            continue
        if kind == "session":
            owner = owners[sid]
            parent = item.path.parent
            if key == "measurements":
                manifest["consolidated"].append(dict(
                    source=list(option.key), members=option.files, canonical=canonical[sid],
                    reconstruction="Use published_columns and object_id in table order. Measurement provenance is in scientific_sessions."))
                def bind(owner=owner):
                    def write(path):
                        frame, metadata = measurement_data(owner)
                        files = frame_writer(frame, index_label="object_id")(path)
                        session_records.setdefault(owner.session_id, {}).update(metadata)
                        return files
                    return write
                item = changed_item(item, Path(canonical[sid]), bind=bind)
            elif key == "retained":
                item = changed_item(item, parent / "retained.tif")
            elif key == "counting_roi":
                item = changed_item(item, parent / "counting_region.tif")
            elif key == "csv":
                sampling_sessions.add(sid)
                manifest["consolidated"].append(dict(
                    source=list(option.key), members=option.files,
                    canonical=dict(objects=canonical.get(sid), sampling=(parent / "sampling_by_z.csv").as_posix(),
                                   scientific_session=sid),
                    object_table_projections={
                        "retained_mask_properties.csv": "retained = True",
                        "excluded_mask_properties.csv": "retained = False",
                        "z_guard_excluded_mask_properties.csv": "excluded_by_z_guard = True",
                        "perinuclear_marker_metrics.csv": "Columns containing _ring_",
                        "manual_mask_review.csv": ["object_id", "manual_decision", "manual_reason", "automatic_keep",
                                                   "automatic_failure_reasons", "excluded_by_z_guard",
                                                   "excluded_by_sampling_roi", "retained"],
                    } if sid in canonical else None))
                def bind(owner=owner):
                    return frame_writer(sampling_table(verified[owner.session_id]), index=False)
                item = changed_item(item, parent / "sampling_by_z.csv", title="Sampling by Z", bind=bind)
            elif key == "intensity":
                def bind(owner=owner):
                    def write(path):
                        table = compartment_metrics.intensity_table(owner.filtering_result)
                        return frame_writer(table.rename(columns={"nuclear_id": "object_id"}), index=False)(path)
                    return write
                item = changed_item(item, parent / "marker_intensities.csv", bind=bind)
            elif key == "pdf":
                reports.append((owner, option))
                manifest["consolidated"].append(dict(source=item.record(), canonical=REPORT_PATH.as_posix()))
                continue
        elif kind in ("association", "integrated") and key in ("results", "partial_results"):
            reference = option.metadata["sessions"][0]["session_id"]
            count_option = catalog["session", reference, "csv"]
            q = None if count_option.reason else state.sessions[reference].quantification_result
            output = AssociationArtifacts((kind, sid, "figures") in ready_keys)
            artifacts[sid] = output
            def bind(option=option, q=q, output=output):
                return association_writer(inventory, option, q, canonical, all_pairs, output, pair_rows, association_records)
            item = changed_item(item, item.path.parent / "evidence", files=association_members(option, canonical),
                                bundle=True, bind=bind)
            manifest["consolidated"].append(dict(
                source=list(option.key), members=[name for name in option.files if name not in item.option.files
                                                   and not name.endswith((".png", ".svg"))],
                canonical=dict(association=sid, evidence=item.path.as_posix(), measurements={
                    source["session_id"]: canonical[source["session_id"]]
                    for source in option.metadata["sessions"] if source["session_id"] in canonical
                })))
            association_items.append((len(association_items) + 1, item))
        elif kind == "association" and key == "occupancy" and sid in all_pairs:
            manifest["consolidated"].append(dict(source=list(option.key), canonical="scientific_associations",
                                                 field="cytoplasmic_volume_fraction"))
            continue
        elif kind in ("association", "integrated") and key == "figures":
            if (kind, sid, "results") not in ready_keys:
                item = replace(item, option=replace(option, reason="Select current association evidence to export its figures."))
            else:
                def bind(sid=sid):
                    def write(path):
                        path.mkdir()
                        for name, encoded in artifacts[sid].figure_files.items():
                            (path / name).write_bytes(encoded)
                        return sorted(path.iterdir())
                    return write
                item = replace(item, option=replace(option, bind=bind))
            extra_figures.append(item)
            continue
        compact.append(item)
    compact.extend(extra_figures)

    for key, option in catalog.items():
        if option.reason or key in selected:
            continue
        if key[0] == "session" and key[2] == "counted" and ("session", key[1], "retained") in ready_keys:
            retained = next(item.path for item in compact if item.option.key == ("session", key[1], "retained"))
            manifest["consolidated"].append(dict(source=list(key), canonical=retained.as_posix()))
            continue
        if key[0] == "association" and key[2] == "occupancy" and key[1] in all_pairs:
            manifest["consolidated"].append(dict(source=list(key), canonical="scientific_associations",
                                                 field="cytoplasmic_volume_fraction"))
            continue
        if (key[0] == "session" and key[2] not in SESSION_DEFAULTS
                or key[0] in ("association", "integrated") and key[2] not in ("results", "partial_results")
                or key[0] == "image"):
            manifest["optional_not_selected"].append(dict(source=list(key[:2]), output=key[2], title=option.title))

    def bind_density():
        for sid, owner in owners.items():
            session = session_records.setdefault(sid, {})
            q = verified.get(sid)
            if owner.filtering_is_current and owner.filtering_result.get("properties") is not None:
                f = owner.filtering_result
                n, retained = len(f["properties"]), len(f["retained_ids"])
                session.update(measured=n, retained=retained, excluded=n - retained)
            session.update(session_id=sid, name=owner.display_name, scientific_role=owner.scientific_role,
                           counting_status="Current" if q else "Unavailable")
            if owner.scientific_role != "nuclear":
                continue
            n = q["retained_nuclei_in_roi"] if q else None
            if q:
                session["counting"] = json_values(deepcopy(q))
            density_rows.append(density_row(owner, q, population="Total eligible nuclei", evidence="Counting",
                                            count=n, density=nuclear_quantification.reference_density(n, q) if q else None))
        def write(path):
            density_rows.extend(pair_rows)
            return csv_rows(path, DENSITY_FIELDS, density_rows)
        return write

    def bind_report():
        namespaces = []
        selected_sections = {owner.session_id: option.owner for owner, option in reports}
        for sid in dict.fromkeys([*selected_sections, *sorted(sampling_sessions)]):
            owner = owners[sid]
            title = selected_sections.get(sid)
            # The published record and active draft checks are also used by the broad writer.
            if inventory.filtering is not None and state.active_session_id == owner.session_id:
                inventory.filtering.validate_roi_layer()
                if not np.array_equal(owner.scientific_roi, np.asarray(inventory.filtering.roi_layer.data) > 0):
                    raise ValueError("Apply the current filters and review the scientific ROI.")
            namespace = scientific_namespace(state, owner, None, ("pdf",) if title else ())
            namespace["mntb_roi"] = namespace["mntb_roi"].copy()
            namespaces.append((sid, title, namespace))
        return lambda path: report_writer(path, density_rows, namespaces, session_records)

    def bind_index():
        sample = inventory.record.get("sample_name")
        linked = [item for item in compact if not (item.option.reason or item.omitted)]
        return lambda path: index_writer(path, sample, density_rows, linked, owners, session_records,
                                         association_items, association_records, artifacts)

    # A ready-only export can still write its core files when an optional provider is pending.
    if any(not (item.option.reason or item.omitted) for item in compact) or reports:
        for key, title, path, bind in (
                ("density_summary", "Density summary", DENSITY_PATH, bind_density),
                ("scientific_report", "Scientific report", REPORT_PATH, bind_report),
                ("index", "Offline index", INDEX_PATH, bind_index)):
            option = Option(("project", inventory.project, key), "Project", "Scientific Results", title, "",
                            path.parent, path.name, "", {}, (), bind)
            compact.append(Item(option, path))
    return compact, manifest
