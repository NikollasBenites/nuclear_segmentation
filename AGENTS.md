# Repository Guidelines

## Project structure

NuCytoSeg is a Python desktop application for calibrated 3D microscopy. The package lives in `src/nuclear_segmentation/`. Start in `desktop.py` for the Qt6 entry point, `desktop_window.py` for workflow navigation, and `project_state.py` for session ownership and result validity. The `stages/` directory contains pipeline steps such as segmentation, measurement, and export. Packaged assets include `icons/*.svg` and `defaults.json`.

Tests live in `tests/`. Use `docs/` for workflow-specific validation notes and screenshots, including the native replay steps in `docs/audit-followup.md`.

## Build, test, and run

From the repository root, activate a Python 3.12 or newer environment. Run the commands below as needed.

| Command | Purpose |
| --- | --- |
| `python -m pip install -e '.[gui,segmentation,test]'` | Install the editable app, PyQt6, Cellpose, and pytest. |
| `nucytoseg --demo` | Open the Qt6 workspace with synthetic image layers. Use `nucytoseg` for the Welcome screen. |
| `python -m pytest -q` | Run the full test suite. |
| `python -m pytest -q tests/test_sampling_geometry.py` | Run focused checks for calibrated sampling geometry. |
| `python -m pip wheel --no-deps . -w dist` | Build the application wheel. |

Add the `lif` or `zarr` extra when working on Leica imports or Zarr exports.

## Coding style

Use four-space indentation, `snake_case` for modules and functions, and `PascalCase` for classes. Follow the surrounding Python formatting and check whitespace with `git diff --check`. Keep scientific calculations independent of Qt widgets. For mask inspection, identify an object by its source session and label ID because different sessions can reuse the same integer.

## Testing guidelines

Name pytest modules `test_<feature>.py` and tests `test_<behavior>`. Use small synthetic arrays with known spacing and label IDs to check numerical results. For checkpoint changes, save and reopen a project. Run rendered viewer tests on an OpenGL-capable display. Offscreen Qt skips some canvas checks.

## Commits and pull requests

Use a short imperative commit subject, such as `Fix multi-marker recovery for archived matching thresholds`. In a pull request, describe the affected workflow and how you verified it. Link a related issue when available. For visible UI changes, include a screenshot and identify the platform used.
