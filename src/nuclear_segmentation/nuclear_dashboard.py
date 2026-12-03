"""Interactive population cards for one ordered nuclear pair."""
from functools import partial

from qtpy.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .nuclear_explorer import combo
from .nuclear_matching_plots import COLORS, NuclearMatchingPlotData
from .nuclear_quantification import object_rows
from .visual_components import MetricGrid, action, note


class NuclearDashboard(QScrollArea):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.key = self.pair = self.selection = None
        self.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        self.setWidget(body)
        self.context = note()
        layout.addWidget(self.context)
        self.view = combo(["Automatic", "Reviewed"])
        layout.addWidget(self.view)
        self.view.currentTextChanged.connect(self.change_view)
        self.cards = MetricGrid()
        layout.addWidget(self.cards)
        self.status = note()
        layout.addWidget(self.status)
        self.reset = action("Reset display filter", "restore")
        self.reset.clicked.connect(self.restore_population)
        layout.addWidget(self.reset)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        for text, symbol, destination in (("Measurements", "bars", "measurements"), ("Quality Control", "quality", "quality_control"),
                                         ("Explorer", "eye", "matching"), ("Manual Review", "review", "association_review"),
                                         ("Export", "export", "export")):
            btn = action(text, symbol)
            actions.addWidget(btn)
            btn.clicked.connect(partial(self.navigate, destination))
        self.details = note()
        layout.addWidget(self.details)
        layout.addStretch()

    def navigate(self, destination, *_):
        window = self.panel.window
        if destination == "measurements":
            window.toggle_results_action.setChecked(True)
            window.results.setCurrentWidget(window.results.nuclear_table)
        else:
            window.set_workflow(destination)

    def change_view(self):
        if self.pair:
            self.pair.display["dashboard_view"] = self.view.currentText()
            self.panel.window._mark_project_dirty()
            self.key = None
            self.reset_filter()
            self.panel.refresh()

    def restore_population(self):
        registry = self.panel.state.nuclear_pairs
        if registry.active is self.pair and registry.current(self.pair):
            self.selection = ("both", None, "Full population")
            self.panel.explorer.dashboard_population = ("both", None)
            self.panel.explorer.bind(self.pair, *registry.inspect(self.pair.sessions))
            self.status.setText("Showing all retained reference and target nuclei")
            self.reset.setEnabled(False)

    def reset_filter(self):
        self.selection = None
        self.panel.explorer.dashboard_population = None
        if self.panel.stage == "quantification":
            self.panel.explorer.release()
        self.status.setText("Showing the full population")
        self.reset.setEnabled(False)

    def inspect(self, side, ids, title, *_):
        registry = self.panel.state.nuclear_pairs
        if registry.active is not self.pair or not registry.current(self.pair):
            return
        self.selection = (side, ids, title)
        self.panel.explorer.dashboard_population = (side, ids)
        self.panel.explorer.bind(self.pair, *registry.inspect(self.pair.sessions))
        self.status.setText(f"Display-only filter · {title} · {len(ids)} {side} nuclei and their counterparts")
        self.reset.setEnabled(True)

    def bind(self, pair, message, summary):
        from qtpy.QtCore import QSignalBlocker
        self.context.setText(message)
        self.details.setText(summary)
        if self.pair is not pair:
            self.reset_filter()
            self.pair = pair
        if not pair:
            self.cards.set_metrics(())
            self.key = None
            return
        with QSignalBlocker(self.view):
            self.view.setCurrentText(pair.display.get("dashboard_view", "Automatic"))
        key = (id(pair.result), len(pair.reviews), self.view.currentText())
        if key == self.key:
            return
        self.reset_filter()
        self.key = key
        rows = object_rows(pair)
        data = NuclearMatchingPlotData(rows, pair.result["candidates"], pair.evidence["settings"])
        metrics = []
        def add(title, side, members, color=None):
            ids = frozenset(r["label_id"] for r in members)
            total = len(rows[side])
            value = f"{len(ids)}/{total} {side} nuclei" + (f" · {len(ids)/total:.1%}" if total else "")
            metrics.append((title, value, partial(self.inspect, side, ids, title), color))
        for side in ("reference", "target"):
            add(f"Retained {side} nuclei", side, rows[side])
            for name, members in data.groups(side, self.view.currentText()).items():
                add(f"{name} · {side}", side, members, COLORS[name])
        add("Explicitly reviewed references", "reference",
            [r for r in rows["reference"] if r["review_status"] not in ("Not reviewed", "Requires review")])
        add("Explicitly accepted associations", "reference", [r for r in rows["reference"] if r["reviewed_target_id"] is not None])
        for name in ("Rejected", "Unresolved", "Requires review"):
            if self.view.currentText() != "Reviewed":
                add(name + " review", "reference", data.groups("reference", "Reviewed")[name], COLORS[name])
        self.cards.set_metrics(metrics)
