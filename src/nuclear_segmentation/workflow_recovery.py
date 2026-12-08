"""Translate published scientific prerequisites into guarded desktop actions."""
from dataclasses import dataclass

from qtpy.QtCore import QSignalBlocker, Qt
from qtpy.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import matched_quantification
from .association_management import find as find_association
from .display_names import association_label, participants, role_label, session_label
from .collapsible_section import CollapsibleSection
from .matching_navigation import SpatialView
from .nuclear_pairs import latest_reviews
from .nuclear_quantification import eligible_counting_record, review_status
from .visual_components import note


LABELS = {
    "image": "Open Image", "project": "Open Project", "calibration": "Review Spatial Calibration",
    "normalize": "Review Normalization", "z": "Review Z-Intensity Correction",
    "segment": "Open Segmentation", "segmentation_inputs": "Review Segmentation Inputs",
    "measure": "Recalculate Measurements", "filters": "Review Filter Settings",
    "roi": "Review Scientific ROI", "count": "Review Counting Settings",
    "pair": "Review Session Pair", "activate": "Activate Reference Session",
    "match": "Recalculate Association", "components": "Resolve Component Associations",
    "prepare": "Open Image Preparation", "review": "Open Association Review",
    "outputs": "Select Scientific Outputs", "component_settings": "Review Component Settings",
    "match_settings": "Review Matching Settings", "channels": "Review Measurement Channels",
}


@dataclass(frozen=True)
class Requirement:
    action: str
    reason: str
    owner: str | None = None
    export_source: tuple = ()


@dataclass(frozen=True)
class Origin:
    project: object
    modality: int
    owners: tuple
    association: str | None
    stage: str
    subpage: str | None
    tab: str
    geometry: tuple
    object_id: int | None
    candidate: int | None
    population: str | None
    detached_graph: bool
    detached_dashboard: bool
    dashboard_filter: tuple | None


def reveal(widget):
    """Expand nested disclosures before scrolling and focusing the actual control."""
    parent = widget.parentWidget()
    scroll_areas = []
    while parent is not None:
        if isinstance(parent, CollapsibleSection):
            parent.set_expanded(True)
        if isinstance(parent, QScrollArea):
            scroll_areas.append(parent)
        parent = parent.parentWidget()
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    for scroll in scroll_areas:
        scroll.ensureWidgetVisible(widget, 4, 8)


class RecoveryControls(QWidget):
    """One compact control, with a chooser when several owners need attention."""
    def __init__(self, window, *, deferrable=False):
        super().__init__()
        self.window = window
        self.scope = self.items = None
        self.deferrable = deferrable
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        self.message = note()
        layout.addWidget(self.message)
        self.chooser = QComboBox()
        self.chooser.setAccessibleName("Pending workflow requirements")
        self.chooser.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.chooser)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.go = QPushButton()
        self.go.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.go, 1)
        self.later = QPushButton()
        row.addWidget(self.later)
        self.chooser.currentIndexChanged.connect(self.present)
        self.go.clicked.connect(self.execute)
        self.later.clicked.connect(self.defer)
        self.hide()

    def bind(self, scope, items):
        if (scope, items) != (self.scope, self.items):
            self.scope, self.items = scope, items
            with QSignalBlocker(self.chooser):
                self.chooser.clear()
                recovery = self.window.recovery
                for item in items:
                    title = recovery.action_label(item)
                    self.chooser.addItem(f"{recovery.caption(item)} · {title}" if item.owner else title)
            self.chooser.setVisible(len(items) > 1)
        self.present()

    def current(self):
        i = self.chooser.currentIndex()
        return self.items[i] if self.items and 0 <= i < len(self.items) else None

    def present(self):
        item = self.current()
        recovery = self.window.recovery
        deferred = self.deferrable and recovery.deferred == (self.scope, item)
        self.setVisible(item is not None and not deferred)
        if item is None:
            return
        self.message.setText(recovery.caption(item) + "\n" + item.reason)
        self.go.setText(recovery.action_label(item))
        self.go.setToolTip(item.reason)
        self.go.setEnabled(recovery.available())
        edit = self.deferrable and self.window.navigation.current_workflow == "proofreading"
        self.later.setVisible(edit)
        self.later.setText("Continue Proofreading" if item.action == "measure" else "Review Later")

    def execute(self):
        self.window.recovery.execute(self.scope, self.current())

    def defer(self):
        self.window.recovery.deferred = self.scope, self.current()
        self.present()


class WorkflowRecovery:
    def __init__(self, window):
        self.window = window
        self.state = window.project_state
        self.project = None
        self.edited = {}
        self.published = {}
        self.origin = self.deferred = self.pending_selection = None
        self.executing = False
        self.export_origin = None
        self.state.geometry_committed.connect(self.committed)
        window.filtering.measurements_published.connect(self.after_publication)

    def sync_project(self):
        project = self.state.session_revision().project_id
        if project != self.project:
            self.project = project
            self.export_origin = None
            self.edited.clear()
            self.published.clear()
            self.origin = self.deferred = self.pending_selection = None

    def session_removed(self, identity, associations):
        self.edited.pop(identity, None)
        self.published.pop(identity, None)
        for key in ("origin", "pending_selection"):
            origin = getattr(self, key)
            if origin and (identity in origin.owners or origin.association in associations):
                setattr(self, key, None)
        if self.export_origin:
            _, owner, _, (_, owners, association) = self.export_origin
            if identity == owner or identity in owners or association in associations:
                self.export_origin = None
        if self.deferred:
            scope, item = self.deferred
            selection = scope[2]
            if (scope[0].session_id == identity or selection and
                    (identity in selection[1] or selection[2] in associations) or item and
                    (item.owner == identity or item.export_source and item.export_source[1] in associations)):
                self.deferred = None

    def committed(self):
        self.sync_project()
        owner = self.state.session_revision()
        self.edited[owner.session_id] = owner
        self.window._refresh_progress()

    def after_publication(self, revision, measurement, roi_origin):
        self.sync_project()
        if revision == self.state.session_revision() and measurement == self.state.active_session.measurement_revision:
            self.published[revision.session_id] = revision, measurement, roi_origin
            self.window._refresh_progress()

    def selection(self):
        s = self.state
        if s.multi.modality:
            a = s.multi.active
            return 2, ((a.reference, *a.targets) if a else ()), a.association_id if a else None
        if s.nuclear_pairs.modality:
            a = s.nuclear_pairs.active
            return 1, s.nuclear_pairs.selected, a.association_id if a else None
        owners = s.matching_pair.selected_pair_ids
        record = s.multi.cytoplasmic.get(owners)
        return 0, owners, record.association_id if record else None

    def scope(self):
        w, s = self.window, self.state
        association = self.selection() if w.interface.presentation.association else ()
        owners = association[1] if association else ()
        revisions = tuple((s.session_revision(k), s.sessions[k].measurement_revision) for k in owners if k in s.sessions)
        return (s.session_revision(), s.active_session.measurement_revision, association, revisions,
                w.navigation.current_workflow, w.navigation.current_subpage)

    def action_label(self, item):
        if item.action == "pair":
            if item.export_source and item.export_source[0] in {"association", "integrated"}:
                return "Open Automatic Matching"
            if self.state.multi.modality:
                return "Open Association Setup"
        return LABELS[item.action]

    def caption(self, item):
        session = self.state.sessions.get(item.owner)
        if session:
            return role_label(session_label(self.state, session), session.scientific_role)
        return self.action_label(item)

    def available(self):
        w = self.window
        return not (self.executing or w._closed or self.state.restoring_project or w._project_job
                    or w._import_thread or w.geometry_panel.busy or w.geometry_panel.guided.worker
                    or w.multi_panel.queue or any(c.busy for c in (w.filtering, w.segmentation, w.crop_workspace,
                        w.normalization, w.z_correction, w.image_preparation, w.image_export,
                        w.matching_display.execution, w.nuclear_panel.execution)))

    def measurement(self, session):
        owner = session.session_id
        if not session.segmentation_is_current:
            if session.segmentation_result is None:
                return Requirement("segment", "Current segmentation is unavailable.", owner)
            return Requirement("segmentation_inputs", session.outdated_segmentation_status, owner)
        incompatible = (session.filtering_result or {}).get("incompatible_settings")
        if incompatible:
            return Requirement("filters", "Review incompatible filters for " + ", ".join(incompatible) + ".", owner)
        if session.measurement_error or not session.filtering_is_current:
            reason = session.measurement_error or session.measurement_invalidation_reason or "Calculate the current mask measurements."
            if session.pending_geometry_revision == session.geometry_revision and not session.measurement_error:
                reason = "Mask changes saved. Recalculate measurements."
                if session.scientific_role == "nuclear":
                    reason += " Review the scientific ROI before reporting density."
                dependencies = self.dependent_names(owner)
                if dependencies:
                    reason += " Outdated associations · " + ", ".join(dependencies) + "."
            if self.window.filtering.busy and owner == self.state.active_session_id:
                reason = self.window.filtering.working_status
            return Requirement("measure", reason, owner)

    def dependent_names(self, owner):
        s = self.state
        keys = {k for k, p in s.nuclear_pairs.records.items() if p.result is not None and owner in k}
        keys.update(k for k, p in s.multi.cytoplasmic.items() if (p.result or p.historical) and owner in k)
        pair = s.matching_pair
        if pair.attempted_for_selected_pair and owner in pair.selected_pair_ids:
            keys.add(pair.selected_pair_ids)
        names = []
        for key in keys:
            if all(k in s.sessions for k in key):
                pair = s.nuclear_pairs.records.get(key) or s.multi.cytoplasmic.get(key)
                names.append(association_label(s, pair) if pair else participants(s, key[0], key[1:]))
        return sorted(names)

    def density(self, session, ids=None):
        if session.scientific_role != "nuclear":
            return
        owner = session.session_id
        if not session.roi_grid_compatible and owner != self.state.active_session_id:
            return Requirement("measure", "The saved ROI grid is incompatible. Recalculate to generate a provisional ROI.", owner)
        if owner == self.state.active_session_id:
            layer = self.window.filtering.roi_layer
            if layer is None or layer not in self.window.embedding.viewer.layers or not self.state.owns_mask_layer(layer):
                return Requirement("measure", "The current scientific ROI layer is missing. Recalculate to restore it.", owner)
        if not session.roi_grid_compatible:
            return Requirement("roi", "The ROI grid is incompatible. Restore its calibrated shape and transform before acceptance.", owner)
        if (session.scientific_roi_provenance is not None and (session.filtering_result or {}).get("raw_mask_shape")
                and session.scientific_roi_provenance != self.window.filtering._roi_provenance(session.filtering_result)):
            return Requirement("measure", "The ROI belongs to different measurement inputs. Regenerate a compatible provisional ROI.", owner)
        if not session.scientific_roi_reviewed:
            reason = "Inspect and explicitly accept the provisional scientific ROI."
            publication = self.published.get(owner)
            if publication and publication[:2] == (self.state.session_revision(owner), session.measurement_revision):
                reason = {"preserved": "Inspect and accept the existing compatible ROI.",
                          "generated": "Inspect and accept the newly generated provisional ROI.",
                          "replaced": "The previous ROI was incompatible. Inspect the new provisional ROI."}[publication[2]]
                if self.edited.get(owner) == publication[0]:
                    reason = "Measurements updated. " + reason
            if session.scientific_roi is None:
                if (session.filtering_result or {}).get("scientific_roi") is None:
                    return Requirement("measure", "Scientific ROI geometry is missing. Regenerate the provisional ROI.", owner)
                reason = "The scientific ROI is empty or invalid. Correct the ROI layer before acceptance."
            return Requirement("roi", reason + " Review is required for validated density.", owner)
        q = session.quantification_result or {}
        valid = (session.quantification_is_current and q.get("density_status") == "valid" if ids is None
                 else eligible_counting_record(session, ids) is not None)
        if not valid:
            reason = ("The effective sampling volume is empty. Inspect tissue boundaries and Z guards."
                      if q.get("density_status") == "empty sampling volume" else
                      "Verify the reference counting population, tissue boundaries and effective sampling volume.")
            return Requirement("count", reason, owner)

    def export_requirements(self):
        w, s = self.window, self.state
        panel = w.context_panel.export_page
        selected = panel.selected_scientific_outputs()
        if not panel.pair_context and s.active_session.scientific_role == "cytoplasmic":
            issue = self.measurement(s.active_session)
            return [issue] if issue else []
        if not selected:
            return [Requirement("outputs", "Choose the outputs to include in the scientific package.")]
        ref = s.active_session
        if panel.pair_context:
            owner = s.matching_pair.session_id("nuclear")
            if owner not in s.sessions:
                return [Requirement("pair", "Choose the reference nuclear session.")]
            ref = s.sessions[owner]
            if s.active_session_id != owner:
                return [Requirement("activate", "Scientific export uses the selected nuclear session.", owner)]
            if "matched" in selected or "occupancy" in selected or "cytoplasmic_labels" in selected:
                issues = self.association_requirements("matching" if "matched" in selected else "pair_selection")
                if issues:
                    return issues
        issue = self.measurement(ref) or self.density(ref)
        if issue:
            return [issue]
        if "matched" in selected:
            try:
                matched_quantification.current_inputs(s)
            except ValueError as error:
                return [Requirement("count", str(error), ref.session_id)]
        if "intensity" in selected and not ref.filtering_result.get("intensity_definitions"):
            return [Requirement("channels", "Select a channel to measure for the intensity export.", ref.session_id)]
        if tuple(s.voxel_spacing_zyx_um) != tuple((ref.quantification_result or {}).get("voxel_spacing_zyx_um", ())):
            return [Requirement("calibration", "The published counting calibration differs from the current grid.", ref.session_id)]
        draft = w.filtering.panel.filter_settings()
        saved = ref.filtering_result["settings"]
        if draft != saved:
            sampling = ("first_tissue_z", "last_tissue_z", "z_guard_mode", "z_guard_um")
            action = "count" if any(draft.get(k) != saved.get(k) for k in sampling) else "filters"
            return [Requirement(action, "Apply valid filter and counting settings before exporting.", ref.session_id)]
        return []

    def association_requirements(self, stage):
        s = self.state
        mode, owners, _ = self.selection()
        if not owners:
            return [Requirement("pair", "Create or open an integrated association.")]
        if any(k not in s.sessions for k in owners):
            roles = ("reference nuclear", "target nuclear") if mode else ("nuclear", "cytoplasmic")
            missing = [role for role, k in zip(roles, owners) if k not in s.sessions]
            return [Requirement("pair", "Select the required " + " and ".join(missing) + " session(s).")]
        if mode == 2:
            inputs = (entry for target in owners[1:] for entry in s.multi.input_checks(owners[0], target))
        else:
            checks = s.nuclear_pairs.inspect(owners)[1] if mode else s.matching_pair.inspect()[1].values()
            inputs = zip(owners, checks, strict=True)
        items = []
        for owner, check in inputs:
            if check.input is None:
                issue = self.measurement(s.sessions[owner]) if check.recovery in {"measure", "filters", "segment"} else None
                items.append(issue or Requirement(check.recovery or "pair", check.message, owner))
        if items:
            return list(dict.fromkeys(items))
        if mode == 2:
            missing = [t for t in owners[1:] if s.multi.component(owners[0], t)[1] != "Current"]
            if missing:
                items.append(Requirement("components", "Resolve components for " + ", ".join(session_label(s, s.sessions[t]) for t in missing) + ".", owners[0]))
        elif stage != "pair_selection":
            current = s.nuclear_pairs.current(s.nuclear_pairs.active) if mode else s.matching_pair.current_result is not None
            if not current:
                if not mode and s.matching_pair.pending_settings is None:
                    return [Requirement("match_settings", "Enter valid matching thresholds for the selected pair.")]
                return [Requirement("match", "Calculate current evidence for this pair.")]
        if stage == "quantification":
            ref = s.sessions[owners[0]]
            if mode == 0 and ref.session_id != s.active_session_id:
                items.append(Requirement("activate", "Validated density uses the selected nuclear session.", ref.session_id))
            else:
                ids = ref.filtering_result["retained_ids"] if mode == 2 else (
                    s.nuclear_pairs.active.result["reference"] if mode == 1 else None)
                issue = self.density(ref, ids)
                if not issue and mode == 0:
                    try:
                        matched_quantification.current_inputs(s)
                    except ValueError as error:
                        issue = Requirement("count", str(error), ref.session_id)
                if issue:
                    items.append(issue)
            if mode == 1:
                pair = s.nuclear_pairs.active
                if pair.display.get("dashboard_view") == "Reviewed" and any(
                        review_status(event, pair) in {"Requires review", "Unresolved"}
                        for event in latest_reviews(pair).values()):
                    items.append(Requirement("review", "Reviewed outcomes include stale or unresolved decisions."))
            elif mode == 0:
                pair = s.matching_pair
                result = pair.current_result
                if self.window.results.dashboard.interpretation.currentText() == "Reviewed" and any(
                        pair.review.status(result, key[2]) in {"Requires Review", "Unresolved"}
                        for key in pair.review.records if key[:2] == owners and key[2] in result.statistics.nuclear_voxels):
                    items.append(Requirement("review", "Reviewed outcomes include stale or unresolved decisions."))
        return items

    def requirements(self):
        w, s = self.window, self.state
        self.sync_project()
        if s.restoring_project or w._closed:
            return ()
        if w._pending_lif_series is not None and w._pending_lif_series.voxel_spacing_zyx_um is None:
            return (Requirement("calibration", "Enter the missing calibration for the selected LIF series."),)
        if not s.dataset_ready:
            return (Requirement("image", "Load a calibrated acquisition."), Requirement("project", "Open a saved native project."))
        stage = w.navigation.current_workflow
        if not s.voxel_spacing_zyx_um:
            return (Requirement("calibration", "Provide valid Z, Y and X spacing."),)
        if stage == "export" and w.navigation.current_subpage == "multichannel_images":
            return () if w.image_preparation.is_current() else (Requirement("prepare", "Prepare current image channels for TIFF export."),)
        if stage == "export":
            return w.context_panel.export_page.workspace.requirements()
        if w.interface.presentation.association:
            return tuple(self.association_requirements(stage))
        session = s.active_session
        owner = session.session_id
        if stage in {"segmentation", "preprocessing"}:
            mode = (s.normalization_configuration or {}).get("mode")
            if w.context_panel.segmentation_page.z_input_error:
                return (Requirement("z", w.context_panel.segmentation_page.z_input_error, owner),)
            if mode not in {None, "cellpose_default", "disabled"} and not s.normalization_is_current:
                return (Requirement("normalize", "Apply the selected input normalization before segmentation.", owner),)
        history = (session.segmentation_result or {}).get("edit_history", ())
        edited = s.geometry_pending or bool(history and history[-1].get("result_revision") == session.geometry_revision)
        if stage in {"proofreading", "mask_review", "quantification", "quality_control", "export"} or edited:
            issue = self.measurement(session)
            if issue:
                return (issue,)
            if stage in {"quantification", "mask_review", "export"} or edited:
                issue = self.density(session)
                if issue:
                    return (issue,)
        return ()

    def remember(self):
        w, s = self.window, self.state
        if not w.interface.presentation.association:
            return
        mode, owners, association = self.selection()
        if not owners or any(k not in s.sessions for k in owners):
            return
        explorer = w.nuclear_panel.explorer
        label = candidate = population = None
        if mode == 1:
            label, candidate = explorer.objects.currentData(), explorer.candidates.currentData()
        elif mode == 2:
            integrated = w.multi_panel.explorer
            label = integrated.reference.currentData()
            population = integrated.population.currentData()
            candidate = integrated.objects.currentData()
        dashboard_filter = None
        if mode == 1 and w.navigation.current_workflow == "quantification":
            dashboard_filter = w.nuclear_panel.dashboard.capture_filter()
        self.origin = Origin(s.session_revision().project_id, mode, owners, association, w.navigation.current_workflow,
                             w.navigation.current_subpage, w.results.tabText(w.results.currentIndex()),
                             tuple(s.sessions[k].geometry_revision for k in owners), label, candidate, population,
                             w.graph_window.isVisible(), w.results.dashboard_window.isVisible(), dashboard_filter)

    def can_return(self):
        origin = self.origin
        return bool(origin and self.state.session_revision().project_id == origin.project and all(k in self.state.sessions for k in origin.owners)
                    and self.state.active_session_id in origin.owners and not self.window.interface.presentation.association)

    def return_execution(self):
        if not self.can_return() or self.selection() != (self.origin.modality, self.origin.owners, self.origin.association):
            return None
        return next((item for item in self.association_requirements("matching")
                     if item.action in {"match", "components"}), None)

    def return_to_association(self, *, recalculate=False):
        if not self.can_return() or not self.available() or not self.window._project_idle():
            return
        w, s, origin = self.window, self.state, self.origin
        mode, owners = origin.modality, origin.owners
        pending = self.return_execution() if recalculate else None
        if recalculate and pending is None:
            return
        if mode == 1:
            pair = s.nuclear_pairs.records.get(owners)
            if not pair or pair.association_id != origin.association:
                return
            s.nuclear_pairs.select(*owners)
        elif mode == 2:
            selection = s.multi.records.get((owners[0], tuple(sorted(owners[1:]))))
            if not selection or selection.association_id != origin.association:
                return
            s.multi.select(owners[0], owners[1:])
        elif s.matching_pair.selected_pair_ids != owners or self.selection()[2] != origin.association:
            return
        self.origin = None
        w.show_association_stage(mode, origin.stage)
        if origin.subpage:
            w.navigation.set_subpage(origin.subpage, emit=True)
        self.pending_selection = origin
        self.restore_selection()
        for i in range(w.results.count()):
            if w.results.isTabVisible(i) and w.results.tabText(i) == origin.tab:
                w.results.setCurrentIndex(i)
                break
        if origin.detached_graph and w.results.isTabVisible(w.results.indexOf(w.results.graph_page)):
            w.results.detach_graph()
        if origin.detached_dashboard and w.results.currentWidget() in (w.results.dashboard_page, w.results.nuclear_dashboard_page):
            w.results.toggle_dashboard()
        if pending and pending in self.association_requirements("matching") and self.available():
            self.run_association(pending.action)

    def restore_selection(self):
        origin = self.pending_selection
        if origin is None:
            return
        w, s = self.window, self.state
        self.pending_selection = None
        if (self.project != origin.project or not w.interface.presentation.association
                or w.navigation.current_workflow != origin.stage
                or self.selection() != (origin.modality, origin.owners, origin.association)
                or origin.geometry != tuple(s.sessions[k].geometry_revision for k in origin.owners)):
            return
        if origin.modality == 2:
            explorer = w.multi_panel.explorer
            if w.multi_panel.result is None and w.multi_panel.pool.activeThreadCount():
                self.pending_selection = origin
                return
            controls = [(explorer.reference, origin.object_id), (explorer.population, origin.population),
                        (explorer.objects, origin.candidate)]
        elif origin.modality == 1:
            w.nuclear_panel.dashboard.restore_filter(origin.dashboard_filter)
            explorer = w.nuclear_panel.explorer
            controls = [(explorer.objects, origin.object_id), (explorer.candidates, origin.candidate)]
        else:
            # MatchingDisplay restores its own revision-validated InspectionLocation.
            return
        for control, value in controls:
            index = control.findData(value)
            if value is not None and index >= 0:
                control.setCurrentIndex(index)

    def can_return_to_export(self):
        origin = self.export_origin
        w = self.window
        return bool(origin and origin[0] == self.state.session_revision().project_id and
                    origin[1] in self.state.sessions and (w.navigation.current_workflow != "export" or
                    w.navigation.current_subpage != "scientific_results"))

    def return_to_export(self):
        if not self.can_return_to_export() or not self.available():
            return
        w, s = self.window, self.state
        _, original_owner, analysis, selection = self.export_origin
        mode, owners, association = selection
        if owners and all(k in s.sessions for k in owners):
            if mode == 2 and (owners[0], tuple(sorted(owners[1:]))) in s.multi.records:
                s.multi.select(owners[0], owners[1:])
            elif mode == 1:
                s.nuclear_pairs.select(*owners)
            elif mode == 0 and self.selection() != selection:
                s.multi.open_component(*owners)
        s.multi.modality, s.nuclear_pairs.modality = mode == 2, mode == 1
        if s.active_session_id != original_owner:
            w._select_session(original_owner)
            if s.active_session_id != original_owner:
                return
        self.export_origin = self.origin = None
        w.interface.set_mode(analysis)
        w.open_project_export(category=w.context_panel.export_page.workspace.category)

    def run_association(self, action):
        if action == "components":
            self.window.multi_panel.start()
        else:
            controller = self.window.nuclear_panel if self.state.nuclear_pairs.modality else self.window.matching_display
            controller.execution.start()

    def reveal_matching_action(self, mode):
        w = self.window
        w.toggle_context_action.setChecked(True)
        if mode == 2:
            reveal(w.multi_panel.run)
        elif mode == 1:
            panel = w.nuclear_panel
            reveal(panel.run if panel.run.isEnabled() else panel.selectors["target"])
        else:
            panel = w.context_panel.matching_page
            _, field, _ = panel.threshold_input()
            reveal(field or panel.run)

    def execute(self, scope, item):
        if not self.available() or scope != self.scope() or item not in self.requirements():
            return
        w, s = self.window, self.state
        if not w._project_idle():
            return
        self.executing = True
        try:
            action = item.action
            if (w.navigation.current_workflow == "export" and w.navigation.current_subpage == "scientific_results"
                    and action != "outputs"):
                self.export_origin = (s.session_revision().project_id, s.active_session_id, w.interface.mode, self.selection())
                if item.export_source and item.export_source[0] in {"association", "integrated"} and action == "pair":
                    try:
                        mode, _, record = find_association(s, item.export_source[1])
                    except ValueError:
                        return
                    if mode == 2:
                        s.multi.select(record.reference, record.targets)
                    else:
                        if any(k not in s.sessions for k in record.sessions):
                            return
                        s.multi.open_component(*record.sessions)
                    w.show_association_stage(mode, "matching")
                    self.reveal_matching_action(mode)
                    return

            if action in {"image", "project"}:
                (w.open_image_dialog if action == "image" else w.open_project)()
                return
            if action == "component_settings":
                w.multi_panel.open_pair("matching", target=item.owner)
                self.reveal_matching_action(0)
                return
            if action == "match_settings":
                w.set_workflow("matching")
                self.reveal_matching_action(0)
                return
            if action == "outputs":
                workspace = w.context_panel.export_page.workspace
                w.toggle_context_action.setChecked(True)
                reveal(workspace.category_buttons[workspace.category])
                return
            if action in {"pair", "review", "components", "match"}:
                w.toggle_context_action.setChecked(True)
                w.set_workflow({"pair": "pair_selection", "review": "association_review"}.get(action, "matching"))
                if action in {"match", "components"}:
                    self.run_association(action)
                elif action == "pair":
                    mode, owners, _ = self.selection()
                    if mode == 2:
                        setup = w.multi_panel.setup
                        reveal(setup.open_mode if setup.open_mode.isChecked() else setup.new_mode)
                    else:
                        selectors = w.nuclear_panel.selectors if mode else w.context_panel.matching_page.selectors
                        side = next((i for i, owner in enumerate(owners) if not owner or owner == item.owner), 1)
                        reveal(tuple(selectors.values())[side])
                return
            view = SpatialView.capture(w.embedding.viewer)
            if action not in {"activate", "prepare"}:
                self.remember()
                if w.results.dashboard_window.isVisible():
                    w.results.dashboard_window.close()
            if item.owner and item.owner != s.active_session_id:
                w._select_session(item.owner)
                if s.active_session_id != item.owner:
                    return
            if action == "activate":
                return
            if action == "measure" and w.navigation.current_workflow == "proofreading":
                w.filtering.calculate()
                return
            stage, subpage = {
                "segment": ("segmentation", None), "segmentation_inputs": ("segmentation", None),
                "measure": ("mask_review", "filtering"), "filters": ("mask_review", "filtering"),
                "roi": ("mask_review", "roi_counting"), "count": ("mask_review", "roi_counting"),
                "prepare": ("export", "multichannel_images"), "calibration": ("project", None), "channels": ("project", None),
                "normalize": ("preprocessing", "normalization"), "z": ("preprocessing", "z_correction"),
            }[action]
            w.toggle_context_action.setChecked(True)
            if action == "normalize":
                w.interface.set_profile("Advanced")
            w.set_workflow(stage, transfer_inspection=False)
            if subpage:
                w.navigation.set_subpage(subpage, emit=True)
            review = w.context_panel.mask_review_page
            if action == "roi":
                layer = w.filtering.roi_layer
                if layer is not None and layer in w.embedding.viewer.layers and s.owns_mask_layer(layer):
                    layer.visible = True
                reveal(review.accept_roi_button)
            elif action == "count":
                reveal(review.first_tissue_z)
            elif action == "calibration":
                reveal(w.context_panel.project_page.spacing_fields[0])
            elif action == "channels":
                section = w.context_panel.project_page.sections["channels"]
                section.set_expanded(True)
                reveal(section.header)
            elif action == "prepare":
                reveal(w.context_panel.export_page.image_preparation_panel.preview_button)
            elif action == "filters":
                reveal(review.minimum_volume)
            elif action == "normalize":
                reveal(w.context_panel.preprocessing_page.normalization_calculate_button)
            elif action == "z":
                panel = w.context_panel.preprocessing_page.z_correction_panel
                apply_ready = item.export_source and panel.apply_button.isEnabled()
                reveal(panel.apply_button if apply_ready else panel.calculate_button)
            elif action == "segment":
                reveal(w.context_panel.segmentation_page.execute_button)
            elif action == "segmentation_inputs":
                section = w.context_panel.segmentation_page.input_section
                section.set_expanded(True)
                reveal(section.header)
            elif action == "measure":
                w.filtering.calculate()
            view.restore(w.embedding.viewer)
        finally:
            self.executing = False
            w._refresh_progress()
