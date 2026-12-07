"""Calibrated TIFF exchange and read-only returned-mask comparison."""
import json
from pathlib import Path

import numpy as np
import tifffile
from qtpy.QtCore import QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import QFileDialog, QMessageBox

from .core import calibrated_label_tiff, file_sha256
from .image_export import export_images

EXCHANGE_KEY = "tiff_exchange"
EXCHANGE_TITLE = "3D Proofreading TIFF Exchange"
FORMAT = "NuCytoSeg 3D Proofreading TIFF Exchange"
FLUORESCENCE = "fluorescence.ome.tif"
MASK = "reference_mask.tif"
MANIFEST = "exchange_manifest.json"
FILES = (FLUORESCENCE, FLUORESCENCE + ".json", MASK, MANIFEST)
LEGACY_KEY = "syglass"
LEGACY_FORMAT = "NuCytoSeg syGlass TIFF exchange"
LEGACY_MASK = "syglass_reference_mask.tif"


def exchange_key(key):
    return EXCHANGE_KEY if key == LEGACY_KEY else key


def validate_exchange_labels(labels):
    if labels.dtype.kind not in "ui" or int(labels.min()) < 0 or int(labels.max()) > 65535:
        raise ValueError("3D Proofreading TIFF Exchange requires IDs in 0…65535. Use exact-ID export for this mask.")


def write_exchange(folder, original, labels, grid, *, fluorescence_source="original working", provenance=None):
    validate_exchange_labels(labels)
    spacing = grid["spacing_zyx_um"]
    if len(original) != len(grid["channels"]) or any(a.shape != labels.shape for a in original):
        raise ValueError("The selected fluorescence and reference mask must share the working ZYX grid.")
    calibrated_label_tiff(folder / MASK, labels, spacing, require_uint16=True, origin=grid.get("translation_zyx_um"))
    export_images(folder / "fluorescence", original, grid["channels"], spacing,
                  origin=grid.get("translation_zyx_um"), provenance=provenance, pixel_type="uint16", file_format="ome")
    record = dict(format=FORMAT, version=1, grid=grid, shape_zyx=list(labels.shape),
                  fluorescence_source=fluorescence_source, processing=provenance or [],
                  mask=MASK, mask_sha256=file_sha256(folder / MASK),
                  fluorescence=FLUORESCENCE,
                  instructions="Import fluorescence and reference mask on the same XYZ grid. Preserve integer IDs "
                               "and export a full-resolution grayscale ZYX mask. Keep the originals for comparison.")
    with (folder / MANIFEST).open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)


def compare(manifest, returned):
    manifest = Path(manifest)
    record = json.loads(manifest.read_text(encoding="utf-8"))
    reference_name = {FORMAT: MASK, LEGACY_FORMAT: LEGACY_MASK}.get(record.get("format"))
    if record.get("version") != 1 or reference_name is None or record.get("mask") != reference_name:
        raise ValueError("Select the exchange manifest from the original TIFF export.")
    reference = manifest.parent / reference_name
    if file_sha256(reference) != record["mask_sha256"]:
        raise ValueError("The reference TIFF differs from the exported mask.")
    shape = tuple(record["shape_zyx"])
    original_ids, returned_ids = set(), set()
    changed = 0
    with tifffile.TiffFile(reference) as first, tifffile.TiffFile(returned) as second:
        for image in (first, second):
            series = image.series[0]
            if (len(image.series) != 1 or series.dtype.kind not in "ui"
                    or series.shape not in (shape, shape[1:] if shape[0] == 1 else shape)
                    or series.axes not in ("ZYX", "QYX", "IYX", "YX")
                    or len(series.pages) != shape[0]):
                raise ValueError("Expected one integer full-resolution grayscale stack on the reference ZYX grid.")
        for a, b in zip(first.series[0].pages, second.series[0].pages, strict=True):
            before, after = a.asarray(), b.asarray()
            if int(after.min()) < 0:
                raise ValueError("Returned labels must be nonnegative integers.")
            changed += int(np.count_nonzero(before != after))
            original_ids.update(map(int, np.unique(before)))
            returned_ids.update(map(int, np.unique(after)))
    return dict(changed_voxels=changed, added_ids=sorted(returned_ids - original_ids - {0}),
                removed_ids=sorted(original_ids - returned_ids - {0}))


def choose_comparison(window):
    from functools import partial
    if not window._project_idle():
        return
    manifest, _ = QFileDialog.getOpenFileName(window, "Select original exchange manifest", "", "JSON (*.json)")
    if not manifest:
        return
    returned, _ = QFileDialog.getOpenFileName(window, "Select returned full-resolution mask", "", "TIFF (*.tif *.tiff)")
    if returned:
        window._start_project_job("compare", Path(manifest).parent, partial(compare, manifest, returned))


def launch_external_project(window):
    path, _ = QFileDialog.getOpenFileName(window, "Open an external project")
    if path and not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
        QMessageBox.warning(window, "External Project", "The OS could not open this file. Check the installed file association.")
