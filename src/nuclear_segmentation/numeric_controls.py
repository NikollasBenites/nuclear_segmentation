"""Synchronized Qt sliders with exact integer or decimal editors."""
import numpy as np
from qtpy.QtCore import QSignalBlocker, Qt, Signal
from qtpy.QtWidgets import QDoubleSpinBox, QGridLayout, QLabel, QSlider, QSpinBox, QWidget


class SliderEditor(QWidget):
    """A labelled exact editor above a full-width keyboard-operable slider."""

    def build_layout(self, editor, label):
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.editor = editor
        self.editor.setKeyboardTracking(False)
        self.setFocusProxy(editor)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if label:
            title = QLabel(label)
            title.setWordWrap(True)
            title.setBuddy(editor)
            self.slider.setAccessibleName(label)
            editor.setAccessibleName(label)
            layout.addWidget(title, 0, 0)
            layout.addWidget(editor, 0, 1)
            layout.addWidget(self.slider, 1, 0, 1, 2)
        else:
            layout.addWidget(self.slider, 0, 0)
            layout.addWidget(editor, 0, 1)
        layout.setColumnStretch(0, 1)


class SyncedIntegerControl(SliderEditor):
    valueChanged = Signal(int)

    def __init__(self, label, parent=None):
        super().__init__(parent)
        self.build_layout(QSpinBox(), label)
        self.slider.setPageStep(1)
        self.slider.setRange(0, 0)
        self.editor.setRange(0, 0)
        self.slider.valueChanged.connect(self.editor.setValue)
        self.editor.valueChanged.connect(self._edited)

    def _edited(self, value):
        with QSignalBlocker(self.slider):
            self.slider.setValue(value)
        self.valueChanged.emit(value)

    def setRange(self, low, high):
        with QSignalBlocker(self.slider):
            self.slider.setRange(low, high)
        self.editor.setRange(low, high)

    def setValue(self, value):
        self.editor.setValue(value)

    def value(self):
        return self.editor.value()


class SyncedNumericControl(SliderEditor):
    """High-DPI slider plus exact floating-point editor."""

    valueChanged = Signal(float)
    _STEPS = 1000

    def __init__(self, minimum=0.0, maximum=1.0, decimals=4, parent=None, *, label=None):
        super().__init__(parent)
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._syncing = False
        self.build_layout(QDoubleSpinBox(), label)
        self.slider.setRange(0, self._STEPS)
        self.editor.setDecimals(int(decimals))
        self.setRange(minimum, maximum)
        self.slider.valueChanged.connect(self._from_slider)
        self.editor.valueChanged.connect(self._from_editor)

    def setRange(self, minimum, maximum):
        minimum, maximum = float(minimum), float(maximum)
        if not np.isfinite([minimum, maximum]).all() or maximum <= minimum:
            maximum = minimum + 1.0
        value = np.clip(self.value(), minimum, maximum)
        self._minimum, self._maximum = minimum, maximum
        self.editor.setRange(minimum, maximum)
        self.editor.setSingleStep(max((maximum - minimum) / self._STEPS, 10 ** -self.editor.decimals()))
        self.setValue(value)

    def setValue(self, value):
        value = float(np.clip(float(value), self._minimum, self._maximum))
        self._syncing = True
        self.editor.setValue(value)
        position = round((value - self._minimum) / (self._maximum - self._minimum) * self._STEPS)
        self.slider.setValue(position)
        self._syncing = False

    def value(self):
        return float(self.editor.value()) if hasattr(self, "editor") else self._minimum

    def _from_slider(self, position):
        if self._syncing:
            return
        value = self._minimum + (self._maximum - self._minimum) * position / self._STEPS
        self._syncing = True
        self.editor.setValue(value)
        self._syncing = False
        self.valueChanged.emit(self.value())

    def _from_editor(self, value):
        if self._syncing:
            return
        self._syncing = True
        position = round((float(value) - self._minimum) / (self._maximum - self._minimum) * self._STEPS)
        self.slider.setValue(position)
        self._syncing = False
        self.valueChanged.emit(float(value))
