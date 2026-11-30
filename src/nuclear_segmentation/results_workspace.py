"""Persistent views of controller-owned results in the horizontal inspection area."""
from qtpy.QtCore import QAbstractTableModel, QModelIndex, Qt
from qtpy.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout, QLayout, QListView,
                            QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStyle, QStyleOptionToolButton,
                            QStylePainter, QTableView, QTabWidget, QToolButton,
                            QVBoxLayout, QWidget)

from .orthogonal_workspace import OrthogonalWorkspace
from .live_plots import ProjectLivePlots
from .matching_plots import VOLUME_ECDF
from .sampling_geometry import sampling_preview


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


class ResultsPreviewButton(QToolButton):
    """Keep the panel toggle legible when both sidebars narrow the viewer."""

    def minimumSizeHint(self):
        size = self.sizeHint()
        metrics = self.fontMetrics()
        size.setWidth(size.width() - metrics.horizontalAdvance(self.text()) + metrics.horizontalAdvance("Results"))
        return size

    def paintEvent(self, event):
        if self.width() >= self.sizeHint().width():
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = "Results"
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
        page("measurements", "Measurements", measurement, "mask_review segmentation quantification proofreading")
        matching = context.matching_page
        page("associations", "Automatic associations", matching.table, "matching")
        self.objects, self.candidates = QTabWidget(), QTabWidget()
        for ui, title in ((matching.explorer, "Cytoplasmic"), (matching.candidate_explorer, "Nuclear")):
            self.objects.addTab(ui.objects, title)
            self.candidates.addTab(ui.candidates, title)
        for tabs in (self.objects, self.candidates):
            tabs.tabBar().hide()
            matching.explorer_mode.currentIndexChanged.connect(tabs.setCurrentIndex)
        page("objects", "Retained objects", self.objects, "matching")
        page("candidates", "Candidates", self.candidates, "matching")

        self.graph_page = QWidget()
        self.graph_layout = QVBoxLayout(self.graph_page)
        self.graph_layout.setContentsMargins(0, 0, 0, 0)
        self.graph_pair = QScrollArea()
        self.graph_pair.setFrameShape(QFrame.Shape.NoFrame)
        self.graph_pair.setWidgetResizable(True)
        graph_content = QWidget()
        columns = QHBoxLayout(graph_content)
        columns.setContentsMargins(0, 0, 0, 0)
        self.graphs = context.quality_control_page
        self.comparison_graphs = ProjectLivePlots(state)
        self.comparison_graphs.kind.setCurrentText("Sphericity")
        self.comparison_graphs.matching_kind.setCurrentText(VOLUME_ECDF)
        for plot, position in ((self.graphs, "Left"), (self.comparison_graphs, "Right")):
            plot.setAccessibleName(f"{position} QC graph")
            plot.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            plot.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            columns.addWidget(plot, 1)
        self.graph_pair.setWidget(graph_content)
        self.graph_layout.addWidget(self.graph_pair)
        page("graphs", "QC graphs", self.graph_page, "quality_control matching")
        history = QListView()
        history.setModel(window.geometry_panel.history.model())
        page("history", "Edit history", history, "proofreading mask_review")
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
            page(key, title, view, stages)

        z_panel = context.preprocessing_page.z_correction_panel
        z_page = QScrollArea()
        z_page.setWidgetResizable(True)
        z_page.setFrameShape(QFrame.Shape.NoFrame)
        z_content = QWidget()
        z_columns = QHBoxLayout(z_content)
        z_panel.results.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        z_columns.addWidget(z_panel.results, 1)
        z_columns.addWidget(z_panel.profiles, 2)
        z_page.setWidget(z_content)
        page("z_correction", "Z correction", z_page, "preprocessing")

        for table in (matching.table, matching.explorer.objects, matching.explorer.candidates,
                      matching.candidate_explorer.objects, matching.candidate_explorer.candidates):
            model = table.model()
            for column in range(model.columnCount()):
                title = model.headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
                table.setColumnWidth(column, max(86, table.fontMetrics().horizontalAdvance(title) + 30))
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
        page("orthogonal", "Orthogonal Views", self.orthogonal_page, "preprocessing mask_review")
        self.currentChanged.connect(self._remember)
        for signal in (state.changed, state.active_session_changed, state.filtering_result_changed,
                       state.quantification_result_changed, state.scientific_roi_changed):
            signal.connect(self.refresh)
        context.quantification_page.presentation_changed.connect(self.refresh)
        for plot in (z_panel, self.graphs, self.comparison_graphs):
            plot.sampling_provider = lambda: sampling_preview(window)
            for signal in (context.mask_review_page.sampling_edited, state.filtering_result_changed,
                           state.active_session_changed, state.scientific_roi_changed,
                           state.calibration_changed, context.segmentation_page.configuration_changed):
                signal.connect(plot.update_sampling_annotations)
        self.refresh()

    def refresh(self, *args):
        state = self.window.project_state
        frame = (state.filtering_result or {}).get("properties") if state.filtering_is_current else None
        self.measurement_model.set_frame(frame)
        panel = self.window.context_panel.quantification_page
        text = panel.status.text()
        if state.quantification_is_current:
            text = "\n".join([text, *(f"{label.parentWidget().layout().labelForField(label).text()}   {label.text()}"
                                      for label in (*panel.roi_values.values(), *panel.density_values.values()))])
        if text != self.sampling.toPlainText():
            self.sampling.setPlainText(text)

    def _remember(self, index):
        if self.stage and index >= 0:
            self.last_tab[self.stage] = self.tabText(index)

    def set_stage(self, stage, preferred=""):
        if self.stage == stage and not preferred:
            return
        wanted = preferred or self.last_tab.get(stage, "")
        self.stage = None
        first = None
        for key, widget in self.pages.items():
            i = self.indexOf(widget)
            visible = stage in self.applicable[key]
            self.setTabVisible(i, visible)
            if visible and (first is None or self.tabText(i) == wanted):
                first = i
        if first is not None:
            self.setCurrentIndex(first)
        self.stage = stage
        self._remember(self.currentIndex())
        self.refresh()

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
        if self.graph_pair.parentWidget() is not self.graph_page:
            self.graph_layout.addWidget(self.graph_pair)
            self.graph_pair.show()

    def detach_graph(self):
        dialog = self.window.graph_window
        if self.graph_pair.parentWidget() is not dialog:
            dialog.layout().addWidget(self.graph_pair)
        self.graph_pair.show()
        dialog.show()
        for plot in (self.graphs, self.comparison_graphs):
            if plot.dirty:
                plot.redraw()
        dialog.raise_()
