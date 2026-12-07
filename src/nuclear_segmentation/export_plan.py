"""Source-bound preview and execution of a new project export package."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
from uuid import uuid4

from .export_naming import canonical, validate_paths
from .core import file_sha256, safe_filename, software_versions
from .stages.export import _export_folder_error
from .syglass_files import EXCHANGE_KEY, exchange_key

CATEGORIES = ("Scientific Results", "Fluorescence Images", "Segmentation & Association Masks", "External Software Exchange")
COMPACT = "Compact Scientific Export"
PRESETS = ("Custom Export", "Scientific Analysis", "3D Proofreading", "Image Processing",
           "Segmentation Masks", "Complete Scientific Archive", COMPACT)


def legacy_marker_key(name, identity):
    """Historical profile key. Never used as a path."""
    clean = "".join(c if c.isprintable() else "_" for c in name)
    clean = safe_filename(clean, 32)
    if clean.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
            *(p + d for p in ("COM", "LPT") for d in "123456789¹²³")}:
        clean = "_" + clean
    return f"{clean}_{sha256(identity.encode()).hexdigest()[:10]}"


@dataclass
class Option:
    key: tuple
    owner: str
    category: str
    title: str
    description: str
    folder: Path
    name: str
    reason: str
    metadata: dict
    revision: tuple
    bind: object = field(repr=False, compare=False)
    recovery: str = ""
    files: tuple = ()  # Known members relative to a package, or sidecars beside a file.
    bundle: bool = False
    classification: tuple = ()
    recovery_owner: str | None = None


@dataclass
class Item:
    option: Option
    path: Path
    omitted: str = ""

    def record(self):
        o = self.option
        return dict(source=list(o.key[:2]), output=o.key[2], source_name=o.owner, title=o.title,
                    category=o.category, path=self.path.as_posix(), **o.metadata)


@dataclass
class Plan:
    project: str
    grid: dict
    items: list
    simple: bool
    preset: str
    skip_empty: bool
    refresh: object = field(default=None, repr=False, compare=False)

    compact_inventory: object = field(default=None, repr=False, compare=False)

    def signature(self):
        return (self.project, self.grid, self.simple, self.preset, self.skip_empty,
                [(i.record(), i.omitted, i.option.reason, i.option.files, i.option.revision) for i in self.items])


def plan(catalog, keys, project, grid, *, simple=False, preset=PRESETS[0], skip_empty=False):
    items = []
    keys = {(kind, owner, exchange_key(output) if kind == "session" else output)
            for kind, owner, output in keys}
    compact = getattr(catalog, "inventory", None) if preset == COMPACT else None
    if preset == COMPACT:
        if compact is None:
            raise ValueError("Compact export requires the project source inventory.")
        from .compact_export import options
        choices = options(compact, keys)
        simple = False
    else:
        choices = catalog
    for key in sorted(keys):
        o = choices.get(key)
        if o is None:
            o = Option(key, "Unavailable " + key[0], "", "Previously selected output", "", Path(), "", "The selected source or output is unavailable.",
                       {}, (), None)
        relative = o.folder / o.name
        if simple and key[-1] != EXCHANGE_KEY:
            relative = Path(o.name)
            if o.classification:
                relative = Path(o.folder.name) / o.name
        omitted = "Empty classification" if skip_empty and o.classification and o.metadata["object_count"] == 0 else ""
        items.append(Item(replace(o, metadata=deepcopy(o.metadata)), relative, omitted))
    if compact is not None:
        from .compact_export import add_package_documents
        items = add_package_documents(items)
    validate_paths(items)
    return Plan(project, grid, items, simple, preset, skip_empty, getattr(catalog, "refresh", None), compact)


def capture(plan, destination, *, ready_only=False):
    """Bind selected providers on the UI thread. The worker receives only published snapshots."""
    if plan.refresh:
        fresh = plan.refresh(plan)
        if fresh.signature() != plan.signature():
            raise ValueError("Scientific inputs or output options changed. Review a fresh preview.")
        plan = fresh
    destination = Path(destination)
    error = _export_folder_error(destination.parent, destination.name)
    if error or not destination.parent.is_dir():
        raise ValueError(error or "Choose an existing parent directory.")
    if any(canonical(p.name) == canonical(destination.name) for p in destination.parent.iterdir()):
        raise ValueError("The export package name already exists in the destination.")
    blocked = next((i.option for i in plan.items if i.option.reason), None)
    if blocked is not None and not ready_only:
        raise ValueError(f"{blocked.owner} · {blocked.title}: {blocked.reason}")
    compact = None
    if plan.compact_inventory is not None:
        from .compact_export import CapturedPackage
        compact = CapturedPackage(plan.compact_inventory, plan.items)
    jobs, skipped = [], []
    groups = defaultdict(list)
    for item in plan.items:
        o = item.option
        if o.reason or item.omitted:
            skipped.append(dict(item.record(), reason=o.reason or item.omitted))
            continue
        if item.path.is_absolute() or ".." in item.path.parts:
            raise ValueError("Invalid package member path.")
        for filename in o.files:
            if Path(filename).name != filename or len(filename.encode("utf-8")) > 255:
                raise ValueError(f"Invalid portable filename for {o.owner}: {filename}")
        if o.classification:
            groups[item.path.parent].append(item)
        else:
            members = None if o.bundle and not o.files else (
                [item.path / f for f in o.files] if o.bundle else [item.path, *(item.path.parent / f for f in o.files)])
            jobs.append((item.path, [item.record()], compact.bind(item) if compact else o.bind(), members))
    for folder, items in groups.items():
        classes = tuple(i.option.classification for i in items)
        jobs.append((folder, [i.record() for i in items], items[0].option.bind(classes),
                     [folder / "association_class_masks.json", *(i.path for i in items)]))
    if compact is not None:
        compact.finish_capture()
        jobs.sort(key=lambda job: job[1][0]["source"][0] == "project")
    if not jobs and (not skipped or any(i.option.reason for i in plan.items)):
        raise ValueError("Select at least one ready output.")
    return ExportJob(destination, plan.project, plan.grid, plan.simple, plan.preset,
                     [i.record() for i in plan.items], jobs, skipped, compact.metadata if compact else None)


@dataclass
class ExportJob:
    destination: Path
    project: str
    grid: dict
    simple: bool
    preset: str
    requested: list
    jobs: list
    skipped: list
    compact_metadata: dict | None = None

    def write(self, progress=lambda message: None):
        root = self.destination
        root.mkdir(exist_ok=False)
        manifest = root / "export_manifest.json"
        record = dict(format="NuCytoSeg project export", version=1, export_id=str(uuid4()),
                      captured_project=self.project, acquisition=self.grid, sample_name=self.grid.get("sample_name"),
                      created_utc=datetime.now(timezone.utc).isoformat(), software=software_versions(),
                      organization="simple" if self.simple else "organized", preset=self.preset,
                      requested=self.requested, skipped=self.skipped, completed=[], failed=[],
                      status="incomplete", checksum_policy="SHA-256 per file including Zarr metadata and chunks.")
        if self.compact_metadata is not None:
            record["compact_science"] = self.compact_metadata
        try:
            record["software"]["NuCytoSeg"] = version("nuclear-segmentation-app")
        except PackageNotFoundError:
            from . import __version__
            record["software"]["NuCytoSeg"] = __version__

        def save():
            temp = root / ".manifest.tmp"
            temp.write_text(json.dumps(record, indent=2, allow_nan=False), encoding="utf-8")
            temp.replace(manifest)

        save()
        for path, rows, writer, expected in self.jobs:
            try:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                progress(f"Writing {rows[0]['source_name']} · {rows[0]['title']}")
                files = writer(target)
                if expected is not None and {f.relative_to(root) for f in files} != set(expected):
                    raise ValueError("The writer’s file inventory differs from the confirmed preview.")
                entries = []
                for f in files:
                    relative = f.relative_to(root)
                    file_type = f.suffix.lower()[1:] or "file"
                    if any(part.endswith(".zarr") for part in relative.parts[:-1]):
                        file_type = "Zarr metadata" if f.name.startswith(".") else "Zarr chunk"
                    entries.append(dict(path=relative.as_posix(), file_type=file_type, bytes=f.stat().st_size,
                                        sha256=file_sha256(f)))
                record["completed"].append(dict(outputs=rows, files=entries))
                save()
            except Exception as error:
                record["failed"].append(dict(outputs=rows, reason=str(error)))
                record["status"] = "failed"
                save()
                raise RuntimeError(f"Export stopped. Inspect the incomplete package at {root}: {error}") from error
        record["status"] = "completed_with_skips" if self.skipped else "completed"
        save()
        return root
