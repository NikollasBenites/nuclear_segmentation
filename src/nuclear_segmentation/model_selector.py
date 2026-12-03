"""An editable Qt model picker with lazy, read-only Cellpose discovery."""
from pathlib import Path

from qtpy.compat import isalive
from qtpy.QtCore import QObject, QRunnable, QSignalBlocker, QThreadPool, Qt, Signal, Slot
from qtpy.QtWidgets import (QComboBox, QCompleter, QFileDialog, QHBoxLayout, QLabel,
                            QPushButton, QStyle, QToolButton, QVBoxLayout, QWidget)

from .cellpose_models import discover_models, is_model_path, local_file
from .combo_popup import configure_completion_popup
from .ui_layout import fit_combo_text


class _DiscoverySignals(QObject):
    finished = Signal(object, str)


class _Discovery(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = _DiscoverySignals()

    def run(self):
        catalog, message = None, ""
        try:
            catalog = discover_models()
        except ImportError as error:
            message = f"Cellpose 4.x and PyTorch are required. {error}"
        except Exception as error:
            message = f"Cellpose model discovery unavailable. {error}"
        try:
            self.signals.finished.emit(catalog, message)
        except RuntimeError:
            # Qt may destroy the sender while discovery finishes during shutdown.
            if isalive(self.signals):
                raise


class ModelSelector(QWidget):
    model_changed = Signal(str)
    availability_changed = Signal()

    def __init__(self, default, parent=None):
        super().__init__(parent)
        self.default = default
        self.catalog = None
        self.error = ""
        self._worker = None
        self._local_choices = {}
        self.unavailable = ""
        self.combo = QComboBox()
        self.combo.setAccessibleName("Cellpose model for next run")
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo.lineEdit().setPlaceholderText("Model name or local file path")
        fit_combo_text(self.combo)
        completer = self.combo.completer()
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        configure_completion_popup(self.combo)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(0)
        self.browse = QPushButton("Browse Local Model…")
        self.browse.clicked.connect(self._browse)
        self.refresh_button = QToolButton()
        self.refresh_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        self.refresh_button.setAccessibleName("Refresh Available Models")
        self.refresh_button.setToolTip("Refresh Available Models")
        self.refresh_button.clicked.connect(self.refresh_models)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.combo)
        buttons = QHBoxLayout()
        buttons.addWidget(self.browse)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        self.combo.currentTextChanged.connect(self._update_status)
        self.combo.currentTextChanged.connect(self.model_changed)
        self.set_identifier(default)

    def showEvent(self, event):
        super().showEvent(event)
        if self.catalog is None and not self.error:
            self.refresh_models()

    def refresh_models(self):
        if self._worker is not None:
            return
        self._worker = _Discovery()
        self.refresh_button.setEnabled(False)
        self._worker.signals.finished.connect(self._discovered)
        self._update_status()
        QThreadPool.globalInstance().start(self._worker)

    @Slot(object, str)
    def _discovered(self, catalog, error):
        if self._worker is None:
            return
        self.catalog, self.error = catalog, error
        self._worker = None
        self.refresh_button.setEnabled(True)
        editor = self.combo.lineEdit()
        cursor = editor.cursorPosition()
        start, length = editor.selectionStart(), editor.selectionLength()
        popup_open = self.combo.view().isVisible()
        if popup_open:
            self.combo.hidePopup()
        self._populate(self.combo.currentText())
        self.availability_changed.emit()
        if start >= 0:
            editor.setSelection(start, length)
        else:
            editor.setCursorPosition(cursor)
        if popup_open and self.combo.isVisible() and self.combo.isEnabled():
            self.combo.showPopup()

    def _availability(self, identifier):
        if self.error:
            return self.error, False
        if self.catalog is not None:
            info = self.catalog.lookup(identifier)
            return info.description, info.available
        if is_model_path(identifier):
            if not local_file(identifier):
                return "Unavailable · local model file is missing", False
        return ("Checking available models…" if self._worker else "Availability has not been checked"), True

    def _description(self, name, status):
        return f"Default · {status}" if name == self.default else status

    def _update_status(self, *_):
        name = self.combo.currentText()
        status, available = self._availability(name)
        self.unavailable = "" if available else status
        self.status.setText(self._description(name, status) if name else "Choose a model or enter a local file path.")
        self.combo.lineEdit().setToolTip(name)

    def _populate(self, selected):
        entries = self.catalog.entries if self.catalog else {}
        names = dict.fromkeys((self.default, *entries, *self._local_choices, selected))
        with QSignalBlocker(self.combo), QSignalBlocker(self.combo.lineEdit()):
            self.combo.clear()
            for name in filter(None, names):
                status, available = self._availability(name)
                self.combo.addItem(name, name)
                item = self.combo.model().item(self.combo.count() - 1)
                description = self._description(name, status)
                item.setToolTip(f"{name}\n{description}")
                item.setAccessibleDescription(description)
                if name == self.default:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                item.setEnabled(available)
            self.combo.setCurrentIndex(self.combo.findData(selected))
            self.combo.setEditText(selected)
        self._update_status()

    def set_identifier(self, identifier):
        selected = identifier if identifier and identifier.strip() else self.default
        changed = self.combo.currentText() != selected
        self._populate(selected)
        # Rebuilding the list is presentation-only. Notify configuration listeners once
        # when an explicit choice or a restored session actually changes the text.
        if changed:
            self.model_changed.emit(selected)

    def dispose(self):
        if self._worker is not None:
            self._worker.signals.finished.disconnect(self._discovered)
            self._worker = None

    def _browse(self):
        selected = self.combo.currentText()
        initial = str(Path(selected).parent) if Path(selected).is_absolute() else ""
        if not initial and self.catalog and self.catalog.directory:
            initial = str(self.catalog.directory)
        path, _ = QFileDialog.getOpenFileName(self, "Browse Local Model", initial, "Cellpose model files (*)")
        if path:
            self._local_choices[path] = None
            self.set_identifier(path)
