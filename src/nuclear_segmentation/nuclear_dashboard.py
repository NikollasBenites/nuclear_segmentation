"""Interactive results for one ordered nuclear association pair."""
from functools import partial

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .association_dashboard import DashboardActions, OutcomeTable, association_color, details_section, heading, interpretation_selector
from .nuclear_matching_plots import NuclearMatchingPlotData
from .nuclear_pairs import SIDES
from .nuclear_quantification import eligible_counting_record, object_rows
from .visual_components import MetricGrid, StatusIndicator, action, note


class NuclearDashboard(QScrollArea):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.key = self.pair = self.selection = None
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        self.setWidget(body)
        layout.addWidget(heading("Nuclear–Nuclear"))
        self.context = note()
        layout.addWidget(self.context)
        header = QHBoxLayout()
        self.validity = StatusIndicator()
        self.view = interpretation_selector()
        self.view.currentTextChanged.connect(self.change_view)
        header.addWidget(self.validity, 1)
        header.addWidget(self.view)
        layout.addLayout(header)
        self.results = QWidget()
        results = QVBoxLayout(self.results)
        results.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.results)
        self.cards = MetricGrid()
        self.outcomes = OutcomeTable()
        self.review_progress = note()
        self.status = note()
        self.reset = action("Reset", "restore")
        self.reset.setAccessibleName("Reset population display filter")
        self.reset.clicked.connect(self.restore_population)
        filter_row = QHBoxLayout()
        filter_row.addWidget(self.status, 1)
        filter_row.addWidget(self.reset)
        self.quantification = MetricGrid()
        self.ratio_status = note()
        self.ratio_status.hide()
        results.addLayout(filter_row)
        for widget in (self.cards, self.outcomes, self.review_progress, self.quantification, self.ratio_status):
            results.addWidget(widget)
        self.sampling, details = details_section("nuclear_sampling", "Sampling Details")
        self.details = note()
        details.addWidget(self.details)
        results.addWidget(self.sampling)
        destinations = (("Measurements", "bars", "measurements"), ("Quality Control", "quality", "quality_control"),
                        ("Manual Review", "review", "association_review"), ("Export", "export", "export"))
        results.addWidget(DashboardActions((title, symbol, partial(self.navigate, destination))
                                           for title, symbol, destination in destinations))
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
            self.panel.refresh()

    def restore_population(self):
        registry = self.panel.state.nuclear_pairs
        if registry.active is self.pair and registry.current(self.pair):
            self.panel.explorer.dashboard_population = ("both", None)
            self.panel.explorer.bind(self.pair, *registry.inspect(self.pair.sessions))
            self.selection = ("both", None, "Full population")
            self.show_filter()

    def reset_filter(self):
        self.selection = None
        self.panel.explorer.dashboard_population = None
        if self.panel.stage == "quantification":
            self.panel.explorer.release()
        self.show_filter()

    def show_filter(self):
        side, ids, title = self.selection or ("both", None, "")
        self.status.setText(f"Display filter · {title} · {len(ids):,} {side} nuclei" if ids is not None
                            else "Display filter · All retained nuclei")
        self.reset.setEnabled(ids is not None)
        self.outcomes.select(side.title(), title)
        for role, card in zip(SIDES, self.cards.cards):
            card.setChecked(role == side and title == f"Retained {role} nuclei")

    def inspect(self, side, ids, title, *_):
        registry = self.panel.state.nuclear_pairs
        if registry.active is not self.pair or not registry.current(self.pair):
            return
        self.selection = (side, ids, title)
        self.panel.explorer.dashboard_population = (side, ids, self.view.currentText())
        self.panel.explorer.bind(self.pair, *registry.inspect(self.pair.sessions))
        self.show_filter()

    def bind(self, pair, names, status, current):
        self.context.setText("\n".join(f"{side.title()} · {name}" for side, name in zip(SIDES, names, strict=True)))
        self.validity.show_status("Current" if current else "Outdated" if pair and pair.result else "Pending", status)
        self.view.setEnabled(current)
        self.results.setVisible(current)
        with QSignalBlocker(self.view):
            self.view.setCurrentText(pair.display.get("dashboard_view", "Automatic") if pair else "Automatic")
        if not current:
            if self.key is not None:
                self.reset_filter()
            self.pair, self.key = pair, None
            return
        key = (pair, id(pair.result), len(pair.reviews), self.view.currentText())
        self.pair = pair
        if key != self.key:
            self.reset_filter()
            self.key = key
            self.render_populations(pair)
        self.render_metrics(pair)

    def render_populations(self, pair):
        rows = object_rows(pair)
        data = NuclearMatchingPlotData(rows, pair.result["candidates"], pair.evidence["settings"])
        view = self.view.currentText()
        groups = {side: data.groups(side, view) for side in SIDES}
        metrics = []
        for side in SIDES:
            ids = frozenset(row["label_id"] for row in rows[side])
            title = f"Retained {side} nuclei"
            metrics.append((title, f"{len(ids):,}", partial(self.inspect, side, ids, title)))
        self.cards.set_metrics(metrics)
        classifications = []
        for title in dict.fromkeys(name for side in SIDES for name in groups[side]):
            cells = []
            for side in SIDES:
                if title not in groups[side]:
                    cells.append(None)
                    continue
                ids = frozenset(row["label_id"] for row in groups[side][title])
                cells.append((len(ids), partial(self.inspect, side, ids, title)))
            classifications.append((title, association_color(title), cells))
        self.outcomes.set_outcomes([(side.title(), len(rows[side])) for side in SIDES], classifications)
        self._associated = len(groups["reference"]["Matched"])
        reviewed = data.groups("reference", "Reviewed")
        total = len(rows["reference"])
        explicit = total - len(reviewed["Requires review"]) - len(reviewed["Not reviewed"])
        percent = f" · {explicit / total:.1%}" if total else ""
        progress = f"Review decisions · {explicit:,} / {total:,}{percent}"
        if reviewed["Unresolved"]:
            progress += f"\nUnresolved · {len(reviewed['Unresolved']):,}"
        if reviewed["Requires review"]:
            progress += f"\nStale decisions · {len(reviewed['Requires review']):,}"
        self.review_progress.setText(progress)
        self.review_progress.setVisible(view == "Automatic")
        self.show_filter()

    def render_metrics(self, pair):
        owner = self.panel.state.sessions[pair.sessions[0]]
        total = len(pair.result["reference"])
        record = eligible_counting_record(owner, pair.result["reference"])
        key = (self.key, id(record))
        if key == getattr(self, "_metric_key", None):
            return
        self._metric_key = key
        fraction = f"{self._associated / total:.1%}" if total else "Unavailable"
        density = "Unavailable"
        details = "Density requires a verified reference counting population, reviewed ROI and effective sampling volume."
        if record is not None:
            volume = record["roi_effective_volume_mm3"]
            density = f"{self._associated / volume:,.4g} nuclei/mm³"
            details = (f"Verified reference population · {total:,}\nEffective volume · {volume:.5g} mm³"
                       f"\nCounting rule · {record['counting_rule']}\nROI SHA-256 · {record['scientific_roi_sha256']}"
                       f"\nEffective sampling planes · {sum(record['effective_sampling_planes']):,}")
        self.quantification.set_metrics((("Associated reference fraction", fraction), ("Associated nuclear density", density)))
        self.details.setText(details)
