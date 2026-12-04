"""One independently configurable view of the published integrated result."""
from pathlib import Path

from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QFileDialog, QFormLayout, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget

from . import multi_plots as plots
from .collapsible_section import CollapsibleSection
from .design_system import style_plot
from .display_names import association_label
from .export_naming import readable
from .nuclear_explorer import choices, combo


class IntegratedGraph(QWidget):
    def __init__(self, panel, secondary=False):
        super().__init__()
        self.panel, self.secondary = panel, secondary
        self.key = self.canvas = None
        self.layout_box = QVBoxLayout(self)
        self.form = QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.layout_box.addLayout(self.form)
        self.graph = combo(plots.PLOTS)
        self.target, self.pattern, self.measure, self.other, self.metric = (combo([]) for _ in range(5))
        self.bins = QSpinBox()
        self.bins.setRange(1, 250)
        self.relative = QCheckBox("Within-group frequencies")
        self.separate = QCheckBox("Separate distributions")
        for title, field in (("Graph", self.graph), ("Component", self.target), ("Observed pattern", self.pattern),
                             ("Measurement", self.measure), ("Second reference channel", self.other),
                             ("Candidate metric", self.metric), ("Histogram bins", self.bins)):
            self.form.addRow(title, field)
        for field in (self.relative, self.separate):
            self.form.addRow(field)
            field.toggled.connect(self.changed)
        for field in (self.graph, self.target, self.pattern, self.measure, self.other, self.metric):
            field.currentIndexChanged.connect(self.changed)
        self.bins.valueChanged.connect(self.changed)

        section = CollapsibleSection("multi_graph_export", "Figure export", expanded=False)
        export_form = QFormLayout()
        self.file_format = combo(["PNG", "SVG", "PDF"])
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 1200)
        self.dpi.setValue(300)
        self.save = QPushButton("Save this figure…")
        export_form.addRow("Format", self.file_format)
        export_form.addRow("Resolution (dpi)", self.dpi)
        export_form.addRow(self.save)
        section.set_content_layout(export_form)
        self.layout_box.addWidget(section)
        self.file_format.currentTextChanged.connect(self.export_changed)
        self.dpi.valueChanged.connect(self.export_changed)
        self.save.clicked.connect(self.save_figure)

    def export_changed(self, *_):
        if self.panel.result and self.panel.state.multi.active:
            self.preferences(write=True)["figure_export"] = dict(format=self.file_format.currentText(), dpi=self.dpi.value())
            self.panel.window._mark_project_dirty()

    def save_figure(self):
        if not self.canvas or not self.panel.result or not self.panel.state.multi.active:
            return
        fmt = self.file_format.currentText().lower()
        name = association_label(self.panel.state, self.panel.state.multi.active)
        filename = readable(name) + "_" + readable(self.graph.currentText()) + "." + fmt
        path, _ = QFileDialog.getSaveFileName(self, "Save integrated figure", filename, f"{fmt.upper()} (*.{fmt})")
        if path:
            try:
                self.canvas.figure.savefig(Path(path), format=fmt, dpi=self.dpi.value())
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Save integrated figure", str(error))

    def preferences(self, *, write=False):
        display = self.panel.state.multi.active.display
        if not self.secondary:
            return display
        return display.setdefault("comparison_graph", {}) if write else display.get("comparison_graph", {})

    def options(self):
        return dict(view=self.panel.view.currentText().lower(), target=self.target.currentData(),
                    pattern=self.pattern.currentData(), intensity=self.measure.currentData(),
                    other=self.other.currentData(), metric=self.metric.currentText(), bins=self.bins.value(),
                    relative=self.relative.isChecked(), separate=self.separate.isChecked())

    def changed(self, *_):
        if self.panel.result and self.panel.state.multi.active:
            prefs = self.preferences(write=True)
            prefs.update({k: v for k, v in self.options().items() if k != "view"})
            prefs["graph"] = self.graph.currentText()
            self.panel.window._mark_project_dirty()
            self.refresh()

    def refresh(self):
        r = self.panel.result
        self.save.setEnabled(r is not None)
        if r is None:
            self.key = None
            if self.canvas and self.canvas.figure.axes:
                self.canvas.figure.clear()
                self.canvas.draw_idle()
            return
        prefs = self.preferences()
        kind = prefs.get("graph", plots.COMBINATIONS if self.secondary else plots.RATES)
        export = prefs.get("figure_export", {})
        for widget, setter, value in (
            (self.file_format, "setCurrentText", export.get("format", "PNG")),
            (self.dpi, "setValue", export.get("dpi", 300)),
            (self.graph, "setCurrentText", kind), (self.bins, "setValue", prefs.get("bins", 25)),
            (self.relative, "setChecked", prefs.get("relative", False)),
            (self.separate, "setChecked", prefs.get("separate", False)),
        ):
            with QSignalBlocker(widget):
                getattr(widget, setter)(value)
        choices(self.target, [(self.panel.label(t), t) for t in r.targets], prefs.get("target"))
        view = self.panel.view.currentText().lower()
        patterns = r.patterns(view)
        choices(self.pattern, [("All patterns", None), *((plots.pattern_label(p), p) for p in patterns)],
                tuple(prefs.get("pattern") or ()))
        sources = [s for s in plots.intensity_sources(r) if kind != plots.SCATTER or s[0] == r.reference]
        choices(self.measure, [(f"{self.panel.label(s)} · {c}", (s, c)) for s, c in sources],
                tuple(prefs.get("intensity") or ()))
        choices(self.other, [(c, c) for s, c in sources if s == r.reference and (s, c) != self.measure.currentData()],
                prefs.get("other"))
        metrics = ["reference_fraction"]
        if r.provenance["targets"][self.target.currentData()]["role"] == "nuclear":
            metrics.append("iou")
        choices(self.metric, [(k, k) for k in metrics], prefs.get("metric"))
        for control, visible in ((self.target, kind in (plots.OVERLAPS, plots.VOLUME, plots.ECDF, plots.INTENSITY)),
                (self.measure, kind in (plots.INTENSITY, plots.SCATTER)), (self.other, kind == plots.SCATTER),
                (self.metric, kind == plots.OVERLAPS), (self.bins, kind in (plots.INTENSITY, plots.VOLUME, plots.OVERLAPS)),
                (self.relative, kind in (plots.INTENSITY, plots.VOLUME)), (self.separate, kind in (plots.INTENSITY, plots.VOLUME))):
            self.form.setRowVisible(control, visible)
        options = self.options()
        key = (self.panel.key, tuple(self.panel.label(k) for k in (r.reference, *r.targets)), kind, repr(options))
        if self.key == key:
            return
        if not self.canvas:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
            self.canvas = FigureCanvasQTAgg(Figure(figsize=(7, 4), layout="constrained"))
            self.layout_box.addWidget(NavigationToolbar2QT(self.canvas, self))
            self.layout_box.addWidget(self.canvas, 1)
        plots.draw(self.canvas.figure, r, kind, **options)
        style_plot(self.canvas.figure)
        self.canvas.draw_idle()
        self.key = key
