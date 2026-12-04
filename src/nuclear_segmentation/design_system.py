"""Semantic tokens and styles for the application-owned Qt interface."""
from dataclasses import dataclass
from pathlib import Path

from qtpy.QtGui import QColor, QFontDatabase, QPalette
from qtpy.QtWidgets import QApplication

BASE_POINTS = (13, 14)
DEFAULT_POINTS = 14
SPACE = 8
SECTION_SPACE = 16
RADIUS = 7
BUTTON_ICON = 19
TOOLBAR_ICON = 23


@dataclass(frozen=True)
class Colors:
    background: str
    surface: str
    raised: str
    field: str
    line: str
    text: str
    muted: str
    accent: str
    highlight: str
    information: str
    analysis: str
    success: str
    warning: str
    destructive: str
    neutral: str
    viewer: str
    on_accent: str
    interactive: str
    interactive_hover: str
    interactive_pressed: str
    interactive_border: str

    @property
    def control_border(self):
        return blend(self.muted, self.line, .70)

    @property
    def hover(self):
        return blend(self.text, self.raised, .08)

    @property
    def pressed(self):
        return blend(self.text, self.raised, .16)

    @property
    def selection(self):
        return blend(self.highlight, self.raised, .12)

    @property
    def disabled(self):
        return blend(self.muted, self.surface, .76)


THEMES = {
    "Dark": Colors("#10161D", "#19232D", "#202D39", "#25333F", "#344653",
                   "#E8EEF4", "#A0B2C3", "#22B8CF", "#FB923C", "#60A5FA",
                   "#A78BFA", "#34D399", "#FDE047", "#FB7185", "#94A3B8",
                   "#000000", "#10161D", "#29465D", "#365A74", "#20394D", "#527C9B"),
    "Light": Colors("#F3F5F8", "#FFFFFF", "#F9FAFC", "#E9EEF3", "#CDD6DF",
                    "#17232F", "#526477", "#087F91", "#C2410C", "#2563EB",
                    "#7C3AED", "#047857", "#8A6508", "#BE123C", "#64748B",
                    "#000000", "#FFFFFF", "#DFEAF4", "#CCDFF0", "#B9D0E4", "#789AB6"),
}


def blend(foreground, background, amount):
    a, b = QColor(foreground), QColor(background)
    return QColor(*(round(x * amount + y * (1 - amount))
                    for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True))).name()


def current_colors():
    app = QApplication.instance()
    return THEMES.get(app.property("nucytosegTheme") if app else None, THEMES["Dark"])


def set_role(widget, name, value):
    """Refresh selectors after a semantic property changes at runtime."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def status_tone(status):
    return {
        "Complete": "success", "Current": "success", "Available": "information",
        "Running": "information", "Outdated": "warning", "Preliminary": "warning", "Partial": "warning",
        "Failed": "destructive", "Requires attention": "destructive",
    }.get(status, "neutral")


def application_font(points):
    native = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if "Inter" in QFontDatabase.families():
        native.setFamilies(["Inter", native.family()])
    native.setPointSize(points)
    return native


def body_points():
    app = QApplication.instance()
    return (app.property("nucytosegPoints") or DEFAULT_POINTS) if app else DEFAULT_POINTS


def style_plot_type(figure):
    body = body_points()
    for axis in figure.axes:
        axis.title.set_fontsize(body)
        axes = [axis.xaxis, axis.yaxis]
        if hasattr(axis, "zaxis"):
            axes.append(axis.zaxis)
        for scale in axes:
            scale.label.set_fontsize(body - 1)
            scale.set_tick_params(labelsize=body - 1)
        if legend := axis.get_legend():
            for text in legend.get_texts():
                text.set_fontsize(body - 1)


def style_plot(figure, colors=None):
    colors = colors or current_colors()
    style_plot_type(figure)
    figure.set_facecolor(colors.surface)
    for axis in figure.axes:
        axis.set_facecolor(colors.raised)
        axis.tick_params(colors=colors.text)
        axis.title.set_color(colors.text)
        axis.xaxis.label.set_color(colors.text)
        axis.yaxis.label.set_color(colors.text)
        for spine in axis.spines.values():
            spine.set_color(colors.muted)
        for grid in (*axis.get_xgridlines(), *axis.get_ygridlines()):
            grid.set_color(colors.muted)
            grid.set_alpha(.24)
        for text in axis.texts:
            if text.get_color() in ("black", "#000000", "white", "#ffffff"):
                text.set_color(colors.text)
        if legend := axis.get_legend():
            frame = legend.get_frame()
            frame.set_facecolor(colors.surface)
            frame.set_edgecolor(colors.line)
            for text in legend.get_texts():
                text.set_color(colors.text)
    for text in figure.texts:
        text.set_color(colors.text)


def apply_theme(window, name, points=DEFAULT_POINTS):
    c = THEMES[name]
    app = QApplication.instance()
    app.setProperty("nucytosegTheme", name)
    app.setProperty("nucytosegPoints", points)
    window.setFont(application_font(points))
    palette = QPalette(window.palette())
    roles = QPalette.ColorRole
    for role, value in (
        (roles.Window, c.surface), (roles.WindowText, c.text), (roles.Text, c.text),
        (roles.ButtonText, c.text), (roles.Button, c.interactive), (roles.Base, c.field),
        (roles.AlternateBase, c.surface), (roles.ToolTipBase, c.field), (roles.ToolTipText, c.text),
        (roles.Highlight, c.selection), (roles.HighlightedText, c.text),
        (roles.PlaceholderText, c.muted), (roles.Link, c.information),
    ):
        palette.setColor(role, QColor(value))
    for role in (roles.Text, roles.ButtonText, roles.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c.disabled))
    window.setPalette(palette)
    window.setStyleSheet(stylesheet(c, points))


def stylesheet(c, points):
    assets = Path(__file__).with_name("icons")
    glyph_suffix = "-dark" if c is THEMES["Dark"] else ""
    secondary = points - 1
    primary_hover = blend(c.on_accent, c.accent, .10 if c is THEMES["Dark"] else .14)
    primary_pressed = blend(c.on_accent, c.accent, .17 if c is THEMES["Dark"] else .20)
    # Lighten dark-theme primaries to maintain contrast with their dark foreground.
    if c is THEMES["Dark"]:
        primary_hover = blend("#FFFFFF", c.accent, .15)
        primary_pressed = blend("#FFFFFF", c.accent, .25)
    tones = "".join(
        f'[tone="{tone}"] {{ color: {getattr(c, tone)}; }}'
        for tone in ("information", "success", "warning", "destructive", "neutral"))
    return f"""
        QMainWindow, #desktopRoot {{ background: {c.background}; }}
        QDialog {{ font-size: {points}pt; color: {c.text}; }}
        QLabel {{ color: {c.text}; }}
        QDialog, QMenu, QMenuBar, QStatusBar, QDockWidget::title, #applicationHeader,
        #workflowNavigation, #workflowStages, #contextContainer, #contextViewport,
        QScrollArea, QTabWidget::pane {{ background: {c.surface}; }}
        #applicationHeader, #contextPanelHeader, #workflowStages {{ border-bottom: 1px solid {c.line}; }}
        #welcomeTitle, #applicationName, #contextHeading {{ font-size: 18pt; font-weight: 600; }}
        #welcomeTitle, #applicationName {{ color: {c.accent}; }}
        #panelTitle, #navigationBrand, #sectionTitle {{ font-size: 15pt; font-weight: 600; }}
        #headerWorkflow, #applicationSubtitle, #panelKicker, #metricCaption, #secondaryText, QStatusBar {{
            color: {c.muted}; font-size: {secondary}pt;
        }}
        #projectSection, #selectedMaskPanel, QHeaderView::section {{ background: {c.raised}; }}
        QPushButton, QToolButton, QTabBar::tab {{
            background: {c.interactive}; color: {c.text}; border: 1px solid {c.interactive_border};
            border-radius: {RADIUS}px; padding: 5px 8px; min-height: 24px; icon-size: {BUTTON_ICON}px;
        }}
        QPushButton:hover, QToolButton:hover, QTabBar::tab:hover {{
            background: {c.interactive_hover}; border-color: {c.interactive_border};
        }}
        QPushButton:pressed, QToolButton:pressed {{ background: {c.interactive_pressed}; }}
        QToolButton:checked, QPushButton:checked, QTabBar::tab:selected {{
            background: {c.selection}; border-color: {c.highlight};
        }}
        QPushButton#associationOutcomeButton {{ font-size: {secondary}pt; padding: 2px 7px; min-height: 20px; }}
        QLabel#associationOutcomeLabel {{ font-size: {secondary}pt; }}
        QPushButton#exportCategory {{ padding: 0; }}
        QLabel#exportCategoryTitle, QLabel#exportSectionTitle {{ font-weight: 600; }}
        QLabel#exportCategoryDescription {{ color: {c.muted}; font-size: {max(9, points - 3)}pt; }}
        QLabel#exportOutputTitle {{ font-size: {points}pt; font-weight: 600; }}
        QPushButton[priority="inspection"], QToolButton[priority="inspection"] {{
            border-color: {c.highlight}; color: {c.highlight};
        }}
        QPushButton[priority="analysis"] {{ border-color: {c.analysis}; color: {c.analysis}; }}
        QPushButton[priority="destructive"], QToolButton[priority="closeProject"] {{
            border-color: {c.destructive}; color: {c.destructive};
        }}
        #openImageButton, QPushButton[priority="primary"], QToolButton[priority="primary"] {{
            background: {c.accent}; border-color: {c.accent}; color: {c.on_accent}; font-weight: 600;
        }}
        #openImageButton:hover, QPushButton[priority="primary"]:hover, QToolButton[priority="primary"]:hover {{
            background: {primary_hover};
        }}
        #openImageButton:pressed, QPushButton[priority="primary"]:pressed, QToolButton[priority="primary"]:pressed {{
            background: {primary_pressed};
        }}
        QPushButton:disabled, QToolButton:disabled, QPushButton[priority]:disabled,
        QToolButton[priority]:disabled, #openImageButton:disabled {{
            background: {c.surface}; color: {c.disabled}; border-color: {c.line};
        }}
        #collapsibleSectionHeader {{ text-align: left; padding: 4px 7px; font-weight: 600; }}
        #collapsibleSectionHeader:checked {{ background: {c.interactive}; border-color: {c.interactive_border}; }}
        #collapsibleSectionHeader:hover {{ background: {c.interactive_hover}; }}
        #collapsibleSectionHeader:focus {{ border-color: {c.information}; }}
        QToolButton[panelEdge="true"], #viewerToolbar QToolButton {{ padding: 2px; }}
        #workflowStages QToolButton {{ padding: 3px 2px; font-size: {secondary}pt; }}
        #workflowStages QToolButton[tone="success"] {{ border-bottom: 2px solid {c.success}; }}
        #workflowStages QToolButton[tone="warning"] {{ border-bottom: 2px solid {c.warning}; }}
        #workflowStages QToolButton[tone="destructive"] {{ border-bottom: 2px solid {c.destructive}; }}
        #workflowStages QToolButton:checked {{
            color: {c.text}; border: 1px solid {c.highlight}; border-bottom: 3px solid {c.highlight}; font-weight: 600;
        }}
        QComboBox, QAbstractSpinBox, QLineEdit, QPlainTextEdit, QTextEdit, QAbstractItemView {{
            background: {c.field}; color: {c.text}; border: 1px solid {c.control_border};
            border-radius: {RADIUS}px; alternate-background-color: {c.surface};
            selection-background-color: {c.selection}; selection-color: {c.text};
        }}
        QComboBox, QAbstractSpinBox, QLineEdit {{ min-height: 24px; padding: 2px 4px; }}
        QComboBox {{ padding-right: 23px; background: {c.interactive}; border-color: {c.interactive_border}; }}
        QComboBox:hover, QMenu::item:selected {{ background: {c.interactive_hover}; color: {c.text}; }}
        QComboBox:on {{ background: {c.interactive_pressed}; }}
        QMenu {{ background: {c.interactive}; color: {c.text}; border: 1px solid {c.interactive_border}; }}
        QMenu::item:disabled {{ color: {c.disabled}; }}
        QComboBox::drop-down {{ width: 22px; border: 0; }}
        QComboBox::down-arrow {{ image: url("{assets / 'chevron.svg'}"); width: 14px; height: 14px; }}
        QAbstractButton:focus, #workflowStages QToolButton:focus, #openImageButton:focus,
        QPushButton[priority]:focus, QToolButton[priority]:focus,
        QComboBox:focus, QLineEdit:focus, QAbstractSpinBox:focus, QAbstractItemView:focus {{
            border: 1px solid {c.information};
        }}
        QComboBox:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled {{
            background: {c.surface}; color: {c.disabled}; border-color: {c.line};
        }}
        QTableView::item:hover {{ background: {c.interactive_hover}; color: {c.text}; }}
        QTableView::item:selected {{
            background: {blend(c.highlight, c.raised, .22)}; color: {c.text};
            border-bottom: 2px solid {c.highlight};
        }}
        QCheckBox, QRadioButton {{ spacing: {SPACE}px; padding: 3px 1px; border: 1px solid transparent; }}
        #multiAssociationSetup QRadioButton {{ color: {c.text}; }}
        QCheckBox:disabled, QRadioButton:disabled {{ color: {c.disabled}; }}
        QCheckBox::indicator, QRadioButton::indicator,
        QListWidget#multiTargetList::indicator,
        QListWidget#exportChannelList::indicator {{
            width: 17px; height: 17px; background: {c.field}; border: 1px solid {c.control_border}; border-radius: 4px;
        }}
        QRadioButton::indicator {{ border-radius: 9px; }}
        QCheckBox::indicator:hover, QRadioButton::indicator:hover,
        QListWidget#multiTargetList::indicator:hover,
        QListWidget#exportChannelList::indicator:hover {{
            border-color: {c.highlight};
        }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked,
        QListWidget#multiTargetList::indicator:checked,
        QListWidget#exportChannelList::indicator:checked {{
            border-color: {c.highlight}; background: {c.selection};
        }}
        QCheckBox::indicator:checked,
        QListWidget#multiTargetList::indicator:checked,
        QListWidget#exportChannelList::indicator:checked {{
            image: url("{assets / ("check" + glyph_suffix + ".svg")}");
        }}
        QRadioButton::indicator:checked {{ image: url("{assets / ("dot" + glyph_suffix + ".svg")}"); }}
        QListWidget#exportChannelList::indicator:indeterminate {{
            background: {c.selection}; image: url("{assets / ("dot" + glyph_suffix + ".svg")}");
        }}
        QCheckBox::indicator:disabled, QRadioButton::indicator:disabled,
        QListWidget#multiTargetList::indicator:disabled,
        QListWidget#exportChannelList::indicator:disabled {{
            border-color: {c.line};
        }}
        QMenuBar::item:selected, QMenu::item:selected {{ background: {c.selection}; color: {c.text}; }}
        QMenu::item {{ padding: 5px 24px; }}
        QMenu::separator {{ height: 1px; background: {c.line}; margin: 4px 8px; }}
        QToolTip {{ background: {c.field}; color: {c.text}; border: 1px solid {c.control_border}; padding: 5px; }}
        QSplitter::handle {{ background: {c.line}; width: 4px; height: 4px; }}
        QSplitter::handle:hover, QSplitter#layersSplitter::handle:vertical:hover {{ background: {c.highlight}; }}
        QSplitter#layersSplitter::handle:vertical {{ height: 8px; background: {c.line}; }}
        QHeaderView::section {{ color: {c.text}; font-size: {secondary}pt; padding: 5px; border: 1px solid {c.line}; }}
        QTreeView#layerTree::item:selected {{ border-left: 2px solid {c.highlight}; }}
        QScrollBar:vertical {{ background: {c.surface}; width: 13px; margin: 0; }}
        QScrollBar:horizontal {{ background: {c.surface}; height: 13px; margin: 0; }}
        QScrollBar::handle {{ background: {c.control_border}; border: 2px solid {c.surface}; border-radius: 6px; min-height: 22px; min-width: 22px; }}
        QScrollBar::handle:hover {{ background: {c.muted}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
        QProgressBar {{ color: {c.text}; background: {c.field}; border: 1px solid {c.line}; border-radius: 5px; text-align: center; }}
        QProgressBar::chunk {{ background: {blend(c.accent, c.field, .26)}; border-right: 2px solid {c.accent}; }}
        QSlider::groove:horizontal {{ height: 5px; background: {c.control_border}; border-radius: 2px; }}
        QSlider::handle:horizontal {{ width: 16px; margin: -6px 0px; background: {c.accent}; border: 1px solid {c.surface}; border-radius: 8px; }}
        QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {{ background: {c.highlight}; }}
        QSlider::handle:horizontal:disabled {{ background: {c.control_border}; }}
        #metricCard {{ background: {c.raised}; border: 1px solid {c.line}; border-radius: {RADIUS}px; }}
        #metricCard[interactive="true"] {{ background: {c.interactive}; border-color: {c.interactive_border}; }}
        #metricCard[interactive="true"]:hover {{ background: {c.interactive_hover}; border-color: {c.interactive_border}; }}
        #metricCard[interactive="true"]:pressed {{ background: {c.interactive_pressed}; }}
        #metricCard[interactive="true"]:checked {{ background: {c.selection}; border-color: {c.highlight}; }}
        #metricCard[interactive="true"]:focus {{ border-color: {c.information}; }}
        #metricValue {{ font-size: 24pt; font-weight: 600; }}
        #statusIndicator {{ font-weight: 600; }}
        {tones}
    """
