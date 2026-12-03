"""Inspect sparse overlaps from one nucleus to multiple cytoplasmic objects."""
from collections import defaultdict
from dataclasses import dataclass
from weakref import ref

from qtpy.QtCore import QModelIndex, QItemSelectionModel, QSignalBlocker, Qt, Signal
from qtpy.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QLabel,
                            QVBoxLayout, QWidget)

from .association_review import STATES
from .matching_explorer import ResultSelection, inspection_table
from .visual_components import action, navigation_row


@dataclass(frozen=True)
class MergeSelection(ResultSelection):
    nucleus: int
    ids: tuple[int, ...]

    def is_current(self, pair):
        if not super().is_current(pair):
            return False
        stats = self.source().statistics
        return (len(self.ids) >= 2 and len(set(self.ids)) == len(self.ids) and
                all(stats.intersections.get((self.nucleus, cyto), 0) > 0 for cyto in self.ids))

    def summary(self, review):
        result = self.source()
        stats = result.statistics
        count = sum(stats.intersections[self.nucleus, cyto] for cyto in self.ids)
        volume = sum(stats.cytoplasmic_voxels[cyto] for cyto in self.ids) * stats.voxel_volume_um3
        others = {n for n, c in stats.intersections if c in self.ids}
        sessions = review.key(None)[:2]
        for (nuclear_session, cyto_session, nucleus), record in review.records.items():
            if ((nuclear_session, cyto_session) == sessions and record["cytoplasmic_id"] in self.ids
                    and review.status(result, nucleus) == "Matched"):
                others.add(nucleus)
        others.discard(self.nucleus)
        total = stats.nuclear_voxels[self.nucleus]
        message = f"Combined volume {volume:.6g} µm³ · nuclear overlap {count}/{total} voxels ({count/total:.2%})."
        if others:
            message += "\nOther retained nuclei linked to or overlapping these objects: " + ", ".join(map(str, sorted(others)))
        return message


class CandidateExplorer(QWidget):
    changed = Signal()
    focus_requested = Signal()
    navigated = Signal()

    def __init__(self):
        super().__init__()
        self.result = self.nucleus = None
        self.awaiting_choice = False
        self.by_nucleus = {}
        self.focus_role = "nuclear"
        form = QVBoxLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.minimum_fraction = 0.0
        self.dashboard_population = None
        self.exact_population = False
        self.context_label = None
        self.accepted = QComboBox()
        self.accepted.setAccessibleName("Accepted cytoplasmic association")
        self.accepted.addItems(["Any accepted count", "Zero accepted", "One accepted"])
        self.review_filter = QComboBox()
        self.review_filter.setAccessibleName("Manual review status")
        self.review_filter.addItems(["All review states", *STATES, "Requires Review"])
        form.addWidget(QLabel("Accepted Association Count"))
        form.addWidget(self.accepted)
        form.addWidget(QLabel("Manual Review Status"))
        form.addWidget(self.review_filter)
        self.classes = QComboBox()
        self.classes.setAccessibleName("Automatic classification")
        self.classes.addItems(["All classes", "MATCH", "AMBIGUOUS", "NO_MATCH"])
        form.addWidget(QLabel("Automatic Classification"))
        form.addWidget(self.classes)
        self.multiple = QCheckBox("Multiple Candidates Only")
        self.multiple.setChecked(True)
        form.addWidget(self.multiple)
        self.position = QLabel()
        self.position.setWordWrap(True)
        form.addWidget(self.position)
        self.objects = inspection_table(form, "Retained nuclei",
                ("Nucleus ID", "Automatic class", "Candidate count", "Candidate IDs",
                 "Manual review", "Accepted associations"))
        self.objects.setSortingEnabled(True)
        self.objects.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.object_nav = self._navigation(form, self.objects, "nucleus")
        instruction = QLabel("Select candidate rows for merge review")
        instruction.setWordWrap(True)
        form.addWidget(instruction)
        self.candidates = inspection_table(form, "Cytoplasmic candidates",
                ("Cyto ID", "Intersection (voxels)", "Fraction of nucleus", "Cyto volume (µm³)",
                 "Other auto-linked nuclei", "Intersection (µm³)", "Automatically accepted"))
        self.candidates.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.candidates.setSortingEnabled(True)
        self.candidates.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.candidates.model().sorting_rows.connect(self._save_candidate_selection)
        self.candidates.model().sorted_rows.connect(self._restore_candidates)
        self.candidate_nav = self._navigation(form, self.candidates, "candidate")
        self.focus = action("Focus Selected Object", "focus", "inspection")
        self.focus.setToolTip("Center the viewer on the selected mask.")
        self.focus.clicked.connect(lambda: self.focus_requested.emit())
        self.follow = QCheckBox("Follow selected object")
        self.follow.setChecked(True)
        self.isolate = QCheckBox("Isolate this selection")
        self.isolate.setToolTip("Show only this nucleus and its selected or overlapping candidates.")
        self.restore = action("Restore Display", "restore", "inspection")
        self.restore.setToolTip("Leave isolation and show the full display population.")
        self.restore.setEnabled(False)
        self.restore.clicked.connect(lambda: self.isolate.setChecked(False))
        self.isolate.toggled.connect(self.restore.setEnabled)
        self.summary = QLabel("Run automatic matching to inspect candidate masks.")
        self.summary.setWordWrap(True)
        self.review = action("Guided Merge…", "link", "analysis")
        for widget in (self.follow, self.focus, self.isolate, self.restore, self.summary, self.review):
            form.addWidget(widget)
        self.review.setEnabled(False)
        self.accepted.currentIndexChanged.connect(self._filter)
        self.review_filter.currentIndexChanged.connect(self._filter)
        self.multiple.toggled.connect(self._filter)
        self.classes.currentIndexChanged.connect(self._filter)
        self.objects.model().sorted_rows.connect(self._restore_nucleus)
        self.objects.selectionModel().currentRowChanged.connect(self._navigate_object)
        self.objects.clicked.connect(self._navigate_object)
        self.candidates.selectionModel().currentRowChanged.connect(self._candidate_changed)
        self.candidates.clicked.connect(self._candidate_changed)
        self.candidates.selectionModel().selectionChanged.connect(self._selection_changed)
        self.isolate.toggled.connect(lambda: self.changed.emit())
        self._update_navigation()

    @staticmethod
    def _navigation(form, view, noun):
        buttons = navigation_row(form, noun)
        for button, delta in zip(buttons, (-1, 1), strict=True):
            button.clicked.connect(lambda _, d=delta: view.selectRow(view.currentIndex().row() + d))
        return view, buttons

    def focus_population(self, labels, *, exact=False):
        if labels != self.dashboard_population or exact != self.exact_population:
            self.dashboard_population = labels
            self.exact_population = exact
            self.context_label = None
            self._filter()

    def focus_context(self, label):
        context = label if label not in self.dashboard_population else None
        if context != self.context_label:
            self.context_label = context
            self._filter()

    def _update_navigation(self):
        row, total = self.objects.currentIndex().row(), self.objects.model().rowCount()
        if self.nucleus is not None and self.nucleus == self.context_label:
            self.position.setText(f"ID {self.nucleus} · Outside the selected population")
        else:
            self.position.setText(f"{row + 1} of {total:,} displayed nuclei · ID {self.nucleus}" if self.nucleus is not None
                                  else f"{total:,} nuclei match the inspection filters")
        for table, (previous, following) in (self.object_nav, self.candidate_nav):
            pos = table.currentIndex().row()
            previous.setEnabled(pos > 0)
            following.setEnabled(pos + 1 < table.model().rowCount())
        self.focus.setEnabled(self.nucleus is not None)
        self.isolate.setEnabled(self.nucleus is not None)

    def set_result(self, result, review):
        if result is self.result:
            return
        self.awaiting_choice = False
        self.dashboard_population = None
        self.exact_population = False
        self.context_label = None
        self.result, self.decisions = result, review
        self.by_nucleus = defaultdict(dict)
        self.linked = defaultdict(list)
        self.nucleus = None
        if result:
            for row in result.nuclei:
                if row.accepted_cytoplasmic_id is not None:
                    self.linked[row.accepted_cytoplasmic_id].append(row.nuclear_id)
            for (nucleus, cyto), count in result.statistics.intersections.items():
                self.by_nucleus[nucleus][cyto] = count
        self._filter()

    def _filter(self):
        rows = []
        for r in self.result.nuclei if self.result else ():
            ids = self.by_nucleus[r.nuclear_id]
            if self.exact_population:
                if r.nuclear_id in self.dashboard_population or r.nuclear_id == self.context_label:
                    status = self.decisions.status(self.result, r.nuclear_id)
                    rows.append((r.nuclear_id, r.auto_class, len(ids), tuple(sorted(ids)), status,
                                 int(r.accepted_cytoplasmic_id is not None)))
                continue
            count = self.accepted.currentIndex()
            if count and count - 1 != int(r.accepted_cytoplasmic_id is not None):
                continue
            if self.dashboard_population is not None and r.nuclear_id not in self.dashboard_population:
                continue
            status = self.decisions.status(self.result, r.nuclear_id) if self.decisions else None
            if self.review_filter.currentIndex() and status != self.review_filter.currentText():
                continue
            if (not self.multiple.isChecked() or len(ids) >= 2) and self.classes.currentText() in ("All classes", r.auto_class):
                rows.append((r.nuclear_id, r.auto_class, len(ids), tuple(sorted(ids)),
                             status, int(r.accepted_cytoplasmic_id is not None)))
        self.objects.model().replace(rows)
        self._restore_nucleus()

    def clear_inspection(self, unavailable):
        self.awaiting_choice = unavailable
        self.objects.selectionModel().clear()
        self._object_changed(QModelIndex())
        if unavailable:
            self.summary.setText("Previous selection unavailable. Select a nucleus.")

    def _restore_nucleus(self):
        if self.awaiting_choice:
            self.clear_inspection(True)
            return
        rows = self.objects.model().rows
        pos = next((i for i, r in enumerate(rows) if r[0] == self.nucleus), None)
        if not rows:
            self.clear_inspection(False)
            return
        with QSignalBlocker(self.objects.selectionModel()):
            self.objects.selectRow(0 if pos is None else pos)
        self._object_changed(self.objects.currentIndex(), keep_candidate=pos is not None)
        self._update_navigation()

    def _navigate_object(self, index):
        if index.isValid():
            self._object_changed(index)
            self.navigated.emit()

    def _object_changed(self, index, *, keep_candidate=False):
        if index.isValid():
            self.awaiting_choice = False
        nucleus = self.objects.model().rows[index.row()][0] if index.isValid() else None
        if nucleus is not None and self.nucleus == nucleus:
            if not keep_candidate:
                self.focus_role = "nuclear"
            self.changed.emit()
            return
        self.focus_role = "nuclear"
        self.nucleus = nucleus
        self._replace_candidates()
        self._selection_changed()

    def set_display_fraction(self, fraction):
        self.minimum_fraction = fraction
        if self.nucleus is not None:
            selected = self.selection()
            focus = self.focus_id if self.focus_role == "cytoplasmic" else None
            self._replace_candidates()
            visible = {row[0] for row in self.candidates.model().rows}
            self.restore_candidates(selected.ids, focus if focus in visible else None)

    def _replace_candidates(self):
        rows = []
        if self.nucleus is not None:
            stats = self.result.statistics
            for cyto, count in self.by_nucleus[self.nucleus].items():
                if count / stats.nuclear_voxels[self.nucleus] < self.minimum_fraction:
                    continue
                linked = self.linked[cyto]
                rows.append((cyto, count, count / stats.nuclear_voxels[self.nucleus],
                             stats.cytoplasmic_voxels[cyto] * stats.voxel_volume_um3,
                             tuple(n for n in linked if n != self.nucleus),
                             count * stats.voxel_volume_um3, self.nucleus in linked))
        self.candidates.model().replace(rows)

    def _save_candidate_selection(self):
        selection = self.selection()
        self._sorted_ids = selection.ids if selection else ()
        self._sorted_focus = self.focus_role, self.focus_id

    def _restore_candidates(self):
        role, label = self._sorted_focus
        self.restore_candidates(self._sorted_ids, label if role == "cytoplasmic" else None)

    def restore_candidates(self, ids, focus):
        model = self.candidates.model()
        selection = self.candidates.selectionModel()
        select = QItemSelectionModel.SelectionFlag
        self.focus_role = "nuclear" if focus is None else "cytoplasmic"
        with QSignalBlocker(selection):
            selection.clear()
            for i, row in enumerate(model.rows):
                if row[0] in ids:
                    selection.select(model.index(i, 0), select.Select | select.Rows)
                if self.focus_role == "cytoplasmic" and row[0] == focus:
                    selection.setCurrentIndex(model.index(i, 0), select.NoUpdate)
        self._selection_changed()

    def _candidate_changed(self):
        self.focus_role = "cytoplasmic" if self.candidates.currentIndex().isValid() else "nuclear"
        self._update_navigation()
        self.changed.emit()
        if self.candidates.currentIndex().isValid():
            self.navigated.emit()

    @property
    def focus_id(self):
        index = self.candidates.currentIndex()
        if self.focus_role == "cytoplasmic" and index.isValid():
            return self.candidates.model().rows[index.row()][0]
        return self.nucleus

    def selection(self):
        if self.nucleus is None:
            return None
        ids = tuple(sorted(self.candidates.model().rows[i.row()][0]
                           for i in self.candidates.selectionModel().selectedRows()))
        return MergeSelection(ref(self.result), self.result.statistics.population_identity, self.nucleus, ids)

    def _selection_changed(self):
        selection = self.selection()
        self.review.setEnabled(bool(selection and len(selection.ids) >= 2))
        if selection and selection.ids:
            message = selection.summary(self.decisions)
        elif selection:
            count = len(self.by_nucleus[self.nucleus])
            message = (f"Nucleus {self.nucleus} · {count} overlapping cytoplasmic "
                       + ("candidate" if count == 1 else "candidates"))
            if count >= 2:
                message += ". Select two or more to review a possible merge."
        else:
            message = "No nuclei in this view."
        self.summary.setText(message)
        self._update_navigation()
        self.changed.emit()
