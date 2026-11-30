"""Content-sized Qt popup lists. All geometry is in device-independent pixels."""
from qtpy.QtCore import QEvent, QObject, QRect, QSize, Qt
from qtpy.QtGui import QFontMetrics, QPalette
from qtpy.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QListView, QStyle, QStyledItemDelegate,
                            QStyleOptionMenuItem, QStyleOptionViewItem)


class _PopupRows(QStyledItemDelegate):
    """Use the platform check mark, reserving its column independently of item icons."""
    def __init__(self, combo, view):
        super().__init__(view)
        self.combo = combo
        self.view = view
        self.row_width = 0

    def _gutter(self):
        style = self.view.style()
        return (style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, self.view)
                + 2 * style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, self.view))

    def _options(self, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        return opt

    def text_width(self, opt):
        metrics = QFontMetrics(opt.font, self.view)
        return max((max(metrics.horizontalAdvance(line), metrics.boundingRect(line).width())
                    for line in opt.text.split("\n")), default=0)

    def natural_width(self, option, index):
        opt = self._options(option, index)
        style = self.view.style()
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, opt, self.view) + 1
        width = self.text_width(opt) + 2 * margin
        if not opt.icon.isNull():
            width += opt.decorationSize.width() + 2 * margin
        return self._gutter() + max(width, super().sizeHint(option, index).width())

    def _text_rect(self, opt):
        return self.view.style().subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, self.view)

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        width = self.natural_width(option, index)
        if self.row_width and width > self.row_width:
            opt = self._options(option, index)
            opt.rect = QRect(0, 0, max(1, self.row_width - self._gutter()), hint.height())
            area = self._text_rect(opt)
            height = opt.fontMetrics.boundingRect(0, 0, max(1, area.width() - 4), 0,
                                                  Qt.TextFlag.TextWrapAnywhere, opt.text).height()
            return QSize(self.row_width, max(hint.height(), height + 4))
        return QSize(width, hint.height())

    def paint(self, painter, option, index):
        opt = self._options(option, index)
        style = self.view.style()
        gutter = self._gutter()
        outer = QRect(opt.rect)
        # Paint the native selection background across the check column as well.
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, self.view)
        opt.rect = QStyle.visualRect(opt.direction, outer, outer.adjusted(gutter, 0, 0, 0))
        if self.row_width and self.natural_width(option, index) > self.row_width:
            area = self._text_rect(opt).adjusted(2, 0, -2, 0)
            text, opt.text = opt.text, ""
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, self.view)
            painter.save()
            painter.setFont(opt.font)
            role = QPalette.ColorRole.HighlightedText if opt.state & QStyle.StateFlag.State_Selected else QPalette.ColorRole.Text
            painter.setPen(opt.palette.color(role))
            painter.drawText(area, Qt.TextFlag.TextWrapAnywhere | Qt.AlignmentFlag.AlignVCenter, text)
            painter.restore()
        else:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, self.view)
        selected = (index.data() == self.combo.currentText() if self.combo.isEditable()
                    else index.row() == self.combo.currentIndex())
        if selected:
            mark = QStyleOptionMenuItem()
            mark.initFrom(self.view)
            mark.state = opt.state | QStyle.StateFlag.State_On
            mark.rect = QStyle.visualRect(opt.direction, outer, QRect(outer.x(), outer.y(), gutter, outer.height()))
            mark.checked = True
            style.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorMenuCheckMark, mark, painter, self.view)


class _PopupSizer(QObject):
    def __init__(self, combo, completion=None):
        super().__init__(combo)
        self.combo = combo
        self.completion = completion
        self._sizing = False
        # Keep Qt's editable combo, model, keyboard navigation and platform style.
        # A Qt-managed popup exposes geometry on Cocoa as well as other platforms.
        if completion is None:
            combo.setStyleSheet(combo.styleSheet() + "\nQComboBox { combobox-popup: 0; }")
        self.view = combo.view() if completion is None else completion.popup()
        delegate = self.view.itemDelegate()
        if completion is not None or delegate.metaObject().className() in ("QComboMenuDelegate", "QComboBoxDelegate", "QStyledItemDelegate"):
            self.view.setItemDelegate(_PopupRows(combo, self.view))
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.installEventFilter(self)

    def eventFilter(self, view, event):
        # QCompleter also resets popup geometry as the user types each character.
        update = event.type() == QEvent.Type.Show or (self.completion is not None and view.isVisible()
                 and event.type() in (QEvent.Type.Resize, QEvent.Type.Move))
        if update and not self._sizing:
            self._sizing = True
            try:
                self._fit(view)
            finally:
                self._sizing = False
        return False

    def _fit(self, view):
        combo = self.combo
        limit = combo.maxVisibleItems()
        if self.completion is not None:
            view.setFont(combo.view().font())
            view.setPalette(combo.view().palette())
            limit = self.completion.maxVisibleItems()
        popup = view.window()
        bounds = combo.screen().availableGeometry()
        style = view.style()
        option = QStyleOptionViewItem()
        option.initFrom(view)
        option.font = view.font()
        option.widget = view
        option.decorationSize = combo.iconSize()
        delegate = view.itemDelegate()
        if isinstance(delegate, _PopupRows):
            delegate.row_width = 0
        width = 0
        model, root = view.model(), view.rootIndex()
        count = model.rowCount(root)
        for row in range(count):
            index = model.index(row, combo.modelColumn(), root)
            width = max(width, delegate.sizeHint(option, index).width())
        frame = popup.frameWidth() + view.frameWidth()
        margins = popup.contentsMargins()
        chrome = max(2 * frame, margins.left() + margins.right(), popup.width() - view.width())
        scrollbar = style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, view)
        if (count > limit or view.verticalScrollBar().maximum() > 0
                or width + chrome > bounds.width()):
            chrome += scrollbar
        target = min(bounds.width(), max(combo.width(), width + chrome))
        if isinstance(delegate, _PopupRows):
            delegate.row_width = max(1, target - chrome) if width + chrome > bounds.width() else 0
        popup.resize(target, min(popup.height(), bounds.height()))
        view.doItemsLayout()
        # Wrapped items can be taller than the initial single-line size hint.
        if width + chrome > bounds.width() and isinstance(view, QListView):
            rows = min(count, limit)
            height = sum(view.sizeHintForRow(i) for i in range(rows)) + 2 * frame
            popup.resize(target, min(bounds.height(), height))
        popup.move(max(bounds.left(), min(popup.x(), bounds.right() - popup.width() + 1)),
                   max(bounds.top(), min(popup.y(), bounds.bottom() - popup.height() + 1)))


def configure_completion_popup(combo):
    combo._nucytoseg_completion = _PopupSizer(combo, combo.completer())


def configure_combo_popup(combo):
    if not hasattr(combo, "_nucytoseg_popup"):
        combo._nucytoseg_popup = _PopupSizer(combo)


class DesktopComboPopups(QObject):
    """Include lazily created channel rows and dialogs without changing closed sizes."""
    def __init__(self, window):
        super().__init__(window)
        QApplication.instance().installEventFilter(self)
        for combo in window.findChildren(QComboBox):
            configure_combo_popup(combo)

    def eventFilter(self, widget, event):
        if isinstance(widget, QComboBox) and event.type() in (QEvent.Type.Polish, QEvent.Type.Show):
            # QWidget.isAncestorOf stops at the dialog/window boundary.
            owner = widget.window()
            while owner is not None and owner is not self.parent():
                owner = owner.parentWidget()
            if owner is not None:
                configure_combo_popup(widget)
        return False

    def dispose(self):
        QApplication.instance().removeEventFilter(self)
