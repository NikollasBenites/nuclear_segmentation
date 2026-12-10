"""Matching controls and read-only layers in the existing desktop viewer."""
from __future__ import annotations

from .display_names import session_label, session_details
from math import isfinite
from weakref import ref

from qtpy.QtGui import QColor
from qtpy.QtCore import QAbstractTableModel, QModelIndex, QObject, QSignalBlocker, Qt, Signal
from qtpy.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QLabel, QLineEdit, QMenu, QMessageBox, QProgressBar, QSpinBox,
    QStackedWidget, QTableView, QToolButton, QVBoxLayout, QWidget, QWidgetAction,
)

from .association_display import AssociationDisplayControls, DEFAULT_DIM, DisplayCriteria, REASON_LABELS, display_population
from .automatic_matching import COLORS, MatchingSettings
from .matching_appearance import HIGHLIGHT_OPACITIES, MaskAppearance, appearance_control, relationships
from .candidate_explorer import CandidateExplorer
from .matching_explorer import AssociationExplorer, ResultSelection
from .matching_inspection import MatchingInspection, add_population, focus_population
from .matching_navigation import ExplorerPreferences, InspectionLocation, result_key, row_for, sources
from .matching_execution import MatchingExecution
from .collapsible_section import CollapsibleSection
from .mask_selection import pick_population, plain_viewer_click
from .matching_pair import MATCHING_LAYER, MATCHING_ROLES
from .visual_components import MetricGrid, ProportionBar, StatusIndicator, action


class MatchingTable(QAbstractTableModel):
    sorted_rows = Signal()
    columns = (("Nucleus ID", "nuclear_id"), ("Automatic class", "auto_class"),
               ("Auto-linked cyto ID", "accepted_cytoplasmic_id"),
               ("Best cyto ID", "best_cytoplasmic_id"), ("Second cyto ID", "second_cytoplasmic_id"),
               ("Best fraction", "best_nuclear_fraction"), ("Second fraction", "second_nuclear_fraction"),
               ("Total fraction", "total_nuclear_fraction"), ("Candidates", "cytoplasmic_candidate_count"),
               ("Overlap (voxels)", "overlap_voxels"), ("Overlap (µm³)", "overlap_volume_um3"),
               ("Nucleus (µm³)", "nuclear_volume_um3"), ("Best cyto (µm³)", "best_cytoplasmic_volume_um3"),
               ("IoU", "iou"), ("Dice", "dice"), ("Automatic reason", "classification_reason"))

    def __init__(self, parent):
        super().__init__(parent)
        self.result = None
        self.rows = []
        self.row_numbers = {}
        self.order = 0, Qt.SortOrder.AscendingOrder

    def show_result(self, result):
        if self.result is not result:
            self.result = result
            self.sort(*self.order)

    def sort(self, column, order):
        if not 0 <= column < len(self.columns):
            return
        field = self.columns[column][1]

        def sort_key(row):
            value = getattr(row, field)
            return value is None, value

        self.beginResetModel()
        self.order = column, order
        rows = self.result.nuclei if self.result else ()
        self.rows = sorted(rows, key=sort_key, reverse=order == Qt.SortOrder.DescendingOrder)
        self.row_numbers = {row.nuclear_id: i for i, row in enumerate(self.rows)}
        self.endResetModel()
        self.sorted_rows.emit()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.columns) if not parent.isValid() else 0

    def headerData(self, section, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section][0]
        return super().headerData(section, orientation, role)

    def data(self, index, role):
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.UserRole) and index.isValid():
            row = self.rows[index.row()]
            value = getattr(row, self.columns[index.column()][1])
            if role == Qt.ItemDataRole.UserRole:
                return value
            if self.columns[index.column()][1].endswith("_nuclear_fraction"):
                return f"{value:.2%}"
            if isinstance(value, float):
                return f"{value:.6g}"
            return "—" if value is None else str(value)


class MatchingPanel(QWidget):
    inspection_table_requested = Signal(str)
    _default_opacity = 45

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 0)
        self.selectors = {}
        self.summaries = {}
        self.visibility = {}
        self.opacity = {}
        self.styles = {}
        for role in MATCHING_ROLES:
            layout = self._section(root, role, f"{role.title()} Masks")
            label = QLabel(f"{role.title()} Session")
            selector = self.selectors[role] = QComboBox()
            selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            selector.setAccessibleName(label.text())
            label.setBuddy(selector)
            layout.addWidget(label)
            layout.addWidget(selector)
            self.summaries[role] = self._note(layout)

        compatibility = self._section(root, "compatibility", "Compatibility")
        self.compatibility = self._note(compatibility)
        visualization = self._section(root, "visualization", "Visualization")
        self.show_inputs = action("Show Pair Masks", "labels")
        self.show_inputs.setToolTip("Show the retained nuclear and cytoplasmic masks for the selected pair.")
        visualization.addWidget(self.show_inputs)
        settings = QToolButton()
        settings.setText("Settings")
        settings.setAccessibleName("Association display settings")
        settings.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(settings)
        settings.setMenu(menu)
        contents = QWidget()
        appearance = QVBoxLayout(contents)
        menu_action = QWidgetAction(menu)
        menu_action.setDefaultWidget(contents)
        menu.addAction(menu_action)
        for role in MATCHING_ROLES:
            self.styles[role] = appearance_control(appearance, role)
            visible = self.visibility[role] = QCheckBox(f"{role.title()} masks")
            visible.setAccessibleName(f"Show {role} masks")
            visualization.addWidget(visible)
            label = QLabel(f"{role.title()} opacity")
            opacity = self.opacity[role] = QSpinBox()
            opacity.setRange(0, 100)
            opacity.setSuffix("%")
            opacity.setAccessibleName(label.text())
            label.setBuddy(opacity)
            appearance.addWidget(label)
            appearance.addWidget(opacity)
        self.class_colors = QCheckBox("Class colors")
        self.class_colors.setToolTip("Color nuclei by their automatic classifications.")
        appearance.addWidget(self.class_colors)
        visualization.addWidget(settings)
        self.display_controls = AssociationDisplayControls(visualization, appearance)
        highlights = CollapsibleSection("highlights", "Highlight Appearance", expanded=False)
        highlight_layout = QVBoxLayout()
        self.highlight_controls = {}
        for kind, default in HIGHLIGHT_OPACITIES.items():
            label = QLabel(f"{kind.title()} highlight opacity")
            control = self.highlight_controls[kind] = QSpinBox()
            control.setRange(0, 100)
            control.setValue(default)
            control.setSuffix("%")
            control.setAccessibleName(label.text())
            label.setBuddy(control)
            highlight_layout.addWidget(label)
            highlight_layout.addWidget(control)
        reset = action("Reset Highlight Appearance", "reset")
        reset.clicked.connect(self.reset_highlight_appearance)
        highlight_layout.addWidget(reset)
        highlights.set_content_layout(highlight_layout)
        appearance.addWidget(highlights)
        self.pick_target = QComboBox()
        self.pick_target.setAccessibleName("Mask selection target")
        self.pick_target.addItems(["Nuclear", "Cytoplasmic"])
        self.selection_status = self._note(root)
        self.manual_outcome = self._note(root)
        self.manual_outcome.setAccessibleName("Manual review status and final target")
        self.custom_advanced = self._note(root)
        self.custom_advanced.setText("Custom advanced settings active")
        self.custom_advanced.setToolTip("Expand Scientific matching thresholds to inspect the next run settings.")
        self.custom_advanced.hide()
        automatic = self._section(root, "automatic", "Scientific matching thresholds")
        self.total_minimum = self._fraction(automatic, "Minimum total overlap fraction")
        self.minimum = self._fraction(automatic, "Minimum best overlap fraction")
        self.maximum = self._fraction(automatic, "Maximum second-best overlap fraction")
        self.threshold_warning = StatusIndicator()
        self.threshold_warning.hide()
        automatic.addWidget(self.threshold_warning)
        self.defaults = action("Restore Defaults", "restore")
        automatic.addWidget(self.defaults)
        self.run = action("Run Automatic Matching", "link", "primary")
        root.addWidget(self.run)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Automatic matching progress")
        root.addWidget(self.progress)
        results = self._section(root, "results", "Matching Results")
        self.result_status = StatusIndicator()
        results.addWidget(self.result_status)
        self.result_metrics = MetricGrid()
        self.result_actions = MetricGrid()
        self.proportions = ProportionBar()
        self.metric_filters = ()
        self.dashboard_result = None
        results.addWidget(self.result_metrics)
        results.addWidget(self.proportions)
        results.addWidget(self.result_actions)
        self.summary = self._note(results)
        self.summary.setObjectName("secondaryText")
        self.table = QTableView()
        self.table.setAccessibleName("Automatic classifications by nuclear ID")
        self.table_model = MatchingTable(self.table)
        self.table.setModel(self.table_model)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.verticalHeader().hide()
        self.table.setMinimumHeight(90)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        results.addWidget(self.table)
        self.graphs = action("View Matching Graphs", "bars")
        results.addWidget(self.graphs)
        associations = self._section(root, "associations", "Association Explorer")
        self.explorer = AssociationExplorer()
        self.explorer_mode = QComboBox()
        self.explorer_mode.setAccessibleName("Association explorer")
        self.explorer_mode.addItems(["Cytoplasmic-first", "Nuclear-first"])
        associations.addWidget(QLabel("Inspect objects by"))
        associations.addWidget(self.explorer_mode)
        associations.addWidget(QLabel("Direct mask selection target"))
        associations.addWidget(self.pick_target)
        self.cross_correction = action("", "segment", "analysis")
        self.cross_correction.hide()
        self.edit_selected = action("Edit selected geometry…", "paint", "inspection")
        self.review_selected = action("Review association…", "review", "analysis")
        associations.addWidget(self.edit_selected)
        associations.addWidget(self.cross_correction)
        associations.addWidget(self.review_selected)
        self.candidate_explorer = CandidateExplorer()
        self.display_overlap = QDoubleSpinBox()
        self.display_overlap.setRange(0, 100)
        self.display_overlap.setSuffix(" %")
        self.display_overlap.setAccessibleName("Minimum candidate overlap for display only")
        self.display_overlap.setToolTip("Fraction of the complete nucleus. Filters candidate rows only.")
        advanced = self._section(associations, "candidate_display", "Candidate display filter")
        advanced.addWidget(QLabel("Minimum Candidate Overlap (% of nucleus)"))
        advanced.addWidget(self.display_overlap)

        self.display_overlap.valueChanged.connect(lambda value: self.explorer.set_display_fraction(value / 100))
        self.display_overlap.valueChanged.connect(lambda value: self.candidate_explorer.set_display_fraction(value / 100))
        pages = QStackedWidget()
        pages.addWidget(self.explorer)
        pages.addWidget(self.candidate_explorer)
        associations.addWidget(pages)
        self.explorer_mode.currentIndexChanged.connect(pages.setCurrentIndex)
        self.explorer_mode.activated.connect(lambda: self.inspection_table_requested.emit("objects"))
        for text, key in (("Open Objects Table", "objects"), ("Open Candidates Table", "candidates")):
            button = action(text, "other")
            button.clicked.connect(lambda _, key=key: self.inspection_table_requested.emit(key))
            associations.insertWidget(4, button)
        self.reset_explorer = action("Reset Explorer Filters", "reset")
        self.reset_explorer.clicked.connect(self.reset_inspection_filters)
        associations.addWidget(self.reset_explorer)
        self.defaults.clicked.connect(self.reset_thresholds)
        root.addStretch(1)
        self.reset_appearance()
        self.sections = {s.key: s for s in self.findChildren(CollapsibleSection)}
        self.sections["candidate_display"].set_expanded(False, emit=False)
        self._inspecting = False

    def present_result(self, current):
        if current != self._inspecting:
            self._inspecting = current
            # Keep both population summaries accessible when a valid result is empty.
            self.sections["compatibility"].set_expanded(not current)
            self.sections["results"].set_expanded(current)
            self.sections["associations"].set_expanded(current)

    @staticmethod
    def _fraction(layout, title):
        control = QLineEdit()
        control.setAccessibleName(title)
        label = QLabel(title)
        label.setWordWrap(True)
        label.setBuddy(control)
        layout.addWidget(label)
        layout.addWidget(control)
        return control

    def reset_thresholds(self):
        settings = MatchingSettings()
        self.total_minimum.setText(str(settings.minimum_total_overlap_fraction))
        self.minimum.setText(str(settings.match_min))
        self.maximum.setText(str(settings.second_max))

    def threshold_input(self):
        """Return the next-run settings or identify the input that needs attention."""
        values = []
        for field in (self.total_minimum, self.minimum, self.maximum):
            try:
                value = float(field.text())
            except ValueError:
                return None, field, f"{field.accessibleName()} must be a number between 0 and 1."
            if not isfinite(value) or not 0 <= value <= 1:
                return None, field, f"{field.accessibleName()} must be a finite number between 0 and 1."
            values.append(value)
        total, best, second = values
        if best == 0:
            return None, self.minimum, "Minimum best overlap fraction must be greater than zero."
        if total > best:
            return None, self.total_minimum, "Minimum total overlap fraction must be at most the minimum best overlap fraction."
        return MatchingSettings(best, second, total), None, ""

    def sync_thresholds(self, settings):
        with QSignalBlocker(self.total_minimum), QSignalBlocker(self.minimum), QSignalBlocker(self.maximum):
            self.total_minimum.setText(str(settings.minimum_total_overlap_fraction) if settings else "")
            self.minimum.setText(str(settings.match_min) if settings else "")
            self.maximum.setText(str(settings.second_max) if settings else "")

    def reset_inspection_filters(self):
        ui = self.candidate_explorer
        with QSignalBlocker(self.explorer.accepted):
            self.explorer.accepted.setCurrentIndex(0)
        for control in (ui.accepted, ui.classes, ui.review_filter):
            with QSignalBlocker(control):
                control.setCurrentIndex(0)
        with QSignalBlocker(ui.multiple):
            ui.multiple.setChecked(False)
        ui.focus_population(None)
        self.display_overlap.setValue(0)
        self.explorer._filter()
        ui._filter()

    def reset_appearance(self):
        self.reset_mask_options()
        self.display_controls.restore_options()
        self.display_controls.apply_filters()

    def highlight_opacities(self):
        return {kind: control.value() for kind, control in self.highlight_controls.items()}

    def reset_highlight_appearance(self):
        for kind, value in HIGHLIGHT_OPACITIES.items():
            self.highlight_controls[kind].setValue(value)

    def reset_mask_options(self):
        with QSignalBlocker(self.class_colors):
            self.class_colors.setChecked(False)
        for role in MATCHING_ROLES:
            visible, opacity = self.visibility[role], self.opacity[role]
            with QSignalBlocker(visible), QSignalBlocker(opacity), QSignalBlocker(self.styles[role]):
                self.styles[role].setCurrentIndex(0)
                visible.setChecked(True)
                opacity.setValue(self._default_opacity)

    def appearance_options(self):
        controls = self.display_controls
        return {
            "mode": controls.mode.currentData(), "dim_percent": controls.dim.value(),
            "related": bool(controls.cytoplasmic.currentData()),
            "classified": self.class_colors.isChecked(),
            "highlights": self.highlight_opacities(),
            **{role: [self.styles[role].currentIndex(), self.visibility[role].isChecked(),
                      self.opacity[role].value()] for role in MATCHING_ROLES},
        }

    def apply_appearance_options(self, options):
        highlights = options.get("highlights", {})
        for kind, default in HIGHLIGHT_OPACITIES.items():
            value = highlights.get(kind) if isinstance(highlights, dict) else None
            with QSignalBlocker(self.highlight_controls[kind]):
                self.highlight_controls[kind].setValue(value if type(value) is int and 0 <= value <= 100 else default)
        self.reset_mask_options()
        self.display_controls.apply_filters()
        for role in MATCHING_ROLES:
            values = options.get(role)
            if not isinstance(values, list) or len(values) != 3:
                continue
            style, visible, opacity = values
            if type(style) is int and type(visible) is bool and type(opacity) is int:
                with QSignalBlocker(self.styles[role]), QSignalBlocker(self.visibility[role]), QSignalBlocker(self.opacity[role]):
                    self.styles[role].setCurrentIndex(min(max(0, style), self.styles[role].count() - 1))
                    self.visibility[role].setChecked(visible)
                    self.opacity[role].setValue(opacity)
        with QSignalBlocker(self.class_colors):
            self.class_colors.setChecked(options.get("classified") is True)
        dim = options.get("dim_percent")
        self.display_controls.restore_options(options.get("mode"), dim if type(dim) is int else DEFAULT_DIM,
                                              options.get("related") is True)

    @staticmethod
    def _section(root, key, title):
        section = CollapsibleSection(key, title)
        layout = QVBoxLayout()
        layout.setContentsMargins(8, 5, 8, 8)
        section.set_content_layout(layout)
        root.addWidget(section)
        return layout

    @staticmethod
    def _note(layout):
        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(label)
        return label


class MatchingDisplay(QObject):
    """Present a captured pair without adopting the active session's layer ownership."""


    legend_changed = Signal(object)
    population_changed = Signal()
    results_presented = Signal()

    def __init__(self, viewer, state, panel, session_display, parent=None):
        super().__init__(parent)
        self.viewer = viewer
        self.state = state
        self.panel = panel
        self.session_display = session_display
        self.layers = {}
        self._pair = state.matching_pair
        self._threshold_context = None
        self._displayed = None
        self._default_preferences = ExplorerPreferences.capture(panel)
        self.appearance_defaults = panel.appearance_options()
        self._preferences_key = None
        self.locations = {}
        self.review_choices = {}
        self._unavailable = ""
        self._previous_layer = None
        self._active = False
        self.viewer_selection = None
        self._requested = False
        self._showing = False
        self._syncing = False
        self._isolated_ids = None
        self._pick_ids = {}
        self._dashboard_query = None
        self._dashboard_previous = None
        self.dashboard_scope = None
        self._scope_cache = None
        self.renderer = MaskAppearance(viewer, state)
        self.inspection = MatchingInspection(self)
        viewer.mouse_drag_callbacks.append(self._pick)
        viewer.dims.events.order.connect(self.render)
        viewer.dims.events.ndisplay.connect(self.render)
        panel.table_model.sorted_rows.connect(self.render)
        panel.table.selectionModel().currentRowChanged.connect(self._result_row)
        for box in panel.styles.values():
            box.currentIndexChanged.connect(self.render)
        for control in panel.highlight_controls.values():
            control.valueChanged.connect(self.render)
        panel.explorer_mode.currentIndexChanged.connect(self._explorer_changed)
        panel.candidate_explorer.changed.connect(self.render)
        panel.candidate_explorer.focus_requested.connect(self._focus_candidate)
        panel.candidate_explorer.navigated.connect(self._candidate_navigated)
        state.association_review_changed.connect(self._review_changed)
        self.execution = MatchingExecution(state, self)
        self.execution.changed.connect(self.refresh)
        self.execution.progress_changed.connect(self._progress)
        panel.total_minimum.textChanged.connect(self._settings_changed)
        panel.minimum.textChanged.connect(self._settings_changed)
        panel.maximum.textChanged.connect(self._settings_changed)
        panel.run.clicked.connect(self.execution.start)
        panel.class_colors.toggled.connect(self._toggle_colors)
        panel.display_controls.changed.connect(self._display_changed)
        panel.display_controls.defaults_requested.connect(self.reset_display)
        self._state_signals = (
            state.sessions_changed, state.channels_changed, state.matching_selection_changed,
            state.segmentation_result_changed, state.filtering_result_changed,
            state.inactive_session_validity_changed, state.calibration_changed, state.matching_result_changed,
        )
        for signal in self._state_signals:
            signal.connect(self.refresh)
        panel.show_inputs.clicked.connect(self.show)
        viewer.layers.events.removed.connect(self._removed)
        for role in MATCHING_ROLES:
            panel.selectors[role].currentIndexChanged.connect(lambda _, role=role: self._select(role))
            panel.visibility[role].toggled.connect(lambda visible, role=role: self._set_visible(role, visible))
            panel.opacity[role].valueChanged.connect(lambda value, role=role: self._set_opacity(role, value))

    def _review_changed(self):
        if self.dashboard_scope is not None and self.dashboard_scope.reviewed:
            self.clear_dashboard_scope(render=False)
        self.panel.display_controls.invalidate()
        ui = self.panel.candidate_explorer
        if self._active and ui.result is self._pair.current_result:
            ui._filter()
        self.render()

    def set_active(self, active, *, preserve_scope=False):
        if self._active == active:
            return
        if not active:
            self._save_location()
            if not preserve_scope:
                self.clear_dashboard_scope()
        self._active = active
        if active:
            self.refresh()
        else:
            self._stop_showing()
            if not preserve_scope and self.viewer_selection is not None:
                self.present_viewer_selection(None, {}, {})
            self.panel.table_model.show_result(None)
            self.panel.explorer.set_result(None, "Matching inactive.")
            self.panel.candidate_explorer.set_result(None, self._pair.review)
            self.panel.candidate_explorer.isolate.setChecked(False)
            self.panel.selection_status.clear()
            self.panel.manual_outcome.clear()
            self.legend_changed.emit(None)

    def proofreading_target(self):
        p = self.panel
        index = p.explorer.index
        if not self._active or not index or index.result is not self._pair.current_result:
            return None
        if p.explorer_mode.currentIndex():
            ui = p.candidate_explorer
            if ui.nucleus is None:
                return None
            role, label = ui.focus_role, ui.focus_id
            refs = (ui.selection().ids or tuple(ui.by_nucleus[ui.nucleus])) if role == "nuclear" else (ui.nucleus,)
        else:
            selected = p.explorer.selection
            if not selected:
                return None
            role, label = selected.focus_role, selected.focus_id
            refs = (selected.cytoplasmic_id,) if role == "nuclear" else selected.associated_ids
        selection = ResultSelection(ref(index.result), index.result.statistics.population_identity)
        return selection, role, label, refs

    def _save_location(self):
        index = self.panel.explorer.index
        if index is not None and not self._unavailable:
            self.locations[result_key(index.result)] = InspectionLocation.capture(self)

    def _pair_key(self):
        return (self.state.session_revision().project_id, *(self._pair.session_id(role) for role in MATCHING_ROLES))

    def location(self):
        return self.locations.get(self._pair_key())

    def review_nucleus(self, result):
        loc = self.location()
        choice = self.review_choices.get(result_key(result))
        if choice is None and loc is not None:
            choice = loc.revisions, loc.inspected_nucleus
        if choice and choice[1] is not None:
            if choice[0] != sources(result) or choice[1] not in result.statistics.nuclear_voxels:
                return None, True
            return choice[1], False
        return None, False

    def remember_review_nucleus(self, result, label):
        if result is self._pair.current_result and label in result.statistics.nuclear_voxels:
            self.review_choices[result_key(result)] = sources(result), label

    def show(self):
        if self._active:
            self.refresh(request_visualization=True)

    def _result_row(self, current, previous):
        if self._syncing:
            return
        if current.isValid() and self.panel.table_model.result is self._pair.current_result:
            label = self.panel.table_model.rows[current.row()].nuclear_id
            self.select_object("nuclear", label)
            if self.panel.candidate_explorer.follow.isChecked() and "nuclear" in self.layers:
                focus_population(self.viewer, self.state, self.layers["nuclear"], label)

    def _pick(self, viewer, event):
        review = self.parent().association_panel
        if not (self._active or review.active and review.layers):
            return
        result = self._pair.current_result
        if not (yield from plain_viewer_click(event)) or result is None or result is not self._pair.current_result:
            return
        layers = self.layers if self._active else dict(zip(MATCHING_ROLES, review.layers))
        shown = self._pick_ids if self._active else review.pick_ids
        renderer = self.renderer if self._active else review.renderer
        rendered = {role: renderer.edges[role][1] if self.panel.styles[role].currentIndex() == 1
                    and role in renderer.edges else layer for role, layer in layers.items()}
        preferred = self.panel.pick_target.currentText().lower()
        if self.dashboard_scope is not None:
            active = viewer.layers.selection.active
            preferred = next((role for role in layers if active in (layers[role], rendered[role])), preferred)
        picked = pick_population(rendered, preferred, viewer, event, shown)
        self.viewer_selection = (result, *picked) if picked else None
        if self._active:
            if picked:
                self.select_object(*picked)
            elif self.dashboard_scope is not None:
                explorer = self.panel.candidate_explorer if self.panel.explorer_mode.currentIndex() else self.panel.explorer
                explorer.clear_inspection(False)
            self.present_viewer_selection(self.panel.explorer.index, layers, shown)
        elif review.active:
            if picked:
                review.select_object(*picked)
            self.present_viewer_selection(review.index, layers, shown)

    def present_viewer_selection(self, index, layers, shown):
        window = self.parent()
        if not hasattr(window, "results"):
            return
        summary = window.results.dashboard.inspected_mask
        if self.viewer_selection is not None and index is not None:
            result, role, label = self.viewer_selection
            layer = layers.get(role)
            visible_ids = shown.get(role)
            if (result is index.result and layer is not None and layer.visible and layer.opacity
                    and (visible_ids is None or label in visible_ids)):
                owner = self._pair.session_id(role)
                name = session_label(self.state, self.state.sessions[owner])
                stats = result.statistics
                if role == "nuclear":
                    row = index.nuclei[label]
                    status = self._pair.review.status(result, label)
                    lines = [f"{name} · Nuclear #{label} · {row.auto_class} · {row.classification_reason} · "
                             f"accepted target {row.accepted_cytoplasmic_id or '—'} · review {status}"]
                    pairs = ((label, cyto) for cyto in index.by_nucleus[label])
                else:
                    count = index.objects[label].accepted_count
                    lines = [f"{name} · Cytoplasmic #{label} · {count} accepted nuclei"]
                    pairs = ((nucleus, label) for nucleus, _ in index.overlaps[label])
                for nucleus, cyto in pairs:
                    shared = stats.intersections[nucleus, cyto]
                    n, c = stats.nuclear_voxels[nucleus], stats.cytoplasmic_voxels[cyto]
                    lines.append(f"Nuclear #{nucleus} → Cytoplasmic #{cyto} · {index.nuclei[nucleus].auto_class} · "
                                 f"reference {shared/n:.1%} · target {shared/c:.1%} · "
                                 f"IoU {shared/(n+c-shared):.3f} · {shared:,} shared voxels")
                summary.setText("\n".join(lines))
                summary.show()
                window.mask_selection.present_external(self, layer, label, highlight=False)
                return
        self.viewer_selection = None
        summary.clear()
        summary.hide()
        window.mask_selection.present_external(self)

    def select_object(self, role, label):
        if self._syncing or not self._active:
            return
        index = self.panel.explorer.index
        if not index or index.result is not self._pair.current_result:
            return
        nuclear = role == "nuclear"
        if label not in (index.nuclei if nuclear else index.objects):
            return
        switching = self.panel.explorer_mode.currentIndex() != int(nuclear)
        was_isolated = (self.panel.candidate_explorer.isolate.isChecked() if not nuclear
                        else bool(self.inspection.appearance))
        self._syncing = True
        try:
            ui = self.panel.candidate_explorer if nuclear else self.panel.explorer
            self.panel.explorer_mode.setCurrentIndex(int(nuclear))
            if switching and nuclear:
                ui.isolate.setChecked(was_isolated)
            if nuclear and ui.classes.currentText() not in ("All classes", index.nuclei[label].auto_class):
                ui.classes.setCurrentIndex(0)
            if nuclear:
                row = index.nuclei[label]
                if ui.accepted.currentIndex() and ui.accepted.currentIndex() - 1 != int(row.accepted_cytoplasmic_id is not None):
                    ui.accepted.setCurrentIndex(0)
                if ui.review_filter.currentIndex() and ui.review_filter.currentText() != self._pair.review.status(index.result, label):
                    ui.review_filter.setCurrentIndex(0)
                if ui.multiple.isChecked() and len(index.by_nucleus[label]) < 2:
                    ui.multiple.setChecked(False)
                if ui.exact_population:
                    ui.focus_context(label)
                elif ui.dashboard_population is not None and label not in ui.dashboard_population:
                    ui.focus_population(None)
            else:
                if ui.dashboard_population is not None:
                    ui.focus_context(label)
                elif ui.accepted.currentIndex() and ui.accepted.currentIndex() - 1 != min(index.objects[label].accepted_count, 2):
                    ui.accepted.setCurrentIndex(0)
            pos = next((i for i, row in enumerate(ui.objects.model().rows) if row[0] == label), None)
            if pos is None:
                return
            ui.objects.selectRow(pos)
            if nuclear:
                ui._object_changed(ui.objects.currentIndex())
            else:
                ui._object_clicked(ui.objects.currentIndex())
        finally:
            self._syncing = False
        if switching and not nuclear and was_isolated:
            self.inspection.isolate()
        else:
            self.render()

    def _explorer_changed(self):
        self.inspection.reset()
        if not self._syncing:
            self.show()
            self.render()

    def _candidate_navigated(self):
        if self.panel.candidate_explorer.follow.isChecked():
            self._focus_candidate()

    def _focus_candidate(self):
        ui = self.panel.candidate_explorer
        if self._syncing or not self._active or self.panel.explorer_mode.currentIndex() != 1:
            return
        if ui.result is self._pair.current_result and ui.focus_id is not None:
            if ui.focus_role not in self.layers:
                self.show()
            if ui.focus_role in self.layers:
                focus_population(self.viewer, self.state, self.layers[ui.focus_role], ui.focus_id)

    def render(self, *args):
        if self._syncing or not self._active:
            return
        index = self.panel.explorer.index
        scope = self.dashboard_scope
        focus = isolated = None
        marks = {}
        if index and index.result is self._pair.current_result:
            if self.panel.explorer_mode.currentIndex():
                ui = self.panel.candidate_explorer
                if ui.result is index.result and ui.nucleus is not None:
                    focus = ui.focus_role, ui.focus_id
                    if ui.isolate.isChecked():
                        ids = ui.selection().ids or ui.by_nucleus[ui.nucleus]
                        isolated = {"nuclear": {ui.nucleus}, "cytoplasmic": set(ids)}
            else:
                ui = self.panel.explorer
                s = ui.selection
                if s:
                    focus = s.focus_role, s.focus_id
                    if self.inspection.appearance:
                        ids = set(s.associated_ids)
                        if ui.include.isChecked():
                            ids.update(s.other_candidate_ids)
                        isolated = {"nuclear": ids, "cytoplasmic": {s.cytoplasmic_id}}
                ui.restore.setEnabled(bool(self.inspection.appearance))
        else:
            index = None
        message = ""
        outcome = ""
        if focus:
            role, label = focus
            marks = relationships(index, role, label, scope.targets if scope is not None and scope.result is index.result else None)
            if isolated is not None:
                if role == "cytoplasmic" and not self.panel.explorer_mode.currentIndex() and not ui.include.isChecked():
                    marks = {k: v for k, v in marks.items() if v != "candidate"}
                if self.panel.explorer_mode.currentIndex() and role == "nuclear":
                    marks = {k: v for k, v in marks.items() if v != "candidate" or k[1] in isolated[k[0]]}
                for pop, obj in marks:
                    isolated[pop].add(obj)
            if role == "nuclear":
                row = index.nuclei[label]
                review = self._pair.review
                status = review.status(index.result, label)
                record = review.records.get(review.key(label))
                final = record["cytoplasmic_id"] if status == "Matched" else "—"
                message = f"Nucleus {label} · {row.auto_class} · {row.classification_reason}"
                outcome = f"Manual: {status} · Final target: {final}"
            else:
                message = f"Cytoplasmic object {label} · {index.objects[label].accepted_count} accepted nuclei"
        if focus:
            self.review_choices.pop(result_key(index.result), None)
            self._unavailable = ""
        message = message or self._unavailable
        self._isolated_ids = isolated
        controls = self.panel.display_controls
        population, scope = self.display_population(index)
        selected, dim, accepted = controls.effects(population, isolated, scope=scope)
        self._pick_ids = {} if dim else selected
        controls.summarize(index, population, focus, isolated, selected, dim,
                           self.panel.visibility["nuclear"].isChecked())
        for card, query in zip(self.panel.result_actions.cards, self.panel.metric_filters, strict=True):
            card.setChecked(controls.criteria == query and (scope is None or not scope.reviewed))
        # Offer the opposite inspection direction when it has an applicable correction.
        cross = self.panel.cross_correction
        use_watershed = bool(focus and focus[0] == "cytoplasmic" and self.panel.explorer_mode.currentIndex() == 1)
        use_merge = bool(focus and focus[0] == "nuclear" and self.panel.explorer_mode.currentIndex() == 0
                         and len(index.by_nucleus[focus[1]]) >= 2)
        cross.setVisible(use_watershed or use_merge)
        if use_watershed or use_merge:
            cross.setText("Guided Watershed" if use_watershed else "Inspect Merge Candidates")
            cross.setToolTip(f"Inspect correction options for object {focus[1]}.")
        self.panel.edit_selected.setEnabled(bool(focus and index))
        self.panel.review_selected.setEnabled(bool(index))
        self.panel.selection_status.setText(message)
        self.panel.manual_outcome.setText(outcome)
        self.panel.manual_outcome.setVisible(bool(outcome))
        self.legend_changed.emit(message if index or message else None)
        table = self.panel.table
        with QSignalBlocker(table.selectionModel()):
            if focus and focus[0] == "nuclear" and focus[1] in self.panel.table_model.row_numbers:
                table.selectRow(self.panel.table_model.row_numbers[focus[1]])
            else:
                table.setCurrentIndex(QModelIndex())
                table.clearSelection()
        if (self.viewer_selection is not None and index is not None and focus is not None
                and self.viewer_selection[0] is index.result):
            previous_role, previous_label = self.viewer_selection[1:]
            visible = self._pick_ids.get(previous_role)
            if visible is None or previous_label in visible:
                self.viewer_selection = (index.result, *focus)
        if len(self.layers) == 2:
            classified = self.panel.class_colors.isChecked() or controls.constrained or scope is not None
            self.renderer.render(self.layers, self.panel.styles, index, classified, marks, isolated,
                                 selected=selected, background_alpha=dim, accepted=accepted,
                                 highlight_opacities=self.panel.highlight_opacities())
        self.present_viewer_selection(index, self.layers, self._pick_ids)
        self.population_changed.emit()

    def display_population(self, index):
        controls = self.panel.display_controls
        scope = self.dashboard_scope
        population = controls.populations(index, self._pair.review)
        if scope is not None and index is not None and scope.result is index.result:
            if scope.criteria is None or scope.reviewed:
                if self._scope_cache is None:
                    self._scope_cache = display_population(index, self._pair.review, controls.criteria,
                                                           scope=scope.nuclei, reviewed=scope.reviewed)
                population = self._scope_cache
        else:
            scope = None
        return population, scope

    def _display_changed(self):
        if self._syncing:
            return
        scope = self.dashboard_scope
        controls = self.panel.display_controls
        if scope is not None and (controls.criteria != self._scope_criteria
                                  or (scope.cytoplasmic is not None and not controls.cytoplasmic.currentData())):
            self.clear_dashboard_scope(render=False)
        if self._active:
            if self.dashboard_scope is None and self._dashboard_query != self.panel.display_controls.criteria:
                self._dashboard_query = None
                self._dashboard_previous = None
                self.panel.candidate_explorer.focus_population(None)
            if self._pair.current_result is not None and len(self.layers) != len(MATCHING_ROLES):
                self.show()
            else:
                self.render()

    def reset_display(self):
        self.clear_dashboard_scope(render=False)
        self._dashboard_query = self._dashboard_previous = None
        self._syncing = True
        try:
            self.inspection.reset()
            self.panel.candidate_explorer.isolate.setChecked(False)
            self.panel.reset_appearance()
            for role, layer in self.layers.items():
                layer.visible = self.panel.visibility[role].isChecked()
                layer.opacity = self.panel.opacity[role].value() / 100
        finally:
            self._syncing = False
        self.render()

    def _dashboard_filter(self, query):
        if self.panel.dashboard_result is not self._pair.current_result:
            return
        if self.dashboard_scope is not None and query == self.dashboard_scope.criteria:
            self.clear_dashboard_scope()
            return
        self.clear_dashboard_scope(render=False)
        self.inspection.reset()
        self.panel.candidate_explorer.isolate.setChecked(False)
        controls = self.panel.display_controls
        if query == self._dashboard_query:
            previous = self._dashboard_previous
            self._dashboard_query = self._dashboard_previous = None
            controls.apply_filters(previous.classes, reason=previous.reason, review=previous.review, multiple=previous.multiple)
            return
        if self._dashboard_query is None:
            self._dashboard_previous = controls.criteria
        self._dashboard_query = query
        with QSignalBlocker(controls):
            controls.apply_filters(query.classes, reason=query.reason, multiple=query.multiple)
        if query.multiple:
            self.panel.explorer_mode.setCurrentIndex(0)
            self.panel.explorer.accepted.setCurrentIndex(3)
        else:
            ui = self.panel.candidate_explorer
            self.panel.explorer_mode.setCurrentIndex(1)
            ui.focus_population(controls.populations(self.panel.explorer.index, self._pair.review).nuclei)
        self._display_changed()
        if self.parent().toggle_results_action.isChecked():
            self.panel.inspection_table_requested.emit("objects")

    def inspect_dashboard_scope(self, scope):
        review = self.parent().association_panel
        if not (self._active or review.active) or scope.result is not self._pair.current_result:
            return
        if self.dashboard_scope is not None and self.dashboard_scope.title == scope.title:
            self.clear_dashboard_scope()
            return
        controls = self.panel.display_controls
        if self.dashboard_scope is None:
            self._scope_previous = controls.criteria
            self._scope_explorer = self.panel.explorer_mode.currentIndex()
            self._scope_previous_query = self._dashboard_query, self._dashboard_previous
            self._scope_related = controls.cytoplasmic.currentIndex()
            ui = self.panel.candidate_explorer if self._scope_explorer else self.panel.explorer
            self._scope_focus = ((ui.focus_role, ui.focus_id) if self._scope_explorer and ui.focus_id is not None
                                 else (ui.selection.focus_role, ui.selection.focus_id) if not self._scope_explorer and ui.selection
                                 else None)
        self._syncing = True
        try:
            self.inspection.reset()
            self.panel.candidate_explorer.isolate.setChecked(False)
            self.dashboard_scope = scope
            self._scope_cache = None
            self._dashboard_query = None
            with QSignalBlocker(controls):
                criteria = scope.criteria or DisplayCriteria(frozenset(COLORS))
                controls.apply_filters(criteria.classes, reason=criteria.reason, review=criteria.review, multiple=criteria.multiple)
                controls.cytoplasmic.setCurrentIndex(1)
            self._scope_criteria = controls.criteria
            cytoplasmic_first = scope.title in {"Retained cytoplasmic objects", "Multiple associations"}
            self.panel.explorer_mode.setCurrentIndex(0 if cytoplasmic_first else 1)
            self.panel.explorer.focus_population(scope.cytoplasmic if cytoplasmic_first else None)
            self.panel.candidate_explorer.focus_population(scope.nuclei, exact=True)
        finally:
            self._syncing = False
        if review.active:
            review._render()
        elif len(self.layers) == len(MATCHING_ROLES):
            self.render()
        else:
            self.show()

    def clear_dashboard_scope(self, *, render=True):
        scope = self.dashboard_scope
        if scope is None:
            return
        self.dashboard_scope = self._scope_cache = None
        controls = self.panel.display_controls
        syncing, self._syncing = self._syncing, True
        focus = None
        try:
            compatible = scope.result is self._pair.current_result
            if compatible and controls.criteria == self._scope_criteria:
                previous = self._scope_previous
                self._dashboard_query, self._dashboard_previous = self._scope_previous_query
                with QSignalBlocker(controls):
                    controls.apply_filters(previous.classes, reason=previous.reason, review=previous.review,
                                           multiple=previous.multiple)
                self.panel.explorer_mode.setCurrentIndex(self._scope_explorer)
                focus = self._scope_focus
            if controls.cytoplasmic.currentIndex() == 1:
                with QSignalBlocker(controls):
                    controls.cytoplasmic.setCurrentIndex(self._scope_related)
            self.panel.explorer.focus_population(None)
            self.panel.candidate_explorer.focus_population(None)
        finally:
            self._syncing = syncing
        if render and focus is not None:
            self.select_object(*focus)
        elif render:
            self.render()
        if render and self.parent().association_panel.active:
            self.parent().association_panel._render()

    def _stop_showing(self):
        self._remove_layers()
        if self._showing:
            self._showing = False
            self.session_display.resume()
            previous = self._previous_layer
            if previous in self.viewer.layers and previous.visible:
                self.viewer.layers.selection.active = previous
        self._previous_layer = None

    def _progress(self, percent):
        self.panel.progress.setValue(percent)
        self.panel.progress.setFormat("Classifying overlaps…" if percent == 100 else "Counting voxels · %p%")

    def _settings_changed(self):
        settings, _, _ = self.panel.threshold_input()
        # Preserve drafts as typed, including edits that remain invalid.
        self._threshold_context = self._pair, self._pair.selected_pair_ids, settings
        self._pair.set_settings(settings)
        self._show_threshold_warning(settings is None)

    def _show_threshold_warning(self, invalid):
        warning = self.panel.threshold_warning
        _, _, message = self.panel.threshold_input() if invalid else (None, None, "")
        warning.show_status("Outdated", message)
        warning.setVisible(bool(message))

    def _toggle_colors(self, enabled):
        self.refresh(request_visualization=enabled)

    def _select(self, role):
        self.select_pair_session(role, self.panel.selectors[role].currentData())

    def select_pair_session(self, role, session_id):
        pair = self._pair
        if session_id == pair.session_id(role):
            return
        if self.execution.busy or self.parent().geometry_panel.busy:
            self.refresh_pair_selection()
            return
        multi = self.state.multi
        if pair.has_automatic_record and not multi.records:
            answer = QMessageBox.question(
                self.panel, "Change Association Pair?",
                "Switch the displayed association pair? Manual decision history and published evidence remain available for multi-marker analysis.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.refresh_pair_selection()
                return
        pair.select(role, session_id)
        if multi.records and pair.selected_pair_ids in multi.cytoplasmic:
            multi.open_component(*pair.selected_pair_ids)

    def _session_summary(self, session):
        segmentation = ("current" if session.segmentation_is_current else
                        "outdated" if session.segmentation_result else "missing")
        filtering = ("current" if session.filtering_is_current else
                     "outdated" if session.filtering_result or session.pending_geometry_revision is not None
                     else "missing")
        count = (session.filtering_result or {}).get("retained_count")
        summary = f"Segmentation {segmentation} · Filtering {filtering}"
        if count is not None:
            summary += f" · {count:,} retained" if session.filtering_is_current else f" · {count:,} previously retained"
        if segmentation == "outdated" and session.segmentation_invalidation_reason:
            summary += f"\n{session.outdated_segmentation_status}"
        elif filtering == "outdated" and session.measurement_invalidation_reason:
            summary += f"\nMeasurements outdated — {session.measurement_invalidation_reason}. Recalculate measurements."
        return summary

    def _refresh_selector(self, role, check):
        selector = self.panel.selectors[role]
        with QSignalBlocker(selector):
            selector.clear()
            selector.addItem(f"Select a {role} session", None)
            if self.state.dataset_ready:
                channels = {c.index: c.name for c in self.state.channels}
                for session in self.state.sessions.values():
                    if session.scientific_role != role:
                        continue
                    index = session.source_channel_index
                    source = channels.get(index, "Source channel unavailable")
                    title = session_label(self.state, session, channel=True)
                    selector.addItem(title, session.session_id)
                    selector.setItemData(
                        selector.count() - 1, f"{session_details(self.state, session)}\n{self._session_summary(session)}",
                        Qt.ItemDataRole.ToolTipRole,
                    )
            selector.setCurrentIndex(max(0, selector.findData(self._pair.session_id(role))))
            selector.setEnabled(selector.count() > 1 and not self.execution.busy)
            selector.setToolTip(selector.currentText())
        session = self.state.sessions.get(self._pair.session_id(role))
        summary = self._session_summary(session) if session else ""
        if check.input is not None and not check.input.retained_ids:
            summary = f"0 retained · Validated\nNo retained {role} objects. Review filter settings."
        self.panel.summaries[role].setText(summary)

    def refresh_pair_selection(self, inspected=None):
        pair, checks = self._pair.inspect() if inspected is None else inspected
        for role in MATCHING_ROLES:
            self._refresh_selector(role, checks[role])
        if not self.state.dataset_ready:
            message = "Load an image to select matching inputs."
        elif pair is None:
            message = "\n".join(
                f"{self.panel.selectors[role].currentText()} · {role.title()} · {checks[role].message}"
                for role in MATCHING_ROLES if checks[role].input is None
            )
        else:
            message = "Compatible grid and validated retained masks."
        self.panel.compatibility.setText(message)

    def refresh(self, *args, request_visualization=False):
        if self.viewer_selection and self.viewer_selection[0] is not self.state.matching_pair.current_result:
            self.present_viewer_selection(None, {}, {})
        if self.dashboard_scope is not None and self.dashboard_scope.result is not self.state.matching_pair.current_result:
            self.clear_dashboard_scope(render=False)
        if self._pair is not self.state.matching_pair:
            self.locations.clear()
            self.review_choices.clear()
            self._unavailable = ""
            self._stop_showing()
            self.panel.explorer.set_result(None, "Run automatic matching to inspect associations.")
            self.panel.explorer.accepted.setCurrentIndex(3)
            self.panel.explorer.include.setChecked(False)
            self._pair = self.state.matching_pair
            self._requested = False
            with QSignalBlocker(self.panel.display_controls):
                self.panel.apply_appearance_options(self.appearance_defaults)
            self.panel.table_model.show_result(None)
            self.panel.summary.clear()
            self.panel.result_status.clear()
        threshold_context = self._pair, self._pair.selected_pair_ids, self._pair.pending_settings
        if threshold_context != self._threshold_context:
            self._threshold_context = threshold_context
            self.panel.sync_thresholds(self._pair.pending_settings)
        self._show_threshold_warning(self._pair.pending_settings is None)
        if not self._active:
            candidates = self.panel.candidate_explorer
            if candidates.result is not None and candidates.result is not self._pair.current_result:
                candidates.set_result(None, self._pair.review)
            index = self.panel.explorer.index
            if index is not None and self._pair.current_result is not index.result:
                self.panel.explorer.set_result(None, "Matching results unavailable.")
            return
        pair, checks = self._pair.inspect()
        result = self._pair._result_for(pair)
        explorer = self.panel.explorer
        previous = explorer.index.result if explorer.index else None
        changed = result is not previous
        if changed and previous is not None:
            self._save_location()
            self.inspection.reset()
        loc = self.location()
        if not result:
            self._unavailable = "Previous selection unavailable until matching results are current." if loc else ""
        self.refresh_pair_selection((pair, checks))
        if pair is None:
            self._stop_showing()
        else:
            if request_visualization:
                self._requested = True
            if self._requested:
                self._show_pair(pair)
        self._syncing = True
        try:
            key = self._pair_key()
            if key != self._preferences_key:
                self._preferences_key = key
                (loc.preferences if loc else self._default_preferences).apply(self.panel)
                self.panel.candidate_explorer.isolate.setChecked(False)
            self._show_results(pair, result)
            self.panel.present_result(result is not None)
            explorer.set_result(result, self.panel.result_status.text())
            self.panel.candidate_explorer.set_result(result, self._pair.review)
            if changed and result:
                self._unavailable = ""
                if loc and not loc.restore(self, result):
                    label = loc.nucleus if loc.preferences.mode else loc.parent
                    if label is not None:
                        role = "nuclear" if loc.preferences.mode else "cytoplasmic"
                        self._unavailable = f"Previous {role} selection {label} unavailable for the current geometry or filters."
        finally:
            self._syncing = False
        if changed and result:
            self._restore_review_choice(result, loc)
        self.render()
        if changed and result and loc:
            loc.scroll(self.panel)
        self.panel.show_inputs.setEnabled(pair is not None and len(self.layers) != len(MATCHING_ROLES))
        for role in MATCHING_ROLES:
            self.panel.visibility[role].setEnabled(role in self.layers)
            self.panel.opacity[role].setEnabled(role in self.layers)

    def _restore_review_choice(self, result, loc):
        explorer = self.panel.explorer
        choice = self.review_choices.pop(result_key(result), None)
        if choice and (choice[0] != sources(result) or choice[1] not in result.statistics.nuclear_voxels):
            self._syncing = True
            try:
                self.panel.explorer_mode.setCurrentIndex(1)
                self.panel.candidate_explorer.clear_inspection(True)
            finally:
                self._syncing = False
            self.review_choices[result_key(result)] = choice
            self._unavailable = f"Previous nuclear selection {choice[1]} unavailable for the current geometry."
        elif choice:
            pos = row_for(explorer.candidates, choice[1])
            if not self.panel.explorer_mode.currentIndex() and explorer.selection and pos is not None:
                explorer.candidates.selectRow(pos)
            elif not loc or choice[1] != loc.inspected_nucleus or self._unavailable:
                self.select_object("nuclear", choice[1])
                self._candidate_navigated()

    def _show_results(self, pair, result):
        panel, context = self.panel, self._pair
        panel.run.setEnabled(pair is not None and context.pending_settings is not None and not self.execution.busy)
        panel.progress.setVisible(context.job is not None)
        self._progress(self.execution.percent)
        panel.class_colors.setEnabled(result is not None)
        panel.table_model.show_result(result)
        lines = []
        if context.has_automatic_record and context.executed_settings is not None:
            settings = context.executed_settings
            lines.append(f"Last completed settings · Best ≥ {settings.match_min}, second ≤ {settings.second_max}, "
                         f"total ≥ {settings.minimum_total_overlap_fraction}")
        if context.job is not None:
            status = "Running automatic matching…"
        elif context.pending_settings is None:
            status = "Run automatic matching after correcting the thresholds."
        elif context.error is not None:
            status = f"Calculation failed. {context.error} Run automatic matching to retry."
        elif result is not None:
            total = len(result.nuclei)
            status = "Current automatic result." if total else "Current empty result · Zero nuclei to classify."
            if not pair.cytoplasmic.retained_ids:
                lines.append("The retained cytoplasmic population is empty.")
            if not pair.cytoplasmic.retained_ids or result.class_counts["NO_MATCH"]:
                lines.append("A missing retained cytoplasmic candidate does not establish absence of marker expression.")
        elif context.attempted_for_selected_pair:
            status = "Outdated · Check the selected inputs and run with the displayed settings."
        else:
            status = "Ready to run automatic matching." if pair else "Select compatible inputs to run automatic matching."
        if context.pending_settings is not None and context.executed_settings is not None:
            pending = context.pending_settings
            if pending != context.executed_settings:
                lines.append(f"Pending settings · Best ≥ {pending.match_min}, second ≤ {pending.second_max}, "
                             f"total ≥ {pending.minimum_total_overlap_fraction}")
        if self.execution.busy and context.job is None and result is None:
            status += " Waiting for the previous worker to finish."
        kind = ("Current" if result is not None else "Pending" if context.pending_settings is None
                else "Failed" if context.error is not None
                else "Running" if context.job is not None else "Outdated" if context.attempted_for_selected_pair
                else "Pending")
        panel.result_status.show_status(kind, status)
        self._dashboard(result)
        panel.summary.setText("\n".join(lines))
        self.results_presented.emit()

    def _dashboard(self, result):
        panel = self.panel
        if result is panel.dashboard_result:
            return
        panel.dashboard_result = result
        if result is None:
            panel.metric_filters = ()
            panel.result_actions.set_metrics(())
            panel.result_metrics.set_metrics(())
            panel.proportions.set_pieces(())
            return
        total = len(result.nuclei)
        panel.result_metrics.set_metrics((("Total retained nuclei", f"{total:,}"),))
        groups = []
        for name, count in result.class_counts.items():
            value = f"{count:,} · {count / total:.1%}" if total else f"{count:,}"
            groups.append((name, value, DisplayCriteria(frozenset({name}))))
        for reason, count in result.no_match_reason_counts.items():
            groups.append((REASON_LABELS.get(reason, reason), f"{count:,}",
                           DisplayCriteria(frozenset({"NO_MATCH"}), reason=reason)))
        groups.append(("Multiple associations", f"{result.multiple_objects:,} objects · {result.nuclei_in_multiple:,} nuclei",
                       DisplayCriteria(frozenset(COLORS), multiple=True)))
        panel.metric_filters = tuple(query for _, _, query in groups)
        panel.result_actions.set_metrics((title, value, lambda _, q=query: self._dashboard_filter(q))
                                         for title, value, query in groups)
        panel.proportions.set_pieces((result.class_counts[name], QColor.fromRgbF(*color))
                                    for name, color in COLORS.items())

    def _show_pair(self, pair):
        if not self._showing:
            if self.session_display.suspended:
                return
            self.session_display.clear_population()
            self._previous_layer = self.viewer.layers.selection.active
            self.session_display.suspend(keep_hidden=True)
            self._showing = True
        if self._displayed != pair or len(self.layers) != len(MATCHING_ROLES):
            self._remove_layers()
            self._add_layers(pair)
        else:
            for role, layer in self.layers.items():
                layer.name = self._layer_name(role)

    def _layer_name(self, role):
        session = self.state.sessions[self._pair.session_id(role)]
        return f"Matching · {role.title()} Masks · {session.display_name}"

    def _add_layers(self, pair):
        for role in MATCHING_ROLES:
            layer = add_population(self.viewer, pair, role, self._layer_name(role),
                                   self.panel.visibility[role].isChecked(), self.panel.opacity[role].value() / 100)
            self.layers[role] = layer
            self.panel.visibility[role].setEnabled(True)
            self.panel.opacity[role].setEnabled(True)
            layer.events.visible.connect(self._appearance_changed)
            layer.events.opacity.connect(self._appearance_changed)
        self._displayed = pair

    def _appearance_changed(self, event):
        role = event.source.metadata[MATCHING_LAYER]
        if event.type == "visible":
            control = self.panel.visibility[role]
            with QSignalBlocker(control):
                control.setChecked(event.source.visible)
        else:
            control = self.panel.opacity[role]
            with QSignalBlocker(control):
                control.setValue(round(event.source.opacity * 100))

        if self._active:
            self.render()
        else:
            self.parent().association_panel._render()

    def _set_visible(self, role, visible):
        if role in self.layers:
            self.layers[role].visible = visible

    def _set_opacity(self, role, value):
        if role in self.layers:
            self.layers[role].opacity = value / 100

    def _removed(self, event):
        layer = event.value
        role = layer.metadata.get(MATCHING_LAYER)
        if self.layers.get(role) is layer:
            del self.layers[role]
            self.renderer.clear()
            self.inspection.reset()
            layer.events.visible.disconnect(self._appearance_changed)
            layer.events.opacity.disconnect(self._appearance_changed)
            if self._active and self._displayed is not None:
                self.panel.visibility[role].setEnabled(False)
                self.panel.opacity[role].setEnabled(False)
                self.panel.show_inputs.setEnabled(True)
        elif self._previous_layer is layer:
            self._previous_layer = None

    def _remove_layers(self):
        self.inspection.reset()
        self.renderer.clear()
        self._displayed = None
        for layer in tuple(self.layers.values()):
            self.viewer.layers.remove(layer)

    def dispose(self):
        self.set_active(False)
        self.panel.explorer.set_result(None, "Matching results unavailable.")
        self.panel.candidate_explorer.set_result(None, self._pair.review)
        self.state.association_review_changed.disconnect(self._review_changed)
        for signal in self._state_signals:
            signal.disconnect(self.refresh)
        self.viewer.layers.events.removed.disconnect(self._removed)
        self.viewer.mouse_drag_callbacks.remove(self._pick)
        self.viewer.dims.events.order.disconnect(self.render)
        self.viewer.dims.events.ndisplay.disconnect(self.render)
