"""Read Cellpose's model registry without constructing a model or downloading weights."""
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from pickletools import genops
from struct import error as StructError
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError


@dataclass(frozen=True)
class ModelAvailability:
    description: str
    available: bool
    file: Path | None = None


def local_file(identifier):
    # Pass exactly the same spelling to Cellpose (including relative paths).
    try:
        return bool(identifier) and Path(identifier).is_file()
    except (OSError, ValueError):
        return False


def is_model_path(identifier):
    return Path(identifier).is_absolute() or "/" in identifier or "\\" in identifier


@dataclass
class ModelCatalog:
    entries: dict[str, ModelAvailability]
    directory: Path | None

    def lookup(self, identifier):
        info = self.entries.get(identifier)
        if info is not None:
            if info.file is not None and not local_file(info.file):
                return ModelAvailability("Unavailable · local model file is missing", False)
            return info
        if local_file(identifier):
            return ModelAvailability("Local file · Cellpose checks compatibility at execution", True)
        if is_model_path(identifier):
            return ModelAvailability("Unavailable · missing local model file. Browse to relink", False)
        return ModelAvailability("Unavailable · this Cellpose installation does not list this model", False)


def _cached_backbone(path):
    """Identify unregistered CP4 checkpoints from metadata, without unpickling any object."""
    try:
        with ZipFile(path) as archive:
            metadata = next((item for item in archive.infolist()
                             if item.filename.rsplit("/", 1)[-1] == "data.pkl"), None)
            if metadata is None or metadata.file_size > 2 * 1024 * 1024:
                return None
            # Cellpose 4 checks W2 in its state dict and uses cls_token to recognize DINO.
            keys = {value for _, value, _ in genops(archive.read(metadata)) if isinstance(value, str)}
    except (OSError, BadZipFile, ValueError, EOFError, OverflowError, RuntimeError, StructError, ZlibError):
        return None
    if {"W2", "encoder.patch_embed.proj.weight", "out.weight"} <= keys:
        return "dino" if "encoder.cls_token" in keys else "sam"
    if "output.2.weight" in keys and "W2" not in keys:
        return "legacy"
    return None


def _dino_supported(models):
    return hasattr(models, "CPDINO") and find_spec("dinov3") is not None


def _local_model(path, models, description, backbone):
    if backbone == "legacy":
        return ModelAvailability("Unavailable · this checkpoint requires an older Cellpose backbone", False, path)
    if backbone == "dino" and not _dino_supported(models):
        return ModelAvailability("Unavailable · DINOv3 is required", False, path)
    return ModelAvailability(description, True, path)


def read_model_catalog(models, version=None, *, include_local_cache=False, selected=None):
    if version and str(version).split(".")[0] != "4":
        raise ValueError(f"NuCytoSeg requires Cellpose 4.x (installed {version}).")
    if not callable(getattr(models, "CellposeModel", None)):
        raise ValueError("This installation does not provide CellposeModel.")
    path = getattr(models, "MODEL_DIR", None)
    directory = Path(path) if path else None
    entries = {}
    for name in getattr(models, "MODEL_NAMES", ()):
        if name.startswith("cpdino") and not _dino_supported(models):
            entries[name] = ModelAvailability("Unavailable · DINOv3 is required", False)
        elif directory is None:
            entries[name] = ModelAvailability("Built-in model · cache location unknown", True)
        elif local_file(directory / name):
            entries[name] = ModelAvailability("Built-in model · cached", True)
        else:
            entries[name] = ModelAvailability("Built-in model · download required on first run", True)
    user_models = getattr(models, "get_user_models", None)
    for name in user_models() if callable(user_models) else ():
        if name and name not in entries and (selected is None or name == selected):
            path = Path(name) if local_file(name) or directory is None else directory / name
            if local_file(path):
                entries[name] = _local_model(path, models, "Registered user model", _cached_backbone(path))
            else:
                entries[name] = ModelAvailability("Unavailable · registered model file is missing", False)
    if include_local_cache and directory and directory.is_dir():
        known = {directory / name for name in entries}
        for path in sorted(directory.iterdir()):
            if path in known or not local_file(path):
                continue
            backbone = _cached_backbone(path)
            if backbone in {"sam", "dino"}:
                entries[str(path.absolute())] = _local_model(path, models, "Local Cellpose 4 checkpoint", backbone)
    if selected and selected not in entries and local_file(selected):
        path = Path(selected)
        entries[selected] = _local_model(path, models, "Local model file", _cached_backbone(path))
    return ModelCatalog(entries, directory)


def discover_models():
    import cellpose
    from cellpose import models

    return read_model_catalog(models, getattr(cellpose, "version", None), include_local_cache=True)
