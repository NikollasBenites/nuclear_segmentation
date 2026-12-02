"""Versioned QSettings persistence isolated from scientific configuration."""
from __future__ import annotations

from dataclasses import dataclass
import json

from qtpy.QtCore import QByteArray, QSettings
from qtpy.QtGui import QGuiApplication

from .design_system import BASE_POINTS, DEFAULT_POINTS


DEFAULT_RESULTS_HEIGHT = 0  # Choose a content-aware height until the user sizes the panel.
SETTINGS_VERSION = 1
SETTINGS_GROUP = f"workspace/v{SETTINGS_VERSION}"
DETACHABLE_PANELS = ("dashboard", "orthogonal", "graphs")


@dataclass(frozen=True)
class WorkspaceSnapshot:
    geometry: QByteArray
    window_state: QByteArray
    splitter_sizes: tuple[int, ...]
    navigation_collapsed: bool
    navigation_visible: bool
    context_visible: bool
    workflow: str
    expanded_left: int = 235
    expanded_right: int = 350
    manual_review: bool = False
    results_visible: bool = False
    results_height: int = DEFAULT_RESULTS_HEIGHT
    results_tab: str = ""
    project_sections: tuple[tuple[str, bool], ...] = ()
    workflow_subpages: tuple[tuple[str, str], ...] = ()
    proofreading_sections: tuple[tuple[str, bool], ...] = ()
    layers_split: bytes = b""
    shell_sections: tuple[tuple[str, bool], ...] = ()
    detached_geometry: tuple[tuple[str, QByteArray], ...] = ()
    layers_height: int = 0


class WorkspaceSettings:
    """Read and write desktop layout only; never analysis configuration."""

    def __init__(self, settings: QSettings | None = None):
        self.settings = settings or QSettings("NuCytoSeg", "NuCytoSeg")

    def font_points(self):
        try:
            points = int(self.settings.value("appearance/points", DEFAULT_POINTS))
        except (TypeError, ValueError):
            return DEFAULT_POINTS
        return points if points in BASE_POINTS else DEFAULT_POINTS

    def association_appearance(self):
        try:
            value = json.loads(str(self.settings.value("appearance/association", "{}")))
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def save_association_appearance(self, value):
        self.settings.setValue("appearance/association", json.dumps(value))

    def _key(self, slot: str, name: str) -> str:
        return f"{SETTINGS_GROUP}/{slot}/{name}"

    def _sections(self, slot, name):
        try:
            values = json.loads(str(self.settings.value(self._key(slot, name), "{}")))
        except (TypeError, ValueError):
            return ()
        if not isinstance(values, dict):
            return ()
        return tuple((str(key), value) for key, value in values.items() if isinstance(value, bool))

    def read(self, slot: str = "current") -> WorkspaceSnapshot | None:
        geometry = self.settings.value(self._key(slot, "geometry"), QByteArray())
        if not isinstance(geometry, QByteArray) or geometry.isEmpty():
            return None
        state = self.settings.value(self._key(slot, "window_state"), QByteArray())
        raw_sizes = self.settings.value(self._key(slot, "splitter_sizes"), [])
        try:
            sizes = tuple(max(0, int(value)) for value in raw_sizes)
        except (TypeError, ValueError):
            sizes = ()
        raw_subpages = self.settings.value(self._key(slot, "workflow_subpages"), "{}")
        try:
            subpages = json.loads(str(raw_subpages))
        except (TypeError, ValueError):
            subpages = {}
        workflow = str(self.settings.value(self._key(slot, "workflow"), "project"))
        if isinstance(subpages, dict) and subpages.get("mask_review") == "mask_editing":
            subpages["mask_review"] = "filtering"
            if workflow == "mask_review":
                workflow = "proofreading"
        return WorkspaceSnapshot(
            geometry=geometry,
            window_state=state if isinstance(state, QByteArray) else QByteArray(),
            splitter_sizes=sizes,
            shell_sections=self._sections(slot, "shell_sections"),
            detached_geometry=tuple(
                (key, geometry) for key in DETACHABLE_PANELS
                if isinstance(geometry := self.settings.value(self._key(slot, f"detached/{key}")), QByteArray)
                   and not geometry.isEmpty()
            ),
            layers_split=bytes(self.settings.value(self._key(slot, "layers_split"), QByteArray(), type=QByteArray)),
            layers_height=self.settings.value(self._key(slot, "layers_height"), 0, type=int),
            expanded_left=self.settings.value(self._key(slot, "expanded_left"), 235, type=int),
            expanded_right=self.settings.value(self._key(slot, "expanded_right"), 350, type=int),
            navigation_collapsed=self.settings.value(
                self._key(slot, "navigation_collapsed"), False, type=bool
            ),
            navigation_visible=self.settings.value(
                self._key(slot, "navigation_visible"), True, type=bool
            ),
            context_visible=self.settings.value(
                self._key(slot, "context_visible"), True, type=bool
            ),
            workflow=workflow,
            manual_review=self.settings.value(self._key(slot, "manual_review"), False, type=bool),
            results_visible=self.settings.value(self._key(slot, "results_visible"), False, type=bool),
            results_height=self.settings.value(self._key(slot, "results_height"), DEFAULT_RESULTS_HEIGHT, type=int),
            results_tab=str(self.settings.value(self._key(slot, "results_tab"), "")),
            project_sections=self._sections(slot, "project_sections"),
            proofreading_sections=self._sections(slot, "proofreading_sections"),
            workflow_subpages=tuple(
                (key, value) for key, value in subpages.items() if isinstance(value, str)
            ) if isinstance(subpages, dict) else (),
        )

    def write(self, snapshot: WorkspaceSnapshot, slot: str = "current") -> None:
        values = {
            "geometry": snapshot.geometry,
            "expanded_left": snapshot.expanded_left,
            "expanded_right": snapshot.expanded_right,
            "window_state": snapshot.window_state,
            "splitter_sizes": list(snapshot.splitter_sizes),
            "layers_split": QByteArray(snapshot.layers_split),
            "layers_height": snapshot.layers_height,
            "navigation_collapsed": snapshot.navigation_collapsed,
            "navigation_visible": snapshot.navigation_visible,
            "context_visible": snapshot.context_visible,
            "workflow": snapshot.workflow,
            "manual_review": snapshot.manual_review,
            "results_visible": snapshot.results_visible,
            "results_height": snapshot.results_height,
            "results_tab": snapshot.results_tab,
            "project_sections": json.dumps(dict(snapshot.project_sections)),
            "shell_sections": json.dumps(dict(snapshot.shell_sections)),
            **{f"detached/{key}": dict(snapshot.detached_geometry).get(key, QByteArray()) for key in DETACHABLE_PANELS},
            "proofreading_sections": json.dumps(dict(snapshot.proofreading_sections)),
            "workflow_subpages": json.dumps(dict(snapshot.workflow_subpages)),
        }
        for name, value in values.items():
            self.settings.setValue(self._key(slot, name), value)
        self.settings.sync()

    def save_with_history(self, snapshot: WorkspaceSnapshot) -> None:
        current = self.read("current")
        if current is not None:
            self.write(current, "previous")
        self.write(snapshot, "current")

    def clear(self) -> None:
        self.settings.remove(SETTINGS_GROUP)
        self.settings.sync()


def geometry_intersects_screen(window) -> bool:
    """Return whether the restored frame reaches any currently available screen."""
    frame = window.frameGeometry()
    screens = QGuiApplication.screens()
    return not screens or any(frame.intersects(screen.availableGeometry()) for screen in screens)


def move_to_available_screen(window) -> None:
    """Move a recovered window onto the primary screen after monitor changes."""
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        width = min(window.width(), available.width())
        height = min(window.height(), available.height())
        window.resize(max(window.minimumWidth(), width), max(window.minimumHeight(), height))
        window.move(available.left() + 24, available.top() + 24)
