"""Portable names for project exports. Original source keys remain in the manifest."""
import re
import unicodedata
from pathlib import Path

DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
           *(p + n for p in ("COM", "LPT") for n in "123456789¹²³")}
INVALID = re.compile(r'[<>:"/\\|?*]')


def canonical(value):
    return unicodedata.normalize("NFKC", str(value)).casefold()


def readable(value):
    value = unicodedata.normalize("NFC", value).replace("→", "_to_").replace(" + ", "_and_")
    value = INVALID.sub("_", "".join(ch if ch.isprintable() else "_" for ch in value))
    value = re.sub(r"[\s_·]+", "_", value).strip(" ._")
    value = value.encode("utf-8")[:64].decode("utf-8", "ignore").rstrip(" ._") or "Source"
    if value.split(".")[0].upper() in DEVICES:
        value = "_" + value
    return value


def allocate(requests):
    bases = {key: readable(name) for key, name in requests.items()}
    reserved = {canonical(base) for base in bases.values()}
    used = set()
    result = {}
    for key in sorted(bases):
        base = candidate = bases[key]
        number = 1
        if canonical(base) in used:
            while True:
                number += 1
                candidate = f"{base}_{number:02d}"
                if canonical(candidate) not in reserved and canonical(candidate) not in used:
                    break
        used.add(canonical(candidate))
        result[key] = candidate
    return result


def validate_paths(items):
    files = {}
    folders = set()
    bundles = {}
    shared = set()

    def register(path, directory=False):
        if path.is_absolute() or not path.parts:
            raise ValueError("Invalid relative export path.")
        for part in path.parts:
            if (part in (".", "..") or part != part.rstrip(" .") or INVALID.search(part)
                    or not part.isprintable() or part.split(".")[0].upper() in DEVICES
                    or len(part.encode()) > 255):
                raise ValueError(f"Invalid portable export path: {path}")
        key = canonical(path.as_posix())
        parents = {canonical(p.as_posix()) for p in path.parents if p.parts}
        if key in files or (not directory and key in folders) or parents.intersection(files):
            raise ValueError(f"Two outputs would use the same path: {path}")
        folders.update(parents)
        if directory:
            folders.add(key)
        else:
            files[key] = path

    for name in ("export_manifest.json", ".manifest.tmp"):
        register(Path(name))
    for item in items:
        o = item.option
        if o.reason or item.omitted:
            continue
        key = canonical(item.path.as_posix())
        for root, owner in bundles.items():
            if key == root or key.startswith(root + "/") or root.startswith(key + "/"):
                raise ValueError(f"Overlapping export packages: {owner} and {item.path}")
        if o.bundle:
            if key in folders:
                raise ValueError(f"Overlapping export package: {item.path}")
            bundles[key] = item.path
        register(item.path, o.bundle)
        for member in o.files:
            if Path(member).name != member:
                raise ValueError(f"Invalid package member: {member}")
            register((item.path if o.bundle else item.path.parent) / member)
        if o.classification and item.path.parent not in shared:
            shared.add(item.path.parent)
            register(item.path.parent / "association_class_masks.json")
