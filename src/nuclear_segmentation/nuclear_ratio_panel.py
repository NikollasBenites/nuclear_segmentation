"""Fluorescence ratio configuration and current measurement report."""
from qtpy.QtCore import QSize
from qtpy.QtWidgets import QFormLayout, QHBoxLayout, QVBoxLayout, QWidget

from .association_dashboard import details_section, interpretation_selector
from .nuclear_explorer import choices, combo
from .nuclear_fluorescence_ratio import BASES, INTENSITIES, METHODS, QUANTILES, RatioConfiguration, current_result
from .nuclear_pairs import SIDES
from .visual_components import StatusIndicator, action, note


class RatioMeasurements(QWidget):
    def __init__(self, panel, table):
        super().__init__()
        self.panel = panel
        self.pair = self.signature = self.rows_key = None
        self.rows = []
        self.table = table
        self.table.clicked.connect(self.inspect)
        layout = QVBoxLayout(self)
        self.config, config_layout = details_section("ratio_configuration", "Ratio Configuration")
        self.config.set_expanded(True)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        config_layout.addLayout(form)
        self.controls = {
            "numerator": combo([]), "denominator": combo([]),
            "method": combo(METHODS), "intensity": combo(INTENSITIES),
            "basis": combo(BASES), "numerator_mask": combo(()), "denominator_mask": combo(()),
        }
        for field, label in (("numerator", "Numerator channel"), ("denominator", "Denominator channel"),
                             ("method", "Measurement method"), ("intensity", "Intensity measurement"),
                             ("basis", "Measurement basis"), ("numerator_mask", "Numerator mask"),
                             ("denominator_mask", "Denominator mask")):
            widget = self.controls[field]
            widget.setAccessibleName(label)
            if field.endswith("_mask"):
                choices(widget, ((side.title(), side) for side in SIDES), "reference")
            form.addRow(label, widget)
            widget.currentIndexChanged.connect(self.preview)
        self.equation = note()
        form.addRow(self.equation)
        self.apply = action("Apply ratio", "check", "primary")
        self.apply.clicked.connect(self.configure)
        form.addRow(self.apply)
        layout.addWidget(self.config)
        row = QHBoxLayout()
        self.status = StatusIndicator()
        self.view = interpretation_selector()
        self.view.currentTextChanged.connect(self.change_view)
        row.addWidget(self.status, 1)
        row.addWidget(self.view)
        layout.addLayout(row)
        self.stats = note()
        self.stats.setToolTip(QUANTILES + ". Standard deviation uses n − 1.")
        layout.addWidget(self.stats)
        self.reset = action("Reset mask inspection", "restore")
        self.reset.clicked.connect(panel.clear_ratio_inspection)
        layout.addWidget(self.reset)
        layout.addWidget(table, 1)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return QSize(hint.width(), min(hint.height(), 240))

    def values(self):
        controls = self.controls
        method = controls["method"].currentText()
        numerator_mask = controls["numerator_mask"].currentData()
        return dict(numerator=controls["numerator"].currentData(), denominator=controls["denominator"].currentData(),
                    method=method, intensity=controls["intensity"].currentText(), basis=controls["basis"].currentText(),
                    numerator_mask=numerator_mask, denominator_mask=(numerator_mask if method == METHODS[0]
                                                                       else controls["denominator_mask"].currentData()))

    def preview(self, *_):
        values = self.values()
        paired = values["method"] == METHODS[1]
        self.controls["denominator_mask"].setEnabled(paired)
        prefix = values["intensity"]
        numerator = self.controls["numerator"].currentText()
        denominator = self.controls["denominator"].currentText()
        expression = (f"{prefix} ({numerator}, {values['numerator_mask']} mask) / "
                      f"{prefix} ({denominator}, {values['denominator_mask']} mask)")
        if paired:
            expression += "\nDifferences in mask geometry can affect the ratio."
        self.equation.setText(expression)
        try:
            RatioConfiguration(**values)
            ready = self.pair is not None
        except ValueError:
            ready = False
        self.apply.setEnabled(ready)

    def configure(self):
        self.pair.ratio_configuration = RatioConfiguration(**self.values())
        self.config.set_expanded(False)
        self.panel.clear_ratio_inspection()
        self.panel.window._mark_project_dirty()
        self.panel.state.nuclear_association_changed.emit()

    def change_view(self, view):
        if self.pair is not None:
            self.pair.display["dashboard_view"] = view
            self.panel.clear_ratio_inspection()
            self.panel.window._mark_project_dirty()
            self.panel.state.nuclear_association_changed.emit()

    def bind(self, pair, valid):
        import pandas as pd
        from qtpy.QtCore import QSignalBlocker
        from .nuclear_fluorescence_ratio import FIELDS

        self.setEnabled(pair is not None)
        channel_items = tuple((channel.name, channel.index) for channel in self.panel.state.channels)
        config = pair.ratio_configuration if pair else None
        signature = pair, config, channel_items
        if signature != self.signature:
            pair_changed = self.pair is not pair
            self.signature, self.pair = signature, pair
            for key, side in (("numerator", "target"), ("denominator", "reference")):
                selected = getattr(config, key) if config else self.controls[key].currentData()
                if pair and config is None and pair_changed:
                    owner = self.panel.state.sessions[pair.sessions[SIDES.index(side)]]
                    selected = owner.source_channel_index
                entries = channel_items
                if config is not None and selected not in dict((idx, name) for name, idx in channel_items):
                    entries = ((f"Unavailable channel {selected}", selected), *entries)
                choices(self.controls[key], entries, selected)
            if pair_changed or config:
                for key in ("method", "intensity", "basis", "numerator_mask", "denominator_mask"):
                    control = self.controls[key]
                    with QSignalBlocker(control):
                        if key.endswith("_mask"):
                            value = getattr(config, key) if config else ("target" if key == "denominator_mask" else "reference")
                            control.setCurrentIndex(control.findData(value))
                        else:
                            if config:
                                control.setCurrentText(getattr(config, key))
                            else:
                                control.setCurrentIndex(0)
            self.config.set_expanded(config is None)
            self.preview()
        view = pair.display.get("dashboard_view", "Automatic") if pair else "Automatic"
        with QSignalBlocker(self.view):
            self.view.setCurrentText(view)
        result = current_result(self.panel.state, pair) if valid else None
        key = (id(result), view, channel_items, valid, config)
        if key == self.rows_key:
            return
        self.rows_key = key
        self.rows = result.rows(view, self.panel.state.channels) if result else []
        frame = pd.DataFrame.from_records(self.rows, columns=FIELDS).astype(object)
        frame = frame.where(pd.notna(frame), "—")
        labels = {"iou": "IoU", "distance_um": "Centroid distance (µm)", "ratio": "Fluorescence ratio"}
        frame.columns = [labels.get(field, field.replace("_", " ").capitalize()) for field in FIELDS]
        self.table.model().set_frame(frame)
        if result is None:
            self.status.show_status("Unavailable", "Awaiting a current association" if not valid else "Configure a fluorescence ratio")
            self.stats.clear()
            return
        self.status.show_status("Unavailable" if result.unavailable else "Current",
                                result.unavailable or result.name(self.panel.state.channels))
        summary = result.summaries[view]
        labels = ("Mean", "Sample SD", "Median", "Q1", "Q3", "Minimum", "Maximum")
        keys = ("mean", "sample_standard_deviation", "median", "q1", "q3", "minimum", "maximum")
        stats = " · ".join(f"{label} {summary[key]:.5g}" if summary[key] is not None else f"{label} —"
                           for label, key in zip(labels, keys, strict=True))
        text = (f"{view} · {summary['accepted']:,} accepted · {summary['valid']:,} valid · {summary['invalid']:,} invalid\n"
                f"Unique nuclei · {summary['unique_reference']:,} reference · {summary['unique_target']:,} target\n{stats}")
        if summary["repeated_target_ids"]:
            text += f"\n{len(summary['repeated_target_ids']):,} repeated target IDs · See target observation count in the table."
        self.stats.setText(text)

    def inspect(self, index):
        model = self.table.model()
        row = index.row() if model.order is None else model.order[index.row()]
        if row < len(self.rows):
            self.panel.inspect_ratio_rows(self.pair, [self.rows[row]])
