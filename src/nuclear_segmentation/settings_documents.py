"""Portable JSON settings with explicit preview and atomic file replacement."""
import difflib
import json
from pathlib import Path

from qtpy.QtCore import QIODevice, QSaveFile
from qtpy.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QVBoxLayout


def formatted(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def transfer(parent, title, save, capture, validate, apply, *, transform=None):
    try:
        before = capture()
        if save:
            path, _ = QFileDialog.getSaveFileName(parent, f"Save {title}", "", "JSON (*.json)")
            if path:
                data = (formatted(before) + "\n").encode()
                out = QSaveFile(path)
                if not out.open(QIODevice.OpenModeFlag.WriteOnly) or out.write(data) != len(data) or not out.commit():
                    raise OSError(out.errorString())
            return
        path, _ = QFileDialog.getOpenFileName(parent, f"Load {title}", "", "JSON (*.json)")
        if not path:
            return
        proposal = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(proposal, dict):
            raise ValueError("Expected a JSON settings object.")
        if transform is not None:
            proposal = transform(proposal)
        validate(proposal)
        before = capture()
        diff = "\n".join(difflib.unified_diff(formatted(before).splitlines(), formatted(proposal).splitlines(),
                                              fromfile="Current controls", tofile="Proposed controls", lineterm=""))
        dialog = QDialog(parent)
        dialog.setWindowTitle(f"Preview {title}")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Apply these settings to the pending controls?"))
        text = QPlainTextEdit(diff or "Settings already match.")
        text.setReadOnly(True)
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(640, 500)
        if dialog.exec():
            if before != capture():
                raise ValueError("The controls changed during preview. Open the settings file again.")
            apply(proposal)
    except (KeyError, ValueError, TypeError, IndexError, OSError, OverflowError) as error:
        QMessageBox.warning(parent, title, str(error))
