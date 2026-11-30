"""OME-NGFF 0.4, Zarr v2. Coarse levels are inspection-only samples."""
from itertools import product
from pathlib import Path
import shutil

import numpy as np

from .core import normalized_chunks_czyx, require_ome_zarr_packages


def _pyramid(group, channels, name, spacing, offset, compressor, *, labels=False):
    shape = channels[0].shape
    if len(shape) != 3 or min(shape) <= 0 or any(vol.shape != shape for vol in channels):
        raise ValueError("Every channel must share the same nonempty ZYX grid.")
    dtype = np.result_type(*[a.dtype for a in channels])
    if labels and (len(channels) != 1 or dtype.kind not in "iu"):
        raise ValueError("Label pyramids require a single integer ZYX volume.")
    axes = [{"name": axis, "type": "space", "unit": "micrometer"} for axis in "zyx"]
    if not labels:
        axes.insert(0, {"name": "c", "type": "channel"})
    datasets = []
    ranges = [[np.inf, -np.inf] for _ in channels]
    for level in range(5):
        step = 2**level
        nz, ny, nx = shape
        spatial = (nz, (ny + step - 1) // step, (nx + step - 1) // step)
        full = (len(channels), *spatial)
        chunks = normalized_chunks_czyx((1, 8, 256, 256), full)
        array = group.create_dataset(str(level), shape=spatial if labels else full,
                                     chunks=chunks[1:] if labels else chunks, dtype=dtype, compressor=compressor)
        for c, volume in enumerate(channels):
            for z, y, x in product(*(range(0, n, k) for n, k in zip(spatial, chunks[1:]))):
                dst = tuple(slice(i, min(n, i + k)) for i, n, k in zip((z, y, x), spatial, chunks[1:]))
                src = (dst[0], *(slice(s.start * step, s.stop * step, step) for s in dst[1:]))
                block = volume[src]
                array[dst if labels else (c, *dst)] = block
                if level == 0 and not labels:
                    if not np.isfinite(block).all():
                        raise ValueError("The fluorescence channel contains nonfinite intensities.")
                    ranges[c][0] = min(ranges[c][0], float(block.min()))
                    ranges[c][1] = max(ranges[c][1], float(block.max()))
        scale = [spacing[0], spacing[1] * step, spacing[2] * step]
        datasets.append(dict(path=str(level), coordinateTransformations=[
            dict(type="scale", scale=scale if labels else [1., *scale]),
            dict(type="translation", translation=list(offset) if labels else [0., *offset])]))
        if max(spatial[1:]) <= (128 if level else 1):
            break
    group.attrs["multiscales"] = [dict(version="0.4", name=name, axes=axes, datasets=datasets,
                                       metadata=dict(method="Nearest-neighbor XY decimation anchored at voxel zero"))]
    return ranges


def write_store(path, channels, names, spacing, offset, masks, provenance):
    zarr, blosc = require_ome_zarr_packages()
    path = Path(path)
    if not len(channels) or len(channels) != len(names) or len(set(names)) != len(names):
        raise ValueError("Channel names and arrays must correspond in acquisition order.")
    if (len(spacing) != 3 or not np.isfinite(spacing).all() or min(spacing) <= 0 or
            len(offset) != 3 or not np.isfinite(offset).all()):
        raise ValueError("Invalid ZYX calibration or translation.")
    path.mkdir(exist_ok=False)
    try:
        root = zarr.open_group(str(path), mode="a")
        compressor = blosc(cname="zstd", clevel=3, shuffle=blosc.BITSHUFFLE)
        ranges = _pyramid(root, channels, path.stem, spacing, offset, compressor)
        root.attrs["omero"] = dict(version="0.4", channels=[
            dict(label=name, color="FFFFFF", active=True, window=dict(min=lo, max=hi, start=lo, end=hi))
            for name, (lo, hi) in zip(names, ranges)])
        root.attrs["nucytoseg"] = provenance
        if masks:
            labels = root.create_group("labels")
            for role, volume in masks.items():
                if volume.shape != channels[0].shape:
                    raise ValueError("Image and label grids differ.")
                group = labels.create_group(role)
                _pyramid(group, [volume], role, spacing, offset, compressor, labels=True)
                group.attrs["image-label"] = {"version": "0.4", "source": {"image": "../../"}}
            labels.attrs["labels"] = list(masks)
    except Exception:
        shutil.rmtree(path)
        raise


def open_levels(path, group=None):
    """Open array handles for bounded slicing or lazy visualization."""
    zarr, _ = require_ome_zarr_packages()
    root = zarr.open_group(str(path), mode="r")
    image = root[group] if group else root
    meta, = image.attrs["multiscales"]
    if meta.get("version") != "0.4":
        raise ValueError("Expected an NGFF 0.4 image.")
    return [image[d["path"]] for d in meta["datasets"]], meta
