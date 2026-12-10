"""Display criteria and sparse populations for the current automatic result."""
from dataclasses import dataclass

from qtpy.QtCore import QObject, QSignalBlocker, Qt, QTimer, Signal
from qtpy.QtGui import QColor
from qtpy.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QSlider

from .association_review import STATES
from .automatic_matching import COLORS, NO_MATCH_REASONS
from .visual_components import Swatch, action, note

REASON_LABELS = {
    "ZERO_OVERLAP": "Zero overlap",
    "BELOW_MINIMUM_OVERLAP": "Below minimum overlap",
}
DEFAULT_DIM = 12


@dataclass(frozen=True)
class DisplayCriteria:
    classes: frozenset
    reason: str | None = None
    review: str | None = None
    multiple: bool = False


@dataclass(frozen=True)
class DisplayPopulation:
    nuclei: frozenset
    cytoplasmic: frozenset
    accepted: frozenset


def display_population(index, review, query, *, scope=None, reviewed=False):
    """Read sparse intersections, including overlaps with nonaccepted candidates."""
    nuclei, cytoplasmic, accepted = set(), set(), set()
    for label, row in index.nuclei.items():
        target = row.accepted_cytoplasmic_id
        if ((scope is not None and label not in scope)
                or row.auto_class not in query.classes
                or (query.reason and row.classification_reason != query.reason)
                or (query.multiple and (target is None or index.objects[target].accepted_count < 2))
                or (query.review and review.status(index.result, label) != query.review)):
            continue
        nuclei.add(label)
        cytoplasmic.update(index.by_nucleus[label])
        if target is not None and not reviewed:
            accepted.add(target)
    # A valid manual target may have no spatial intersection at all.
    if review and review.records:
        for key, record in review.records.items():
            label = key[-1]
            if label in nuclei and key == review.key(label) and review.status(index.result, label) == "Matched":
                target = record["cytoplasmic_id"]
                if target in index.objects:
                    cytoplasmic.add(target)
                    accepted.add(target)
    return DisplayPopulation(frozenset(nuclei), frozenset(cytoplasmic), frozenset(accepted))


class AssociationDisplayControls(QObject):
    changed = Signal()
    defaults_requested = Signal()

    def __init__(self, layout, appearance_layout):
        super().__init__()
        self.classes = {}
        self._cache = None
        self._result = None
        self.criteria_enabled = []
        self.summary = note()
        self.summary.setAccessibleName("Association display summary")
        layout.addWidget(self.summary)
        for name, color in COLORS.items():
            row = QHBoxLayout()
            row.addWidget(Swatch(QColor.fromRgbF(*color)))
            control = self.classes[name] = QCheckBox(name)
            control.setChecked(True)
            control.toggled.connect(self.changed)
            row.addWidget(control, 1)
            layout.addLayout(row)
            self.criteria_enabled.append(control)
        self.mode = self._combo(layout, "Outside the selected population", [("Hide", "hide"), ("Dim", "dim")])
        dim_row = QHBoxLayout()
        self.dim_label = QLabel()
        self.dim = QSlider(Qt.Orientation.Horizontal)
        self.dim.setRange(0, 50)
        self.dim.setAccessibleName("Background-mask opacity")
        self.dim.setToolTip("Percentage of each mask layer's normal opacity. For example, 12% of a 60% layer is 7.2%.")
        self.dim_label.setBuddy(self.dim)
        dim_row.addWidget(self.dim, 1)
        dim_row.addWidget(self.dim_label)
        appearance_layout.addWidget(note("Background-mask opacity"))
        appearance_layout.addLayout(dim_row)
        self.dim_timer = QTimer(self)
        self.dim_timer.setSingleShot(True)
        self.dim_timer.setInterval(16)
        self.dim_timer.timeout.connect(self.changed)
        self.dim.valueChanged.connect(self._dim_changed)
        self.dim.sliderReleased.connect(self._finish_dimming)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.reason = self._combo(layout, "No-match reason", [("Any reason", None)])
        self.manual = self._combo(layout, "Manual review status",
                                  [("All review states", None), *((state, state) for state in (*STATES, "Requires Review"))])
        self.multiple = QCheckBox("Multiple associations")
        self.multiple.setToolTip("Nuclei automatically linked to a cytoplasmic object shared by two or more nuclei.")
        self.multiple.toggled.connect(self.changed)
        layout.addWidget(self.multiple)
        self.criteria_enabled.extend((self.reason, self.manual, self.multiple))
        for text, symbol, classes in (
            ("Show All", "eye", COLORS), ("Clear Selection", "eye_off", ()),
            ("Ambiguous Only", "warning", ("AMBIGUOUS",)),
        ):
            button = action(text, symbol)
            button.clicked.connect(lambda _, selected=classes: self.apply_filters(selected))
            self.criteria_enabled.append(button)
            layout.addWidget(button)
        self.cytoplasmic = self._combo(layout, "Cytoplasmic population", [
            ("All Cytoplasmic Masks", False), ("Related Candidates Only", True)])
        self.cytoplasmic.setMinimumContentsLength(10)
        self.cytoplasmic.setToolTip("Related candidates include accepted targets and all recorded overlaps for the displayed nuclei.")
        reset = action("Reset Display", "reset")
        reset.clicked.connect(self.defaults_requested)
        layout.addWidget(reset)
        self.dim.setValue(DEFAULT_DIM)
        self._mode_changed()
        self._set_result(None)

    def _combo(self, layout, title, entries):
        label = QLabel(title)
        label.setWordWrap(True)
        layout.addWidget(label)
        control = QComboBox()
        control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        control.setAccessibleName(title)
        label.setBuddy(control)
        for text, data in entries:
            control.addItem(text, data)
        control.currentIndexChanged.connect(self.changed)
        layout.addWidget(control)
        return control

    def _dim_changed(self, value):
        self.dim_label.setText(f"{value}%")
        if self.dim.isSliderDown():
            if not self.dim_timer.isActive():
                self.dim_timer.start()
        else:
            self.changed.emit()

    def _finish_dimming(self):
        if self.dim_timer.isActive():
            self.dim_timer.stop()
            self.changed.emit()

    def _mode_changed(self):
        self.dim.setEnabled(self.mode.currentData() == "dim")

    @property
    def criteria(self):
        return DisplayCriteria(frozenset(name for name, control in self.classes.items() if control.isChecked()),
                               self.reason.currentData(), self.manual.currentData(), self.multiple.isChecked())

    @property
    def constrained(self):
        query = self.criteria
        return query.classes != COLORS.keys() or bool(query.reason or query.review or query.multiple)

    def apply_filters(self, classes=COLORS, *, reason=None, review=None, multiple=False):
        for name, control in self.classes.items():
            with QSignalBlocker(control):
                control.setChecked(name in classes)
        for box, value in ((self.reason, reason), (self.manual, review)):
            with QSignalBlocker(box):
                box.setCurrentIndex(max(0, box.findData(value)))
        with QSignalBlocker(self.multiple):
            self.multiple.setChecked(multiple)
        self.changed.emit()

    @staticmethod
    def _result_identity(result):
        grid, nuclear, cytoplasmic = result.statistics.population_identity
        return (
            grid.series_index, grid.time_index, grid.working_shape_czyx, grid.spacing_zyx_um,
            grid.crop_bounds_y0_y1_x0_x1,
            *((owner.session_id, owner.input_revision, owner.geometry_revision, channel, measurement)
              for ((owner, channel, _), measurement) in zip((nuclear, cytoplasmic), result.measurement_revisions, strict=True)),
            result.settings.match_min, result.settings.second_max, result.settings.minimum_total_overlap_fraction,
        )

    def checkpoint_filters(self, result):
        if result is None or result is not self._result:
            return None
        query = self.criteria
        return dict(identity=self._result_identity(result), classes=tuple(sorted(query.classes)),
                    reason=query.reason, review=query.review, multiple=query.multiple)

    def restore_checkpoint_filters(self, result, saved):
        if result is None or not isinstance(saved, dict) or saved.get("identity") != self._result_identity(result):
            return
        classes, reason, review = (saved.get(key) for key in ("classes", "reason", "review"))
        if not isinstance(classes, tuple) or any(not isinstance(name, str) or name not in COLORS for name in classes):
            return
        with QSignalBlocker(self):
            self._result = result
            self._set_result(result)
            self.apply_filters(classes, reason=reason if reason in NO_MATCH_REASONS else None,
                               review=review if review in (*STATES, "Requires Review") else None,
                               multiple=saved.get("multiple") is True)
        self.invalidate()

    def _set_result(self, result):
        for widget in self.criteria_enabled:
            widget.setEnabled(result is not None)
        for name, control in self.classes.items():
            count = f"{result.class_counts[name]:,}" if result is not None else "—"
            control.setText(f"{name}  ·  {count}")
        with QSignalBlocker(self.reason):
            self.reason.clear()
            self.reason.addItem("Any reason", None)
            if result is not None:
                for reason, count in result.no_match_reason_counts.items():
                    self.reason.addItem(f"{REASON_LABELS.get(reason, reason)} ({count:,})", reason)

    def populations(self, index, review):
        result = index.result if index is not None else None
        if result is not self._result:
            with QSignalBlocker(self):
                self._result = result
                self._set_result(result)
                self.apply_filters()
            self.invalidate()
        if index is None:
            return None
        query = self.criteria
        if self._cache is None or query != self._cache[0]:
            self._cache = query, display_population(index, review, query)
        return self._cache[1]

    def invalidate(self):
        self._cache = None

    def effects(self, population, isolated, *, scope=None):
        if isolated is not None:
            return isolated, 0., None
        if population is None:
            return {}, 0., None
        masks = {}
        if self.constrained or scope is not None:
            masks["nuclear"] = population.nuclei
        if scope is not None and scope.cytoplasmic is not None:
            masks["cytoplasmic"] = scope.cytoplasmic
        elif self.cytoplasmic.currentData():
            masks["cytoplasmic"] = population.cytoplasmic
        background_alpha = self.dim.value() / 100 if self.mode.currentData() == "dim" else 0.
        return masks, background_alpha, population.accepted if "cytoplasmic" in masks else None

    def summarize(self, index, population, focus, isolated, selected, opacity, visible):
        if population is None:
            self.summary.setText("Display populations are available after a current matching run.")
            return
        total, count = len(index.nuclei), len(population.nuclei)
        fraction = f" · {count / total:.1%}" if total else ""
        message = f"{count:,} / {total:,} nuclei matching display filters{fraction}"
        if self.constrained or self.cytoplasmic.currentData():
            message += " · filters active"
        if isolated is not None:
            message += " · isolation active"
        elif "nuclear" in selected and opacity and visible:
            message += f" · {total - count:,} dimmed at {self.dim.value()}%"
        if focus:
            role, label = focus
            message += f"\nSelected {role} ID {label}"
            ids = selected.get(role)
            if ids is not None and label not in ids:
                message += " · dimmed context" if opacity else " · hidden by display"
        if total and not count:
            message += "\nNo nuclei match the active filters."
        self.summary.setText(message)

    def restore_options(self, mode="hide", percent=DEFAULT_DIM, related=False):
        with QSignalBlocker(self):
            self.mode.setCurrentIndex(max(0, self.mode.findData(mode)))
            self.dim.setValue(percent)
            self.cytoplasmic.setCurrentIndex(int(related))
            self._mode_changed()
        self.changed.emit()
