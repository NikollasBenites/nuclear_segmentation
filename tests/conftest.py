"""Supply default choices for desktop regression dialogs."""
import itertools
import pytest


@pytest.fixture(autouse=True)
def discard_unsaved_project_by_default(monkeypatch):
    from nuclear_segmentation.desktop_window import DesktopWindow
    monkeypatch.setattr(DesktopWindow, "_ask_project_changes", lambda self: "discard")


@pytest.fixture(autouse=True)
def approve_export_name(monkeypatch):
    from qtpy.QtWidgets import QDialog, QLineEdit
    original = QDialog.exec_
    serial = itertools.count()
    def execute(dialog):
        if dialog.windowTitle() == 'Review export folder name':
            field = dialog.findChild(QLineEdit)
            field.setText('test_export_' + str(next(serial)))
            return QDialog.Accepted
        return original(dialog)
    monkeypatch.setattr(QDialog, 'exec_', execute)


@pytest.fixture(autouse=True)
def approve_shared_spatial_change(monkeypatch):
    from qtpy.QtWidgets import QMessageBox

    original = QMessageBox.question

    def answer(parent, title, *args):
        if title == "Change Association Pair?":
            return QMessageBox.StandardButton.Yes
        if title in {"Apply Working Crop", "Reset Working Crop", "Apply Voxel Calibration",
                     "Apply Shared Z Correction", "Reset Shared Z Correction"}:
            return QMessageBox.StandardButton.Apply
        return original(parent, title, *args)

    monkeypatch.setattr(QMessageBox, "question", answer)
