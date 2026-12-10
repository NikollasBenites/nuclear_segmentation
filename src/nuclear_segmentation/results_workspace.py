"""Persistent views of controller-owned results in the horizontal inspection area."""
from qtpy.QtCore import QAbstractTableModel, QModelIndex, Qt
from qtpy.QtGui import QFontMetrics
from qtpy.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QListView, QStackedWidget,
                            QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStyle, QStyleOptionToolButton,
                            QStylePainter, QTableView, QTabWidget, QToolButton,
                            QVBoxLayout, QWidget)

from .design_system import application_font
from .multi_tables import IntegratedTableModel
from .orthogonal_workspace import OrthogonalWorkspace
from .quantification_dashboard import TITLE, QuantificationDashboard
from .live_plots import ProjectLivePlots
from .matching_plots import VOLUME_ECDF
from .sampling_geometry import sampling_preview
from .visual_components import action, note


class MeasurementModel(QAbstractTableModel):
    """Expose the published DataFrame by reference, including its exact object index."""
    def __init__(self, parent):
        super().__init__(parent)
        self.frame = None
        self.order = None

    def set_frame(self, frame):
        if self.frame is frame:
            return
        self.beginResetModel()
        self.frame = frame
        self.order = None
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or self.frame is None else len(self.frame)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or self.frame is None else len(self.frame.columns) + 1

    def headerData(self, section, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal and self.frame is not None:
            return str(self.frame.columns[section - 1]) if section else "Object ID"
        return super().headerData(section, orientation, role)

    def data(self, index, role):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            row = index.row() if self.order is None else self.order[index.row()]
            return str(self.frame.iat[row, index.column()-1] if index.column() else self.frame.index[row])

    def sort(self, column, order):
        if self.frame is None or not 0 <= column < self.columnCount():
            return
        values = self.frame.iloc[:, column - 1] if column else self.frame.index.to_series()
        labels = values.sort_values(ascending=order == Qt.SortOrder.AscendingOrder, kind="stable").index
        self.beginResetModel()
        self.order = self.frame.index.get_indexer(labels)
        self.endResetModel()


class ResultRows(QStackedWidget):
    """Keep the real view and its selection model alive when the result has no rows."""
    def __init__(self, view, message):
        super().__init__()
        self.view = view
        self.message = message
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setTextFormat(Qt.TextFormat.PlainText)
        self.empty.setMargin(self.fontMetrics().height())
        self.addWidget(view)
        self.addWidget(self.empty)
        model = view.model()
        for signal in (model.modelReset, model.rowsInserted, model.rowsRemoved):
            signal.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        if self.view.model().rowCount():
            self.setCurrentWidget(self.view)
        else:
            self.empty.setText(self.message())
            self.setCurrentWidget(self.empty)


class ResultsPreviewButton(QToolButton):
    """Keep the panel toggle legible when both sidebars narrow the viewer."""

    def __init__(self, compact_text="Results"):
        super().__init__()
        self.compact_text = compact_text

    def minimumSizeHint(self):
        size = self.sizeHint()
        size.setWidth(self.iconSize().width() + 12)
        return size

    def paintEvent(self, event):
        if self.width() >= self.sizeHint().width():
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        if self.width() >= self.fontMetrics().horizontalAdvance(self.compact_text) + self.iconSize().width() + 10:
            option.text = self.compact_text
        else:
            option.toolButtonStyle = Qt.ToolButtonStyle.ToolButtonIconOnly
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)


class GraphWindow(QDialog):
    def closeEvent(self, event):
        super().closeEvent(event)
        if hasattr(self.parent(), "results"):
            self.parent().results.dock_graph()


class ResultsWorkspace(QTabWidget):
    def __init__(self, window):
        super().__init__()
        self.setAccessibleName("Results / Preview")
        self.setMinimumHeight(80)
        self.window = window
        self.pages = {}
        self.applicable = {}
        self.last_tab = {}
        self.stage = None
        self.scope = None
        def page(key, title, widget, stages):
            self.pages[key] = widget
            self.applicable[key] = stages.split()
            self.addTab(widget, title)

        state, context = window.project_state, window.context_panel
        measurement = QTableView()
        self.measurement_model = MeasurementModel(measurement)
        measurement.setModel(self.measurement_model)
        measurement.setSortingEnabled(True)
        measurement.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        measurement.verticalHeader().hide()
        measurements = ResultRows(measurement, self._measurement_message)
        window.filtering.status_changed.connect(measurements.refresh)
        page("measurements", "Measurements", measurements, "mask_review segmentation quantification proofreading")
        self.nuclear_table = QTableView()
        self.nuclear_model = MeasurementModel(self.nuclear_table)
        self.nuclear_table.setModel(self.nuclear_model)
        self.nuclear_table.setSortingEnabled(True)
        self.nuclear_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.nuclear_table.selectionModel().currentRowChanged.connect(self.inspect_nuclear_row)
        self._nuclear_table_key = None
        self.nuclear_measurements = QTabWidget()
        self.nuclear_measurements.addTab(self.nuclear_table, "Association evidence")
        self.nuclear_measurement_models = {}
        for side in ("reference", "target"):
            table = QTableView()
            model = self.nuclear_measurement_models[side] = MeasurementModel(table)
            table.setModel(model)
            table.setSortingEnabled(True)
            self.nuclear_measurements.addTab(table, f"{side.title()} measurements")
        page("nuclear_pairs", "Measurements", self.nuclear_measurements,
             "pair_selection matching association_review quantification quality_control export")
        from .nuclear_ratio_panel import RatioMeasurements
        ratio_table = QTableView()
        ratio_table.setModel(MeasurementModel(ratio_table))
        ratio_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.ratio_measurements = RatioMeasurements(window.nuclear_panel, ratio_table)
        ratio_scroll = QScrollArea()
        ratio_scroll.setWidgetResizable(True)
        ratio_scroll.setWidget(self.ratio_measurements)
        self.ratio_page = ratio_scroll
        page("nuclear_ratio", "Fluorescence Ratio", ratio_scroll, "quantification")
        self.multi_tables = QTabWidget()
        self.multi_models = []
        for title in ("Reference nuclei", "Component relationships"):
            table = QTableView()
            model = IntegratedTableModel(title == "Component relationships", table)
            table.setModel(model)
            self.multi_models.append(model)
            self.multi_tables.addTab(table, title)
        page("multi_evidence", "Integrated measurements", self.multi_tables,
             "matching association_review quantification quality_control export")
        matching = context.matching_page
        associations = ResultRows(matching.table, self._matching_message)
        window.matching_display.results_presented.connect(associations.refresh)
        page("associations", "Automatic associations", associations, "matching")
        self.objects, self.candidates = QTabWidget(), QTabWidget()
        for ui, title in ((matching.explorer, "Cytoplasmic"), (matching.candidate_explorer, "Nuclear")):
            objects = ResultRows(ui.objects, lambda: self._matching_message("No objects in the current display filter."))
            candidates = ResultRows(ui.candidates, lambda ui=ui: self._matching_message(
                "No candidates for the selected object in the current display filter."
                if ui.objects.currentIndex().isValid() else "Select a retained object to inspect its candidates."))
            ui.objects.selectionModel().currentChanged.connect(candidates.refresh)
            window.matching_display.results_presented.connect(objects.refresh)
            window.matching_display.results_presented.connect(candidates.refresh)
            self.objects.addTab(objects, title)
            self.candidates.addTab(candidates, title)
        for tabs in (self.objects, self.candidates):
            tabs.tabBar().hide()
            matching.explorer_mode.currentIndexChanged.connect(tabs.setCurrentIndex)
        page("objects", "Retained objects", self.objects, "matching")
        page("candidates", "Candidates", self.candidates, "matching")

        self.graph_page = QWidget()
        self.graph_layout = QVBoxLayout(self.graph_page)
        self.graph_layout.setContentsMargins(0, 0, 0, 0)
        self.graph_content = QWidget()
        graph_controls = QVBoxLayout(self.graph_content)
        graph_controls.setContentsMargins(5, 2, 5, 0)
        header = QHBoxLayout()
        header.addWidget(note("Quality Control Graphs"), 1)
        self.graph_expand = action("Expand", "expand")
        self.graph_expand.clicked.connect(self.toggle_graph_height)
        header.addWidget(self.graph_expand)
        self.graph_detach = action("Detach", "export")
        self.graph_detach.clicked.connect(self.toggle_graph_dock)
        header.addWidget(self.graph_detach)
        graph_controls.addLayout(header)
        self._graph_restore_sizes = None
        self.graph_pair = QScrollArea()
        self.graph_pair.setFrameShape(QFrame.Shape.NoFrame)
        self.graph_pair.setWidgetResizable(True)
        graph_content = QWidget()
        columns = QHBoxLayout(graph_content)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.graphs = context.quality_control_page
        self.comparison_graphs = ProjectLivePlots(state)
        self.comparison_graphs.kind.setCurrentText("Sphericity")
        self.comparison_graphs.matching_kind.setCurrentText(VOLUME_ECDF)
        for plot, position in ((self.graphs, "Left"), (self.comparison_graphs, "Right")):
            plot.setAccessibleName(f"{position} QC graph")
            plot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            plot.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            # Allow scrolling before reducing the canvas below the space needed
            # by scientific units and rotated axis labels at 14 pt.
            plot.canvas.setMinimumSize(410, 260)
            columns.addWidget(plot, 1)
        self.graph_pair.setWidget(graph_content)
        graph_controls.addWidget(self.graph_pair)
        graph_controls.addWidget(window.nuclear_panel.qc.graph)
        window.nuclear_panel.qc.graph.hide()
        graph_controls.addWidget(window.multi_panel.graph_widget)
        window.multi_panel.graph_widget.hide()
        self.graph_layout.addWidget(self.graph_content)
        page("graphs", "QC graphs", self.graph_page, "quality_control matching association_review")
        history = QListView()
        history.setModel(window.geometry_panel.history.model())
        page("history", "Edit history", ResultRows(history, lambda: "No geometry edits recorded for this session."), "proofreading mask_review")
        self.sampling = QPlainTextEdit()
        self.sampling.setReadOnly(True)
        page("sampling", "Sampling summary", self.sampling, "quantification mask_review")
        for key, title, editor, stages in (
            ("execution", "Execution log", context.segmentation_page.execution_log, "segmentation project preprocessing"),
            ("export", "Scientific export", context.export_page.scientific_results.text, "export"),
            ("images", "Image export", context.export_page.results.text, "export"),
        ):
            view = QPlainTextEdit()
            view.setReadOnly(True)
            view.setDocument(editor.document())
            view.setPlaceholderText({"execution": "Segmentation execution messages appear here.",
                                     "export": "Scientific export messages appear here.",
                                     "images": "Image export messages appear here."}[key])
            page(key, title, view, stages)

        z_panel = context.preprocessing_page.z_correction_panel
        z_page = QScrollArea()
        z_page.setWidgetResizable(True)
        z_page.setFrameShape(QFrame.Shape.NoFrame)
        z_content = QWidget()
        z_columns = QHBoxLayout(z_content)
        z_panel.results.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        z_columns.addWidget(z_panel.results, 1, Qt.AlignmentFlag.AlignTop)
        z_columns.addWidget(z_panel.profiles, 2)
        z_page.setWidget(z_content)
        page("z_correction", "Z correction", z_page, "preprocessing")

        self.matching_tables = (matching.table, matching.explorer.objects, matching.explorer.candidates,
                                matching.candidate_explorer.objects, matching.candidate_explorer.candidates)
        self.size_matching_columns(window.workspace_settings.font_points())
        self.orthogonal_page = QWidget()
        dock = QVBoxLayout(self.orthogonal_page)
        dock.setContentsMargins(0, 0, 0, 0)
        self.orthogonal = OrthogonalWorkspace(window)
        dock.addWidget(self.orthogonal)
        self.section_window = QDialog(window)
        self.section_window.setWindowTitle("NuCytoSeg — Orthogonal Views")
        self.section_window.resize(850, 480)
        QVBoxLayout(self.section_window)
        self.orthogonal.detach_button.clicked.connect(self.toggle_sections)
        self.section_window.finished.connect(self.dock_sections)
        self.redock_sections = QPushButton("Return Orthogonal Views here")
        self.redock_sections.clicked.connect(self.section_window.close)
        dock.addWidget(self.redock_sections)
        self.redock_sections.hide()
        page("orthogonal", "Orthogonal Views", self.orthogonal_page, "preprocessing segmentation mask_review proofreading matching association_review")
        self.dashboard_page = QWidget()
        dashboard_layout = QVBoxLayout(self.dashboard_page)
        dashboard_layout.setContentsMargins(0, 0, 0, 0)
        self.dashboard = QuantificationDashboard(window)
        dashboard_layout.addWidget(self.dashboard)
        self.dashboard_window = QDialog(window)
        self.dashboard_window.setWindowTitle(f"NuCytoSeg — {TITLE}")
        self.dashboard_window.resize(820, 520)
        QVBoxLayout(self.dashboard_window)
        self.dashboard_window.finished.connect(self.dock_dashboard)
        self.dashboard_return = QPushButton("Redock Quantification Dashboard")
        self.dashboard_return.clicked.connect(self.dashboard_window.close)
        dashboard_layout.addWidget(self.dashboard_return)
        self.dashboard_return.hide()
        self.dashboard.detach.clicked.connect(self.toggle_dashboard)
        self.dashboard.expand.clicked.connect(self.orthogonal._toggle_height)
        graph_controls.insertWidget(1, self.dashboard.reasons)
        self.dashboard.reasons.hide()
        page("dashboard", TITLE, self.dashboard_page, "quantification pair_selection association_review")
        self.nuclear_dashboard_page = QWidget()
        layout = QVBoxLayout(self.nuclear_dashboard_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(window.nuclear_panel.dashboard)
        window.nuclear_panel.dashboard.detach.clicked.connect(self.toggle_dashboard)
        window.nuclear_panel.dashboard.expand.clicked.connect(self.orthogonal._toggle_height)
        page("nuclear_dashboard", "Nuclear association dashboard", self.nuclear_dashboard_page, "quantification")
        page("multi_dashboard", "Multi-marker dashboard", window.multi_panel.dashboard, "quantification")
        self.currentChanged.connect(self._remember)
        for signal in (state.changed, state.active_session_changed, state.filtering_result_changed,
                       state.quantification_result_changed, state.scientific_roi_changed,
                       state.segmentation_result_changed, state.matching_selection_changed, state.matching_result_changed,
                       state.association_review_changed,
                       state.nuclear_association_changed, state.channels_changed, state.inactive_session_validity_changed):
            signal.connect(self.refresh)
        context.quantification_page.presentation_changed.connect(self.refresh)
        for plot in (z_panel, self.graphs, self.comparison_graphs):
            plot.sampling_provider = lambda: sampling_preview(window)
            for signal in (context.mask_review_page.sampling_edited, state.filtering_result_changed,
                           state.active_session_changed, state.scientific_roi_changed,
                           state.calibration_changed, context.segmentation_page.configuration_changed):
                signal.connect(plot.update_sampling_annotations)
        self.refresh()

    def size_matching_columns(self, points):
        metrics = QFontMetrics(application_font(points - 1))
        for table in self.matching_tables:
            model = table.model()
            for column in range(model.columnCount()):
                title = model.headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
                table.setColumnWidth(column, max(86, metrics.horizontalAdvance(title) + 30))

    def _measurement_message(self):
        if self.measurement_model.frame is not None:
            return "Measurements are current. The table contains zero objects."
        return "No current measurements available. " + self.window.filtering.working_status

    def _matching_message(self, empty="Matching completed with zero retained nuclei."):
        panel = self.window.context_panel.matching_page
        if panel.table_model.result is not None:
            return empty
        status = panel.result_status.text()
        pair = self.window.project_state.matching_pair
        if pair.attempted_for_selected_pair or pair.job is not None or pair.error is not None:
            return status
        return "No matching results calculated. " + status

    def initial_height(self, available):
        page = self.currentWidget()
        state = self.window.project_state
        rich = ((page is self.orthogonal_page and self.orthogonal.grid is not None)
                or (page is self.graph_page and (state.filtering_is_current or state.matching_pair.current_result is not None))
                or (page is self.pages["z_correction"] and bool(state.z_correction_reports)))
        lines = 14 if rich or page in (self.dashboard_page, self.nuclear_dashboard_page) else 6
        return min(self.tabBar().sizeHint().height() + lines * self.fontMetrics().lineSpacing(), available // 3)

    def refresh(self, *args):
        state = self.window.project_state
        presentation = self.window.interface.presentation
        self.dashboard.refresh_reasons(self.stage == "quality_control" and presentation.association
                                       and not (state.nuclear_pairs.modality or state.multi.modality))
        self.refresh_nuclear_table()
        frame = (state.filtering_result or {}).get("properties") if state.filtering_is_current else None
        self.measurement_model.set_frame(frame)
        self.pages["measurements"].refresh()
        panel = self.window.context_panel.quantification_page
        text = panel.status.text()
        if state.quantification_is_current:
            text = "\n".join([text, *(f"{label.parentWidget().layout().labelForField(label).text()}   {label.text()}"
                                      for label in (*panel.roi_values.values(), *panel.density_values.values()))])
        if text != self.sampling.toPlainText():
            self.sampling.setPlainText(text)

    def inspect_nuclear_row(self, index, _previous):
        registry = self.window.project_state.nuclear_pairs
        pair = registry.active
        model = self.nuclear_model
        if (not index.isValid() or model.frame is None or not self._nuclear_table_key or not registry.current(pair)
                or self._nuclear_table_key[:2] != (pair.association_id, id(pair.result))):
            return
        row = model.frame.iloc[index.row() if model.order is None else model.order[index.row()]]
        side, label = row["Population"], int(row["Label"])
        panel = self.window.nuclear_panel
        explorer = panel.explorer
        if explorer.pair is not pair:
            explorer.bind(pair, *registry.inspect(pair.sessions))
        target = row["Automatic target"]
        explorer.select_object(side, label, evidence=True, candidate=int(target) if target.isdecimal() else None)

    def refresh_nuclear_table(self):
        registry = self.window.project_state.nuclear_pairs
        pair = registry.active
        active = registry.modality and self.window.interface.presentation.association
        current = active and registry.current(pair)
        self.ratio_measurements.bind(pair if active else None, current)
        if not current:
            self._nuclear_table_key = None
            self.nuclear_model.set_frame(None)
            for model in self.nuclear_measurement_models.values():
                model.set_frame(None)
            return
        frames = {side: self.window.project_state.sessions[owner].filtering_result.get("properties")
                  for side, owner in zip(self.nuclear_measurement_models, pair.sessions, strict=True)}
        key = (pair.association_id, id(pair.result), len(pair.reviews), tuple(map(id, frames.values())))
        if self._nuclear_table_key == key:
            return
        self._nuclear_table_key = key
        for side, frame in frames.items():
            if frame is not None and set(frame.index) != pair.result[side].keys():
                frame = frame.reindex(list(pair.result[side]))
            self.nuclear_measurement_models[side].set_frame(frame)
        import pandas as pd
        from .nuclear_quantification import object_rows
        rows = []
        for side, objects in object_rows(pair).items():
            for obj in objects:
                rows.append({"Population": side, "Label": obj["label_id"],
                             "Automatic": obj["classification"], "Volume (µm³)": obj["volume_um3"],
                             "Automatic target": str(obj.get("target_id") or "—"),
                             "Reviewed target": str(obj.get("reviewed_target_id") or "—"),
                             "Review": obj.get("review_status", "Matched" if obj.get("reviewed_match") else "—")})
        self.nuclear_model.set_frame(pd.DataFrame(rows))

    def bind_multi_tables(self, result):
        for model in self.multi_models:
            model.bind(result)

    def _remember(self, index):
        if self.stage and index >= 0:
            self.last_tab[self.scope, self.stage] = self.tabText(index)
            multi = self.window.multi_panel
            if self.currentWidget() is self.graph_page and self.window.project_state.multi.modality and multi.stage:
                multi.draw()

    def set_stage(self, stage, preferred=""):
        scope = self.window.interface.scope
        if self.scope != scope:
            self.orthogonal.refresh_sources()
        else:
            self.orthogonal.schedule()
        presentation = self.window.interface.presentation
        if self.stage == stage and self.scope == scope and not preferred:
            return
        previous = "Orthogonal Views" if self.currentWidget() is self.orthogonal_page else ""
        wanted = preferred or self.last_tab.get((scope, stage), TITLE if stage == "quantification" else previous)
        nuclear = presentation.association and self.window.project_state.nuclear_pairs.modality
        multi = presentation.association and self.window.project_state.multi.modality
        self.graph_pair.setVisible(not (nuclear or multi))
        self.window.multi_panel.graph_widget.setVisible(multi)
        self.window.nuclear_panel.qc.graph.setVisible(nuclear)
        if multi and not preferred:
            wanted = "Multi-marker dashboard" if stage == "quantification" else "QC graphs"
        if nuclear and not preferred:
            wanted = {"quality_control": "QC graphs", "quantification": "Nuclear association dashboard"}.get(stage, wanted)
        self.stage = None
        first = None
        for key, widget in self.pages.items():
            i = self.indexOf(widget)
            visible = stage in self.applicable[key] and presentation.result_allowed(key)
            if multi:
                visible = (stage, key) in {("quantification", "multi_dashboard"), ("association_review", "multi_dashboard"), ("quality_control", "graphs"), ("matching", "graphs"), ("association_review", "graphs")} or (key == "multi_evidence" and stage != "pair_selection")
            elif presentation.association and self.window.project_state.nuclear_pairs.modality:
                visible = key == "nuclear_pairs" or (key == "graphs" and stage in {"matching", "association_review"}) or (stage, key) in {("quantification", "nuclear_dashboard"), ("association_review", "nuclear_dashboard"), ("quantification", "nuclear_ratio"), ("quality_control", "graphs")}
            elif key == "dashboard" and stage == "association_review":
                visible = presentation.association
            elif key in ("nuclear_pairs", "nuclear_dashboard", "nuclear_ratio", "multi_dashboard", "multi_evidence"):
                visible = False
            self.setTabVisible(i, visible)
            if visible and (first is None or self.tabText(i) == wanted):
                first = i
        if first is not None:
            self.setCurrentIndex(first)
        self.stage = stage
        self.scope = scope
        self.sync_plots(presentation)
        self._remember(self.currentIndex())
        self.refresh()

    def sync_plots(self, presentation):
        for plot in (self.graphs, self.comparison_graphs):
            plot.set_presentation(presentation, self.window.interface.profile == "Basic")

    def toggle_dashboard(self):
        if self.dashboard_window.isVisible():
            self.dashboard_window.close()
        else:
            nuclear = self.currentWidget() is self.nuclear_dashboard_page
            dashboard = self.window.nuclear_panel.dashboard if nuclear else self.dashboard
            self.detached_dashboard = dashboard
            self.dashboard_window.setWindowTitle("NuCytoSeg — Nuclear–Nuclear" if nuclear else f"NuCytoSeg — {TITLE}")
            self.dashboard_window.layout().addWidget(dashboard)
            self.dashboard_return.show()
            dashboard.expand.setEnabled(False)
            dashboard.detach.setText("Redock")
            self.dashboard_window.show()
            dashboard.show()

    def dock_dashboard(self, *_):
        dashboard = getattr(self, "detached_dashboard", self.dashboard)
        page = self.dashboard_page if dashboard is self.dashboard else self.nuclear_dashboard_page
        page.layout().insertWidget(0, dashboard)
        self.dashboard_return.hide()
        dashboard.expand.setEnabled(True)
        dashboard.detach.setText("Detach")
        dashboard.show()

    def toggle_sections(self):
        if self.section_window.isVisible():
            self.section_window.close()
        else:
            self.section_window.layout().addWidget(self.orthogonal)
            self.redock_sections.show()
            self.orthogonal.expand_action.setEnabled(False)
            self.orthogonal.detach_button.setText("Redock")
            self.section_window.show()
            self.orthogonal.show()

    def dock_sections(self, *_):
        self.orthogonal_page.layout().addWidget(self.orthogonal)
        self.redock_sections.hide()
        self.orthogonal.expand_action.setEnabled(True)
        self.orthogonal.detach_button.setText("Detach")
        self.orthogonal.show()

    def dock_graph(self):
        if self.graph_content.parentWidget() is not self.graph_page:
            self.graph_layout.addWidget(self.graph_content)
            self.graph_content.show()
            self.graph_detach.setText("Detach")
            self.graph_expand.show()

    def show_graphs(self, _checked=False, *, matching=False):
        if matching:
            for plot in (self.graphs, self.comparison_graphs):
                plot.category.setCurrentText("Matching")
        if self.graph_content.parentWidget() is self.window.graph_window:
            self.detach_graph()
            return
        self.setCurrentWidget(self.graph_page)
        self.window.toggle_results_action.setChecked(True)
        for plot in (self.graphs, self.comparison_graphs):
            if plot.dirty:
                plot.redraw()

    def toggle_graph_height(self):
        splitter = self.window.vertical_splitter
        if self._graph_restore_sizes is None:
            self._graph_restore_sizes = splitter.sizes()
            total = sum(self._graph_restore_sizes)
            splitter.setSizes([total // 3, total - total // 3])
            self.graph_expand.setText("Restore")
        else:
            splitter.setSizes(self._graph_restore_sizes)
            self._graph_restore_sizes = None
            self.graph_expand.setText("Expand")

    def toggle_graph_dock(self):
        if self.graph_content.parentWidget() is self.window.graph_window:
            self.window.graph_window.close()
            self.show_graphs()
        else:
            self.detach_graph()

    def detach_graph(self):
        dialog = self.window.graph_window
        if self.graph_content.parentWidget() is not dialog:
            if self._graph_restore_sizes is not None:
                self.toggle_graph_height()
            dialog.resize(dialog.size().boundedTo(self.window.screen().availableGeometry().size()))
            dialog.layout().addWidget(self.graph_content)
            self.graph_detach.setText("Redock")
            self.graph_expand.hide()
        self.graph_content.show()
        dialog.show()
        for plot in (self.graphs, self.comparison_graphs):
            if plot.dirty:
                plot.redraw()
        dialog.raise_()
        dialog.activateWindow()
