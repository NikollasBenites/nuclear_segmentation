"""Pair-owned graph controls and a single reusable Matplotlib canvas."""
from qtpy.QtCore import QSignalBlocker
from qtpy.QtWidgets import QCheckBox, QFormLayout, QSpinBox, QVBoxLayout, QWidget

from . import nuclear_matching_plots as plots, nuclear_ratio_plots as ratio_plots
from .nuclear_fluorescence_ratio import current_result
from .design_system import style_plot
from .nuclear_explorer import combo
from .nuclear_quantification import object_rows
from .visual_components import note


class NuclearQC(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.window = panel.window
        self.ratio_picks = {}
        self.ratio_selection = None
        self.pair = self.data = self.data_key = self.render_key = None
        self.canvas = None
        self.graph = QWidget()
        self.graph_layout = QVBoxLayout(self.graph)
        form = self.form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.controls = {}
        self.kind = combo((*plots.PLOTS, *ratio_plots.PLOTS))
        form.addRow("Graph", self.kind)
        for key, label, items in (
            ("side", "Retained population", ("reference", "target", "both")),
            ("view", "Outcomes", ("Automatic", "Reviewed")),
            ("pool", "Candidate pairs", plots.POOLS),
            ("metric", "Candidate metric", tuple(plots.METRICS.values())),
        ):
            self.controls[key] = widget = combo(items)
            form.addRow(label, widget)
            widget.currentIndexChanged.connect(self.changed)
        self.controls["bins"] = bins = QSpinBox()
        bins.setRange(1, 250)
        form.addRow("Bins", bins)
        bins.valueChanged.connect(self.changed)
        for key, label in (("relative", "Within-group frequencies"), ("separate", "Separate panels"),
                           ("identity", "Show equal-intensity line")):
            self.controls[key] = widget = QCheckBox(label)
            form.addRow(widget)
            widget.toggled.connect(self.changed)
        self.classes = {}
        for name in plots.COLORS:
            self.classes[name] = box = QCheckBox(name)
            box.toggled.connect(self.changed)
            form.addRow(box)
        self.context = note()
        form.addRow(self.context)
        self.kind.currentIndexChanged.connect(self.choose)
        from .visual_components import action
        self.reset = action("Reset mask inspection", "restore")
        self.reset.clicked.connect(self.reset_inspection)
        self.reset.hide()
        form.addRow(self.reset)

    def bind(self, pair, message):
        key = (id(pair.result), len(pair.reviews), pair.association_id) if pair else None
        self.context.setText(message)
        self.setEnabled(pair is not None)
        if key != self.data_key:
            self.ratio_picks.clear()
            self.reset_inspection()
            self.pair = pair
            self.data_key = key
            self.data = plots.NuclearMatchingPlotData(object_rows(pair), pair.result["candidates"],
                                                      pair.evidence["settings"]) if pair else None
            self.render_key = None
            if pair:
                with QSignalBlocker(self.kind):
                    self.kind.setCurrentText(pair.display.get("qc_graph", plots.OVERVIEW))
                self.configure()
            elif self.canvas:
                self.canvas.figure.clear()
                self.canvas.draw_idle()
        if pair:
            self.draw()

    def choose(self):
        if self.pair:
            previous = self.pair.display.get("qc_graph", plots.OVERVIEW)
            kind = self.kind.currentText()
            self.pair.display["qc_graph"] = kind
            if kind in plots.PLOTS or previous in plots.PLOTS:
                self.pair.display["qc_matching_graph"] = kind if kind in plots.PLOTS else previous
            self.reset_inspection()
            self.window._mark_project_dirty()
            self.configure()
            self.draw()

    def configure(self):
        p = plots
        kind = self.kind.currentText()
        options = self.pair.display.get("qc_options", {}).get(kind, {})
        pools = ("Accepted", "Plausible") if kind == p.LINKS else p.POOLS
        side = self.controls["side"]
        pool = self.controls["pool"]
        for widget, items in ((side, ("reference", "target", "both") if kind == p.PROPORTIONS else ("reference", "target")),
                              (pool, pools)):
            with QSignalBlocker(widget):
                widget.clear()
                widget.addItems(items)
        defaults = p.default_options(kind)
        if kind in ratio_plots.PLOTS:
            defaults.update(view=self.pair.display.get("dashboard_view", "Automatic"), identity=False)
        for key, value in (defaults | options).items():
            if key not in self.controls:
                continue
            widget = self.controls[key]
            with QSignalBlocker(widget):
                if key == "bins":
                    widget.setValue(value)
                elif key in ("relative", "separate", "identity"):
                    widget.setChecked(value)
                else:
                    widget.setCurrentText(p.METRICS[value] if key == "metric" else value)
        for name, widget in self.classes.items():
            with QSignalBlocker(widget):
                widget.setChecked(name not in options.get("hidden", ()))
        self.visibility()

    def visibility(self):
        p = plots
        kind = self.kind.currentText()
        population = kind in (p.PROPORTIONS, p.HISTOGRAM, p.ECDF, p.LINKS)
        show = dict(side=population, view=population or kind in (p.VOLUMES, p.OVERLAP, p.DISTANCE)
                    or kind in (p.BEST, p.METRIC) and self.controls["pool"].currentText() == "Accepted",
                    pool=kind in (p.BEST, p.LINKS, p.METRIC, p.OVERLAP, p.DISTANCE), metric=kind == p.METRIC,
                    bins=kind in (p.OVERVIEW, p.HISTOGRAM, p.METRIC, p.BEST),
                    relative=kind == p.HISTOGRAM, separate=kind == p.HISTOGRAM)
        show["identity"] = kind == ratio_plots.COMPONENTS
        if kind in ratio_plots.PLOTS:
            show.update(view=True, bins=kind == ratio_plots.DISTRIBUTION)
        for key, widget in self.controls.items():
            self.form.setRowVisible(widget, show[key])
        self.form.setRowVisible(self.reset, kind in ratio_plots.PLOTS and self.ratio_selection is not None)
        groups = self.data.groups(self.controls["side"].currentText(), self.controls["view"].currentText()
                                  ) if kind in (p.ECDF, p.HISTOGRAM) else {}
        for name, widget in self.classes.items():
            self.form.setRowVisible(widget, name in groups)

    def options(self):
        w = self.controls
        if self.kind.currentText() in ratio_plots.PLOTS:
            return dict(view=w["view"].currentText(), bins=w["bins"].value(), identity=w["identity"].isChecked())
        return dict(side=w["side"].currentText(), view=w["view"].currentText(), pool=w["pool"].currentText(),
                    metric=tuple(plots.METRICS)[w["metric"].currentIndex()], bins=w["bins"].value(),
                    relative=w["relative"].isChecked(), separate=w["separate"].isChecked(),
                    hidden=[name for name, box in self.classes.items() if not box.isChecked()])

    def changed(self):
        if self.pair:
            self.pair.display.setdefault("qc_options", {})[self.kind.currentText()] = self.options()
            self.window._mark_project_dirty()
            self.reset_inspection()
            self.visibility()
            self.draw()

    def draw(self):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
        if self.canvas is None:
            self.canvas = FigureCanvasQTAgg(Figure(figsize=(7, 4), layout="constrained"))
            self.graph_layout.addWidget(NavigationToolbar2QT(self.canvas, self.graph))
            self.graph_layout.addWidget(self.canvas, 1)
            self.canvas.mpl_connect("pick_event", self.pick_ratio)
        kind, options = self.kind.currentText(), self.options()
        title = self.context.text()
        ratio = current_result(self.panel.state, self.pair) if kind in ratio_plots.PLOTS else None
        channel_names = tuple((channel.index, channel.name) for channel in self.panel.state.channels)
        ratio_key = (id(ratio), options["view"]) if ratio else None
        if self.ratio_selection is not None and self.ratio_selection != ratio_key:
            self.reset_inspection()
        key = (self.data_key, kind, options, title, self.window.theme_combo.currentText(), ratio_key, channel_names)
        if self.render_key != key:
            self.ratio_picks = {}
            if ratio:
                view = options["view"]
                self.ratio_picks = ratio_plots.draw(
                    self.canvas.figure, kind, ratio.rows(view, self.panel.state.channels),
                    ratio.name(self.panel.state.channels), view, ratio.measurements, bins=options["bins"],
                    identity=options["identity"], unavailable=ratio.unavailable)
            elif kind in ratio_plots.PLOTS:
                self.canvas.figure.clear()
                axes = self.canvas.figure.subplots()
                axes.text(.5, .5, "Configure a current ratio in Fluorescence Ratio measurements.",
                          transform=axes.transAxes, ha="center", va="center", wrap=True)
                axes.set_axis_off()
            else:
                self.data.draw(self.canvas.figure, kind, **options, title=title)
            style_plot(self.canvas.figure)
            self.canvas.draw_idle()
            self.render_key = key

    def reset_inspection(self):
        self.ratio_selection = None
        self.panel.clear_ratio_inspection()
        self.form.setRowVisible(self.reset, False)

    def pick_ratio(self, event):
        if self.canvas.toolbar.mode or event.mouseevent.button != 1:
            return
        group = self.ratio_picks.get(event.artist)
        if not group or self.pair is not self.panel.state.nuclear_pairs.active:
            return
        result = current_result(self.panel.state, self.pair)
        if result is None:
            return
        view = self.controls["view"].currentText()
        rows = [row for index in event.ind for row in group[index]] if hasattr(event, "ind") else group
        self.panel.inspect_ratio_rows(self.pair, rows)
        self.ratio_selection = id(result), view
        self.form.setRowVisible(self.reset, True)
