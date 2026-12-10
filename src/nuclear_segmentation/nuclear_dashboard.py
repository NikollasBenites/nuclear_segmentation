"""Interactive results for one ordered nuclear association pair."""
from functools import partial

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import QHBoxLayout, QLayout, QProgressBar, QScrollArea, QVBoxLayout, QWidget

from .association_dashboard import DashboardActions, OutcomeTable, association_color, details_section, heading, interpretation_selector
from .nuclear_fluorescence_ratio import current_result
from .nuclear_matching_plots import NuclearMatchingPlotData
from .nuclear_pairs import SIDES
from .nuclear_quantification import eligible_counting_record, object_rows, reference_density
from .workflow_recovery import RecoveryControls
from .visual_components import MetricGrid, StatusIndicator, action, note


def population_fraction(count, total):
    percent = f"{count / total:.1%}" if total else "Unavailable"
    return f"{percent} · {count:,}/{total:,}"


class NuclearDashboard(QScrollArea):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.key = self.pair = self.selection = None
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.setWidget(body)
        layout.addWidget(heading("Nuclear–Nuclear"))
        self.context = note()
        layout.addWidget(self.context)
        self.recovery_controls = RecoveryControls(panel.window)
        layout.addWidget(self.recovery_controls)
        header = QHBoxLayout()
        self.validity = StatusIndicator()
        self.view = interpretation_selector()
        self.view.currentTextChanged.connect(self.change_view)
        header.addWidget(self.validity, 1)
        header.addWidget(self.view)
        self.expand = action("Expand", "expand")
        self.detach = action("Detach", "export")
        header.addWidget(self.expand)
        header.addWidget(self.detach)
        layout.addLayout(header)
        self.results = QWidget()
        results = QVBoxLayout(self.results)
        results.setContentsMargins(0, 0, 0, 0)
        results.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.addWidget(self.results)
        self.cards = MetricGrid()
        self.outcomes = OutcomeTable()
        self.inspected_mask = note()
        self.inspected_mask.hide()
        self.outcomes.setToolTip("For overlapping masks, select the reference or target layer in Layers before clicking.")
        results.addWidget(self.inspected_mask)
        results.addWidget(note("Dashboard colors show outcomes. Viewer colors identify the reference and target roles in Mask appearance."))
        self.review_progress = QProgressBar()
        self.review_progress.setAccessibleName("Explicit review decisions")
        self.review_attention = note()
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
        for widget in (self.cards, self.outcomes, self.review_progress, self.review_attention, self.quantification, self.ratio_status):
            results.addWidget(widget)
        self.sampling, details = details_section("nuclear_sampling", "Sampling Details")
        self.details = note()
        details.addWidget(self.details)
        results.addWidget(self.sampling)
        destinations = (("Measurements", "bars", "measurements"), ("Quality Control", "quality", "quality_control"),
                        ("Fluorescence Ratio", "bars", "ratio"),
                        ("Manual Review", "review", "association_review"), ("Export", "export", "export"))
        results.addWidget(DashboardActions((title, symbol, partial(self.navigate, destination))
                                           for title, symbol, destination in destinations))
        layout.addStretch()

    def navigate(self, destination, *_):
        window = self.panel.window
        if destination == "export":
            window.open_contextual_export()
        elif destination in {"measurements", "ratio"}:
            window.results.dashboard_window.close()
            window.toggle_results_action.setChecked(True)
            window.results.setCurrentWidget(window.results.ratio_page if destination == "ratio"
                                            else window.results.nuclear_measurements)
        else:
            window.set_workflow(destination)

    def change_view(self):
        if self.pair:
            self.panel.clear_ratio_inspection()
            self.pair.display["dashboard_view"] = self.view.currentText()
            self.panel.window._mark_project_dirty()
            self.panel.refresh()
            self.panel.window._refresh_progress()

    def restore_population(self):
        self.panel.clear_ratio_inspection()
        registry = self.panel.state.nuclear_pairs
        if registry.active is self.pair and registry.current(self.pair):
            self.panel.explorer.dashboard_population = ("both", None)
            self.panel.explorer.bind(self.pair, *registry.inspect(self.pair.sessions))
            self.selection = ("both", None, "Full population")
            self.show_filter()

    def capture_filter(self):
        if self.selection and self.key:
            side, _, title = self.selection
            return self.key[1:-1], side, title

    def restore_filter(self, saved):
        if not saved or not self.key or saved[0] != self.key[1:-1]:
            return
        _, side, title = saved
        if side == "both":
            self.restore_population()
            return
        button = self.outcomes.buttons.get((side.title(), title))
        if button is None:
            index = ("reference", "relationships", "target").index(side)
            button = self.cards.cards[index]
        button.click()

    def reset_filter(self):
        self.selection = None
        self.panel.explorer.dashboard_population = None
        if self.panel.stage == "quantification":
            self.panel.explorer.release()
        self.show_filter()

    def show_filter(self):
        side, ids, title = self.selection or ("both", None, "")
        self.status.setText(f"Display filter · {title} · {len(ids):,} {side} nuclei and counterparts" if ids is not None
                            else "Display filter · All retained nuclei")
        if side == "relationships":
            self.status.setText(f"Display filter · {title} · {len(ids):,} accepted relationships")
        self.reset.setEnabled(ids is not None)
        self.outcomes.select(side.title(), title)
        for role, card in zip(("reference", "relationships", "target"), self.cards.cards):
            card.setChecked(role == side and (role == "relationships" or title.startswith("Retained ")))

    def inspect(self, captured, side, ids, title, *_):
        if captured != self.key:
            return
        self.panel.clear_ratio_inspection()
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
        from .display_names import session_label
        self.names = tuple(session_label(self.panel.state, self.panel.state.sessions[k]) for k in pair.sessions)
        key = (pair, id(pair.result), len(pair.reviews), self.view.currentText(), self.names)
        self.pair = pair
        if key != self.key:
            self.reset_filter()
            self.key = key
            self.render_populations(pair)
        self.render_metrics(pair)
        ratio = current_result(self.panel.state, pair)
        self.ratio_status.setVisible(pair.ratio_configuration is not None)
        if ratio is not None:
            stats = ratio.summaries[self.view.currentText()]
            name = ratio.name(self.panel.state.channels)
            if stats["valid"]:
                self.ratio_status.setText(f"{name} · Median {stats['median']:.4g} · "
                                          f"IQR {stats['q1']:.4g}–{stats['q3']:.4g} · {stats['valid']:,} valid")
            else:
                self.ratio_status.setText(f"{name} · {ratio.unavailable or 'No valid ratio observations'}")
        elif pair.ratio_configuration is not None:
            self.ratio_status.setText("Fluorescence ratio unavailable")

    def render_populations(self, pair):
        rows = object_rows(pair)
        data = NuclearMatchingPlotData(rows, pair.result["candidates"], pair.evidence["settings"])
        view = self.view.currentText()
        groups = {side: data.groups(side, view) for side in SIDES}
        metrics = []
        relationships = frozenset(data.accepted[view])
        self.associated_counts = tuple(len({edge[i] for edge in relationships}) for i in range(2))
        for side, name in zip(SIDES, self.names, strict=True):
            ids = frozenset(row["label_id"] for row in rows[side])
            title = f"Retained {name} nuclei — {side.title()}"
            metrics.append((title, f"{len(ids):,}", partial(self.inspect, self.key, side, ids, title)))
        title = "Matched pairs" if pair.settings.one_to_one else "Accepted relationships"
        metrics.insert(1, (title, f"{len(relationships):,}", partial(self.inspect, self.key, "relationships", relationships, title)))
        self.cards.set_metrics(metrics)
        self.cards.cards[1].setToolTip("Show both masks in each accepted relationship. With one-to-one matching disabled, "
                                      "several reference nuclei can share a target. Unmatched objects do not establish "
                                      "biologically negative marker expression.")
        classifications = []
        for title in dict.fromkeys(name for side in SIDES for name in groups[side]):
            cells = []
            for side in SIDES:
                if title not in groups[side]:
                    cells.append(None)
                    continue
                ids = frozenset(row["label_id"] for row in groups[side][title])
                cells.append((len(ids), partial(self.inspect, self.key, side, ids, title)))
            classifications.append((title, association_color(title), cells))
        self.outcomes.set_outcomes([(side.title(), len(rows[side])) for side in SIDES], classifications,
                                   population_names={s.title(): f"{n} · {s.title()}" for s, n in zip(SIDES, self.names)})
        reviewed = data.groups("reference", "Reviewed")
        total = len(rows["reference"])
        explicit = total - len(reviewed["Requires review"]) - len(reviewed["Not reviewed"])
        percent = f" · {explicit / total:.1%}" if total else ""
        self.review_progress.setRange(0, max(total, 1))
        self.review_progress.setValue(explicit)
        self.review_progress.setFormat(f"Review decisions · {explicit:,} / {total:,}{percent}")
        attention = []
        if reviewed["Unresolved"]:
            attention.append(f"Unresolved · {len(reviewed['Unresolved']):,}")
        if reviewed["Requires review"]:
            attention.append(f"Stale decisions · {len(reviewed['Requires review']):,}")
        self.review_attention.setText("  •  ".join(attention))
        self.review_progress.setVisible(view == "Automatic")
        self.review_attention.setVisible(view == "Automatic" and bool(attention))
        self.show_filter()

    def render_metrics(self, pair):
        owner = self.panel.state.sessions[pair.sessions[0]]
        total = len(pair.result["reference"])
        record = eligible_counting_record(owner, pair.result["reference"])
        key = (self.key, id(record))
        if key == getattr(self, "_metric_key", None):
            return
        self._metric_key = key
        density = "Unavailable"
        details = "Density requires a verified reference counting population, reviewed ROI and effective sampling volume."
        if record is not None:
            volume = record["roi_effective_volume_mm3"]
            value = reference_density(self.associated_counts[0], record)
            density = (f"{value:,.2f}".rstrip("0").rstrip(".") if value >= .01 else f"{value:.4g}") + " nuclei/mm³"
            details = (f"Verified reference population · {total:,}\nEffective volume · {volume:.5g} mm³"
                       f"\nCounting rule · {record['counting_rule']}\nROI SHA-256 · {record['scientific_roi_sha256']}"
                       f"\nEffective sampling planes · {sum(record['effective_sampling_planes']):,}")
            settings = record.get("filter_settings", {})
            if "z_guard_um" in settings:
                details += f"\nGuard zone · {settings['z_guard_um']:g} µm ({settings['z_guard_mode']})"
            if "first_tissue_z" in settings:
                details += f"\nTissue Z planes · {settings['first_tissue_z']}–{settings['last_tissue_z']}"
        ref, target = self.names
        self.quantification.set_metrics((
            (f"{ref} associated with {target} · Reference", population_fraction(self.associated_counts[0], total)),
            (f"{target} associated with {ref} · Target", population_fraction(self.associated_counts[1], len(pair.result["target"]))),
            (f"Associated {ref} nuclear density", density),
        ))
        for card, side in zip(self.quantification.cards, SIDES):
            card.setToolTip(f"Unique associated {side} nuclei divided by all retained {side} nuclei. "
                            "The two populations can have different sizes, so the same relationships can give different percentages.")
        self.details.setText(details)
