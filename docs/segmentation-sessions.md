# Manage Segmentation Sessions

Open **Manage Segmentation Sessions** from the Project workflow, the header button next to Rename Session, or the Tools menu. In Associations, **Manage Project Sessions** opens the same dialog. The inventory lists each session’s name, role, acquisition channel, geometry status, measurement status, retained count, scientific ROI and number of stored dependent associations. The active session is marked.

Select a row and choose **Open Session**, **Rename Session** or **Delete Session**. Renaming changes the display name used in the project, association labels and future export paths. Stable session IDs continue to own the scientific records. **New Session** opens the existing session creation dialog.

## Review the deletion impact

**Delete Session** opens a confirmation listing the data owned by the selected session, the affected associations and their modalities, and affected export selections. Cancel is the default. If the selected session is active, choose a remaining session to activate before confirming. Deleting an inactive session keeps the current active session. Activating a replacement loads that session’s own geometry, measurements and review state.

The cascade removes both directions of affected Nuclear–Nuclear pairs, affected Nuclear–Cytoplasmic pairs and integrated configurations in which the deleted session is a participant. Their matching and manual review evidence is removed. Unrelated pairs retain their decisions and Undo history. Integrated configurations with surviving participants retain their identity when component evidence is missing and report that component as unavailable. Recomputing missing evidence requires a separate workflow action.

Deletion releases session-owned data, including segmentation, committed edits, measurements, filter populations, session-normalized fluorescence, scientific ROI and sampling results. The original acquisition, shared image channels, shared image preparation and Z correction, other sessions and previously written exports are retained. Finish running operations and save or discard geometry previews before deleting. If scientific evidence or dependencies change during confirmation, review the updated impact.

## Protected session and project persistence

The original nuclear session has the historical ID `nuclear`. Native loading requires that ID, and legacy initialization and import use its record. The original session is protected even when another nuclear session exists. Other nuclear and cytoplasmic sessions can be removed. The application requires an active session and always keeps at least one.

Save the native project to persist deletion. Native v2, v3 and v4 projects keep their existing formats. Reopening a project saved after deletion restores the remaining session IDs, names, evidence and a valid active session. Previous native saves remain available at their original paths.

Project Export removes the deleted sources and their affected selections, refreshes its counts and rebuilds its preview. Saved export profiles can still mention removed IDs. Loading such a profile displays the missing outputs as pending in the preview. Use **Remove Unavailable Outputs** to clear them.

For release checks, exercise the session manager with measured nuclear and cytoplasmic sessions, stored associations, and a saved checkpoint. Cancel one deletion, remove an inactive session and then remove an active session with an explicit replacement. Inspect the remaining association, ROI and export state before saving and after reopening. See the [desktop and regression validation](export-and-session-validation.md).
