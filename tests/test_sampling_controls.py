from qtpy.QtCore import Qt
from qtpy.QtTest import QTest
from nuclear_segmentation.mask_review_panel import SyncedIntegerControl
from test_desktop_shell import qapp, settings, window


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


def test_matching_type_and_slider_at_narrow_and_wide_sizes(window, qapp):
    from nuclear_segmentation.design_system import body_points
    from qtpy.QtWidgets import QLabel
    panel = window.context_panel.mask_review_page
    window.set_workflow("mask_review")
    window.navigation.set_subpage("roi_counting", emit=True)
    for theme, width in (("Dark", 1024), ("Light", 1440)):
        window.set_theme(theme)
        window.resize(width, 680)
        QTest.qWait(30)
        field = panel.first_tissue_z
        assert field.editor.font().pointSizeF() == body_points()
        assert field.findChild(QLabel).font().pointSizeF() == field.editor.font().pointSizeF()
        assert field.slider.width() >= 160
        assert window.context_panel.heading.font().pointSizeF() > field.editor.font().pointSizeF()


def test_mouse_track_and_typed_integer(qapp):
    from qtpy.QtCore import QPoint
    control = SyncedIntegerControl("Plane")
    control.setRange(0, 60)
    control.resize(260, 65)
    control.show()
    qapp.processEvents()
    QTest.mouseClick(control.slider, Qt.MouseButton.LeftButton, pos=QPoint(control.slider.width()-5, control.slider.height()//2))
    assert control.value() == control.slider.value() > 0
    control.editor.selectAll()
    QTest.keyClicks(control.editor, "57")
    QTest.keyClick(control.editor, Qt.Key.Key_Return)
    assert control.slider.value() == control.value() == 57
    control.close()
