# Workflow recovery and nuclear population inspection

## Recover a session after proofreading

Saving a geometry change or undoing a saved edit invalidates the affected session's measurements. The inline notice names the session and any recorded pair relationships that depend on it. **Continue Proofreading** dismisses the notice for this requirement. The optional **Workflow Assistant** still lists the action. A new revision or a different requirement updates the notice. Previewing, cancelling, discarding, and attempting to save an unchanged mask do not publish a geometry change.

**Recalculate Measurements** runs the existing filtering controller. The Proofreading preference **Automatically recalculate measurements after saving edits** uses that same worker. A nuclear session with new current measurements can still require scientific ROI review. A cytoplasmic session can resume matching when its own input checks pass.

**Review Scientific ROI** activates the owning nuclear session and opens **Session Analysis → Mask Review → ROI & Counting**. It expands **Scientific MNTB ROI**, scrolls to **Accept Reviewed MNTB ROI**, and shows the ROI layer. Inspect the geometry and click the acceptance button when appropriate. Compatible previously drawn geometry can be accepted again. An incompatible saved grid requires regeneration. A transformed live layer can be corrected, and an empty ROI must be edited before acceptance. Counting settings have a separate destination when the effective sampling volume is empty.

Association recovery remembers the modality, ordered session identities or common-reference target set, stage, subpage and Results tab. The app uses the original association record, scoped Explorer selection, and pair-owned display settings when it returns. A changed geometry revision prevents replaying the captured selection. **Return to Association** restores navigation. **Return and Recalculate Association** also runs the existing execution controller when the inputs are ready. For a multi-marker analysis, its component queue skips current relationships.

## Prerequisites audited

| Workspace | Blocking condition and control |
| --- | --- |
| Project and image import | Open an acquisition or a native project. Missing spatial calibration leads to the Project spacing fields. TIFF metadata resolution and LIF series selection retain their existing dialogs. |
| Preprocessing and Segmentation | A selected normalization mode can require applying current settings. A scientific input error from an applied Z correction leads to its own correction controls. An optional preview alone creates no recovery requirement. Missing or outdated masks lead to Segmentation. |
| Mask Review and ROI & Counting | Missing, failed or outdated measurements lead to recalculation. Incompatible saved thresholds lead to Filtering. The scientific ROI and counting controls have distinct actions. |
| Proofreading | Only a committed scientific geometry change raises the post-edit requirement. A live editing transaction blocks recovery navigation. Pending corrections can be inspected in the assistant. |
| Session Pair and Automatic Matching | Each failed population check identifies its owner. A chooser handles multiple affected sessions. Pair selection, segmentation, measurements, calibration, and invalid matching settings route to their existing controls. Spatial matching uses retained populations and its existing grid checks. |
| Association Review | Missing current evidence routes back to matching. The Nuclear Explorer exposes object and candidate navigation in both stages. Decisions and comments are available in Association Review. Reviewed dashboards with stale or unresolved pair decisions link to Review. |
| Quantification and Quality Control | Session measurements, ROI review, and counting settings route to their owning controls. Association QC can recover missing current pair evidence. Existing counts and classification controls remain available when density alone is unavailable. |
| Nuclear–Cytoplasmic dashboard | Activates the pair's nuclear session for validated density. The matched fraction uses eligible nuclei. The number of distinct cytoplasmic objects and the number of participating nuclei use separate units. |
| Nuclear–Nuclear dashboard | The reference session owns density. The accepted-relationship card displays the exact masks for the chosen outcome view. Each fraction names the session and divides its associated unique labels by its own retained population. |
| Multi-marker dashboard | The common reference owns the counting population. Component actions use the selected target set. Combined populations count distinct reference nuclei, with each target relationship kept identifiable. |
| Scientific Export | Recovery follows the selected package and session role. Controls cover activating the reference, selecting outputs, measurement channels, matching, filtering, ROI, counting and calibration. The existing export validator makes the final decision. |
| Multichannel Image Export | Missing or outdated prepared images lead to **Step 1 — Prepare Channels** and **Prepare Previews**. The user selects the channels, preparation route and output format. |

## Implementation and lifecycle

Development started at `72b3c795b7abab0949f8e08e39508a4113034596` on `feature/nucytoseg-qt6-shell`. The supplied checkout was clean on `work` at `2fed532`. The local feature branch was fast-forwarded to the remote development revision before implementation.

| Files under `src/nuclear_segmentation` | Change |
| --- | --- |
| `workflow_recovery.py` (new), `workflow_assistant.py`, `desktop_window.py` | Translate existing readiness into actions, bind compact controls, capture and validate navigation context, and restore association work. |
| `geometry_edit.py`, `project_state.py`, `filtering_workspace.py`, `mask_review_panel.py` | Signal successful commits and guarded publications, distinguish ROI reuse and replacement, and expose the exact review and counting controls. |
| `matching_pair.py`, `matching_panel.py`, `nuclear_pairs.py`, `multi_association.py` | Attach recovery destinations to existing population checks and expose structured component input checks to both the queue and recovery UI. |
| `scientific_input.py`, `segmentation_panel.py` | Identify existing applied Z-correction validation failures for direct navigation. |
| `nuclear_panel.py`, `nuclear_explorer.py`, `results_workspace.py` | Share the Explorer, group display controls, and bind the existing nuclear graph and tables in both inspection stages. |
| `nuclear_dashboard.py`, `association_dashboard.py`, `quantification_dashboard.py`, `multi_panel.py` | Display owner-specific recovery, accepted masks, explicit denominators, session names and sampling context. |

The new tests are in `tests/test_workflow_recovery.py`. Additional regression assertions in `tests/test_geometry_edit.py`, `tests/test_session_validity.py` and `tests/test_nuclear_pairs.py` cover failure, incompatible settings, stale workers and revision-scoped selections. User-facing documentation changed in `README.md`, `docs/nuclear-association.md` and this new report, `docs/workflow-recovery.md`.

Each action checks the project, owner, scientific revisions, association selection, stage, current requirement, and worker/transaction state at execution. A successful measurement publication also verifies the current owner, published measurement revision, and nuclear ROI control availability. Restoration suppresses recovery presentation until the restored state is ready. Dismissal and return locations are transient UI state. Native checkpoints retain the scientific evidence that determines which recovery actions are needed after reopening.

Matching thresholds and classifications, manual review events, counting guards, effective volume, density calculations, segmentation execution and export formats retain their existing implementations. Density values receive display formatting only. The independent instance-label TIFF export continues to use the established class memberships.

## Graph scope and informational states

The nuclear and multi-marker graph workspaces each have one selectable scientific canvas. The nuclear–cytoplasmic workspace supports two independent plot controls. Full side-by-side graph parity across modalities was incomplete at the starting revision. This change exposes the existing nuclear canvas during Automatic Matching and Association Review and preserves a detached graph across compatible stages. Leaving a stage that can display the graph redocks it. Returning through recovery can reopen the applicable detached view with current pair evidence.

Running operations show progress until publication or failure. The measurement controller has no interactive cancellation command. Interrupted calculations follow the failure path. Optional processing previews, absent fluorescence-ratio configuration, empty but scientifically valid populations, and unreviewed candidates remain informational unless the chosen workflow needs them. Their existing controls let the user choose the scientific operation. File-system errors, unsupported acquisitions, unavailable inference models, and corrupt checkpoint details retain their import, model selection or export diagnostics. There is no automatic repair for external files or model installation.

## Manual acceptance

1. Open a calibrated project with measured nuclear and cytoplasmic masks. In Proofreading, disable automatic recalculation. Discard a preview, then save two real edits. Only the saves should produce the scoped notice. Defer it and reopen the pending action from the Workflow Assistant.
2. Recalculate the edited nuclear session. Check that the notice changes after the worker finishes. Click **Review Scientific ROI**. Inspect the displayed layer, section and acceptance button. Explicitly accept a compatible ROI. Repeat with automatic recalculation enabled and with **Undo Last Saved Edit**.
3. Move the ROI layer off its calibrated grid and try to accept. Restore its transform or recalculate a provisional ROI. Try an empty ROI. Finally set tissue boundaries and guards that leave zero effective sampling volume and inspect the counting action.
4. From each association modality, edit or invalidate one input session. Follow its recovery control. Verify its stable owner even when another session was active. Return without running, then repeat with explicit recalculation. For an integrated set, compare the identities and results of unaffected components. A cytoplasmic edit should leave nuclear ROI acceptance intact.
5. In the nuclear dashboard switch between Automatic and Reviewed, click the center card, and inspect both mask populations. Rename a session and check both fractions and table headings. Try shared targets with one-to-one enforcement disabled. The numerator for each fraction counts distinct labels on that side.
6. Move between Automatic Matching and Association Review while a graph is detached. Inspect the current candidate, opacity and display filters. Run a scientific package export and an association-class TIFF export. In Multichannel Images, follow the recovery action from an outdated preparation and choose the desired channels.
7. Repeat at a narrow window size in both themes and at a higher display scale. Verify the ROI acceptance control is reachable by keyboard and the dashboard cards wrap.

## Automated and desktop validation

The implementation revisions are `4e17467529f0ac003fd619114bebccff02bc6ef4` and `11d736e121e13b764196bdbdff498d8432972dcd`. Validation ran on Linux with Qt 6, napari, Xorg and software OpenGL. The desktop smoke tests opened real windows and interacted with the application controls. Native macOS and Windows were outside this validation run.

| Run | Result |
| --- | --- |
| Starting revision, geometry editing, nuclear panels, session validity and contextual dashboards | 70 passed with a rendered canvas. The initial offscreen run passed 67 and skipped the three rendered cases. |
| Complete final suite across 75 test modules, counting each test once | 655 passed and 1 failed. All 13 additional scientific subtests passed. The two groups affected by status-message fixes passed in full on fresh displays. |
| Focused lightweight regression for recovery, mask review, association selection and obsolete workers | 68 passed at normal scaling. Additional checks passed for preprocessing and export navigation, selection invalidation and dashboard density formatting. |
| High-DPI lightweight regression | 41 passed at 150% scaling. Both Cellpose and PyTorch were absent. Coverage included the rendered nuclear and mixed-modality workflows. |

The full-suite failure was `tests/test_sampling_controls.py::test_matching_type_and_slider_at_narrow_and_wide_sizes`. The tissue-plane spin box reported 9 pt against an expected 14 pt. The same assertion failed on the untouched starting revision under the same Linux configuration. The new rendered recovery tests passed at 1024 × 680. The baseline font discrepancy remains open.

The rendered checks covered multiple saved edits before recalculation, automatic and manual measurement publication, deferral, reopening ROI review through the assistant, explicit acceptance and return from each association modality. The mixed-marker test checked that editing a cytoplasmic mask preserved the reference ROI and that explicit component execution retained the unaffected nuclear result. Other desktop integration tests exercised incompatible and empty ROIs, obsolete jobs, a post-commit calculation failure, incompatible filters, export prerequisites, and the lifetime of a detached graph.

The synthetic regression produced 234 accepted relationships, **234/326 (71.8%)** for the reference and **234/385 (60.8%)** for the target. Unmatched counts were 92 and 151. A shared-target case produced two accepted relationships and one distinct target. Additional cases checked zero denominators, renamed sessions, reviewed selections and both displayed mask populations. A verified reference density of 97,350.1234 nuclei/mm³ displayed as 97,350.12 nuclei/mm³ while preserving the effective volume used for export.

To repeat the rendered regression on a Linux desktop with a functioning OpenGL display, run the following from the repository with the project's test environment active.

```bash
QT_API=pyqt6 QT_QPA_PLATFORM=xcb python -m pytest -q tests/test_workflow_recovery.py
QT_API=pyqt6 QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1.5 python -m pytest -q tests/test_workflow_recovery.py
```
