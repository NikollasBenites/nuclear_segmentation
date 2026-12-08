# Phase 3 native validation

Use the final feature-branch revision for one session on each platform. In the tables, mark each row **Pass**, **Fail** (with issue and reproduction), or **Unavailable** (with reason). Both native sessions are pending. Keep the original acquisitions, checkpoints and reference exports available read-only. Record the tested Git SHA, OS, hardware, Python, Qt/PyQt6, napari, renderer/driver, Cellpose version/device, monitor scales, dataset ID and evidence directory.

## Shared specimen and expected results

Use a calibrated multichannel TIFF and, where available, a Leica LIF with a chosen series/timepoint. Include an irregular ROI, anisotropic Z spacing, an offset crop, a boundary-touching nucleus, a nuclear/cytoplasmic measured pair and an unrelated session. Include a below-minimum association candidate, a shared target, an excluded neighbor, a saved geometry edit and a reviewed decision. Compare the approved macOS baseline export and checkpoint with copies reopened at the handoff revision. Keep a uint32 label above 65535 for the exact-ID export test and a separate uint16-compatible pair for the external proofreading application exchange.

Use these specific observations when recording each platform's results.

| Check | Action and expected evidence |
| --- | --- |
| A. Start and navigation | Launch the installed `nucytoseg`. Create, cancel import, open an older project and reopen a recent one. Switch Basic/Advanced, Session/Association Analysis and the active session. Walk the horizontal stages by keyboard in either profile. Check current role, prerequisites, recovery messages, visible focus and retained pending settings. |
| B. Three local controls | At 1024 × 680 and a larger size, resize each panel. Click its local arrow to hide it, click the same visible arrow to reopen it, then repeat with Space. Test left/right/bottom separately and all collapsed. Check tooltips, accessible names, arrow directions and exact expanded dimensions. Sort a table, select a high ID, scroll and change results tab first. Check each survives. Drag the divider beneath Layers, scroll to the last layer, and verify the chosen height after collapsing, reopening and restarting. |
| C. Presentation state | In Light and Dark, try every layout preset, save/restore a custom layout and enter/leave Focus Mode from it. Compare actual splitter sizes, visible panels, selection, session, slice, zoom, limits, colormap, scale bar, ROI and executed parameters. Restart, restore and reset workspace settings. |
| D. Scientific execution | Import TIFF and LIF where available. Verify series, timepoint, channel names/order, calibration and crop offset. Run nuclear and cytoplasmic processing on the recorded device. Exercise preparation, per-channel Z correction, normalization, filters and a failed/obsolete job. Compare measurement tables, QC histograms/ECDFs, detached graphs and logs. Choose a different QC graph in each column. Detach and redock the pair, then verify both selections, axes and plot controls at each display scale. |
| E. Counting and metrics | Accept the irregular ROI. Compare nuclear and both matched nuclear densities, eligible IDs and denominator against the reference. In Quantification click each section and navigate by keyboard. Check crosshairs and tissue/guard planes after changing side/depth. Check calibrated 3D, physical extent, eligible/excluded ID and effective ROI volume. Independently count retained cytoplasmic voxels inside the effective ROI and divide by all effective ROI voxels. Independently average a marker channel over a complete retained nucleus and verify any executed background subtraction. Inspect empty, stale and unpaired cases. |
| F. Association review | Pick from either population in 2D and rotated 3D. Check candidates, classes, threshold display, Previous/Next, Follow Selection, isolate, focus, stable IDs and unrelated-session isolation. Confirm, override and undo a manual decision with comments. Change thresholds, membership and geometry. Check stale outcomes withdraw and current results can be recalculated. |
| G. Protected geometry | With an excluded neighbor, preview protected paint and erase, split, guided watershed, both merge routes and removal. Cancel, apply, undo, redo, save, reopen and use saved Undo. Compare exact level-zero IDs, transaction owner, before/after geometry and history. View an exported multiscale reference during editing and verify only the full-resolution owned preview accepts strokes. |
| H. Presets and export | Save processing and export JSONs. Preview differences, cancel, apply and reopen. Check pending controls, previous executed provenance and independent scientific export selections. Export original/prepared images, two retained masks, per-object/evidence tables, manual decisions, density, QC and compartment metrics. Compare dtype, ordering, scale, crop offset, high IDs and denominators. Withdraw a prerequisite and check stale components are blocked. |
| I. Native projects | Save and Save As, duplicate as a portable copy, move the whole folder and reopen with the original acquisition unavailable. Test relative path lookup, missing-source relink, same-name wrong bytes, Unicode paths, a v1 Save As and recovery from an invalid checkpoint on a disposable copy. Compare geometry, history, ROI, pending/executed settings and decisions. Check locking in a second process and keep the last complete checkpoint after a failed save. |
| J. Exchange and NGFF | Open working and prepared NGFF 0.4 stores in an independent reader. Compare CZYX/ZYX axes, channel order, crop translation, scaling, odd-sized levels and exact level-zero high IDs. For external proofreading application, use a supported installed release, load the paired fluorescence and mask, confirm orientation/landmarks, save an unchanged TIFF and then one known one-voxel edit. Compare both with the manifest. Try a high-ID TIFF exchange and check its range diagnostic. Record external software/version and any unavailable steps. |
| K. Responsiveness and closing | Record elapsed time, peak RSS and peak disk use for a representative large stack during open, inspection, export and packaging. Check repaint, keyboard access, unsaved prompts, stale jobs and clean shutdown. Reopen the last complete project and compare its scientific records. |

### L. Interactive sampling and typography

1. Open a calibrated anisotropic stack before segmentation. In Preprocessing open Orthogonal Views. Pick XZ and YZ, show XY, and type acquisition coordinates after an offset crop. Check the physical position and mouse/keyboard navigation in the embedded viewer. Change fluorescence source and compare the selected analysis and measurement channels.
2. Open Mask Review → ROI & Counting at 1024 × 680 and at the usual working size. Move each slider, use arrow keys, type an exact plane, set each boundary from the viewer and try crossing the other boundary. Toggle Follow boundary position. Verify Z, zoom, XY and orientation in 2D and rotated 3D. Compare body text, headings, tick labels and legends in Light and Dark, Basic and Advanced.
3. Drag the guard-depth slider and enter an exact fractional µm value. Exercise none, first, last and both, including zero depth and a depth just below and at one plane spacing. Compare the orange/violet centres, amber excluded voxels and teal edges with the reference effective-plane vector. With an empty effective volume verify the density status.
4. Set pending boundaries, save, quit, reopen and switch between two sessions. Run segmentation and measurements, accept an irregular ROI, then compare the density, guard exclusion and retained IDs with the reference. During a drag verify previous density and eligibility are withdrawn. After release verify the calculated result. Check included and excluded objects, their IDs, striped fills and independent visibility controls.
5. Toggle main-viewer sampling in 2D and 3D. Rotate, pick masks and exercise protected brush editing with the overlay visible. Check the three-section view, sampled ROI overview, channels, crop translation and boundary positions. Collapse Tools and Results, expand results, detach, redock, enter and leave Focus Mode and restore the previous dimensions and crosshair.
6. On a stack with a correction, inspect all four diagnostics before and after changing the boundaries. Check the selected channel, zoom, pending labels, calibrated Z axes and guard visibility. Inspect the QC Z profile in the lower panel and detached window. Compare original and corrected intensity curves and gain with the reference.
7. Record first-draw and interaction timings on a representative local stack. Measure a crosshair move, channel switch, mask visibility change, continuous boundary drag, filter completion, expansion and detachment. Record the stack size, voxel spacing, memory high-water mark, GPU, monitor scale, screenshots and the tested revision.

### M. Native GUI audit

Use both appearances and profiles at 1024 × 680 logical pixels and at the usual working size. Record the display scale and OS font setting with each screenshot. Linux reference images, tests and the issue inventory are in the [Phase 3D GUI audit](PHASE_3D_INTERACTIVE_SAMPLING.md#native-gui-audit-after-bidirectional-mask-highlighting).

| Check | Actions and expected observations |
| --- | --- |
| M1 · popup rows and fonts | Open Appearance, Profile, Context and Session with the mouse and keyboard. Check every row, the current-item check and its clearance from text and icons. Repeat with long session/channel names in the header, Preprocessing and Preferences. Open near the right and bottom display edges and after moving to another monitor. All text fits or wraps within the available screen. Scroll and choose the last item. Check the compact closed widths, larger desktop font, readable tooltip and elided project filename. Capture the open menus. |
| M2 · Context and assistant | Exercise both session roles and Association Analysis with Basic and Advanced. Check the independently enabled, collapsed and hidden assistant, open stages with missing results and confirm free navigation. Return from a geometry handoff and compare session role, pending parameters, masks, measurements, pair, decisions and saved status. |
| M3 · Results and layout | In a fresh layout open Edit history before an edit and after one saved edit. Check unavailable, running, current zero-row, filtered-out, outdated and failed measurement/matching states using disposable data. Confirm the message names the actual state. Resize the lower pane, collapse/reopen, detach/redock and restore a saved layout. Compare the dimensions and selected tab. |
| M4 · cross-view inspection | Open Orthogonal Views in Preprocessing. Choose a channel, crosshair, overlay and zoom, then visit Segmentation, Mask Review and Geometry Editing. Click the same known high-ID mask in XY, XZ and YZ on an anisotropic offset crop. Compare the panel ID and highlight on every intersecting section. Move through Z, click background and hide the active masks. Switch session and commit a geometry revision on the disposable copy. In protected editing, matching and manual association review, verify a section click navigates without changing masks or association decisions. Repeat detached. |
| M5 · context at minimum size | With fresh settings enter Geometry Editing. Selection, Geometry Editing and Start Editing should be visible. Collapse a section, leave, return, restart, and restore a named layout. Check the saved choice. Operate sliders, numeric editors, menus and layer controls. Inspect tables, the status bar, QC legends and axis labels docked and detached. |
| M6 · physical units | Read the actual scale-bar text for an acquisition with independently known spacing. Show raw and filtered masks, a selection, crop/ROI helpers and an edit preview. Change Z, session, theme and 2D/3D, then save and reopen the cropped project. Compare physical units, crop translation and exact IDs. On an uncalibrated layer check that the bar makes no physical-unit claim. Capture the bar and a known spatial landmark. |

## Native macOS checklist

| Session item | Result / evidence |
| --- | --- |
| A–C. Welcome, navigation, all three local arrows, layouts, Focus Mode and themes | Pending |
| D–E. Device-backed workflows, orthogonal counting and independent measurements | Pending |
| F–G. 2D/3D picks, decisions, protected editing and saved Undo | Pending |
| H–I. Presets, export, legacy/native checkpoints, relink and portable move | Pending |
| J–K. NGFF, installed external proofreading application exchange where available, resource measurements and shutdown | Pending |
| L1–L7. Complete the sampling workflow on Retina and an external monitor. Move the window between displays and compare control dimensions, font readability, picking, saved settings and native performance. | Pending |
| M1–M6. Recheck the reported clipped menus on Cocoa, including a long dynamic entry. Record profile/state, cross-view interaction, inspector and unit-label evidence on Retina and an external display. | Pending |
| Use VoiceOver to identify and operate the collapsed arrows, coordinate controls and modal dialogs. Check ⌘ shortcuts and system menu while the graph window owns focus. | Pending |
| Move the application between Retina and an external display, change scale, disconnect the display and restart. Check pane dimensions, visible focus and mouse picking. Record Intel/Apple Silicon and CPU/MPS result. | Pending |
| Open a portable project produced on Windows. Compare acquisition digest, geometry, physical units, IDs and reviewed outcomes with the sender's record. | Pending |

### Installation audit follow-up (INST-03 and INST-04)

**INST-03 remains Blocked.** The audit used an M3 MacBook Pro at `99fbe19`. The fresh Python 3.12 `.venv-audit` passed `pip check`, then both NuCytoSeg and a standalone PyQt6 `QApplication` failed to load `cocoa`. `libqcocoa.dylib` was present and an explicit `QT_QPA_PLATFORM_PLUGIN_PATH` produced the same failure. The existing `.venv-nucytoseg` launched the same checkout and displayed a small stack. Use that environment for functional retesting while the fresh install is investigated.

On that Mac, run the following from the audit checkout. Compare the output from both environments, including the plugin loader and dynamic linker errors.

```sh
sw_vers
uname -m
for env in .venv-audit .venv-nucytoseg; do
    "$env/bin/python" -m pip check
    "$env/bin/python" -m pip show PyQt6 PyQt6-Qt6 PyQt6-sip qtpy napari
    QT_DEBUG_PLUGINS=1 "$env/bin/python" - <<'PY'
import ctypes
import platform
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import PYQT_VERSION_STR, QLibraryInfo, QPluginLoader, qVersion

print(sys.executable, sys.version, platform.machine(), platform.mac_ver())
print("PyQt6", PYQT_VERSION_STR, "Qt runtime", qVersion())
root = QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)
plugin = Path(root) / "platforms" / "libqcocoa.dylib"
print("Qt plugin path", root, "Cocoa plugin", plugin, "exists", plugin.is_file())
subprocess.run(["file", "-L", sys.executable, str(plugin)], check=False)
subprocess.run(["otool", "-L", str(plugin)], check=False)
try:
    ctypes.CDLL(str(plugin))
except OSError as error:
    print("Dynamic linker", error)
loader = QPluginLoader(str(plugin))
if not loader.load():
    print("Qt plugin loader", loader.errorString())
PY
    QT_DEBUG_PLUGINS=1 "$env/bin/python" -u -c \
        'from PyQt6.QtWidgets import QApplication; print(QApplication([]).platformName())'
done
```

Record any inherited `QT_*` and `DYLD_*` overrides and the Python executable architecture. Use the comparison to decide whether dependency constraints, installation instructions or launcher changes are justified. Confirm `pip check`, a standalone `QApplication` reporting `cocoa`, and a NuCytoSeg launch with successful stack import and display in a fresh native macOS environment before marking INST-03 Pass.

**INST-04 remains pending.** Run the Windows clean-install and one-stack startup and import checks on native Windows. The post-fix macOS functional check also needs the audit TIFF metadata import, narrow and wide calibration panels, normalization sources, Z preview discard, and DAPI/MAP2 measurements and filtering. Repeat the zero-object and stop cases on the audited MPS path and record the device and elapsed time.

### macOS pre-validation audit checks

Use disposable copies of the baseline specimens. Record the commit, reader versions, measured values, screenshots and checkpoint digests beside each result.

| Check | Action and expected evidence | Native result |
| --- | --- | --- |
| AUD-01 · exact TIFF | Export an offset crop with unequal Z, Y and X spacing, two named channels and a uint32 retained ID above 65535. Move the TIFFs away from the sidecar. In an independent OME reader inspect the three physical sizes and units, channel order and per-plane positions. Compare pixels and IDs with the working arrays. Reopen in NuCytoSeg and verify calibration is filled automatically. Repeat with a uint64 value above 2⁶³, inspecting the TIFF ImageDescription and reopening in NuCytoSeg. Compare crop/source/series/time and label ownership with the archived sidecar. | Pending |
| AUD-02 · preview and rejection | With reviewed results open, load a 2D preset with stitch threshold 0.00001. Verify rejection before Apply and compare pending and executed settings with their prior values. Repeat with 0.0001, inspect the diff, cancel, then apply. Check the exact pending threshold and existing masks and decisions. | Pending |
| AUD-03 · pending corrected routes | Load the saved corrected-input preset into a new compatible acquisition. Save it again and compare its values. Try normalization and preparation before correction, then calculate Z correction and try both again. Preparation requires a calculated report. Normalization requires an applied correction. Verify the executed channel, correction options and output provenance. | Pending |
| AUD-04 · Matching | Start automatic Matching on a reviewed pair with a saved checkpoint. While it runs, try New, Open, Close Project, Save and ⌘Q. Check that the active project stays open and the checkpoint digest and review records survive. After completion verify the owning pair, then save and reopen. | Pending |
| AUD-05 · restored dimensions | Record manually resized left/right widths and results height. Toggle each local control twice. Enter and leave Focus Mode from a mixed layout. Quit with all three panels collapsed and restart on the same display. Compare expanded dimensions, slice, zoom, layers and selected ID. Repeat with a copy of Phase 3A settings containing the old compact rail or hidden navigation. A legacy hidden/compact panel without a saved expanded width uses the default. | Pending |
| AUD-06 · export availability | In a test installation without the Zarr extra, select NGFF. Check the installation diagnostic, absence of a worker and an untouched destination. Try external proofreading application and legacy TIFF with an out-of-range ID. Check that the exact-ID output still succeeds. Repeat NGFF in an installation with the extra. | Pending |
| Canceled or failed replacement | Cancel Save As, interrupt a save on a disposable checkpoint, import a corrupt TIFF and cancel a LIF series choice. Open a project with an unavailable or wrong-fingerprint replacement source. Compare current masks, decisions, path and checkpoint digest after each attempt. Reopen the last valid checkpoint with its original acquisition. | Pending |

Tester, tested revision, build/environment, evidence paths, issue references and sign-off: pending.

## Native Windows checklist

| Session item | Result / evidence |
| --- | --- |
| A–C. Welcome, navigation, all three local arrows, layouts, Focus Mode and themes | Pending |
| D–E. Device-backed workflows, orthogonal counting and independent measurements | Pending |
| F–G. 2D/3D picks, decisions, protected editing and saved Undo | Pending |
| H–I. Presets, export, legacy/native checkpoints, relink and portable move | Pending |
| J–K. NGFF, installed external proofreading application exchange where available, resource measurements and shutdown | Pending |
| L1–L7. Complete the sampling workflow at 100% and 150% scaling, including a change of monitor, native OpenGL, keyboard operation and native project reopen. | Pending |
| M1–M6. Exercise the corrected menus, profile/state, cross-view inspection and scale bar at 100% and 150%. Move openable controls between monitors and inspect a detached window at each scale. | Pending |
| Use Narrator, Tab/Space and Ctrl shortcuts in the main, graph and modal windows. Repeat mouse picks, panel restoration and focus at 100% and 150%, across mixed-DPI displays and after monitor removal. | Pending |
| Test Unicode and long paths, cross-drive external sources, file dialogs, concurrent locks, atomic replacement and permissions errors. Record GPU driver, OpenGL renderer, CPU/CUDA result and installed external proofreading application file association. | Pending |
| Open a portable project produced on macOS. Compare acquisition digest, geometry, physical units, IDs and reviewed outcomes with the sender's record. | Pending |

Tester, tested revision, build/environment, evidence paths, issue references and sign-off: pending.

## Final Phase 3E run order

Record this sequence on macOS and Windows. Use the specimens, external checks and evidence requirements above, including mixed display scales. Preserve comparison copies of the Phase 3 checkpoint and scientific exports.

| Step | Validation |
| --- | --- |
| 1 · Acquire and create sessions | Open a calibrated TIFF or LIF. Record the source series, channels, crop and calibration. Create nuclear and two cytoplasmic sessions with distinct source channels. Repeat with cytoplasmic first. Check the header, all eight session stages, Basic and Advanced, and expanded, collapsed and hidden assistant states. Restart and verify preferences and free navigation. |
| 2 · Prepare, segment and protect | Select the intended Cellpose model and run actual inference on the recorded device. Configure an advanced value and switch profiles before the run. Verify pending and executed settings separately. Repeat and cancel shared crop and calibration changes. Replace a Z-correction preview, discard it, and check that the existing applied route stays current. Explicitly apply a new correction and verify only its dependent results change. |
| 3 · Review and proofread | Measure each role. Use fluorescence reference channels, Orthogonal Views and both selection directions. Select a reviewed nuclear reference from the cytoplasmic session and verify its ownership and read-only geometry. Exercise protected full-resolution paint, erase, split, merge, undo, redo, commit, discard and recalculation with the assistant visible and hidden. Change Z and rotate in 3D. Compare exact mask IDs and verify the affected session alone changes. |
| 4 · Quantify | Accept the nuclear ROI. Compare tissue boundaries, guards, eligible planes, effective volume, measured and corrected densities and exclusion records against the saved scientific reference. Inspect cytoplasmic volume, intensity and object counts. Open, resize, collapse, expand and detach the dashboard at 100% and 150% or the native equivalent. Inspect both themes and the supported minimum size, including long session and channel names. |
| 5 · Match and review | Select the ordered pair, run matching and record decisions. Compare automatic and reviewed counts, matched densities and fractions, including ambiguous outcomes, an excluded object and a shared target. Check the explicit nuclear-owner action, compartment intensity and volume fraction. Hand off a selected object for geometry editing and return to Association Analysis. Confirm the warning when changing to a second cytoplasmic session, cancel once, then apply. Verify the new pair's unavailable status and preserved manual event history. |
| 6 · Export, save and reopen | Export the applicable scientific outputs and prepared channels, then compare dtypes, IDs, units, source routes and provenance. Save and reopen a reviewed pair, a current edited session and stale results. Test a historical implicit-source checkpoint. Confirm reference identity and scientific revisions. Repeat the portable-project and external checks above where available. |
