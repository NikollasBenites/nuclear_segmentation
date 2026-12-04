"""Inspectable populations from the integrated result's authoritative summary."""
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from .visual_components import note


class PopulationRow(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        role = Qt.ItemDataRole.UserRole + 1
        left, right = self.data(column, role), other.data(column, role)
        if left is not None and right is not None:
            return left < right
        return super().__lt__(other)


class SummaryTables(QWidget):
    def __init__(self, inspect):
        super().__init__()
        self.inspect = inspect
        layout = QVBoxLayout(self)
        self.markers = QTreeWidget()
        self.patterns = QTreeWidget()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter observed combinations")
        for title, table in (("Per-marker associations", self.markers), ("Observed combinations", self.patterns)):
            layout.addWidget(note(title))
            if table is self.patterns:
                layout.addWidget(self.search)
            table.setRootIsDecorated(False)
            table.setMinimumHeight(145)
            table.setSortingEnabled(True)
            table.itemClicked.connect(self.inspect_row)
            table.itemActivated.connect(self.inspect_row)
            layout.addWidget(table)
        self.search.textChanged.connect(self.filter)

    def inspect_row(self, item, *_):
        ids, title = item.data(0, Qt.ItemDataRole.UserRole)
        self.inspect(ids, title)

    def filter(self, text):
        for index in range(self.patterns.topLevelItemCount()):
            row = self.patterns.topLevelItem(index)
            row.setHidden(text.casefold() not in " ".join(row.text(c) for c in range(self.patterns.columnCount())).casefold())

    def bind(self, result, summary, label):
        for table in (self.markers, self.patterns):
            table.clear()
        if not result:
            return
        view = summary["view"]
        self.markers.setHeaderLabels(["Target", "Modality", "Validity", "Outcome", "Nuclei", "% retained", "Nuclei/mm³"])
        self.patterns.setColumnCount(len(result.targets) + 3)
        self.patterns.setHeaderLabels([*(label(t) for t in result.targets), "Nuclei", "% retained", "Nuclei/mm³"])

        def add(table, fields, entry, ids):
            row = PopulationRow(table, fields)
            for offset, key in enumerate(("count", "fraction", "eligible_density_per_mm3")):
                value = entry.get(key)
                if value is None:
                    text = "—"
                elif key == "count":
                    text = f"{value:,}"
                elif key == "fraction":
                    text = f"{value:.1%}"
                else:
                    text = f"{value:,.2f}"
                col = len(fields) + offset
                row.setText(col, text)
                row.setData(col, Qt.ItemDataRole.UserRole + 1, value if value is not None else -1)
            row.setData(0, Qt.ItemDataRole.UserRole, (tuple(ids), " · ".join(fields)))
        for target, outcomes in summary["per_target"].items():
            info = result.provenance["targets"][target]
            groups = {}
            for i, row in result.master.items():
                groups.setdefault(row[target][view], []).append(i)
            for outcome, stats in outcomes.items():
                add(self.markers, [label(target), "Nuclear–" + info["role"].title(), info["validity"], outcome],
                    stats, groups.get(outcome, ()))
        patterns = result.patterns(view)
        for stats in summary["patterns"]:
            states = stats["states"]
            add(self.patterns, list(states), stats, patterns[states])
        for table in (self.markers, self.patterns):
            for col in range(table.columnCount()):
                table.resizeColumnToContents(col)
        self.filter(self.search.text())
