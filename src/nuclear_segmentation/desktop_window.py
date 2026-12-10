"""Independent NuCytoSeg QMainWindow composition."""
from __future__ import annotations

from .display_names import session_label, session_details
from dataclasses import replace
from functools import partial
from pathlib import Path
import logging

from qtpy.QtCore import QSize, QSignalBlocker, Qt, QThread, QTimer
from qtpy.QtGui import QAction, QKeySequence
from qtpy.QtWidgets import (
    QWIDGETSIZE_MAX,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .collapsible_section import CollapsibleSection
from .context_panel import ContextPanel
from .design_system import BASE_POINTS, DEFAULT_POINTS, THEMES, apply_theme
from .crop_workspace import CropWorkspaceController
from .combo_popup import DesktopComboPopups
from .analysis_objectives import ASSOCIATION_ANALYSIS, ASSOCIATION_STAGES, MODES, Presentation, SESSION_ANALYSIS, SESSION_STAGES
from .interface_profiles import InterfaceProfiles
from .image_import import TiffImportWorker, inspect_tiff_catalog
from .metadata_resolution_dialog import MetadataResolutionDialog
from .image_display_panel import ImageDisplayPanel
from .image_preparation_workspace import ImagePreparationController
from .image_export_workspace import ImageExportController
from .import_loading import ImportLoadingDialog
from .layer_panel import LayerPanel
from .legacy_import import import_legacy_analysis
from .lif_import import LifEnumerationWorker, LifImportWorker
from .mask_context_menu import MaskContextMenu
from .mask_selection import MaskSelectionController
from .native_project import WRITABLE_VERSIONS, _manifest, ProjectWorker, open_project, save_project, snapshot_state
from .napari_embedding import DISPLAY_NAME, EmbeddedNapariWidget
from .normalization_workspace import NormalizationController
from .selected_mask_panel import SelectedMaskPanel
from .project_state import ProjectState
from .series_browser import ImageSeriesBrowser
from . import association_checkpoint, multi_checkpoint, nuclear_checkpoint
from .nuclear_panel import NuclearPanel
from .multi_panel import MultiPanel
from .association_panel import AssociationPanel
from .matching_inspection import center_on_voxel, focus_voxel
from .matching_panel import MatchingDisplay
from .matching_navigation import SpatialView
from .session_display import SessionMaskDisplay
from .segmentation_execution import SegmentationController
from .filtering_workspace import FilteringController
from .viewer_toolbar import ViewerToolbar
from .geometry_panel import GeometryPanel
from .results_workspace import GraphWindow, ResultsPreviewButton, ResultsWorkspace
from .workflow_assistant import WorkflowAssistant
from .workflow_recovery import RecoveryControls, WorkflowRecovery
from .workflow_progress import statuses
from .workflow_navigation import WorkflowNavigation
from .ui_layout import ElidedLabel
from .ui_icons import icon
from .workspace_settings import (
    DEFAULT_RESULTS_HEIGHT,
    WorkspaceSettings,
    WorkspaceSnapshot,
    geometry_intersects_screen,
    move_to_available_screen,
)
from .z_correction_workspace import ZCorrectionController


class DesktopWindow(QMainWindow):
    """Independent application shell with Phase 2A project import."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        load_demo: bool = False,
        qt_viewer_factory=None,
        settings=None,
        restore_workspace: bool = True,
        show_welcome: bool = False,
        bioimage_factory=None,
    ):
        super().__init__(parent)
        self.setObjectName("nucytosegDesktopWindow")
        self.setWindowTitle(f"{DISPLAY_NAME} — Scientific Image Analysis")
        self.setMinimumSize(1024, 680)
        self.resize(1440, 900)
        self._closed = False
        self._focus_mode = False
        self._focus_snapshot = None
        self._import_thread = None
        self._import_worker = None
        self._project_job = None
        self._compartment_readout = None
        self._occupancy_layer = None
        self._occupancy_display = None
        self._results_visibility_explicit = False
        self.project_directory = None
        self._project_revision = None
        self._project_version = None
        self.project_dirty = False
        self._pending_import_path: Path | None = None
        self._pending_lif_series = None
        self._loading_dialog = None
        self.import_diagnostics = []
        self._load_after_worker_finished = False
        self._close_when_import_finishes = False
        self._bioimage_factory = bioimage_factory
        self._syncing_channels = False
        self._channel_layer_callbacks = {}
        self.workspace_settings = WorkspaceSettings(settings)
        self.project_state = ProjectState(self)

        self.navigation = WorkflowNavigation()
        self.embedding = EmbeddedNapariWidget(
            load_demo=load_demo,
            qt_viewer_factory=qt_viewer_factory,
            show_controls=False,
        )
        self.viewer_toolbar = ViewerToolbar(self.embedding.viewer)
        viewer_workspace = QWidget()
        viewer_layout = QVBoxLayout(viewer_workspace)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(0)
        viewer_layout.addWidget(self.embedding, 1)
        edge = QHBoxLayout()
        self.navigation_edge_button = ResultsPreviewButton("Tools")
        self.results_collapse_button = ResultsPreviewButton()
        self.results_collapse_button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.context_collapse_button = ResultsPreviewButton("Params")
        for button, title in ((self.navigation_edge_button, "Tools"), (self.results_collapse_button, "Results / Preview"),
                              (self.context_collapse_button, "Parameters")):
            button.setProperty("panelEdge", True)
            button.setText(title)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            if edge.count():
                edge.addStretch()
            edge.addWidget(button)
        viewer_layout.addLayout(edge)
        self.navigation_edge_button.clicked.connect(lambda: self.toggle_navigation_action.toggle())
        self.results_collapse_button.clicked.connect(lambda: self.toggle_results_action.trigger())
        self.context_collapse_button.clicked.connect(lambda: self.toggle_context_action.toggle())
        self._panel_widths = [235, 350]
        self.navigation.collapsed_changed.connect(self._navigation_collapsed)

        self.context_panel = ContextPanel(self.project_state)
        self.context_panel.quantification_page.metrics_requested.connect(self._inspect_metrics)
        self._default_session_settings = self.context_panel.segmentation_page.pending_config()
        self.graph_window = GraphWindow(self)
        self.graph_window.setWindowTitle("NuCytoSeg — Quality Control")
        self.graph_window.resize(1060, 660)
        QVBoxLayout(self.graph_window)
        self.context_panel.show_graphs_button.clicked.connect(lambda: self.results.show_graphs())
        self.context_panel.matching_page.graphs.clicked.connect(self._show_matching_graphs)
        self.context_panel.matching_page.inspection_table_requested.connect(self._show_matching_table)
        self.context_container = self._build_context_container()
        self.mask_selection = MaskSelectionController(self.embedding.viewer, self)
        self.crop_workspace = CropWorkspaceController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.preprocessing_page,
            self,
        )
        self.crop_workspace.confirm_spatial_change = self._confirm_spatial_change
        self.crop_workspace.working_dataset_changed.connect(
            self._display_working_dataset
        )
        self.crop_workspace.working_dataset_changed.connect(
            self.context_panel.segmentation_page.refresh
        )
        self.crop_workspace.status_changed.connect(self.statusBar().showMessage)
        self.normalization = NormalizationController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.preprocessing_page,
            self,
        )
        self.normalization.status_changed.connect(self.statusBar().showMessage)
        self.z_correction = ZCorrectionController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.preprocessing_page.z_correction_panel,
            self,
        )
        self.z_correction.status_changed.connect(self.statusBar().showMessage)
        self.image_preparation = ImagePreparationController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.export_page.image_preparation_panel,
            self,
            correction_panel=self.context_panel.preprocessing_page.z_correction_panel,
        )
        self.image_preparation.status_changed.connect(self.statusBar().showMessage)
        self.image_export = ImageExportController(
            self.project_state,
            self.image_preparation,
            self.context_panel.export_page,
            self.context_panel.preprocessing_page,
            self,
        )
        self.image_export.status_changed.connect(self.statusBar().showMessage)
        self.segmentation = SegmentationController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.segmentation_page,
            conflict_widgets=(
                self.context_panel.project_page,
                self.context_panel.preprocessing_page,
                self.context_panel.export_page,
            ),
            conflict_operations=(
                self.crop_workspace,
                self.normalization,
                self.z_correction,
                self.image_preparation,
                self.image_export,
            ),
            parent=self,
        )
        self.segmentation.status_changed.connect(self.statusBar().showMessage)
        self.context_panel.segmentation_page.mask_review_requested.connect(
            self._show_mask_review
        )
        self.filtering = FilteringController(
            self.embedding.viewer,
            self.project_state,
            self.context_panel.mask_review_page,
            self.context_panel.segmentation_page.scientific_config,
            self,
            conflict_operations=(self.segmentation,),
            initial_sampling=self.context_panel.segmentation_page.initial_sampling,
        )
        self.segmentation.conflict_operations += (self.filtering,)
        self.filtering.conflict_operations += (self.image_export,)
        self.image_export.bind_filtering(self.filtering)
        self.filtering.status_changed.connect(self.statusBar().showMessage)
        self.z_correction.confirm_route_change = self._confirm_z_route_change
        self.project_state.scientific_channels_changed.connect(self.normalization.invalidate)
        self.project_state.calibration_changed.connect(
            lambda spacing, source: self.normalization.invalidate()
        )
        self.project_state.calibration_changed.connect(
            lambda spacing, source: self.z_correction.invalidate_all()
        )
        self.crop_workspace.working_dataset_changed.connect(
            lambda dataset: self.normalization.invalidate()
        )
        self.crop_workspace.working_dataset_changed.connect(
            lambda dataset: self.z_correction.invalidate_all()
        )
        self.crop_workspace.working_dataset_changed.connect(
            lambda dataset: self.image_preparation.invalidate()
        )
        self.project_state.z_correction_changed.connect(self.image_preparation.invalidate)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("workspaceSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.navigation)
        self.splitter.addWidget(viewer_workspace)
        self.splitter.addWidget(self.context_container)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([255, 835, 350])
        self.navigation.workflow_changed.connect(self.set_workflow)
        self.embedding.status_changed.connect(self.statusBar().showMessage)
        self.viewer_toolbar.status_changed.connect(self.statusBar().showMessage)
        self.viewer_toolbar.tool_changed.connect(self.mask_selection.set_tool)
        self.viewer_toolbar.display_about_to_change.connect(
            self.mask_selection.prepare_display_change
        )
        self.viewer_toolbar.display_about_to_change.connect(
            self.crop_workspace.prepare_display_change
        )
        self.viewer_toolbar.display_about_to_change.connect(
            self.normalization.prepare_display_change
        )
        self.mask_selection.status_changed.connect(self.statusBar().showMessage)
        review_panel = self.context_panel.mask_review_page
        self.mask_display = SessionMaskDisplay(self.embedding.viewer, self.project_state, self.mask_selection, self,
                                               ensure_comparison=self.segmentation.ensure_comparison)
        self.matching_display = MatchingDisplay(
            self.embedding.viewer, self.project_state, self.context_panel.matching_page, self.mask_display, self,
        )
        self.matching_display.legend_changed.connect(lambda text: self.navigation.set_legend("matching", text))
        self.mask_display.status.connect(review_panel.set_visualization_status)
        self.mask_display.changed.connect(self._mark_project_dirty)
        self.mask_display.changed.connect(self._release_comparisons)
        self.mask_selection.selection_changed.connect(self.mask_display.selection_changed)
        self.mask_selection.selection_cleared.connect(self.mask_display.selection_cleared)
        self.filtering.display_updated.connect(self._sync_mask_display)
        self.project_state.filtering_result_changed.connect(self.mask_display.check_population)
        self.project_state.segmentation_result_changed.connect(self._sync_mask_display)
        review_panel.population_requested.connect(self.mask_display.show_population)
        self.mask_display.population_changed.connect(review_panel.present_population)
        review_panel.show_raw_requested.connect(lambda: self.mask_display.show("raw"))
        review_panel.show_all_requested.connect(lambda: self.mask_display.show("filtered"))
        review_panel.show_selected_requested.connect(lambda: self.mask_display.show("selected"))
        review_panel.clear_selection_requested.connect(self.mask_selection.clear_selection)
        self.layer_panel.active_layer_changed.connect(self._update_active_layer_status)
        self.context_panel.project_page.load_pending_requested.connect(
            self.load_pending_image
        )
        self.context_panel.project_page.channel_panel.change_requested.connect(
            self._update_channel_configuration
        )
        self.context_panel.project_page.calibration_requested.connect(
            self._apply_manual_calibration
        )
        self.embedding.viewer.dims.events.current_step.connect(self._update_z_status)
        self._create_actions()
        self.geometry_panel = GeometryPanel(self, review_panel)
        self.nuclear_panel = NuclearPanel(self)
        context = self.context_panel
        self.nuclear_page = context._scroll(self.nuclear_panel)
        context.stack.addWidget(self.nuclear_page)
        self.multi_panel = MultiPanel(self)
        self.multi_page = context._scroll(self.multi_panel)
        context.stack.addWidget(self.multi_page)
        self.association_modality = QComboBox()
        self.association_modality.addItems(("Nuclear–Cytoplasmic Association", "Nuclear–Nuclear Association", "Multi-marker Association"))
        self.association_modality.setAccessibleName("Association modality")
        self.association_modality.setToolTip("Select the association workflow for this project.")
        self.association_modality.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        context.layout().insertWidget(0, self.association_modality)
        self.association_modality.currentIndexChanged.connect(self._set_association_modality)
        self.project_state.nuclear_association_changed.connect(self._mark_project_dirty)
        self.project_state.multi_association_changed.connect(self._mark_project_dirty)
        self.image_export.status_changed.connect(self.nuclear_panel.export_note.setText)
        self.association_panel = AssociationPanel(self)
        self.context_panel.association_page.layout().insertWidget(0, self.association_panel)
        self.project_state.association_review_changed.connect(self._mark_project_dirty)
        self.project_state.matching_result_changed.connect(self._mark_project_dirty)
        self.context_panel.matching_page.candidate_explorer.review.clicked.connect(self.geometry_panel.handoff_merge)
        self.context_panel.matching_page.explorer.review.clicked.connect(self.geometry_panel.guided.handoff)
        matching = self.context_panel.matching_page
        matching.cross_correction.clicked.connect(self._inspect_correction)
        matching.edit_selected.clicked.connect(lambda: self.set_workflow("proofreading"))
        matching.review_selected.clicked.connect(lambda: self.set_workflow("association_review"))
        self.association_panel.inspect_automatic.clicked.connect(lambda: self.set_workflow("matching"))
        self.association_panel.edit_geometry.clicked.connect(lambda: self.set_workflow("proofreading"))
        self.mask_context_menu = MaskContextMenu(self)
        self.mask_selection.selection_changed.connect(self._mask_selection_changed)
        self.segmentation.conflict_operations += (self.geometry_panel,)
        self.filtering.conflict_operations += (self.geometry_panel,)
        self._connect_project_actions()
        project_panel = self.context_panel.project_page
        project_panel.session_selected.connect(self._select_session)
        project_panel.session_creation_requested.connect(self._create_session)
        project_panel.session_source_requested.connect(self._change_session_source)
        state = self.project_state
        state.active_session_about_to_change.connect(self._capture_session_controls)
        state.active_session_changed.connect(self._display_active_session)
        state.changed.connect(self._update_session_title)
        state.sessions_changed.connect(self._update_session_title)
        state.active_session_changed.connect(self._update_session_title)
        self.context_panel.project_page.availability_changed.connect(
            self.close_project_action.setEnabled
        )
        self.interface = InterfaceProfiles(self)
        self.interface.bind_disclosures()
        self.assistant_action = QAction("Workflow Assistant", self)
        self.assistant_action.setCheckable(True)
        self.assistant_action.setChecked(self.interface.settings.value("assistant/enabled", False, type=bool))
        self.recovery = WorkflowRecovery(self)
        self.assistant = WorkflowAssistant(self.interface.settings, self.assistant_action, self)
        assistant_row = QHBoxLayout()
        assistant_row.setContentsMargins(0, 0, 0, 0)
        assistant_row.addStretch(1)
        assistant_row.addWidget(self.assistant, 4)
        viewer_layout.insertLayout(0, assistant_row)
        self.recovery_notice = RecoveryControls(self, deferrable=True)
        viewer_layout.insertWidget(1, self.recovery_notice)
        self.assistant_action.toggled.connect(self._refresh_progress)
        root = QWidget()
        root.setObjectName("desktopRoot")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_application_header())
        root_layout.addWidget(self.navigation.stage_bar)
        self.results = ResultsWorkspace(self)
        self.context_panel.quantification_page.show_dashboard.clicked.connect(self._show_dashboard)
        export_panel = self.context_panel.export_page
        export_panel.workspace.bind(self)
        export_panel.return_to_workspace.clicked.connect(
            lambda: self.recovery.return_to_export() if self.recovery.can_return_to_export() else
            self.open_project_export(category=1))
        export_panel.export_object_table.clicked.connect(self.image_export.export_cytoplasmic_measurements)
        export_panel.activate_nuclear.clicked.connect(self.results.dashboard.activate_nuclear)
        self.context_panel.project_page.manage_associations.clicked.connect(self.manage_associations)
        self.context_panel.manage_associations.clicked.connect(self.manage_associations)
        self.context_panel.project_page.manage_sessions.clicked.connect(self.manage_sessions)
        self.context_panel.manage_sessions.clicked.connect(self.manage_sessions)
        state.session_removed.connect(self._session_removed)
        review = self.context_panel.mask_review_page
        review.sampling_edited.connect(self._sampling_edited)
        state.changed.connect(self._load_initial_sampling)
        state.filtering_result_changed.connect(self._load_initial_sampling)
        state.calibration_changed.connect(self._load_initial_sampling)
        self.context_panel.segmentation_page.configuration_changed.connect(self._load_initial_sampling)
        review.boundary_requested.connect(self._assign_viewer_plane)
        review.boundary_changed.connect(self._follow_tissue_boundary)
        self.z_correction.preview_ready.connect(self._show_z_results)
        self.vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        self.vertical_splitter.addWidget(self.splitter)
        self.vertical_splitter.addWidget(self.results)
        self.vertical_splitter.setChildrenCollapsible(False)
        self.vertical_splitter.setStretchFactor(0, 1)
        self.results_height = DEFAULT_RESULTS_HEIGHT
        self.results.hide()
        root_layout.addWidget(self.vertical_splitter, 1)
        self.screens = QStackedWidget()
        self.workspace_page = root
        self.screens.addWidget(root)
        self.welcome = self.interface.welcome_page()
        self.screens.addWidget(self.welcome)
        self.setCentralWidget(self.screens)
        self._sync_edge_buttons()
        self._create_menus()
        self._create_status_widgets()
        self._progress_timer = QTimer(self)
        self._progress_timer.setSingleShot(True)
        self._progress_timer.timeout.connect(self._refresh_progress)
        # Changes to validity and running operations refresh the navigator in place.
        for signal in (state.changed, state.sessions_changed, state.active_session_changed,
                       state.filtering_result_changed, state.segmentation_result_changed,
                       state.quantification_result_changed, state.calibration_changed,
                       state.normalization_changed, state.z_correction_changed,
                       state.matching_result_changed, state.matching_selection_changed, state.nuclear_association_changed,
                       state.association_review_changed, state.multi_association_changed, state.scientific_roi_changed,
                       self.image_preparation.prepared_changed, self.image_preparation.finished,
                       self.context_panel.export_page.scientific_options_changed,
                       state.channels_changed, self.context_panel.mask_review_page.filters_edited,
                       state.inactive_session_validity_changed, state.import_status_changed,
                       self.matching_display.execution.changed, self.nuclear_panel.execution.changed, self.segmentation.status_changed,
                       self.filtering.status_changed, self.image_export.status_changed, self.image_export.finished,
                       self.normalization.status_changed, self.z_correction.status_changed,
                       self.crop_workspace.status_changed):
            signal.connect(self._refresh_progress)
        self.combo_popups = DesktopComboPopups(self)
        self.set_workflow(self.interface.presentation.stages[0])
        self.statusBar().showMessage("NuCytoSeg ready — open an image to begin")
        self.set_theme(self.workspace_settings.settings.value("appearance/theme", "Dark"))
        matching = self.matching_display
        matching.panel.apply_appearance_options(self.workspace_settings.association_appearance())
        matching.appearance_defaults = matching.panel.appearance_options()
        self.pair_appearance.set_expanded(self.workspace_settings.settings.value(
            "appearance/association_expanded", False, type=bool))
        if restore_workspace:
            self.restore_layout()
        if show_welcome and not load_demo:
            self.screens.setCurrentWidget(self.welcome)

    def _show_z_results(self):
        if self.navigation.current_workflow == "preprocessing" and self.navigation.current_subpage == "z_correction":
            self.results.setCurrentWidget(self.results.pages["z_correction"])
            self.toggle_results_action.setChecked(True)

    def _show_matching_table(self, key):
        self.results.setCurrentWidget(self.results.pages[key])
        self.toggle_results_action.setChecked(True)

    def _show_matching_graphs(self):
        self.results.show_graphs(matching=True)

    def _build_context_container(self) -> QWidget:
        container = QWidget()
        container.setObjectName("contextContainer")
        container.setMinimumWidth(320)
        container.setMaximumWidth(540)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QWidget()
        header.setObjectName("contextPanelHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 12, 10, 8)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.context_title = QLabel()
        self.context_title.setObjectName("panelTitle")
        self.context_title.setWordWrap(True)
        titles.addWidget(self.context_title)
        header_layout.addLayout(titles)
        header_layout.addStretch(1)
        layout.addWidget(header)
        self.return_to_association = QPushButton("Return to Association Analysis")
        self.return_to_association.clicked.connect(self._return_from_recovery)
        layout.addWidget(self.return_to_association)
        self.return_to_association.hide()
        self.return_to_multi = QPushButton("Return to Multi-marker")
        self.return_to_multi.clicked.connect(lambda: self.multi_panel.return_to_multi())
        layout.addWidget(self.return_to_multi)
        self.return_to_multi.hide()
        self.return_and_recalculate = QPushButton("Return and Recalculate Association")
        self.return_and_recalculate.clicked.connect(lambda: self.recovery.return_to_association(recalculate=True))
        self.return_and_recalculate.hide()
        layout.addWidget(self.return_and_recalculate)
        self._association_handoff = False
        self._transferring_inspection = False
        self._workflow_scope = None
        layout.addWidget(self.navigation.subpages)
        layout.addWidget(self.context_panel, 1)
        tools = self.navigation.tools
        self.tool_section = CollapsibleSection("viewer_tools", "Viewer tools")
        tool_layout = QVBoxLayout()
        tool_layout.setContentsMargins(2, 2, 2, 2)
        tool_layout.addWidget(self.viewer_toolbar)
        self.tool_section.set_content_layout(tool_layout)
        tools.insertWidget(0, self.tool_section)
        self.layers_section = CollapsibleSection("layers", "Layers")
        self.layer_panel = LayerPanel(self.embedding.viewer)
        layers_layout = QVBoxLayout()
        layers_layout.setContentsMargins(0, 0, 0, 0)
        self.working_mask_status = QLabel()
        self.working_mask_status.setWordWrap(True)
        self.working_mask_status.setAccessibleName("Working mask scientific status")
        layers_layout.addWidget(self.working_mask_status)
        layers_layout.addWidget(self.layer_panel)
        self.layers_section.set_content_layout(layers_layout)
        self.image_display_panel = ImageDisplayPanel(self.embedding.viewer, self.project_state)
        self.selected_mask_panel = SelectedMaskPanel()
        self.pair_appearance = next(section for section in self.context_panel.matching_page.findChildren(CollapsibleSection)
                                    if section.key == "visualization")
        self.pair_appearance.header.setText("Association display")
        self.pair_appearance.set_expanded(False)
        tools.insertWidget(1, self.pair_appearance)
        tools.insertWidget(2, self.navigation.legend)
        self.image_display_panel.section.set_expanded(False)

        inspectors = QWidget()
        lower = QVBoxLayout(inspectors)
        lower.setContentsMargins(0, 0, 0, 0)
        lower.addWidget(self.image_display_panel)
        lower.addWidget(self.selected_mask_panel)
        lower.addStretch(1)
        self.layers_splitter = QSplitter(Qt.Orientation.Vertical)
        self.layers_splitter.setObjectName("layersSplitter")
        self._expanded_layers_split = None
        self._expanded_layers_height = None
        self.layers_splitter.setChildrenCollapsible(False)
        self.layers_splitter.addWidget(self.layers_section)
        self.layers_splitter.addWidget(inspectors)
        self.layers_splitter.setStretchFactor(0, 1)
        self.layers_splitter.setStretchFactor(1, 0)
        self.layers_splitter.handle(1).setToolTip("Drag to resize the Layers list")
        self.layers_splitter.handle(1).setAccessibleName("Resize Layers list")
        tools.addWidget(self.layers_splitter, 1)
        self._default_layers_split = self.layers_splitter.saveState()
        self.layers_section.expanded_changed.connect(self._toggle_layers_height)
        return container

    def _toggle_layers_height(self, _key, expanded):
        if expanded:
            self.layers_section.setMaximumHeight(QWIDGETSIZE_MAX)
            if self._expanded_layers_split is not None:
                self.layers_splitter.restoreState(self._expanded_layers_split)
                self._expanded_layers_split = None
            if self._expanded_layers_height is not None:
                self._set_layers_height(self._expanded_layers_height)
                self._expanded_layers_height = None
        elif self._expanded_layers_split is None:
            self._expanded_layers_split = self.layers_splitter.saveState()
            self._expanded_layers_height = self.layers_splitter.sizes()[0]
            self.layers_section.setMaximumHeight(self.layers_section.header.sizeHint().height())
        self.layers_splitter.handle(1).setEnabled(expanded)

    def _set_layers_height(self, height):
        if height > 0 and self.layers_section.expanded:
            total = sum(self.layers_splitter.sizes())
            self.layers_splitter.setSizes([height, max(0, total - height)])

    def _build_application_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("applicationHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(6)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        name = QLabel("NuCytoSeg")
        name.setObjectName("applicationName")
        subtitle = self.header_project = ElidedLabel("No project open")
        subtitle.setTextFormat(Qt.TextFormat.PlainText)
        subtitle.setMaximumWidth(200)
        subtitle.setObjectName("applicationSubtitle")
        brand.addWidget(name)
        brand.addWidget(subtitle)
        layout.addLayout(brand)


        self.header_context = ElidedLabel()
        self.header_context.setTextFormat(Qt.TextFormat.PlainText)
        self.header_context.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.header_context.setAccessibleName("Effective scientific context")
        context_labels = QVBoxLayout()
        context_labels.setSpacing(0)
        context_labels.addWidget(self.header_context)
        self.header_owner = ElidedLabel()
        self.header_owner.setTextFormat(Qt.TextFormat.PlainText)
        self.header_owner.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.header_owner.setAccessibleName("Session or association pair and source channels")
        context_labels.addWidget(self.header_owner)
        layout.addLayout(context_labels, 1)

        self.session_selector = QComboBox()
        self.session_selector.setAccessibleName("Active segmentation session and scientific role")
        self.session_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.session_selector.setMinimumContentsLength(12)
        self.session_selector.setMaximumWidth(240)
        self.session_selector.activated.connect(self._activate_header_session)
        layout.addWidget(self.session_selector)
        self.new_session_button = QPushButton(icon("plus"), "New Session")
        self.new_session_button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.new_session_button.setToolTip("Create and activate a segmentation session")
        self.new_session_button.clicked.connect(self.context_panel.project_page.new_session_button.click)
        layout.addWidget(self.new_session_button)
        self.rename_session_button = QPushButton(icon("paint"), "")
        self.rename_session_button.setToolTip("Rename selected segmentation session")
        self.rename_session_button.setAccessibleName(self.rename_session_button.toolTip())
        self.rename_session_button.clicked.connect(self.context_panel.project_page.rename_session_button.click)
        layout.addWidget(self.rename_session_button)
        self.manage_sessions_button = QToolButton()
        self.manage_sessions_button.setIcon(icon("sliders"))
        self.manage_sessions_button.setAccessibleName("Manage Segmentation Sessions")
        self.manage_sessions_button.setToolTip("Manage Segmentation Sessions")
        self.manage_sessions_button.clicked.connect(self.manage_sessions)
        layout.addWidget(self.manage_sessions_button)
        layout.addWidget(self.interface.context_selector)
        layout.addWidget(self.interface.selector)
        self.theme_combo = QComboBox()
        self.theme_combo.setAccessibleName("Application appearance")
        self.theme_combo.setToolTip("Application appearance")
        self.theme_combo.addItems(THEMES)
        self.theme_combo.currentTextChanged.connect(self.set_theme)
        layout.addWidget(self.theme_combo)
        for selector in (self.session_selector, self.interface.context_selector,
                         self.interface.selector, self.theme_combo):
            # The popup exposes full labels when compact header fields must shrink.
            selector.setMinimumWidth(72)
        assistant_toggle = QToolButton()
        assistant_toggle.setCheckable(True)
        assistant_toggle.setChecked(self.assistant_action.isChecked())
        assistant_toggle.toggled.connect(self.assistant_action.setChecked)
        self.assistant_action.toggled.connect(assistant_toggle.setChecked)
        assistant_toggle.setIcon(icon("help"))
        assistant_toggle.setAccessibleName("Toggle Workflow Assistant")
        assistant_toggle.setToolTip("Show or hide the Workflow Assistant")
        layout.addWidget(assistant_toggle)
        focus = QToolButton()
        focus.setIconSize(QSize(22, 22))
        focus.setDefaultAction(self.focus_action)
        focus.setToolTip("Toggle Focus Mode")
        layout.addWidget(focus)

        self.open_image_button = QToolButton()
        self.open_image_button.setObjectName("openImageButton")
        self.open_image_button.setIconSize(QSize(22, 22))
        self.open_image_button.setDefaultAction(self.open_image_action)
        self.open_image_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.open_image_button.setToolTip("Open TIFF, OME-TIFF, or Leica LIF")
        layout.addWidget(self.open_image_button)

        self.close_project_button = QToolButton()
        self.close_project_button.setIconSize(QSize(22, 22))
        self.close_project_button.setDefaultAction(self.close_project_action)
        self.close_project_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.close_project_button.setProperty("priority", "closeProject")
        layout.addWidget(self.close_project_button)
        return header

    def _create_actions(self) -> None:
        self.open_image_action = QAction("Open Image…", self)
        self.open_image_action.setShortcut("Ctrl+Shift+O")
        self.open_image_action.setIcon(icon("open", tone="on_accent"))
        self.open_image_action.triggered.connect(self.open_image_dialog)

        self.close_project_action = QAction("Close Project", self)
        self.close_project_action.setIcon(icon("close"))
        self.close_project_action.setToolTip(
            "Close the current project and return to an empty workspace."
        )
        self.close_project_action.setEnabled(False)
        self.close_project_action.triggered.connect(
            lambda checked=False: self.close_project()
        )

        self.quit_action = QAction("Quit NuCytoSeg", self)
        self.quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.quit_action.triggered.connect(self.close)

        self.toggle_navigation_action = QAction("Viewer tools", self)
        self.toggle_navigation_action.setCheckable(True)
        self.toggle_navigation_action.setChecked(True)
        self.toggle_navigation_action.setShortcut("Ctrl+Shift+L")
        self.toggle_navigation_action.toggled.connect(lambda visible: self.navigation.set_collapsed(not visible))

        self.toggle_context_action = QAction("Parameters", self)
        self.toggle_context_action.setCheckable(True)
        self.toggle_context_action.setChecked(True)
        self.toggle_context_action.setShortcut("Ctrl+Shift+R")
        self.toggle_context_action.toggled.connect(self._toggle_context)

        self.toggle_results_action = QAction("Results / Preview", self)
        self.toggle_results_action.setCheckable(True)
        self.toggle_results_action.setShortcut("Ctrl+Shift+B")
        self.toggle_results_action.toggled.connect(self._toggle_results)
        self.toggle_results_action.triggered.connect(self._remember_results_visibility)

        self.about_action = QAction("About NuCytoSeg", self)
        self.about_action.triggered.connect(lambda: self.interface.about())

        self.focus_action = QAction("Focus Mode", self)
        self.focus_action.setIcon(icon("focus"))
        self.focus_action.setCheckable(True)
        self.focus_action.setShortcut("Ctrl+Shift+F")
        self.focus_action.toggled.connect(self.set_focus_mode)

        self.restore_layout_action = QAction("Restore Previous Layout", self)
        self.restore_layout_action.setIcon(icon("restore"))
        self.restore_layout_action.triggered.connect(self.restore_previous_layout)

        self.reset_layout_action = QAction("Reset Layout", self)
        self.reset_layout_action.setIcon(icon("reset"))
        self.reset_layout_action.triggered.connect(self.reset_layout)

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        file_menu.addActions(self.project_actions)
        file_menu.addAction("Save Portable Project Copy…", lambda: self.save_project(save_as=True, portable=True))
        file_menu.addAction(self.import_legacy_action)
        file_menu.addAction(self.open_image_action)
        file_menu.addAction(self.close_project_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)
        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(self.toggle_navigation_action)
        view_menu.addAction(self.toggle_context_action)
        view_menu.addAction(self.toggle_results_action)
        self.workspace_menu = self.menuBar().addMenu("Workspace")
        self.workspace_menu.addAction(self.focus_action)
        for name in ("Default Workspace", "Image Focus", "Proofreading Workspace", "Data Inspection"):
            self.workspace_menu.addAction(name, partial(self.set_configuration, name))
        self.workspace_menu.addSeparator()
        self.workspace_menu.addAction("Save Custom Layout", self.save_custom_layout)
        self.workspace_menu.addAction("Restore Custom Layout", self.restore_custom_layout)
        self.workspace_menu.addAction(self.restore_layout_action)
        self.workspace_menu.addAction(self.reset_layout_action)
        tools_menu = self.menuBar().addMenu("Tools")
        tools_menu.addAction("Manage Segmentation Sessions…", self.manage_sessions)
        tools_menu.addAction("Manage Associations…", self.manage_associations)
        tools_menu.addAction("Preferences…", self.interface.preferences)
        tools_menu.addAction("Restore Default Appearance", self.restore_default_appearance)
        from . import processing_presets, export_profiles, syglass_files
        tools_menu.addAction("Compare Returned Mask…", partial(syglass_files.choose_comparison, self))
        tools_menu.addAction("Open External Project…", partial(syglass_files.launch_external_project, self))
        tools_menu.addAction("Save Scientific Export Profile…", partial(export_profiles.dialog, self, True))
        tools_menu.addAction("Preview Scientific Export Profile…", partial(export_profiles.dialog, self, False))
        tools_menu.addAction("Save Scientific Processing Preset…", partial(processing_presets.dialog, self, True))
        tools_menu.addAction("Preview Scientific Processing Preset…", partial(processing_presets.dialog, self, False))
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction(self.assistant_action)
        help_menu.addAction("Documentation", self.interface.documentation)
        help_menu.addAction(self.about_action)

    def _create_status_widgets(self) -> None:
        self.workflow_status = QLabel()
        self.active_session_title = QLabel()
        self.active_session_title.setTextFormat(Qt.TextFormat.PlainText)
        self.active_session_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.active_session_title.setMaximumWidth(240)
        self.statusBar().addPermanentWidget(self.active_session_title, 1)
        self._update_session_title()
        self.layer_status = ElidedLabel("Layer: none")
        self.layer_status.setMinimumWidth(90)
        self.layer_status.setMaximumWidth(275)
        self.z_status = QLabel("Z: —")
        for widget in (self.workflow_status, self.layer_status, self.z_status):
            widget.setContentsMargins(8, 0, 8, 0)
            self.statusBar().addPermanentWidget(widget)
        self._update_active_layer_status(self.embedding.viewer.layers.selection.active)
        self._update_z_status()

    def _update_active_layer_status(self, layer) -> None:
        text = f"Layer: {layer.name}" if layer is not None else "Layer: none"
        self.layer_status.setText(text)
        self.layer_status.setToolTip(text)

    def _confirm_shared_science(self, title, description, impact):
        if not self._project_idle():
            return False
        state = self.project_state
        owner = state.session_revision().project_id
        details = "\n".join(impact) if impact else "There are no current scientific results to invalidate."
        answer = QMessageBox.question(
            self, title, f"{description}\n\n{details}\n\n"
            "Current results listed above will become outdated. Historical masks, manual edits and "
            "scientific provenance will be preserved. Apply this change?",
            QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Apply and owner == state.session_revision().project_id

    def _confirm_spatial_change(self, title, description):
        return self._confirm_shared_science(
            title, f"{description} affects the entire project, including inactive segmentation sessions.",
            self.project_state.shared_spatial_impact(),
        )

    def _confirm_z_route_change(self, indexes, reset):
        impacts = self.project_state.z_correction_impact(indexes, reset=reset)
        if not impacts:
            return self._project_idle()
        title = "Reset Shared Z Correction" if reset else "Apply Shared Z Correction"
        return self._confirm_shared_science(
            title, "Z correction changes a shared channel input used by these sessions.", impacts,
        )

    def _apply_manual_calibration(self, spacing) -> None:
        if not self.project_state.dataset_ready:
            self.statusBar().showMessage("Load a dataset before applying calibration", 5000)
            return
        try:
            spacing = self.project_state.validated_spacing(spacing)
            if spacing == self.project_state.voxel_spacing_zyx_um:
                self.statusBar().showMessage("Voxel calibration unchanged", 5000)
                return
            if not self._confirm_spatial_change("Apply Voxel Calibration", "Changing voxel calibration"):
                return
            self.project_state.set_calibration(spacing)
        except (TypeError, ValueError) as error:
            self.context_panel.project_page.expand_section("calibration")
            self.statusBar().showMessage(f"Calibration: {error}", 6000)
            return
        calibrated_spacing = self.project_state.voxel_spacing_zyx_um
        offset_y, offset_x = self.project_state.working_offset_yx
        translation = (0.0, offset_y * calibrated_spacing[1], offset_x * calibrated_spacing[2])
        for layer in self._channel_layer_callbacks:
            if layer in self.embedding.viewer.layers:
                layer.scale = calibrated_spacing
                layer.translate = translation
        self.statusBar().showMessage("Manual Z/Y/X calibration applied", 5000)

    def open_image_dialog(self, *, title="Open microscopy image") -> bool:
        if not self._project_idle():
            return False
        path, _ = QFileDialog.getOpenFileName(
            self,
            title,
            "",
            "Microscopy images (*.tif *.tiff *.ome.tif *.ome.tiff *.lif);;"
            "TIFF images (*.tif *.tiff *.ome.tif *.ome.tiff);;Leica LIF (*.lif)",
        )
        return bool(path) and self.prepare_image_import(path)

    def _project_has_user_data(self) -> bool:
        if self.project_state.dataset_ready:
            return True
        return any(
            not (getattr(layer, "metadata", {}) or {}).get("nucytoseg_demo", False)
            for layer in self.embedding.viewer.layers
        )

    def _connect_project_actions(self):
        panel = self.context_panel.project_page
        self.project_actions = []
        for name, shortcut, handler in (
            ("New Project", QKeySequence.StandardKey.New, self.new_project),
            ("Open Project…", QKeySequence.StandardKey.Open, self.open_project),
            ("Save Project", QKeySequence.StandardKey.Save, self.save_project),
            ("Save Project As…", QKeySequence.StandardKey.SaveAs, partial(self.save_project, save_as=True)),
        ):
            action = QAction(name, self)
            action.setShortcut(shortcut)
            action.triggered.connect(lambda checked=False, callback=handler: callback())
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            panel.project_actions.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
            self.project_actions.append(action)
        self.import_legacy_action = QAction("Import Legacy Analysis…", self)
        self.import_legacy_action.triggered.connect(lambda: self.import_legacy_project())
        legacy_button = QToolButton()
        legacy_button.setDefaultAction(self.import_legacy_action)
        panel.project_actions.addWidget(legacy_button, alignment=Qt.AlignmentFlag.AlignLeft)
        state = self.project_state
        prep = self.context_panel.preprocessing_page
        for signal in (
            state.changed, state.channels_changed, state.calibration_changed,
            state.sessions_changed, state.active_session_changed,
            state.normalization_changed, state.normalization_roi_changed,
            state.z_correction_changed, state.segmentation_result_changed,
            state.filtering_result_changed, state.scientific_roi_changed,
            state.perinuclear_markers_changed, self.crop_workspace.working_dataset_changed,
            prep.normalization_settings_changed, prep.z_correction_panel.settings_changed,
            prep.z_correction_panel.include_zeros.toggled,
            prep.z_correction_panel.channel_list.itemSelectionChanged,
            prep.z_correction_panel.inspected_channel_changed,
            prep.channel_combo.currentIndexChanged, prep.method_combo.currentIndexChanged,
            self.context_panel.segmentation_page.configuration_changed,
            self.context_panel.mask_review_page.filters_edited,
        ):
            signal.connect(self._mark_project_dirty)
        self._update_project_actions()

    def _mark_project_dirty(self, *args):
        if self.project_state.dataset_ready and not self.project_state.restoring_project:
            self.project_dirty = True
        self._update_project_actions()

    def _update_project_actions(self):
        available = self._import_thread is None and not self.geometry_panel.busy
        self.import_legacy_action.setEnabled(available)
        for action in self.project_actions[:2]:
            action.setEnabled(available)
        for action in self.project_actions[2:]:
            action.setEnabled(available and self.project_state.dataset_ready)
        label = self.context_panel.project_page.project_description
        path = self.project_directory
        title = path.name if path else ("Unsaved project" if self.project_state.dataset_ready else "No native project directory")
        label.setText(title + (" · Unsaved changes" if path and self.project_dirty else ""))
        label.setToolTip(str(path or ""))
        if hasattr(self, "header_project"):
            project = path.name if path else (self.project_state.dataset.source_filename if self.project_state.dataset_ready else "No project open")
            self.header_project.setText(project)
            self.header_project.setToolTip(project)

    def manage_associations(self):
        from .association_manager_dialog import AssociationManager
        if self._project_idle() and not self._project_job and not self.multi_panel.queue:
            AssociationManager(self).exec()

    def manage_sessions(self):
        from .session_manager_dialog import SessionManager
        if self._session_management_ready():
            dialog = SessionManager(self)
            dialog.exec()
            dialog.deleteLater()

    def _session_management_ready(self):
        if not self.project_state.dataset_ready:
            self.statusBar().showMessage("Open an image or native project to manage segmentation sessions.", 5000)
            return False
        if self.project_state.restoring_project or self._project_job or self.multi_panel.queue or self.recovery.executing:
            self.statusBar().showMessage("Wait for the active project operation to finish.", 5000)
            return False
        return self._session_switch_ready()

    def session_deletion_impact(self, identity):
        from .session_management import impact
        workspace = self.context_panel.export_page.workspace
        return impact(self.project_state, identity, workspace.selected, workspace.representation.currentData())

    def delete_segmentation_session(self, confirmed, replacement=None):
        from .session_management import delete
        if not self._session_management_ready():
            return False
        workspace = self.context_panel.export_page.workspace
        _, owners, association = self.recovery.selection()
        affected = confirmed.identity in owners or any(a.identity == association for a in confirmed.associations)
        delete(self.project_state, confirmed, replacement=replacement,
               selected=workspace.selected, exchange_source=workspace.representation.currentData())
        if affected and self.interface.presentation.association:
            self.set_workflow("pair_selection")
        message = f"Deleted segmentation session “{confirmed.name}”."
        if replacement is not None:
            message += f" Active session is now “{self.project_state.active_session.display_name}”."
        self.statusBar().showMessage(message, 8000)
        return True

    def _session_removed(self, confirmed):
        self.recovery.session_removed(confirmed.identity, {a.identity for a in confirmed.associations})
        self.context_panel.export_page.workspace.session_removed(confirmed)

    def _project_idle(self):
        if self.geometry_panel.guided.worker is not None:
            self.statusBar().showMessage("Wait for the watershed calculation to finish.", 5000)
            return False
        if self.geometry_panel.busy:
            self.statusBar().showMessage("Save or discard the active mask preview first.", 5000)
            return False
        if self._import_thread is not None or any(controller.busy for controller in (
            self.crop_workspace, self.normalization, self.z_correction, self.image_preparation,
            self.image_export, self.segmentation, self.filtering, self.matching_display.execution, self.nuclear_panel.execution,
        )):
            self.statusBar().showMessage("Wait for the active operation to finish.", 5000)
            return False
        return True

    def new_project(self):
        return self.open_image_dialog(title="New Project — Open Image")

    def _ask_project_changes(self):
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle("Unsaved Project")
        dialog.setText("Save the current analysis before closing or replacing it?")
        save = dialog.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        save.setEnabled(self.project_state.dataset_ready)
        discard = dialog.addButton("Discard Changes", QMessageBox.ButtonRole.DestructiveRole)
        cancel = dialog.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        return {save: "save", discard: "discard"}.get(dialog.clickedButton(), "cancel")

    def _confirm_close_project(self, after=None) -> bool:
        if not self.project_dirty:
            return True
        choice = self._ask_project_changes()
        if choice == "save":
            self.save_project(after=after or partial(self.close_project, confirm=False))
        return choice == "discard"

    def save_project(self, directory=None, *, save_as=False, after=None, portable=False):
        if not self._project_idle() or not self.project_state.dataset_ready:
            return False
        state = self.project_state
        review = self.context_panel.mask_review_page
        if state.filtering_result is not None and review._filter_timer.isActive():
            self.statusBar().showMessage("Wait for the filter settings to settle before saving.", 5000)
            return False
        active = self._project_revision if not (save_as or portable) and self._project_version in WRITABLE_VERSIONS and (
            directory is None or Path(directory).expanduser().absolute() == self.project_directory
        ) else None
        directory = directory or (self.project_directory if active else None)
        if directory is None:
            suggested = state.original_dataset.source_path.with_suffix(".ncs-project")
            if self._project_version == 1 and self.project_directory is not None:
                suggested = self.project_directory.with_name(f"{self.project_directory.name}-v2")
            directory, _ = QFileDialog.getSaveFileName(self, "Name the New Project Folder", str(suggested))
        if not directory:
            return False
        folder = Path(directory).expanduser().absolute()
        prep = self.context_panel.preprocessing_page
        z_panel = prep.z_correction_panel
        self._capture_session_controls()
        snapshot = snapshot_state(state)
        snapshot.update(
            association_display=self.matching_display.panel.display_controls.checkpoint_filters(state.matching_pair.current_result),
            projection_settings=(prep.channel_combo.currentData(), prep.method_combo.currentData()),
            z_settings={channel.index: z_panel.options_for(channel.index) for channel in state.channels},
            z_inspected=z_panel.current_index(),
            z_selected=z_panel.selected_indexes(),
            z_include_zeros=z_panel.include_zeros.isChecked(),
            z_previews={index: layer.data for index, layer in self.z_correction.preview_layers.items()
                        if index in state.z_correction_reports and index not in state.z_correction_pending},
            normalization_settings=prep.normalization_settings(),
            normalization_pixels=(self.normalization.preview_layer.data
                                  if self.normalization.preview_layer is not None else None),
        )
        snapshot["z_preview_state"]["pixels"] = {
            index: layer.data for index, layer in self.z_correction.preview_layers.items()
            if index in state.z_correction_pending
        }
        kind = "package" if portable else "save"
        return self._start_project_job(kind, folder, partial(save_project, folder, snapshot, active, portable=portable), after)

    def open_project(self, directory=None, *, replacement=None, confirm=True):
        if not self._project_idle():
            return False
        if directory is None:
            directory = QFileDialog.getExistingDirectory(self, "Open NuCytoSeg Project Folder")
        if not directory:
            return False
        folder = Path(directory).expanduser().absolute()
        if confirm and not self._confirm_close_project(partial(self.open_project, folder, confirm=False)):
            return False
        return self._start_project_job(
            "open", folder, partial(open_project, folder, replacement, self._bioimage_factory),
            relocated=replacement is not None,
        )

    def import_legacy_project(self, directory=None, *, replacement=None):
        if not self._project_idle():
            return False
        if directory is None:
            directory = QFileDialog.getExistingDirectory(self, "Import Legacy Analysis Folder")
        if not directory:
            return False
        folder = Path(directory).expanduser().absolute()
        return self._start_project_job(
            "legacy", folder, partial(import_legacy_analysis, folder, replacement, self._bioimage_factory)
        )

    def _confirm_legacy_import(self, summary):
        return QMessageBox.question(
            self, "Legacy Analysis Compatibility", summary + "\n\nImport this analysis?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Yes

    def _complete_legacy_import(self, dataset, restored, payload):
        if self._restore_native_project(dataset, restored, payload):
            self.project_dirty = True
            self._update_project_actions()
            self.statusBar().showMessage("Legacy analysis imported. Use Save Project As to convert it.", 7000)

    def _inspect_metrics(self):
        from .compartment_metrics import inspection_inputs, inspection_results
        if self._project_idle():
            association = self.interface.presentation.association
            volume, intensity = self.compartment_readout_key()
            key = (volume if association else None, intensity)
            snapshot = inspection_inputs(self.project_state, occupancy=association)
            self._start_project_job("metrics", None, lambda: inspection_results(*snapshot), identity=key)
            if self.navigation.current_workflow != "quantification":
                self.set_workflow("quantification")
            self._show_dashboard()
            self.results.dashboard.reveal_compartments()

    def compartment_readout_key(self):
        state = self.project_state
        pair = state.matching_pair
        quantification = state.quantification_result or {}
        source = (state.session_revision(), state.active_session.measurement_revision,
                  state.quantification_is_current, state.scientific_roi_reviewed, id(state.scientific_roi),
                  id(state.quantification_result), id(state.filtering_result),
                  quantification.get("scientific_roi_sha256"), tuple(quantification.get("effective_sampling_planes", ())),
                  quantification.get("counting_rule"))
        return (source, pair.capture()), source

    def open_contextual_export(self):
        s = self.project_state
        key = ("session", s.active_session_id, "csv" if s.active_session.scientific_role == "nuclear" else "measurements")
        if self.interface.presentation.association:
            mode, owners, identity = self.recovery.selection()
            key = ("integrated" if mode == 2 else "association", identity, "results") if identity else None
        self.open_project_export(key)

    def open_project_export(self, key=None, category=0):
        self.set_workflow("export")
        self.navigation.set_subpage("scientific_results", emit=True)
        workspace = self.context_panel.export_page.workspace
        workspace.refresh()
        if key:
            option = workspace.current_options().get(key)
            if option:
                category = option.category
            workspace.selected.add(key)
            if option:
                workspace.update_custom_preset()
            else:
                workspace.preset.setCurrentIndex(0)
        workspace.set_category(category, key[:2] if key else None, key[2] if key else None)

    def _export_marker_intensities(self):
        self.open_project_export(("session", self.project_state.active_session_id, "intensity"))

    def _inspect_occupancy(self):
        from .compartment_metrics import capture, occupancy_overlay
        if self._occupancy_layer is not None:
            self._restore_occupancy_display()
            self.results.dashboard.refresh(force=True)
            return
        if not self._project_idle():
            return
        try:
            _, geometry, _ = capture(self.project_state, occupancy=True)
        except ValueError as error:
            self.statusBar().showMessage(str(error), 7000)
            return
        identity = self.compartment_readout_key()[0]
        self._start_project_job("occupancy", None, lambda: occupancy_overlay(*geometry), identity=identity)

    def _show_occupancy_display(self, identity, result):
        from .matching_appearance import lock_labels
        from .mask_selection import INTERNAL_HIGHLIGHT_KEY
        if identity != self.compartment_readout_key()[0] or self.navigation.current_workflow != "quantification":
            return
        if result is None:
            self.statusBar().showMessage("No retained cytoplasmic voxels occupy the effective sampling volume.", 7000)
            return
        mask, offset = result
        grid = identity[1].grid
        viewer = self.embedding.viewer
        previous = tuple(viewer.layers.selection), viewer.layers.selection.active
        visibility = tuple((layer, layer.visible) for layer in viewer.layers if type(layer).__name__ == "Labels")
        self._occupancy_display = identity, visibility, previous
        layer = viewer.add_labels(mask, name="Cytoplasmic occupancy · Effective sampling ROI",
                                  scale=grid.spacing_zyx_um, units=("µm",) * 3,
                                  translate=tuple(origin + start * scale for origin, start, scale in
                                                  zip(grid.translation_zyx_um, offset, grid.spacing_zyx_um, strict=True)),
                                  colormap={None: "transparent", 1: "#22b8cf"}, opacity=.72,
                                  metadata={INTERNAL_HIGHLIGHT_KEY: True})
        lock_labels(layer)
        layer.events.visible.connect(self._occupancy_visibility_changed)
        self._occupancy_layer = layer
        self._set_occupancy_visibility(False)

    def _occupancy_visibility_changed(self):
        if self._occupancy_layer is not None and not self._occupancy_layer.visible:
            self._restore_occupancy_display()
            self.results.dashboard.refresh(force=True)

    def _set_occupancy_visibility(self, restore):
        _, visibility, _ = self._occupancy_display
        layers = self.embedding.viewer.layers
        for layer, was_visible in visibility:
            if layer not in layers:
                continue
            with (layer.events.visible.blocker(self.mask_display._appearance_changed),
                  layer.events.visible.blocker(self.matching_display._appearance_changed)):
                layer.visible = was_visible if restore else False

    def _restore_occupancy_display(self):
        if self._occupancy_display is None:
            return
        _, _, (previous, active) = self._occupancy_display
        viewer = self.embedding.viewer
        layer, self._occupancy_layer = self._occupancy_layer, None
        if layer in viewer.layers:
            layer.events.visible.disconnect(self._occupancy_visibility_changed)
            viewer.layers.remove(layer)
        self._set_occupancy_visibility(True)
        self._occupancy_display = None
        viewer.layers.selection.clear()
        if active in viewer.layers:
            viewer.layers.selection.active = active
        else:
            viewer.layers.selection.update(item for item in previous if item in viewer.layers)

    def _finish_compartment_job(self, job):
        from .compartment_metrics import Measurement
        identity = job["identity"]
        error = job.get("error")
        if job["kind"] == "occupancy":
            if error:
                self.statusBar().showMessage(f"Occupancy inspection failed · {error}", 7000)
            else:
                self.statusBar().clearMessage()
                self._show_occupancy_display(identity, job.get("result"))
        else:
            current = self.compartment_readout_key()
            saved = self._compartment_readout or ((None, None), (None, None))
            keys, values = map(list, saved)
            measurements = (Measurement("Failed", message=error),) * 2 if error else job["result"]
            for i, key in enumerate(identity):
                if key is not None and key == current[i]:
                    keys[i], values[i] = key, measurements[i]
            self._compartment_readout = tuple(keys), tuple(values)
            self.statusBar().clearMessage()
        self.results.dashboard.refresh(force=True)
        if (job["kind"] == "metrics" and self.navigation.current_workflow == "quantification"
                and (self.results.currentWidget() is self.results.dashboard_page or self.results.dashboard_window.isVisible())):
            QTimer.singleShot(0, self.results.dashboard.reveal_compartments)

    def _start_project_job(self, kind, folder, operation, after=None, *, relocated=False, identity=None):
        worker = ProjectWorker(operation)
        inspection = kind in {"metrics", "occupancy"}
        controls = () if inspection else (self.centralWidget(), self.menuBar(), self.graph_window, self.results.dashboard_window)
        self._project_job = {
            "kind": kind, "folder": folder, "after": after, "relocated": relocated,
            "identity": identity, "progress": None,
            "controls": [(widget, widget.isEnabled()) for widget in controls],
        }
        for widget in controls:
            widget.setEnabled(False)
        worker.succeeded.connect(self._project_io_succeeded)
        worker.failed.connect(self._project_io_failed)
        worker.missing_source.connect(self._project_source_missing)
        if inspection:
            self._start_worker(worker, project=True)
            self.statusBar().showMessage("Calculating compartment measurements…" if kind == "metrics" else "Building the occupancy overlay…")
            self.results.dashboard.refresh(force=True)
            return True
        progress = QProgressDialog({
            "compare": "Comparing label planes…", "package": "Copying acquisition and checkpoint…", "save": "Saving project…", "open": "Opening project…", "legacy": "Verifying legacy analysis…",
        }[kind], "", 0, 0, self)
        progress.setCancelButton(None)
        progress.setWindowTitle("NuCytoSeg Project")
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._project_job["progress"] = progress
        self._start_worker(worker, project=True)
        progress.show()
        return True

    def _project_io_succeeded(self, result):
        self._project_job["result"] = result

    def _project_io_failed(self, message):
        self._project_job["error"] = message

    def _project_source_missing(self, path):
        self._project_job["missing"] = path

    def _finish_project_job(self, job):
        if job["progress"] is not None:
            job["progress"].close()
            job["progress"].deleteLater()
        for widget, enabled in job["controls"]:
            widget.setEnabled(enabled)
        folder = job["folder"]
        if job["kind"] in {"metrics", "occupancy"}:
            self._finish_compartment_job(job)
            return
        if "missing" in job:
            path, _ = QFileDialog.getOpenFileName(
                self, "Locate Original Image", job["missing"], "Microscopy images (*.tif *.tiff *.lif)"
            )
            if path:
                if job["kind"] == "legacy":
                    self.import_legacy_project(folder, replacement=path)
                else:
                    self.open_project(folder, replacement=path, confirm=False)
            return
        if "error" in job:
            QMessageBox.warning(self, "NuCytoSeg Project", job["error"])
            return
        result = job.get("result")
        if result is None:
            return
        if job["kind"] == "compare":
            notice = QMessageBox(self)
            notice.setWindowTitle("Returned mask comparison")
            notice.setText(f"{result['changed_voxels']:,} changed voxels · {len(result['added_ids'])} added IDs · "
                           f"{len(result['removed_ids'])} removed IDs. Confirm orientation and calibration in the external viewer.")
            notice.setDetailedText(f"Added IDs: {result['added_ids']}\nRemoved IDs: {result['removed_ids']}")
            notice.exec()
            return
        if job["kind"] == "package":
            self.statusBar().showMessage(f"Portable project saved · {folder}", 6000)
            return
        if job["kind"] == "legacy":
            dataset, restored, payload, summary = result
            if self._confirm_legacy_import(summary):
                complete = partial(self._complete_legacy_import, dataset, restored, payload)
                if self._confirm_close_project(complete):
                    complete()
            return
        if job["kind"] == "open":
            revision, dataset, restored, payload = result
            if not self._restore_native_project(dataset, restored, payload):
                return
        else:
            revision, digest = result
            state = self.project_state
            state.original_dataset = replace(state.original_dataset, source_sha256=digest)
            state.working_dataset = replace(state.working_dataset, source_sha256=digest)
            state.dataset = state.working_dataset
        self.project_directory = folder
        self.interface.refresh_recents(folder)
        self.screens.setCurrentWidget(self.workspace_page)
        self._project_revision = revision
        self._project_version = payload["checkpoint_version"] if job["kind"] == "open" else _manifest(folder)["version"]
        self.project_dirty = job["relocated"]
        self._update_project_actions()
        self._refresh_progress()
        self.statusBar().showMessage(f"Project {'opened' if job['kind'] == 'open' else 'saved'} · {folder.name}", 5000)
        if job["after"] is not None:
            job["after"]()

    def _restore_native_project(self, dataset, restored, payload):
        state = self.project_state
        state.restoring_project = True
        try:
            if not self._apply_imported_dataset(dataset, restored):
                return False
            state.channels = restored["channels"]
            state.segmentation_channel_index = restored["segmentation_channel_index"]
            state.channels_changed.emit(tuple(state.channels))
            # Channel/calibration notifications must precede restored preprocessing.
            state.set_calibration(restored["voxel_spacing_zyx_um"], restored["calibration_source"])
            normalization_keys = ("normalization_configuration", "normalization_preview", "normalization_is_current")
            session_keys = ("sessions", "active_session_id", "association_state", "nuclear_associations", "multi_associations")
            for key, value in restored.items():
                if key not in normalization_keys + session_keys:
                    setattr(state, key, value)
            state.dataset = state.working_dataset
            state.z_correction_changed.emit(None)
            for key in normalization_keys:
                setattr(state, key, restored[key])
            project = self.context_panel.project_page
            project.time_index.setValue(dataset.time_index)
            project.axes_override.setText(dataset.axes_override or "")
            project.set_calibration(state.voxel_spacing_zyx_um, state.calibration_source)
            prep = self.context_panel.preprocessing_page
            channel, method = payload["projection_settings"]
            prep.channel_combo.setCurrentIndex(prep.channel_combo.findData(channel))
            prep.method_combo.setCurrentIndex(prep.method_combo.findData(method))
            z_panel = prep.z_correction_panel
            z_panel._settings.update(payload["z_settings"])
            for row in range(z_panel.channel_list.count()):
                item = z_panel.channel_list.item(row)
                item.setSelected(item.data(Qt.ItemDataRole.UserRole) in payload["z_selected"])
            z_panel.include_zeros.setChecked(payload["z_include_zeros"])
            z_index = payload["z_inspected"]
            position = z_panel.inspect_combo.findData(z_index)
            if position >= 0:
                z_panel.inspect_combo.setCurrentIndex(position)
            z_panel._load_current_settings()
            for index in state.z_correction_reports:
                self.z_correction.invalidate_channel(index)
            if payload["z_previews"]:
                self.z_correction._set_previews(payload["z_previews"], z_panel.current_index())
                for index, layer in self.z_correction.preview_layers.items():
                    if index in state.z_correction_applied and index not in state.z_correction_pending:
                        layer.metadata["z_correction_applied"] = True
                        layer.name = f"Z-corrected applied · {state.channels[index].name}"
                    self.z_correction.invalidate_channel(index)
            self.z_correction._refresh_results()
            prep.restore_normalization_settings(payload["normalization_settings"])
            if state.normalization_roi_mask_yx is not None:
                self.normalization._show_existing_roi_overlay()
                prep.set_normalization_roi_status("Restored normalization reference ROI.")
            if state.normalization_preview is not None and payload["normalization_pixels"] is not None:
                self.normalization._show_preview(
                    state.normalization_preview, payload["normalization_pixels"], 0.0, restoring=True
                )
            if state.normalization_is_current:
                prep.set_normalization_status(
                    "Applied normalization restored.", preview_ready=self.normalization.preview_layer is not None
                )
            state.normalization_changed.emit(state.normalization_configuration, state.normalization_is_current)
            state.restore_sessions(restored["sessions"], restored["active_session_id"])
            self._display_active_session()
            nuclear_checkpoint.install(state.nuclear_pairs, restored.get("nuclear_associations"))
            association_checkpoint.install(state, restored.get("association_state"))
            multi_checkpoint.install(state, restored.get("multi_associations"))
            matching = self.context_panel.matching_page
            matching.display_controls.restore_checkpoint_filters(state.matching_pair.current_result,
                                                                 payload.get("association_display"))
            self.set_workflow("project")
            return True
        finally:
            state.restoring_project = False
            # Restoring the modality can activate Multi-marker after its registry signal.
            self.multi_panel.refresh()
            self._refresh_progress()

    def _activate_header_session(self, index):
        session_id = self.session_selector.itemData(index)
        if session_id is not None:
            self._select_session(session_id)
            if self.project_state.active_session_id == session_id:
                self.set_analysis_mode(SESSION_ANALYSIS)
            self._update_session_title()

    def _update_session_title(self, *args):
        state = self.project_state
        with QSignalBlocker(self.session_selector):
            self.session_selector.clear()
            for session in state.sessions.values():
                self.session_selector.addItem(session_label(state, session), session.session_id)
                self.session_selector.setItemData(self.session_selector.count() - 1, session_details(state, session), Qt.ItemDataRole.ToolTipRole)
            self.session_selector.setCurrentIndex(self.session_selector.findData(state.active_session_id))
            session_owner = Presentation(SESSION_ANALYSIS, state.active_session.scientific_role)
            self.session_selector.setToolTip(f"{session_owner.title} · {session_owner.owner_text(state)}")
            self.session_selector.setEnabled(state.dataset_ready and not self.geometry_panel.busy)
            self.new_session_button.setEnabled(self.session_selector.isEnabled())
            self.rename_session_button.setEnabled(self.session_selector.isEnabled())
            self.manage_sessions_button.setEnabled(self.session_selector.isEnabled())
        name = state.active_session.display_name
        label = self.active_session_title
        text = f"Session · {name}"
        label.setText(label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, label.maximumWidth()))
        label.setToolTip(text)
        self.active_session_title.setVisible(state.dataset_ready)

    def _select_session(self, session_id):
        if not self._session_switch_ready():
            self.context_panel.project_page.refresh_sessions()
            return
        self.project_state.select_session(session_id)

    def _session_switch_ready(self):
        if not self._project_idle():
            return False
        if self.context_panel.mask_review_page._filter_timer.isActive():
            self.statusBar().showMessage("Wait for the pending filter settings before changing segmentation sessions.", 5000)
            return False
        return True

    def _create_session(self, name, role, channel_index):
        if not self.project_state.dataset_ready or self._project_job is not None or not self._project_idle():
            return
        if self.context_panel.mask_review_page._filter_timer.isActive():
            self.statusBar().showMessage("Wait for the pending filter settings before creating a session.", 5000)
            return
        session = self.project_state.create_session(
            name, scientific_role=role, channel_index=channel_index
        )
        self._select_session(session.session_id)
        if self.project_state.active_session_id == session.session_id:
            self.set_analysis_mode(SESSION_ANALYSIS)
            self.set_workflow("segmentation")
            self.statusBar().showMessage(f"Created {role} session · {session.display_name}", 5000)

    def _change_session_source(self, session_id, index):
        if self._project_idle() and session_id == self.project_state.active_session_id:
            if self.project_state.active_channel_index == index:
                return
            self.project_state.set_session_source_channel(session_id, index)
            combo = self.context_panel.preprocessing_page.normalization_channel_combo
            combo.setCurrentIndex(combo.findData(index))
            self.context_panel.segmentation_page.refresh()

    def _capture_session_controls(self):
        session = self.project_state.active_session
        review = self.context_panel.mask_review_page
        session.display_state["channels"] = {c.index: c.visible for c in self.project_state.channels}
        session.segmentation_settings = self.context_panel.segmentation_page.pending_config()
        session.normalization_settings = self.context_panel.preprocessing_page.normalization_settings()
        if session.filtering_result is not None:
            session.filter_controls = review.filter_settings()
            session.intensity_controls = review.intensity_control_settings()
        review.cancel_scheduled_filters()

    def _display_active_session(self):
        state = self.project_state
        session = state.active_session
        was_restoring = state.restoring_project
        state.restoring_project = True
        try:
            with QSignalBlocker(self.context_panel.preprocessing_page):
                for index, visible in session.display_state.get("channels", {}).items():
                    if self._channel_for_index(index).visible != visible:
                        self._update_channel_configuration(index, "visible", visible)
            if not was_restoring:
                self.normalization.display_session()
            self.mask_selection.clear_all()
            self.segmentation.clear_project()
            self.filtering.clear_project()
            self.context_panel.export_page.clear_scientific_history()
            segmentation_panel = self.context_panel.segmentation_page
            with QSignalBlocker(segmentation_panel):
                settings = session.segmentation_settings or self._default_session_settings
                segmentation_panel.restore_settings(settings)
            segmentation_panel.execution_log.clear()
            state.perinuclear_markers_changed.emit(tuple(state.perinuclear_markers))
            state.segmentation_result_changed.emit(state.segmentation_result, state.segmentation_is_current)
            filtering = state.filtering_result
            review = self.context_panel.mask_review_page
            review.set_visualization_status("")
            state.filtering_result_changed.emit(filtering, state.filtering_is_current)
            if filtering is not None:
                if state.segmentation_is_current and session.roi_grid_compatible:
                    self.filtering._create_layers(filtering)
                    if not state.filtering_is_current:
                        self.filtering.filtered_layer.name = "Live filtered masks — outdated"
                controls = session.filter_controls
                review.configure_filtering(
                    filtering if controls is None else dict(filtering, settings=controls),
                    state.filtering_is_current,
                )
                if session.intensity_controls is not None:
                    review.restore_intensity_controls(session.intensity_controls)
                if not state.filtering_is_current:
                    review.measurement_status.setText(self.filtering.working_status)
                if not session.roi_grid_compatible:
                    review.accept_roi_button.setEnabled(False)
                    review.roi_status.setText("ROI geometry was incompatible. Recalculate measurements to review a new ROI.")
            elif state.scientific_roi is not None and state.segmentation_is_current:
                self.filtering._create_roi_layer(state.scientific_roi, state.scientific_roi_reviewed)
            self.mask_display.sync(restore_selection=True)
            self._load_initial_sampling()
            review.cancel_scheduled_filters()
            if state.segmentation_is_current:
                state.scientific_roi_changed.emit(state.scientific_roi, state.scientific_roi_reviewed)
            state.quantification_result_changed.emit(state.quantification_result, state.quantification_is_current)
            self.context_panel.quantification_page.show_restored_result()
        finally:
            state.restoring_project = was_restoring
        if not was_restoring and not self.interface.presentation.association and not self._transferring_inspection:
            self.set_workflow(self.interface.last_stage.get(self.interface.scope,
                                                           self.navigation.current_workflow),
                              transfer_inspection=False)

    def close_project(self, *, confirm: bool = True) -> bool:
        if not self._project_idle():
            return False
        if not self._project_has_user_data() and self._pending_import_path is None:
            return False
        if confirm and not self._confirm_close_project():
            return False
        self.graph_window.hide()
        # Release active inspection callbacks before clearing layers. An active reviewer
        # can otherwise republish its overlays as each layer is removed.
        if self.interface.presentation.association:
            self.set_workflow("project")
        self.mask_selection.clear_selection()
        self.selected_mask_panel.set_selection(None, None)
        self.context_panel.mask_review_page.set_selection(None, None)
        self.normalization.clear_project()
        self.z_correction.clear_project()
        self.image_preparation.clear_project()
        self.image_export.clear_project()
        self.segmentation.clear_project()
        self.filtering.clear_project()
        self.crop_workspace.clear_workspace_for_new_project()
        self._disconnect_channel_layers()
        self.embedding.viewer.layers.clear()
        self._pending_import_path = None
        self._pending_lif_series = None
        self._load_after_worker_finished = False
        self._finish_loading_dialog()
        self.project_state.clear_project()
        self.project_directory = self._project_revision = self._project_version = None
        self.project_dirty = False
        self._update_project_actions()
        self.context_panel.project_page.clear_project()
        self.close_project_action.setEnabled(False)
        self.set_workflow("project")
        self.layer_status.setText("Layer: none")
        self.statusBar().showMessage("Project closed — ready to open another image", 5000)
        self.screens.setCurrentWidget(self.welcome)
        return True

    def prepare_image_import(self, path, *, confirm_replacement: bool = True) -> bool:
        if not self._project_idle():
            return False
        source = Path(path).expanduser().resolve()
        if confirm_replacement and self._project_has_user_data():
            if not self._confirm_close_project(partial(self.prepare_image_import, source, confirm_replacement=False)):
                return False
        if source.suffix.lower() == ".lif":
            if not source.is_file():
                self._show_import_error(f"Image file does not exist: {source}")
                return False
            self.project_state.set_import_status(
                f"Reading series catalog from {source.name}…"
            )
            worker = LifEnumerationWorker(source, self._bioimage_factory)
            worker.succeeded.connect(
                lambda series, selected=source: self._show_series_browser(
                    selected, series
                )
            )
            self._start_worker(worker)
            return True
        try:
            catalog, stamp = inspect_tiff_catalog(source)
        except Exception as error:
            self._show_tiff_import_error(str(error))
            return False
        if len(catalog) == 1:
            inspection = catalog[0]
        else:
            browser = ImageSeriesBrowser(source, catalog, self, source_format=catalog[0].source_format)
            if browser.exec() != ImageSeriesBrowser.DialogCode.Accepted:
                return False
            inspection = browser.selected_series
        if not inspection.supported:
            self._show_tiff_import_error(inspection.limitation)
            return False
        options = {"series_index": inspection.index, "inspection_stamp": stamp}
        if inspection.needs_resolution:
            dialog = MetadataResolutionDialog(inspection, self)
            if dialog.exec() != MetadataResolutionDialog.DialogCode.Accepted:
                return False
            options.update(dialog.import_options)
        if self._pending_lif_series is not None:
            self.context_panel.project_page.set_dataset(self.project_state.dataset)
        self._pending_import_path = None
        self._pending_lif_series = None
        self.project_state.set_import_status(f"Loading {source.name}…")
        worker = TiffImportWorker(source, options)
        worker.succeeded.connect(self._apply_imported_dataset)
        self._start_worker(worker, failure_handler=self._show_tiff_import_error)
        return True

    def _request_import_calibration(self):
        self.toggle_context_action.setChecked(True)
        panel = self.context_panel.project_page
        panel.expand_section("calibration")
        panel.spacing_fields[0].setFocus()
        scroll = self.context_panel.stack.currentWidget()
        scroll.ensureWidgetVisible(panel.spacing_fields[0])
        self.project_state.set_import_status("Calibration missing — enter positive Z, Y, and X spacing in µm")

    def load_pending_image(self) -> bool:
        if self._pending_import_path is None or not self._project_idle():
            return False
        panel = self.context_panel.project_page
        try:
            options = panel.import_options()
        except ValueError as error:
            self._show_import_error(str(error))
            return False
        self.project_state.set_import_status(
            f"Loading {self._pending_import_path.name}…"
        )
        panel.set_loading(True)
        self.open_image_action.setEnabled(False)
        options.pop("axes_override", None)
        self._show_lif_loading_dialog()
        worker = LifImportWorker(
            self._pending_import_path,
            self._pending_lif_series.index,
            options,
            self._bioimage_factory,
        )
        worker.succeeded.connect(self._apply_imported_dataset)
        self._start_worker(worker)
        return True

    def _start_worker(self, worker, *, project=False, failure_handler=None) -> None:
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        if not project:
            worker.failed.connect(failure_handler or self._show_import_error)
        diagnostic = getattr(worker, "diagnostic", None)
        if diagnostic is not None:
            diagnostic.connect(self._record_import_diagnostic)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(self._import_finished)
        thread.finished.connect(thread.deleteLater)
        self._import_thread = thread
        self._import_worker = worker
        self.open_image_action.setEnabled(False)
        self.context_panel.project_page.set_loading(True)
        self._update_project_actions()
        self._refresh_progress()
        thread.start()

    def _show_lif_loading_dialog(self) -> None:
        self._finish_loading_dialog()
        series = self._pending_lif_series
        self._loading_dialog = ImportLoadingDialog(
            self._pending_import_path.name,
            series.name,
            self,
        )
        self._loading_dialog.show()

    def _record_import_diagnostic(self, message: str) -> None:
        text = str(message)
        self.import_diagnostics.append(text)
        self.import_diagnostics[:] = self.import_diagnostics[-500:]
        logging.getLogger("nuclear_segmentation.import").info(text)
        if self._loading_dialog is not None:
            self._loading_dialog.update_stage(text)

    def _finish_loading_dialog(self) -> None:
        if self._loading_dialog is not None:
            self._loading_dialog.finish()
            self._loading_dialog = None

    def _show_series_browser(self, source: Path, series) -> None:
        if self._close_when_import_finishes:
            return
        if not series:
            self._show_import_error("The LIF file contains no readable image series.")
            return
        browser = ImageSeriesBrowser(source, series, self)
        if browser.exec() != ImageSeriesBrowser.DialogCode.Accepted:
            self.project_state.set_import_status("LIF series selection cancelled")
            return
        selected = browser.selected_series
        self._pending_import_path = source
        self._pending_lif_series = selected
        panel = self.context_panel.project_page
        panel.set_lif_series(source, selected)
        panel.set_pending(True)
        self.set_workflow("project")
        if selected.voxel_spacing_zyx_um is None:
            self._request_import_calibration()
            return
        if self._import_thread is None:
            self.load_pending_image()
        else:
            self._load_after_worker_finished = True

    def _import_finished(self) -> None:
        self._import_thread = None
        self._import_worker = None
        self._refresh_progress()
        self.open_image_action.setEnabled(True)
        self.context_panel.project_page.set_loading(False)
        self._update_project_actions()
        if self._project_job is not None:
            job, self._project_job = self._project_job, None
            self._finish_project_job(job)
            return
        if self._close_when_import_finishes:
            self._close_when_import_finishes = False
            self.close()
            return
        if self._load_after_worker_finished:
            self._load_after_worker_finished = False
            self.load_pending_image()
            return

    def _apply_imported_dataset(self, dataset, restored=None) -> bool:
        self._record_import_diagnostic(
            f"layer_creation_started: file={dataset.source_filename} "
            f"series={dataset.series_index}"
        )
        viewer = self.embedding.viewer
        old_layers = [
            layer
            for layer in list(viewer.layers)
            if not (getattr(layer, "metadata", {}) or {}).get(
                "nucytoseg_selection_highlight", False
            )
        ]
        grid = restored["working_dataset"] if restored else dataset
        channels = restored["channels"] if restored else dataset.channels
        spacing = restored["voxel_spacing_zyx_um"] if restored else dataset.voxel_spacing_zyx_um
        oy, ox = restored["working_offset_yx"] if restored else (0, 0)
        added = []
        try:
            for channel in channels:
                added.append(
                    viewer.add_image(
                        grid.data_czyx[channel.index],
                        name=channel.name,
                        colormap=channel.colormap,
                        blending="additive",
                        scale=spacing,
                        translate=(0.0, oy * spacing[1], ox * spacing[2]),
                        units=("µm", "µm", "µm"),
                        visible=channel.visible,
                        metadata={
                            "nucytoseg_imported": True,
                            "channel_index": channel.index,
                            "source_path": str(dataset.source_path),
                            "working_crop": bool(restored and restored["crop_provenance"]),
                        },
                    )
                )
        except Exception as error:
            for layer in added:
                if layer in viewer.layers:
                    viewer.layers.remove(layer)
            show_error = (self._show_tiff_import_error if restored is None
                          and dataset.source_format in ("TIFF", "OME-TIFF") else self._show_import_error)
            show_error(f"Could not create image layers: {error}")
            return False
        self.crop_workspace.clear_workspace_for_new_project()
        self.normalization.clear_project()
        self.z_correction.clear_project()
        self.image_preparation.clear_project()
        self.image_export.clear_project()
        for layer in old_layers:
            if layer in viewer.layers:
                viewer.layers.remove(layer)
        for layer, channel in zip(added, channels):
            layer.name = channel.name
        viewer.dims.axis_labels = ("Z", "Y", "X")
        viewer.layers.selection.active = added[0] if added else None
        viewer.canvas.overlays.scale_bar.visible = True
        self.project_directory = self._project_revision = self._project_version = None
        seg = self.context_panel.segmentation_page
        seg.set_initial_sampling({k: self._default_session_settings["INITIAL_" + k.upper()]
                                  for k in seg.initial_sampling()})
        self.project_state.set_dataset(dataset)
        seg.model_selector.set_identifier(self._default_session_settings["MODEL_NAME"])
        self._connect_channel_layers(added)
        self._pending_import_path = None
        self._pending_lif_series = None
        self.statusBar().showMessage(
            f"Loaded {dataset.source_filename}: {len(dataset.channels)} channel(s)",
            5000,
        )
        self._record_import_diagnostic(
            f"import_completed: file={dataset.source_filename} "
            f"series={dataset.series_index} CZYX={dataset.standardized_shape}"
        )
        self._finish_loading_dialog()
        self.screens.setCurrentWidget(self.workspace_page)
        if restored is None and self.navigation.current_workflow != "project":
            self.set_workflow("project")
        return True

    def _display_working_dataset(self, dataset) -> None:
        viewer = self.embedding.viewer
        self._disconnect_channel_layers()
        old_layers = [
            layer
            for layer in list(viewer.layers)
            if (getattr(layer, "metadata", {}) or {}).get("nucytoseg_imported")
        ]
        spacing = self.project_state.voxel_spacing_zyx_um
        offset_y, offset_x = self.project_state.working_offset_yx
        added = []
        try:
            for channel in self.project_state.channels:
                added.append(
                    viewer.add_image(
                        dataset.data_czyx[channel.index],
                        name=channel.name,
                        colormap=channel.colormap,
                        blending="additive",
                        scale=spacing,
                        translate=(0.0, offset_y * spacing[1], offset_x * spacing[2]),
                        units=("µm", "µm", "µm"),
                        visible=channel.visible,
                        metadata={
                            "nucytoseg_imported": True,
                            "channel_index": channel.index,
                            "source_path": str(dataset.source_path),
                            "working_crop": self.project_state.crop_provenance is not None,
                        },
                    )
                )
        except Exception as error:
            for layer in added:
                if layer in viewer.layers:
                    viewer.layers.remove(layer)
            self._connect_channel_layers(old_layers)
            self.statusBar().showMessage(f"Could not display working crop: {error}", 8000)
            return
        for layer in old_layers:
            if layer in viewer.layers:
                viewer.layers.remove(layer)
        for layer, channel in zip(added, self.project_state.channels):
            layer.name = channel.name
        self._connect_channel_layers(added)
        if added:
            viewer.layers.selection.active = added[0]
        viewer.dims.axis_labels = ("Z", "Y", "X")
        viewer.canvas.overlays.scale_bar.visible = True

    def _channel_for_index(self, index: int):
        return next(
            (channel for channel in self.project_state.channels if channel.index == index),
            None,
        )

    def _layer_for_channel(self, index: int):
        return next(
            (
                layer
                for layer in self.embedding.viewer.layers
                if (getattr(layer, "metadata", {}) or {}).get("nucytoseg_imported")
                and (getattr(layer, "metadata", {}) or {}).get("channel_index") == index
            ),
            None,
        )

    def _update_channel_configuration(self, index: int, field: str, value) -> None:
        if self._syncing_channels:
            return
        try:
            self.project_state.update_channel(index, **{field: value})
        except ValueError as error:
            self.context_panel.project_page.expand_section("channels")
            self.project_state.channels_changed.emit(tuple(self.project_state.channels))
            self.statusBar().showMessage(f"Channel configuration: {error}", 6000)
            return
        layer = self._layer_for_channel(index)
        if layer is None or field == "role":
            return
        self._syncing_channels = True
        try:
            if field == "name":
                layer.name = str(value).strip()
            elif field == "visible":
                layer.visible = bool(value)
            elif field == "colormap":
                layer.colormap = str(value)
        finally:
            self._syncing_channels = False

    def _apply_default_channel_opacity(self, event=None) -> None:
        target = .35 if self.embedding.viewer.dims.ndisplay == 3 else 1.0
        for layer in self._channel_layer_callbacks:
            previous = layer.metadata.get("default_channel_opacity", 1.0)
            if layer.opacity == previous:
                layer.opacity = target
                layer.metadata["default_channel_opacity"] = target

    def _connect_channel_layers(self, layers) -> None:
        self._disconnect_channel_layers()
        for layer in layers:
            index = int(layer.metadata["channel_index"])
            name_callback = lambda event=None, item=layer, channel=index: self._layer_channel_changed(
                item, channel, "name"
            )
            visible_callback = lambda event=None, item=layer, channel=index: self._layer_channel_changed(
                item, channel, "visible"
            )
            layer.events.name.connect(name_callback)
            layer.events.visible.connect(visible_callback)
            self._channel_layer_callbacks[layer] = (name_callback, visible_callback)
        if self._channel_layer_callbacks:
            self.embedding.viewer.dims.events.ndisplay.connect(self._apply_default_channel_opacity)
            self._apply_default_channel_opacity()

    def _layer_channel_changed(self, layer, index: int, field: str) -> None:
        if self._syncing_channels or layer not in self.embedding.viewer.layers:
            return
        value = layer.name if field == "name" else bool(layer.visible)
        self._syncing_channels = True
        try:
            self.project_state.update_channel(index, **{field: value})
        except ValueError as error:
            channel = self._channel_for_index(index)
            if channel is not None:
                if field == "name":
                    layer.name = channel.name
                else:
                    layer.visible = channel.visible
            self.statusBar().showMessage(f"Channel configuration: {error}", 6000)
        finally:
            self._syncing_channels = False

    def _disconnect_channel_layers(self) -> None:
        if self._channel_layer_callbacks:
            self.embedding.viewer.dims.events.ndisplay.disconnect(self._apply_default_channel_opacity)
        for layer, callbacks in self._channel_layer_callbacks.items():
            name_callback, visible_callback = callbacks
            layer.events.name.disconnect(name_callback)
            layer.events.visible.disconnect(visible_callback)
        self._channel_layer_callbacks.clear()

    def _show_tiff_import_error(self, message: str) -> None:
        self._show_import_error(message)
        box = QMessageBox(QMessageBox.Icon.Critical, "TIFF Import Failed",
                          "NuCytoSeg could not import the selected TIFF series.", parent=self)
        box.setDetailedText(message)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    def _show_import_error(self, message: str) -> None:
        self._record_import_diagnostic(f"import_failed: {message}")
        self._finish_loading_dialog()
        self.project_state.set_import_status(f"Import failed: {message}")
        self.statusBar().showMessage(f"Image import failed: {message}", 8000)

    def _load_initial_sampling(self, *_):
        state = self.project_state
        if not state.dataset_ready or state.filtering_result is not None:
            return
        seg = self.context_panel.segmentation_page
        review = self.context_panel.mask_review_page
        stored = state.active_session.filter_controls if state.geometry_pending else None
        review.set_sampling(state.working_dataset.standardized_shape[1], state.voxel_spacing_zyx_um[0],
                            stored or seg.initial_sampling())
        review.pages["roi_counting"].setEnabled(state.active_session.scientific_role == "nuclear")

    def _sampling_edited(self, boundary):
        state = self.project_state
        if state.restoring_project or not state.dataset_ready or state.active_session.scientific_role != "nuclear":
            return
        if state.filtering_result is not None:
            if self.context_panel.mask_review_page.filter_settings() != state.filtering_result["settings"]:
                state.invalidate_quantification()
                self.context_panel.quantification_page._clear("Sampling settings changed · awaiting filtering.")
        if state.filtering_result is None:
            seg = self.context_panel.segmentation_page
            settings = self.context_panel.mask_review_page.filter_settings()
            if state.geometry_pending and state.active_session.filter_controls is not None:
                state.active_session.filter_controls.update({k: settings[k] for k in seg.initial_sampling()})
            else:
                if not boundary:
                    initial = seg.initial_sampling()
                    settings.update({k: initial[k] for k in ("first_tissue_z", "last_tissue_z")})
                seg.set_initial_sampling(settings)
            self._mark_project_dirty()
            self.context_panel.preprocessing_page.z_correction_panel.update_sampling_annotations()
            self.results.orthogonal.schedule()
        self._update_z_status()

    def _assign_viewer_plane(self, boundary):
        state = self.project_state
        dims = self.embedding.viewer.dims
        if not state.dataset_ready or dims.ndim < 3:
            return
        z = round(dims.point[-3] / state.voxel_spacing_zyx_um[0])
        self.context_panel.mask_review_page.assign_boundary(boundary, z)

    def _follow_tissue_boundary(self, z):
        dims = self.embedding.viewer.dims
        if dims.ndim >= 3 and self.project_state.dataset_ready:
            dims.set_point(dims.ndim - 3, z * self.project_state.voxel_spacing_zyx_um[0])

    def _update_z_status(self, event=None) -> None:
        steps = self.embedding.viewer.dims.current_step
        text = f"Z: {steps[0]}" if steps else "Z: —"
        results = getattr(self, "results", None)
        if results and results.orthogonal.plane_indicator.isChecked():
            from .sampling_geometry import sampling_preview
            geometry, _ = sampling_preview(self)
            if geometry and len(steps) >= 3:
                z = round(self.embedding.viewer.dims.point[-3] / geometry.spacing)
                if 0 <= z < len(geometry.tissue):
                    text = f"Z {z} · {geometry.plane_description(z)}"
        self.z_status.setText(text)

    def _mask_selection_changed(self, layer, mask_id) -> None:
        metadata = getattr(layer, "metadata", {})
        owner = (metadata.get("session_id") or metadata.get("source_session_id")
                 or getattr(metadata.get("source_revision"), "session_id", None))
        session = self.project_state.sessions.get(owner)
        self.selected_mask_panel.set_selection(layer, mask_id, f"Session · {session.display_name}" if session else "")
        if layer is None or layer not in (
            self.segmentation.result_layer, self.filtering.filtered_layer,
            self.mask_display.layers.get("edited"), self.geometry_panel.layer,
        ):
            layer = mask_id = None
        self.context_panel.mask_review_page.set_selection(layer, mask_id)

    def _release_comparisons(self):
        if not self.mask_display.suspended and not self.mask_display.population_title and not self.project_state.restoring_project:
            self.segmentation.release_hidden_comparisons()

    def _sync_mask_display(self, *args):
        if not self.project_state.restoring_project:
            self.mask_display.sync(restore_selection=True)
            self._release_comparisons()

    def _inspect_correction(self):
        target = self.matching_display.proofreading_target()
        if target is None:
            return
        _, role, label, _ = target
        self.matching_display.select_object(role, label)
        if role == "cytoplasmic":
            self.geometry_panel.guided.handoff()
        else:
            self.toggle_results_action.setChecked(True)
            self.results.setCurrentWidget(self.results.pages["candidates"])

    def _set_association_modality(self, index):
        self.show_association_stage(index, self.navigation.current_workflow)

    def show_association_stage(self, index, stage):
        """Switch modality and stage together before presenting the destination."""
        if self.geometry_panel.busy:
            state = self.project_state
            with QSignalBlocker(self.association_modality):
                self.association_modality.setCurrentIndex(2 if state.multi.modality else int(state.nuclear_pairs.modality))
            return
        self.project_state.nuclear_pairs.modality = index == 1
        self.project_state.multi.modality = index == 2
        self.interface.set_mode(ASSOCIATION_ANALYSIS)
        self.set_workflow(stage, transfer_inspection=False)
        self._mark_project_dirty()

    def set_analysis_mode(self, mode):
        if mode not in MODES or mode == self.interface.mode:
            return
        if self.geometry_panel.busy:
            self.interface.sync()
            self.statusBar().showMessage("Save or discard the geometry preview before changing context.", 5000)
            return
        self.interface.set_mode(mode)
        self.set_workflow(self.interface.last_stage.get(self.interface.scope,
                                                       self.interface.presentation.stages[0]),
                          transfer_inspection=False)

    def set_workflow(self, key: str, *, transfer_inspection=True, manual=False) -> None:
        # Older workspace snapshots marked manual review as a proofreading submode.
        if key == "proofreading" and manual:
            key = "association_review"
        if self.geometry_panel.busy and key != "proofreading":
            self.navigation.set_workflow(self.navigation.current_workflow)
            self.statusBar().showMessage("Save or discard the geometry preview before changing workflow.", 5000)
            return
        previous = self.navigation.current_workflow
        association_review_handoff = (key == "association_review" and previous in ("matching", "quantification")
                                      and self.interface.presentation.association)
        dashboard = self.results.currentWidget()
        keep_dashboard = (association_review_handoff and self.results.scope == self.interface.scope
                          and dashboard in (self.results.dashboard_page, self.results.nuclear_dashboard_page,
                                            self.multi_panel.dashboard)
                          and (self.toggle_results_action.isChecked() or self.results.dashboard_window.isVisible()))
        if previous != key:
            self._restore_occupancy_display()
            self.mask_display.clear_population()
        review = self.association_panel
        target = None
        target_layer = None
        view = None
        if key == "proofreading" and self.interface.presentation.association:
            self.recovery.remember()
        if key == "proofreading" and previous in ASSOCIATION_STAGES[:3]:
            self._association_handoff = True
            if transfer_inspection and not (self.project_state.nuclear_pairs.modality or self.project_state.multi.modality):
                view = SpatialView.capture(self.embedding.viewer)
                target = self.matching_display.proofreading_target() or review.editing_target(review.focus_role)
        if key == "association_review" and previous != key:
            view = SpatialView.capture(self.embedding.viewer)
        if key in ASSOCIATION_STAGES[:3]:
            self.interface.set_mode(ASSOCIATION_ANALYSIS)
            self._association_handoff = False
        elif key in SESSION_STAGES[1:5] or (key == "project" and not self.project_state.restoring_project):
            self.interface.set_mode(SESSION_ANALYSIS)
        presentation = self.interface.presentation
        if key not in presentation.stages:
            key = presentation.stages[0]
        self.screens.setCurrentWidget(self.workspace_page)
        scope = self.interface.scope
        if self._workflow_scope != scope:
            if self._workflow_scope is not None:
                self.interface.last_subpages[self._workflow_scope] = self.navigation.subpage_selections()
            self.navigation.restore_subpages(self.interface.last_subpages.get(scope, ()))
            self._workflow_scope = scope
        registry = self.project_state.nuclear_pairs
        nuclear = presentation.association and registry.modality
        multi = presentation.association and self.project_state.multi.modality
        self.navigation.apply_presentation(presentation, multi=multi)
        self.navigation.set_workflow(key)
        self.mask_selection.inspection_layers = self.mask_display.inspection_layers if key == "mask_review" else None
        specialised = nuclear or multi
        nuclear_page = specialised and key != "export"
        self.association_modality.setVisible(presentation.association and key != "export")
        with QSignalBlocker(self.association_modality):
            self.association_modality.setCurrentIndex(2 if self.project_state.multi.modality else int(registry.modality))
        if not (nuclear and nuclear_page):
            self.nuclear_panel.activate(None)
        if not (multi and nuclear_page):
            self.multi_panel.activate(None)
        matching_inspection = not specialised and (key == "matching" or (key == "quantification" and presentation.association))
        if not matching_inspection:
            self.matching_display.set_active(False, preserve_scope=association_review_handoff and not specialised)
        review.active = not specialised and key == "association_review"
        if previous != key or not review.active:
            review.keep_dashboard = review.active and keep_dashboard
        if not review.active:
            review.restore()
        if target:
            self._transferring_inspection = True
            try:
                target_layer = self.geometry_panel.inspect_handoff(*target)
            finally:
                self._transferring_inspection = False
        self.interface.last_stage[self.interface.scope] = key
        review.refresh()
        if review.active and previous != key:
            if not review.expansion_chosen:
                review.set_expanded(True, emit=False)
                review._render()
            selected = self.matching_display.viewer_selection
            if (review.expanded or review.keep_dashboard) and selected and selected[0] is review.result:
                review.select_object(*selected[1:])
        elif not review.active and not matching_inspection:
            self.matching_display.clear_dashboard_scope(render=False)
            self.matching_display.present_viewer_selection(None, {}, {})
        if key != "proofreading":
            self.geometry_panel.clear_handoff()
            self.geometry_panel.guided.clear_context()
        self.context_panel.set_workflow(key, self.navigation.current_subpage, multi=multi)
        self.matching_display.set_active(matching_inspection)
        if nuclear_page:
            self.context_panel.stack.setCurrentWidget(self.multi_page if multi else self.nuclear_page)
            (self.multi_panel if multi else self.nuclear_panel).activate(key)
            self.navigation.set_legend(key, None)
            self.results.section_window.close()
        if view is not None:
            viewer = self.embedding.viewer
            view.restore(viewer)
            if target_layer is not None and viewer.dims.ndisplay == 2:
                properties = self.project_state.filtering_result.get("properties")
                point = focus_voxel(target_layer.data, target[2], properties)
                if point is not None:
                    center_on_voxel(viewer, target_layer, point)
        association_display = matching_inspection or review.active
        self.pair_appearance.setVisible(association_display)
        self.context_panel.matching_page.show_inputs.setVisible(key == "matching")
        label = self.context_panel.workflow_label
        self.context_title.setText(self.context_panel.workflow_title)
        if self.results.dashboard_window.isVisible() and (
                key not in ("quantification", "association_review") or self.results.scope != scope):
            self.results.dashboard_window.close()
        first_visit = (self.interface.scope, key) not in self.results.last_tab
        counting = key == "mask_review" and self.navigation.current_subpage == "roi_counting"
        preferred = self.results.tabText(self.results.indexOf(dashboard)) if keep_dashboard else ""
        self.results.set_stage(key, "Orthogonal Views" if counting else preferred)
        if self.graph_window.isVisible() and not self.results.isTabVisible(self.results.indexOf(self.results.graph_page)):
            self.graph_window.close()
        if counting and self.project_state.dataset_ready:
            self.toggle_results_action.setChecked(True)
        if key == "quality_control" or (key == "matching" and first_visit):
            self.toggle_results_action.setChecked(True)
        if (key == "quantification" and first_visit and self.project_state.dataset_ready
                and not self._results_visibility_explicit):
            self.toggle_results_action.setChecked(True)
        self._refresh_progress()
        self.workflow_status.setText(f"Workflow · {label}")
        self.statusBar().showMessage(f"{label} workspace selected")

    def _return_from_recovery(self):
        if self.recovery.can_return_to_export():
            self.recovery.return_to_export()
        elif self.recovery.can_return():
            self.recovery.return_to_association()
        elif self.recovery.available():
            self.set_analysis_mode(ASSOCIATION_ANALYSIS)

    def _refresh_progress(self, *args):
        if self._occupancy_display is not None and self._occupancy_display[0] != self.compartment_readout_key()[0]:
            self._restore_occupancy_display()
        presentation = self.interface.presentation
        owner = presentation.owner_text(self.project_state)
        title = f"{presentation.title} · {owner}" if self.project_state.dataset_ready else presentation.title
        self.header_context.setText(presentation.title)
        self.header_context.setToolTip(title)
        self.header_owner.setText(owner if self.project_state.dataset_ready else "")
        self.header_owner.setVisible(self.project_state.dataset_ready)
        self.header_owner.setToolTip(title)
        self.results.refresh_nuclear_table()
        values = statuses(self)
        self.navigation.set_statuses(values)
        self.context_panel.export_page.apply_presentation(presentation, self.project_state)
        if self.navigation.current_workflow == "export" and not self.image_export.busy:
            self.context_panel.export_page.workspace.refresh()
        items = self.recovery.requirements()
        scope = self.recovery.scope()
        self.recovery_notice.bind(scope, items)
        self.assistant.refresh(self, values, scope, items)
        self.return_to_multi.setVisible(self.multi_panel.can_return())
        self.return_to_multi.setEnabled(self.recovery.available())
        can_return = self.recovery.can_return()
        export_return = self.recovery.can_return_to_export()
        self.return_to_association.setVisible(export_return or can_return or (
            self.navigation.current_workflow == "proofreading" and self._association_handoff))
        self.return_to_association.setEnabled(self.recovery.available())
        self.return_and_recalculate.setVisible(bool(can_return and self.recovery.return_execution()))
        self.return_and_recalculate.setEnabled(self.recovery.available())
        self.return_to_association.setText("Return to Export Workspace" if export_return else "Return to Association" if can_return else "Return to Association Analysis")
        dashboards = (self.results.dashboard, self.nuclear_panel.dashboard, self.multi_panel)
        selected = self.recovery.selection()[0] if presentation.association else 0
        for index, dashboard in enumerate(dashboards):
            relevant = self.navigation.current_workflow == "quantification" and index == selected
            dashboard.recovery_controls.bind(scope, items if relevant else ())
        self.results.sync_plots(presentation)
        basic = self.interface.profile == "Basic"
        self.context_panel.quantification_page.apply_presentation(presentation, basic)
        if self.navigation.current_workflow == "export":
            self.image_export.refresh_scientific()
        self.results.dashboard.refresh()
        self.interface.refresh_disclosures()
        if self.navigation.current_workflow == "pair_selection":
            self.matching_display.refresh_pair_selection()
        if "Running" in values.values():
            self._progress_timer.start(350)

    def _show_dashboard(self):
        if self.interface.presentation.association and self.project_state.nuclear_pairs.modality:
            self.nuclear_panel.open_dashboard()
            return
        self.toggle_results_action.setChecked(True)
        self.results.setCurrentWidget(self.results.dashboard_page)
        self.results.dashboard.refresh(force=True)

    def _show_mask_review(self) -> None:
        self.set_workflow("mask_review")

    def _sync_edge_buttons(self):
        arrows = Qt.ArrowType
        for button, visible, name, hide, show in (
            (self.navigation_edge_button, self.toggle_navigation_action.isChecked(),
             "viewer tools", arrows.LeftArrow, arrows.RightArrow),
            (self.context_collapse_button, self.toggle_context_action.isChecked(),
             "parameters", arrows.RightArrow, arrows.LeftArrow),
            (self.results_collapse_button, self.toggle_results_action.isChecked(),
             "results / preview", arrows.DownArrow, arrows.UpArrow),
        ):
            label = ("Collapse " if visible else "Expand ") + name
            button.setArrowType(hide if visible else show)
            button.setAccessibleName(label)
            button.setToolTip(label)

    def _restore_side_width(self, index, width):
        sizes = self.splitter.sizes()
        sizes[1] += sizes[index] - width
        sizes[index] = width
        self.splitter.setSizes(sizes)

    def _navigation_collapsed(self, collapsed):
        if collapsed:
            self._panel_widths[0] = self.navigation.width()
        else:
            self._restore_side_width(0, self._panel_widths[0])
        with QSignalBlocker(self.toggle_navigation_action):
            self.toggle_navigation_action.setChecked(not collapsed)
        self._sync_edge_buttons()

    def _toggle_context(self, visible: bool) -> None:
        if not visible:
            self._panel_widths[1] = self.context_container.width()
        self.context_container.setVisible(visible)
        if visible:
            self._restore_side_width(2, self._panel_widths[1])
        self._sync_edge_buttons()

    def hide_context_panel(self) -> None:
        self.toggle_context_action.setChecked(False)

    def _remember_results_visibility(self, _checked):
        self._results_visibility_explicit = True

    def _toggle_results(self, visible):
        if not visible and self.results.height() > 0:
            self.results_height = self.results.height()
        self.results.setVisible(visible)
        if visible:
            available = self.vertical_splitter.height()
            desired = self.results_height or self.results.initial_height(available)
            height = max(80, min(desired, available - 180))
            self.vertical_splitter.setSizes([self.vertical_splitter.height() - self.vertical_splitter.handleWidth() - height, height])
        self._sync_edge_buttons()

    def set_configuration(self, name):
        self.focus_action.setChecked(False)
        show_left, show_right, height = {
            "Default Workspace": (True, True, 0), "Image Focus": (False, False, 0),
            "Proofreading Workspace": (True, True, 180), "Data Inspection": (False, True, 330),
        }[name]
        self.toggle_navigation_action.setChecked(show_left)
        self.toggle_context_action.setChecked(show_right)
        self.splitter.setSizes([235, max(320, self.width() - 590), 350])
        self.toggle_results_action.setChecked(bool(height))
        if height:
            self.results_height = height
            self._toggle_results(True)

    def save_custom_layout(self):
        self.workspace_settings.write(self._focus_snapshot or self.workspace_snapshot(), "custom")
        self.statusBar().showMessage("Custom layout saved", 4000)

    def restore_custom_layout(self):
        if self.geometry_panel.busy:
            self.statusBar().showMessage("Save or discard the active geometry preview before restoring a layout.", 5000)
            return
        snapshot = self.workspace_settings.read("custom")
        if snapshot:
            self.focus_action.setChecked(False)
            self.apply_snapshot(snapshot)
        else:
            self.statusBar().showMessage("Save a custom layout first.", 4000)

    def _workspace_sections(self):
        return (self.tool_section, self.layers_section, self.image_display_panel.section, self.pair_appearance)

    def _detachable_panels(self):
        return {
            "dashboard": (self.results.dashboard_window, self.results.toggle_dashboard),
            "orthogonal": (self.results.section_window, self.results.toggle_sections),
            "graphs": (self.graph_window, self.results.detach_graph),
        }

    def workspace_snapshot(self) -> WorkspaceSnapshot:
        return WorkspaceSnapshot(
            geometry=self.saveGeometry(),
            window_state=self.saveState(),
            splitter_sizes=tuple(self.splitter.sizes()),
            layers_split=bytes(self._expanded_layers_split or self.layers_splitter.saveState()),
            layers_height=self._expanded_layers_height or self.layers_splitter.sizes()[0],
            shell_sections=tuple((section.key, section.expanded) for section in self._workspace_sections()),
            detached_geometry=tuple((key, dialog.saveGeometry())
                                    for key, (dialog, _) in self._detachable_panels().items() if dialog.isVisible()),
            expanded_left=self._panel_widths[0] if self.navigation.collapsed or self.navigation.isHidden() else self.navigation.width(),
            expanded_right=self._panel_widths[1] if self.context_container.isHidden() else self.context_container.width(),
            navigation_collapsed=self.navigation.collapsed,
            navigation_visible=self.toggle_navigation_action.isChecked(),
            context_visible=self.toggle_context_action.isChecked(),
            manual_review=self.navigation.current_workflow == "association_review",
            results_visible=self.toggle_results_action.isChecked(),
            results_height=self.results_height if self.results.isHidden() else self.results.height(),
            results_tab=self.results.tabText(self.results.currentIndex()),
            workflow=self.navigation.current_workflow,
            workflow_subpages=self.navigation.subpage_selections(),
            proofreading_sections=tuple((section.key, section.expanded) for section in
                                        self.context_panel.mask_review_page.proofreading_page.findChildren(CollapsibleSection)),
            project_sections=tuple(
                self.context_panel.project_page.section_states().items()
            ),
        )

    def apply_snapshot(self, snapshot: WorkspaceSnapshot) -> bool:
        restored = bool(self.restoreGeometry(snapshot.geometry))
        if restored and not geometry_intersects_screen(self):
            restored = False
        if not restored:
            self.resize(1440, 900)
            move_to_available_screen(self)
        if not snapshot.window_state.isEmpty():
            self.restoreState(snapshot.window_state)
        self.toggle_navigation_action.setChecked(snapshot.navigation_visible and not snapshot.navigation_collapsed)
        self.toggle_context_action.setChecked(snapshot.context_visible)
        if len(snapshot.splitter_sizes) == 3 and sum(snapshot.splitter_sizes) > 0:
            self.splitter.setSizes(list(snapshot.splitter_sizes))
        sections = dict(snapshot.shell_sections)
        for section in self._workspace_sections():
            if section.key in sections:
                section.set_expanded(sections[section.key])
        self._restore_layers_split(snapshot.layers_split or self._default_layers_split, snapshot.layers_height)
        self._panel_widths = [snapshot.expanded_left, snapshot.expanded_right]
        self.navigation.restore_subpages(snapshot.workflow_subpages)
        self.set_workflow(snapshot.workflow, transfer_inspection=False, manual=snapshot.manual_review and snapshot.workflow == "proofreading")
        self._restore_results(snapshot)
        self.context_panel.project_page.set_section_states(snapshot.project_sections)
        states = dict(snapshot.proofreading_sections)
        for section in self.context_panel.mask_review_page.proofreading_page.findChildren(CollapsibleSection):
            if section.key in states:
                section.set_expanded(states[section.key], emit=False)
        detached = dict(snapshot.detached_geometry)
        for key, (dialog, detach) in self._detachable_panels().items():
            if key in detached:
                if not dialog.isVisible():
                    detach()
                if not dialog.restoreGeometry(detached[key]) or not geometry_intersects_screen(dialog):
                    move_to_available_screen(dialog)
            elif dialog.isVisible():
                dialog.close()
        return restored

    def _restore_layers_split(self, state, height=0):
        if self.layers_section.expanded:
            self.layers_splitter.restoreState(state)
            if height:
                QTimer.singleShot(0, lambda: self._set_layers_height(height))
        else:
            self._expanded_layers_split = state
            self._expanded_layers_height = height or None

    def _restore_results(self, snapshot):
        self.toggle_results_action.setChecked(snapshot.results_visible)
        self.results_height = snapshot.results_height
        if snapshot.results_visible:
            self._toggle_results(True)
        self.results.set_stage(self.navigation.current_workflow, snapshot.results_tab)

    def save_layout(self) -> None:
        if not self._focus_mode:
            self.workspace_settings.save_with_history(self.workspace_snapshot())

    def restore_layout(self) -> bool:
        snapshot = self.workspace_settings.read("current")
        return False if snapshot is None else self.apply_snapshot(snapshot)

    def restore_previous_layout(self) -> bool:
        if self._focus_mode:
            self.focus_action.setChecked(False)
        snapshot = self.workspace_settings.read("previous")
        if snapshot is None:
            self.statusBar().showMessage("No previous workspace layout is available", 4000)
            return False
        self.apply_snapshot(snapshot)
        self.statusBar().showMessage("Previous workspace layout restored", 4000)
        return True

    def reset_layout(self) -> None:
        if self._focus_mode:
            self.focus_action.setChecked(False)
        self.workspace_settings.clear()
        self._restore_layers_split(self._default_layers_split)
        self.toggle_results_action.setChecked(False)
        self.showNormal()
        self.resize(1440, 900)
        self.toggle_navigation_action.setChecked(True)
        self.toggle_context_action.setChecked(True)
        self.splitter.setSizes([255, 835, 350])
        self.set_workflow("project")
        self.context_panel.project_page.set_section_states(
            {key: True for key in self.context_panel.project_page.sections}
        )
        self.statusBar().showMessage("Default workspace layout restored", 4000)

    def set_focus_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._focus_mode:
            return
        if enabled:
            self._restore_detached_dashboard = self.results.dashboard_window.isVisible()
            if self._restore_detached_dashboard:
                self.results.dashboard_window.hide()
            self._restore_detached_sections = self.results.section_window.isVisible()
            if self._restore_detached_sections:
                self.results.section_window.hide()
            self._focus_snapshot = self.workspace_snapshot()
            self._focus_mode = True
            self.toggle_navigation_action.setChecked(False)
            self.toggle_results_action.setChecked(False)
            self.toggle_context_action.setChecked(False)
            self.statusBar().showMessage("Focus Mode active — press Ctrl+Shift+F to exit")
        else:
            self._focus_mode = False
            if getattr(self, "_restore_detached_dashboard", False):
                self.results.dashboard_window.show()
                self._restore_detached_dashboard = False
            if getattr(self, "_restore_detached_sections", False):
                self.results.section_window.show()
                self._restore_detached_sections = False
            if self._focus_snapshot is not None:
                snapshot = self._focus_snapshot
                self.toggle_navigation_action.setChecked(snapshot.navigation_visible and not snapshot.navigation_collapsed)
                self.toggle_context_action.setChecked(snapshot.context_visible)
                self.splitter.setSizes(list(snapshot.splitter_sizes))
                self._panel_widths = [snapshot.expanded_left, snapshot.expanded_right]
                self._restore_results(snapshot)
            self._focus_snapshot = None
            self.statusBar().showMessage("Workspace layout restored")

    def set_theme(self, name):
        if name not in THEMES:
            name = "Dark"
        with QSignalBlocker(self.theme_combo):
            self.theme_combo.setCurrentText(name)
        self.workspace_settings.settings.setValue("appearance/theme", name)
        points = self.workspace_settings.font_points()
        apply_theme(self, name, points)
        self.new_session_button.setMinimumWidth(self.new_session_button.sizeHint().width())
        self.results.orthogonal.schedule()
        for plot in (self.results.graphs, self.results.comparison_graphs):
            plot.refresh_appearance()
        if self.nuclear_panel.stage == "quality_control" and self.nuclear_panel.qc.data:
            self.nuclear_panel.qc.render_key = None
            self.nuclear_panel.qc.draw()
        self.context_panel.preprocessing_page.z_correction_panel.refresh_appearance()
        self.interface.sync()

    def set_font_points(self, points):
        if points in BASE_POINTS:
            self.results.size_matching_columns(points)
            self.workspace_settings.settings.setValue("appearance/points", points)
            self.set_theme(self.theme_combo.currentText())

    def restore_default_appearance(self):
        self.workspace_settings.settings.remove("appearance")
        self.set_font_points(DEFAULT_POINTS)
        self.set_theme("Dark")
        self.matching_display.reset_display()
        self.matching_display.appearance_defaults = self.matching_display.panel.appearance_options()
        self.association_panel._reset_display()
        self.pair_appearance.set_expanded(False)
        self.statusBar().showMessage("Default appearance restored", 4000)

    def showEvent(self, event) -> None:
        super().showEvent(event)


    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "close_project_button"):
            style = (Qt.ToolButtonStyle.ToolButtonIconOnly if self.width() < 1350
                     else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.open_image_button.setToolButtonStyle(style)
            self.close_project_button.setToolButtonStyle(style)
        if hasattr(self, "image_display_panel"):
            # Reserve sidebar space for the workflow at the minimum window height.
            extra = max(0, event.size().height() - self.minimumHeight())
            controls = self.image_display_panel.controls_scroll
            controls.setFixedHeight(min(110 + extra // 2, controls.widget().sizeHint().height()))

    def closeEvent(self, event) -> None:
        if (self.nuclear_panel.execution.busy or self.matching_display.execution.busy or self.geometry_panel.busy
                or self.geometry_panel.guided.worker is not None or self._project_job is not None):
            self.statusBar().showMessage("Finish the active operation before closing.", 5000)
            event.ignore()
            return
        if self._import_thread is not None and self._import_thread.isRunning():
            self._close_when_import_finishes = True
            self.statusBar().showMessage(
                "Waiting for the active image read to finish before closing…"
            )
            event.ignore()
            return
        if (
            self.normalization.busy
            or self.crop_workspace.busy
            or self.z_correction.busy
            or self.image_preparation.busy
            or self.image_export.busy
            or self.segmentation.busy
            or self.filtering.busy
        ):
            self.statusBar().showMessage(
                "Wait for the active preprocessing calculation to finish before exiting."
            )
            event.ignore()
            return
        if not self._closed:
            if not self._confirm_close_project(self.close):
                event.ignore()
                return
            self._closed = True
            self._finish_loading_dialog()
            self.save_layout()
            self.workspace_settings.save_association_appearance(self.matching_display.panel.appearance_options())
            self.workspace_settings.settings.setValue("appearance/association_expanded", self.pair_appearance.expanded)
            self.embedding.viewer.dims.events.current_step.disconnect(self._update_z_status)
            self.association_panel.active = False
            self.association_panel.refresh()
            self.combo_popups.dispose()
            self.geometry_panel.dispose()
            self.mask_context_menu.dispose()
            self.nuclear_panel.activate(None)
            self.multi_panel.activate(None)
            self.matching_display.dispose()
            self.mask_display.dispose()
            self.mask_selection.dispose()
            self.normalization.dispose()
            self.z_correction.dispose()
            self.image_preparation.dispose()
            self.image_export.dispose()
            self.segmentation.dispose()
            self.filtering.dispose()
            self.crop_workspace.dispose()
            self._disconnect_channel_layers()
            self.context_panel.project_page.channel_panel.dispose()
            self.context_panel.preprocessing_page.dispose()
            self.context_panel.export_page.image_preparation_panel.dispose()
            self.context_panel.segmentation_page.dispose()
            self.context_panel.mask_review_page.dispose()
            self.context_panel.quantification_page.dispose()
            self.graph_window.close()
            self.results.dashboard_window.close()
            self.results.orthogonal.dispose()
            self.results.graphs.dispose()
            self.results.comparison_graphs.dispose()
            self.layer_panel.dispose()
            self.image_display_panel.dispose()
            self.viewer_toolbar.dispose()
            self.embedding.shutdown()
        event.accept()
