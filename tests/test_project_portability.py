import shutil
import numpy as np

from test_native_project import project, save, open_saved, _segment
from nuclear_segmentation import native_project


def test_move_package_and_relative_source_preserves_exact_geometry(project, tmp_path):
    window, app, source, _, warnings = project
    masks = _segment(window)
    directory = tmp_path / "external"
    save(window, app, directory)
    checkpoint = (directory / native_project.CHECKPOINT).read_bytes()
    package = tmp_path / "bundle Ω"
    save(window, app, package, portable=True)
    assert window.project_directory == directory
    assert (directory / native_project.CHECKPOINT).read_bytes() == checkpoint
    moved = tmp_path / "moved"
    moved.mkdir()
    source.rename(moved / source.name)
    directory.rename(moved / directory.name)
    package.rename(moved / package.name)
    for folder, expected in ((directory, moved / source.name), (package, moved / package.name / "assets/acquisition.tif")):
        open_saved(window, app, moved / folder.name)
        assert window.project_state.original_dataset.source_path == expected
        np.testing.assert_array_equal(window.project_state.segmentation_result["edited_masks"], masks)
        assert window.project_state.segmentation_result["masks"].dtype == masks.dtype
    assert not warnings


def test_conflicting_relative_path_falls_back_only_to_verified_acquisition(project, tmp_path):
    window, app, source, _, _ = project
    folder = tmp_path / "original"
    save(window, app, folder)
    relocated = tmp_path / "relocated"
    copied = relocated / "copy"
    shutil.copytree(folder, copied)
    (relocated / source.name).write_bytes(b"Different acquisition with matching filename")
    _, dataset, _, _ = native_project.open_project(copied)
    assert dataset.source_path == source
