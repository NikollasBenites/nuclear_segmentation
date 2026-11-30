from qtpy.QtCore import Qt
from qtpy.QtTest import QTest
from nuclear_segmentation.mask_review_panel import SyncedIntegerControl
from test_desktop_shell import qapp


def test_integer_slider_exact_and_single_signal(qapp):
    control = SyncedIntegerControl("First tissue Z")
    control.setRange(0, 5003)
    values = []
    control.valueChanged.connect(values.append)
    control.editor.setValue(4097)
    QTest.keyClick(control.slider, Qt.Key.Key_Right)
    assert values == [4097, 4098]
    assert control.editor.value() == control.slider.value() == 4098
    control.setRange(0, 0)
    assert control.value() == control.slider.value() == 0
