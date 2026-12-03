"""Qt table projections backed directly by sparse integrated records."""

from qtpy.QtCore import QAbstractTableModel, QModelIndex, Qt


class IntegratedTableModel(QAbstractTableModel):
    def __init__(self, edges, parent=None):
        super().__init__(parent)
        self.edges = edges
        self.result = None
        self.labels = ()
        self.columns = []
        self.keys = []

    def bind(self, result):
        if self.result is result:
            return
        self.beginResetModel()
        self.result = result
        self.labels = tuple(result.master) if result and not self.edges else ()
        self.keys = []
        if self.edges:
            self.columns = [
                "reference_id",
                "target_session_id",
                "target_id",
                "role",
                "automatic_accepted",
                "reviewed_accepted",
                "intersection_um3",
                "reference_fraction",
                "target_fraction",
                "iou",
                "dice",
                "distance_um",
                "candidate_status",
            ]
        else:
            self.columns = ["Reference ID", "Volume (µm³)"]
            if result:
                for target in result.targets:
                    for key in ("automatic", "automatic_target", "reviewed", "reviewed_target"):
                        name = result.provenance["targets"][target]["name"]
                        self.columns.append(f"{name} [{target}] · {key.replace('_', ' ')}")
                        self.keys.append((target, key))
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid() or self.result is None:
            return 0
        return len(self.result.relationships) if self.edges else len(self.labels)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section]
        return super().headerData(section, orientation, role)

    def data(self, index, role):
        if not index.isValid() or self.result is None or role != Qt.ItemDataRole.DisplayRole:
            return
        i, j = index.row(), index.column()
        if self.edges:
            value = self.result.relationships[i].get(self.columns[j])
        else:
            label = self.labels[i]
            row = self.result.master[label]
            if j < 2:
                value = label if j == 0 else row["volume_um3"]
            else:
                target, key = self.keys[j - 2]
                value = row[target][key]
        return str(value) if value is not None else "—"
