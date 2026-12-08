"""Qt worker boundary for the authoritative legacy Cellpose stage."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from time import perf_counter
import traceback

import numpy as np
from qtpy.QtCore import QObject, QThread, QTimer, Signal, Slot

from .cellpose_models import read_model_catalog
from .geometry_edit import effective_masks, previous_reviewed_ids, retained_geometry
from .runtime import execute_stage
from .scientific_input import capture_scientific_input, prepare_captured_scientific_input
from .segmentation_panel import EMPTY_RESULT_MESSAGE, STOPPING_MESSAGE


class _SegmentationInterrupted(Exception):
    pass


def _check_interruption(*_hook_args):
    if QThread.currentThread().isInterruptionRequested():
        raise _SegmentationInterrupted


def _worker_model_class(cellpose_model, synchronize_device):
    """Add checkpoints to this job's model without changing Cellpose globally."""
    def batch_finished(*_hook_args):
        # The forward has submitted its kernels. Cellpose next copies the output
        # to the CPU. Observe Stop after the outstanding device work has drained.
        synchronize_device()
        _check_interruption()

    class WorkerModel(cellpose_model):
        def eval(self, *args, **kwargs):
            _check_interruption()
            return super().eval(*args, **kwargs)

        def _run_net(self, *args, **kwargs):
            _check_interruption()
            # Cellpose 4 calls net(X) once per tile batch in all three orientations.
            with (
                self.net.register_forward_pre_hook(_check_interruption),
                self.net.register_forward_hook(batch_finished),
            ):
                result = super()._run_net(*args, **kwargs)
            _check_interruption()
            return result

        def _compute_masks(self, *args, **kwargs):
            _check_interruption()
            result = super()._compute_masks(*args, **kwargs)
            _check_interruption()
            return result

    return WorkerModel


def execute_cellpose_stage(scientific_input, progress=print):
    """Inject lazy dependencies and run the shared Cellpose segmentation stage."""
    progress("Initializing PyTorch and Cellpose backend…")
    try:
        import cellpose
        import torch
        from cellpose import io, models
    except ImportError as error:
        raise RuntimeError(
            "Cellpose execution requires PyTorch and Cellpose in this environment."
        ) from error

    namespace = dict(scientific_input.namespace)
    model_name = namespace["MODEL_NAME"]
    catalog = read_model_catalog(models, getattr(cellpose, "version", None), selected=model_name)
    availability = catalog.lookup(model_name)
    if not availability.available:
        raise ValueError(f"{availability.description}: {model_name}")
    namespace.update(
        torch=torch,
        io=io,
        models=models,
        wrap_cellpose_model=_worker_model_class,
        np=np,
        ALLOW_EMPTY_CELLPOSE_RESULT=True,
        perf_counter=perf_counter,
        print=lambda *args, **kwargs: progress(" ".join(str(item) for item in args)),
    )
    progress("Loading model and running the existing Cellpose segmentation stage…")
    try:
        execute_stage(namespace, "segment")
        progress("Validating segmentation results and finalizing application state…")
        return _stage_result(namespace, scientific_input)
    finally:
        # The executed stage defines functions whose globals point back here.
        # Release the model and temporary volumes on success, failure and Stop.
        namespace.clear()


def _stage_result(namespace, scientific_input):
    masks = np.asarray(namespace["masks"])
    masks.setflags(write=False)
    model_input = np.asarray(namespace["model_input_volume"]).view()
    model_input.setflags(write=False)
    return {
        "masks": masks,
        "mask_shape": tuple(int(value) for value in masks.shape),
        "object_count": int(len(namespace["detected_labels"])),
        "maximum_label_id": int(masks.max()),
        "segmentation_channel": namespace["SEGMENTATION_CHANNEL"],
        "model_name": namespace["MODEL_NAME"],
        "model_path": str(namespace["model"].pretrained_model),
        "device": str(namespace["DEVICE"]),
        "device_type": str(namespace["DEVICE"].type),
        "parameters": deepcopy(namespace["eval_parameters"]),
        "input_provenance": deepcopy(scientific_input.provenance),
        "z_corrections": deepcopy(namespace["Z_CORRECTIONS"]),
        "z_correction_reports": deepcopy(namespace["z_correction_reports"]),
        "cellpose_normalize": deepcopy(namespace["CELLPOSE_NORMALIZE"]),
        "model_load_seconds": namespace["CELLPOSE_MODEL_LOAD_SECONDS"],
        "evaluation_seconds": namespace["CELLPOSE_EVAL_SECONDS"],
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_3d_probs": namespace.get("raw_3d_probs"),
        # Retain the exact inference-domain view for QC without reloading or
        # repeating Z correction. This is not a copy or display-adjusted data.
        "model_input_volume": model_input,
    }


class SegmentationWorker(QObject):
    progress = Signal(object, str)
    succeeded = Signal(object, object)
    failed = Signal(object, str)
    finished = Signal()

    def __init__(self, job, runner=execute_cellpose_stage):
        super().__init__()
        self.job = job
        self.runner = runner

    def _progress(self, message):
        _check_interruption()
        self.progress.emit(self.job, message)

    @Slot()
    def run(self):
        try:
            self._progress("Validating and preparing the in-memory scientific input…")
            scientific_input = prepare_captured_scientific_input(self.job)
            _check_interruption()
            result = dict(
                self.runner(scientific_input, self._progress),
                scientific_config=self.job.config(),
                session_id=self.job.owner.session_id,
                scientific_role=self.job.scientific_role,
                source_channel_index=self.job.channel_index,
                input_revision=self.job.owner.input_revision,
                geometry_revision=self.job.owner.geometry_revision + 1,
                normalization_provenance=self.job.normalization_report,
            )
            _check_interruption()
        except _SegmentationInterrupted:
            pass
        except Exception:
            self.failed.emit(self.job, traceback.format_exc())
        else:
            self.succeeded.emit(self.job, result)
        finally:
            self.finished.emit()


class SegmentationController(QObject):
    status_changed = Signal(str)

    def __init__(
        self, viewer, project_state, panel, conflict_widgets=(),
        conflict_operations=(), parent=None, runner=execute_cellpose_stage,
    ):
        super().__init__(parent)
        self.viewer = viewer
        self.project_state = project_state
        self.panel = panel
        self.conflict_widgets = tuple(conflict_widgets)
        self.conflict_operations = tuple(conflict_operations)
        self.runner = runner
        self._thread = None
        self._worker = None
        self._job = None
        self._stop_requested = False
        self._result_layer = None
        self._edited_layer = None
        self._before_layer = None
        self._started = None
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._update_elapsed)
        self._availability_timer = QTimer(self)
        self._availability_timer.setInterval(250)
        self._availability_timer.timeout.connect(self._update_availability)
        self._availability_timer.start()
        self._conflict_enabled = ()
        panel.run_requested.connect(self.run)
        panel.stop_requested.connect(self.stop)
        panel.configuration_changed.connect(self._configuration_changed)
        project_state.segmentation_result_changed.connect(self._sync_result_layer)
        project_state.sessions_changed.connect(self._refresh_result_layer_name)

    @property
    def busy(self) -> bool:
        return self._thread is not None

    @property
    def result_layer(self):
        layer = self._result_layer
        return layer if layer is not None and layer in self.viewer.layers else None

    def run(self) -> bool:
        if self.busy:
            if not self._stop_requested:
                self._status("Cellpose segmentation is already running.")
            return False
        self._update_availability()
        if any(operation.busy for operation in self.conflict_operations):
            self._status("Wait for the active project operation before segmentation.")
            return False
        try:
            if self.panel.model_selector.unavailable:
                raise ValueError(self.panel.model_selector.unavailable)
            config = self.panel.scientific_config()
            job = capture_scientific_input(self.project_state, config)
        except (TypeError, ValueError) as error:
            self._status(f"Segmentation input is not ready: {error}")
            return False

        worker = SegmentationWorker(job, self.runner)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._progress)
        worker.succeeded.connect(self._succeeded)
        worker.failed.connect(self._worker_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(self._finished)
        thread.finished.connect(thread.deleteLater)
        self._worker = worker
        self._job = job
        self._thread = thread
        self._started = perf_counter()
        self.panel.execution_log.clear()
        self.panel.set_execution_running(True)
        self._conflict_enabled = tuple(
            widget.isEnabled() for widget in self.conflict_widgets
        )
        for widget in self.conflict_widgets:
            widget.setEnabled(False)
        self._timer.start()
        self._status(
            f"Starting {config['MODEL_NAME']} on {config['PROCESSING_DEVICE']} "
            f"({'3D' if config['CELLPOSE_DO_3D'] else '2D + stitching'})…"
        )
        thread.start()
        return True

    def stop(self) -> bool:
        if not self.busy or self._job is None or self._stop_requested:
            return False
        # Gate already queued results before asking the worker to stop at a boundary.
        self._stop_requested = True
        self._thread.requestInterruption()
        self.panel.set_execution_stopping()
        self._status(STOPPING_MESSAGE)
        return True

    @Slot(object, str)
    def _progress(self, job, message: str) -> None:
        if (job is self._job and not self._stop_requested
                and job.owner == self.project_state.session_revision()):
            self._status(message)

    def _configuration_changed(self) -> None:
        result = self.project_state.segmentation_result
        if result is None or not self.project_state.segmentation_is_current:
            return
        executed = result.get("scientific_config")
        try:
            pending = executed is None or self.panel.scientific_config() != executed
        except (TypeError, ValueError):
            pending = True
        if not pending:
            self.panel.set_execution_status(self.panel.completed_execution_summary(result), append=False)
            return
        message = (
            "Segmentation parameters modified. Existing masks remain available. "
            "Run Segmentation again to apply the new settings."
        )
        self.panel.set_execution_status(message, append=False)
        self.status_changed.emit(message)

    @Slot(object, object)
    def _succeeded(self, job, result) -> None:
        if job is not self._job or self._stop_requested:
            return
        self._job = None
        self.panel.stop_button.setEnabled(False)
        if job.owner != self.project_state.session_revision():
            self._status("Segmentation discarded because the project or scientific inputs changed.")
            return
        try:
            provenance = job.provenance()
            if (result.get("input_provenance") != provenance
                    or result.get("segmentation_channel") != provenance["segmentation_channel"]):
                raise ValueError("Segmentation provenance does not match the captured input.")
            expected = provenance["working_shape_czyx"][1:]
            if (tuple(result.get("mask_shape", ())) != expected
                    or np.shape(result.get("masks")) != expected):
                raise ValueError(
                    f"Segmentation mask shape {result.get('mask_shape')} does not "
                    f"match {expected}."
                )
            count = result["object_count"]
            if type(count) is not int or count < 0:
                raise ValueError("The segmentation object count is invalid.")
            message = (f"Segmentation complete: {count:,} objects on {result['device']}."
                       if count else EMPTY_RESULT_MESSAGE)
            self.project_state.set_segmentation_result(result)
        except (KeyError, TypeError, ValueError) as error:
            self._failed(f"Invalid segmentation result: {error}")
            return
        self._status(message)

    @Slot(object, str)
    def _worker_failed(self, job, traceback_text: str) -> None:
        if job is not self._job or self._stop_requested:
            return
        self._job = None
        self.panel.stop_button.setEnabled(False)
        if job.owner != self.project_state.session_revision():
            self._status("Segmentation discarded because the project or scientific inputs changed.")
            return
        self._failed(traceback_text)

    def _failed(self, traceback_text: str) -> None:
        message = str(traceback_text).strip()
        final_line = message.splitlines()[-1] if message else "Unknown error"
        self.panel.set_execution_status(f"Segmentation failed: {final_line}")
        self.panel.execution_log.appendPlainText(message)
        self.status_changed.emit(f"Segmentation failed: {final_line}")

    @Slot()
    def _finished(self) -> None:
        stopped = (self._stop_requested and self._job is not None
                   and self._job.owner == self.project_state.session_revision())
        self._timer.stop()
        self._update_elapsed()
        self._thread = None
        self._worker = None
        self._job = None
        self._stop_requested = False
        self._started = None
        for widget, enabled in zip(
            self.conflict_widgets, self._conflict_enabled, strict=True
        ):
            widget.setEnabled(enabled)
        self._conflict_enabled = ()
        self.panel.set_execution_running(False)
        if stopped:
            self._status("Segmentation canceled.")

    def _update_elapsed(self) -> None:
        if self._started is not None:
            self.panel.set_elapsed(perf_counter() - self._started)

    def _update_availability(self) -> None:
        self.panel.set_external_busy(
            any(operation.busy for operation in self.conflict_operations)
        )

    def _sync_result_layer(self, result, current: bool) -> None:
        if result is None:
            self.clear_project()
            return
        state = self.project_state
        provenance = result.get("input_provenance") or {}
        display_outdated = (
            self.result_layer is None and state.working_dataset is not None
            and provenance.get("source_path") == str(state.working_dataset.source_path)
            and provenance.get("source_series") == state.working_dataset.series_index
            and provenance.get("working_shape_czyx") == state.working_dataset.standardized_shape
            and provenance.get("working_offset_yx") == state.working_offset_yx
            and provenance.get("voxel_spacing_zyx_um") == state.voxel_spacing_zyx_um
            and np.shape(result["masks"]) == state.working_dataset.standardized_shape[1:]
        )
        if current or display_outdated:
            self._clear_comparisons()
            if self.result_layer is not None and self.result_layer.data is result["masks"]:
                self.result_layer.metadata.update(state.mask_layer_metadata())
                self.result_layer.name = self._result_layer_name(current)
            else:
                self.clear_project()
                spacing = tuple(state.voxel_spacing_zyx_um)
                offset_y, offset_x = state.working_offset_yx
                self._result_layer = self.viewer.add_labels(
                    result["masks"], name=self._result_layer_name(current), scale=spacing, opacity=.45, units=("µm",) * 3,
                    translate=(0.0, offset_y * spacing[1], offset_x * spacing[2]),
                    metadata={**state.mask_layer_metadata(), "nucytoseg_raw_segmentation": True,
                              "session_display_name": state.active_session.display_name},
                )
                self._result_layer.editable = False
            display = state.active_session.display_state
            mode = display.get("mode")
            for role in ("before", "edited"):
                if (mode == role or (mode == "selected" and display.get("selected_layer") == role)
                        or (mode == "custom" and display.get(role, {}).get("visible"))):
                    self.ensure_comparison(role)
        elif self._result_layer is not None and self._result_layer in self.viewer.layers:
            self._result_layer.name = self._result_layer_name(current)

    def _result_layer_name(self, current: bool) -> str:
        session = self.project_state.active_session
        name = "Raw Cellpose masks"
        if (session.session_id, session.display_name) != ("nuclear", "Nuclear"):
            name = f"{session.display_name} · {name}"
        return name if current else f"{name} — outdated"

    def _refresh_result_layer_name(self) -> None:
        layer = self.result_layer
        state = self.project_state
        if not state.owns_mask_layer(layer):
            return
        display_name = state.active_session.display_name
        if layer.metadata.get("session_display_name") != display_name:
            layer.metadata["session_display_name"] = display_name
            layer.name = self._result_layer_name(state.segmentation_is_current)

    def ensure_comparison(self, role):
        state = self.project_state
        result = state.segmentation_result or {}
        masks = result.get("edited_masks")
        if masks is None or self.result_layer is None:
            return
        if role == "edited":
            if self._edited_layer in self.viewer.layers:
                return
            data = effective_masks(result)
            title = "Complete Committed Geometry (Diagnostic)"
            metadata = {"nucytoseg_edited_segmentation": True}
        else:
            history = result.get("edit_history", ())
            if not history or self._before_layer in self.viewer.layers:
                return
            record = history[-1]
            ids = previous_reviewed_ids(record)
            if ids is None:
                return
            # Reverse the delta and project onto the selection at the source revision.
            data = retained_geometry(masks, ids)
            data.setflags(write=True)
            before = record["before"]
            data.flat[record["indexes"]] = np.where(np.isin(before, np.asarray(ids, dtype=masks.dtype)), before, 0)
            data.setflags(write=False)
            title = "Filtered — Before Editing (Historical)"
            metadata = {"nucytoseg_before_editing": True, "source_geometry_revision": record["source_revision"]}
        layer = self.viewer.add_labels(
            data, name=f"{state.active_session.display_name} · {title}", visible=False, opacity=.45,
            scale=self.result_layer.scale, translate=self.result_layer.translate, units=self.result_layer.units,
            metadata={**state.mask_layer_metadata(), **metadata},
        )
        layer.editable = False
        if role == "edited":
            self._edited_layer = layer
        else:
            self._before_layer = layer

    def release_hidden_comparisons(self):
        for attr in ("_edited_layer", "_before_layer"):
            layer = getattr(self, attr)
            if layer is not None and not layer.visible:
                if layer in self.viewer.layers:
                    self.viewer.layers.remove(layer)
                setattr(self, attr, None)

    def _clear_comparisons(self):
        for layer in (self._edited_layer, self._before_layer):
            if layer is not None and layer in self.viewer.layers:
                self.viewer.layers.remove(layer)
        self._edited_layer = self._before_layer = None

    def clear_project(self) -> None:
        self._clear_comparisons()
        if self._result_layer is not None and self._result_layer in self.viewer.layers:
            self.viewer.layers.remove(self._result_layer)
        self._result_layer = None

    def _status(self, message: str) -> None:
        self.panel.set_execution_status(message)
        self.status_changed.emit(str(message))

    def dispose(self) -> None:
        self._timer.stop()
        self._availability_timer.stop()
        self.clear_project()
        self.panel.run_requested.disconnect(self.run)
        self.panel.stop_requested.disconnect(self.stop)
        self.panel.configuration_changed.disconnect(self._configuration_changed)
        self.project_state.sessions_changed.disconnect(self._refresh_result_layer_name)
        self.project_state.segmentation_result_changed.disconnect(
            self._sync_result_layer
        )
