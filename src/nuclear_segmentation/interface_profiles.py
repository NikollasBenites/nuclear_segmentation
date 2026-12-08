"""Desktop presentation preferences stored independently of project science."""
from pathlib import Path

from qtpy.QtCore import QObject, QSignalBlocker, Qt, QUrl
from qtpy.QtGui import QDesktopServices
from qtpy.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                            QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                            QToolButton, QVBoxLayout, QWidget)

from .analysis_objectives import MODES, Presentation, saved_mode
from .collapsible_section import CollapsibleSection
from .matching_pair import MatchingSettings
from .design_system import BASE_POINTS, THEMES
from .visual_components import action


def choice(title, items):
    control = QComboBox()
    control.setAccessibleName(title)
    control.setToolTip(title)
    control.addItems(list(items))
    return control


def note(text=""):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class InterfaceProfiles(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.settings = window.workspace_settings.settings
        self.profile = self.settings.value("interface/profile", "Advanced")
        if self.profile not in ("Basic", "Advanced"):
            self.profile = "Advanced"
        self.mode = saved_mode(self.settings)
        self.controls = []
        self.font_controls = []
        self.disclosures = {}
        self._advanced_sections = {}
        self.last_stage = {}
        self.last_subpages = {}

        self.selector = choice("Interface profile", ("Basic", "Advanced"))
        self.selector.setCurrentText(self.profile)
        self.selector.currentTextChanged.connect(self.set_profile)

        self.context_selector = choice("Analysis context", MODES)
        self.context_selector.setCurrentText(self.mode)
        self.context_selector.currentTextChanged.connect(window.set_analysis_mode)

    @property
    def presentation(self):
        return Presentation(self.mode, self.window.project_state.active_session.scientific_role,
                            advanced=self.profile == "Advanced")

    @property
    def scope(self):
        state = self.window.project_state
        owner = (tuple(state.matching_pair.session_id(role) for role in ("nuclear", "cytoplasmic"))
                 if self.presentation.association else state.active_session_id)
        if self.presentation.association and state.nuclear_pairs.modality:
            owner = ("nuclear_nuclear", *state.nuclear_pairs.selected)
        if self.presentation.association and state.multi.modality:
            owner = ("multi_marker", state.multi.selected)
        return (state.session_revision().project_id, self.mode, owner)

    def set_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        self.settings.setValue("interface/context", mode)
        self.sync()

    def set_profile(self, profile):
        if profile not in ("Basic", "Advanced") or profile == self.profile:
            return
        self.disclosures[self.profile] = {key: section.expanded for key, section in self._advanced_sections.items()}
        self.profile = profile
        self.apply_disclosures(profile)
        self.settings.setValue("interface/profile", profile)
        self.sync()
        navigation = self.window.navigation
        subpage = navigation.current_subpage
        presentation = self.presentation
        navigation.apply_presentation(
            presentation, multi=presentation.association and self.window.project_state.multi.modality,
        )
        if navigation.current_subpage != subpage:
            self.window.set_workflow(navigation.current_workflow, transfer_inspection=False)
        else:
            self.window._refresh_progress()

    def bind_disclosures(self):
        keys = {"cellpose_advanced", "automatic", "z_correction_advanced", "provenance",
                "normalization_roi", "candidate_display", "quantification_exclusions",
                "review_visualization", "selected_mask_information", "manual_review_status",
                "scientific_export_assets"}
        self._advanced_sections = {
            section.key: section for region in (self.window.context_panel, self.window.navigation)
            for section in region.findChildren(CollapsibleSection) if section.key in keys
        }
        self.apply_disclosures(self.profile)
        panel = self.window.context_panel.segmentation_page
        panel.configuration_changed.connect(self.refresh_disclosures)
        panel.advanced_section.expanded_changed.connect(self.refresh_disclosures)
        matching = self.window.context_panel.matching_page
        matching.sections["automatic"].expanded_changed.connect(self.refresh_disclosures)
        correction = self.window.context_panel.preprocessing_page.z_correction_panel
        correction.settings_changed.connect(self.refresh_disclosures)
        correction.channel_list.itemSelectionChanged.connect(self.refresh_disclosures)
        correction.advanced_settings.expanded_changed.connect(self.refresh_disclosures)
        self.refresh_disclosures()

    def apply_disclosures(self, profile):
        for key, section in self._advanced_sections.items():
            saved = self.disclosures.get(profile, {}).get(key)
            if saved is None:
                saved = profile == "Advanced" and key in {"automatic", "z_correction_advanced",
                                                           "provenance", "quantification_exclusions"}
            section.set_expanded(saved, emit=False)
        context = self.window.context_panel
        context.segmentation_page.set_advanced_visible(profile == "Advanced")
        context.preprocessing_page.set_normalization_advanced(profile == "Advanced")

    def refresh_disclosures(self, *_):
        panel = self.window.context_panel.segmentation_page
        defaults = panel._defaults
        custom = (
            panel.device.currentData() != "auto" or panel.mode.currentData() != defaults["CELLPOSE_DO_3D"]
            or panel.batch_size.value() != defaults["BATCH_SIZE"]
            or panel.stitch.value() != defaults["CELLPOSE_STITCH_THRESHOLD"]
            or [field.value() for field in panel.flow_smooth] != list(defaults["FLOW3D_SMOOTH"])
            or panel.rescale_enabled.isChecked() or panel.diameter_enabled.isChecked()
            or panel.resample.isChecked() != defaults["CELLPOSE_RESAMPLE"]
        )
        basic = self.profile == "Basic"
        panel.custom_advanced.setVisible(basic and custom and not panel.advanced_section.expanded)
        matching = self.window.context_panel.matching_page
        custom = self.window.project_state.matching_pair.pending_settings != MatchingSettings()
        matching.custom_advanced.setVisible(basic and custom and not matching.sections["automatic"].expanded)
        correction = self.window.context_panel.preprocessing_page.z_correction_panel
        correction.custom_advanced.setVisible(basic and not correction.advanced_settings.expanded
                                              and correction.has_custom_advanced_settings())

    def form(self):
        widget = QWidget()
        layout = QFormLayout(widget)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        profile = choice("Interface profile", ("Basic", "Advanced"))
        theme = choice("Application appearance", THEMES)
        font = choice("Base font size", (f"{points} pt" for points in BASE_POINTS))
        for title, control in (("Interface profile", profile), ("Appearance", theme), ("Base font size", font)):
            layout.addRow(title, control)
        self.controls.append((profile, theme))
        self.font_controls.append(font)
        self.sync()
        profile.currentTextChanged.connect(self.set_profile)
        theme.currentTextChanged.connect(self.window.set_theme)
        font.activated.connect(lambda index: self.window.set_font_points(BASE_POINTS[index]))
        return widget

    def sync(self):
        theme = self.settings.value("appearance/theme", "Dark")
        for combo, value in ((self.context_selector, self.mode), (self.selector, self.profile)):
            with QSignalBlocker(combo):
                combo.setCurrentText(value)
        points = f"{self.window.workspace_settings.font_points()} pt"
        for controls, font in zip(self.controls, self.font_controls, strict=True):
            for combo, value in zip((*controls, font), (self.profile, theme, points), strict=True):
                with QSignalBlocker(combo):
                    combo.setCurrentText(value)

    def preferences(self):
        if not hasattr(self, "dialog"):
            self.dialog = QDialog(self.window)
            self.dialog.setWindowTitle("NuCytoSeg Preferences")
            layout = QVBoxLayout(self.dialog)
            layout.addWidget(self.form())
            reset = action("Restore Default Appearance", "reset")
            reset.clicked.connect(self.window.restore_default_appearance)
            layout.addWidget(reset)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(self.dialog.close)
            layout.addWidget(buttons)
        self.dialog.show()
        self.dialog.raise_()

    def welcome_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.addStretch()
        body = QWidget()
        body.setMaximumWidth(780)
        content = QVBoxLayout(body)
        title = QLabel("NuCytoSeg")
        title.setObjectName("welcomeTitle")
        content.addWidget(title)
        content.addWidget(note("Segmentation and quantitative analysis of calibrated microscopy images"))
        row = QHBoxLayout()
        content.addLayout(row)
        for action in self.window.project_actions[:2]:
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setProperty("priority", "primary" if action is self.window.project_actions[0] else "secondary")
            row.addWidget(button)
        row.addStretch()
        columns = QHBoxLayout()
        content.addLayout(columns)
        columns.addWidget(self.form(), 2)
        recent = QVBoxLayout()
        columns.addLayout(recent, 1)
        recent.addWidget(QLabel("Recent projects"))
        self.recents = QListWidget()
        self.recents.setAccessibleName("Recent native projects")
        self.recents.itemActivated.connect(lambda item: self.window.open_project(item.data(Qt.ItemDataRole.UserRole)))
        recent.addWidget(self.recents)
        self.refresh_recents()
        links = QHBoxLayout()
        content.addLayout(links)
        for title, handler in (("Documentation", self.documentation), ("Preferences", self.preferences), ("About", self.about)):
            button = QPushButton(title)
            button.clicked.connect(handler)
            links.addWidget(button)
        outer.addWidget(body, alignment=Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch()
        return page

    def refresh_recents(self, folder=None):
        paths = self.settings.value("interface/recentProjects", [], type=list)
        paths = [p for p in paths if isinstance(p, str)]
        if folder:
            paths = [str(folder)] + [p for p in paths if p != str(folder)]
            self.settings.setValue("interface/recentProjects", paths[:6])
        self.recents.clear()
        for path in paths[:6]:
            item = QListWidgetItem(Path(path).name)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.recents.addItem(item)
        if not paths:
            item = QListWidgetItem("No recent projects")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.recents.addItem(item)

    def documentation(self):
        QDesktopServices.openUrl(QUrl("https://github.com/NikollasBenites/nuclear_segmentation/blob/feature/nucytoseg-qt6-shell/README.md"))

    def about(self):
        QMessageBox.about(self.window, "About NuCytoSeg",
                          "NuCytoSeg\nCalibrated microscopy segmentation, association review and quantification.\n\nPyQt6 desktop with embedded napari.")
