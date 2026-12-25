import os
from pathlib import Path
import threading

from PyQt5 import QtCore, QtWidgets

from zencad.gui.actions import MainWindowActionsMixin
from zencad.gui.calculation_overlay import CalculationOverlay
from zencad.gui.console import ConsoleWidget
from zencad.gui.defaults import (
    DEFAULT_HORIZONTAL_SIZES,
    DEFAULT_VERTICAL_SIZES,
    DEFAULT_WINDOW_SIZE,
    MINIMUM_CONSOLE_HEIGHT,
)
from zencad.gui.editor import CodeEditor
from zencad.gui.example_workspace import ExampleWorkspace
from zencad.gui.file_watcher import FileWatcher
from zencad.gui.info_widget import InfoWidget
from zencad.settings import Settings


class MainWindow(MainWindowActionsMixin, QtWidgets.QMainWindow):
    runner_message = QtCore.pyqtSignal(object)
    scene_patch_ready = QtCore.pyqtSignal()
    camera_action_ready = QtCore.pyqtSignal()

    def __init__(self,
                 title="ZenCad",
                 restore_gui=True,
                 ):
        super().__init__()
        self._persist_gui_state = restore_gui
        self._current_opened = None
        self._presented_path = None
        self._reopen_mode = False
        self._fullscreen = False
        self.view_mode = False
        self._menu_bar_height = None
        self._openlock = QtCore.QMutex(QtCore.QMutex.Recursive)
        self._pending_snapshots = {}
        self._generation_statuses = {}
        self._scene_patch_lock = threading.Lock()
        self._scene_patch_notification_pending = False
        self._scene_patch_bridge_error = None
        self._camera_action_lock = threading.Lock()
        self._camera_action_notification_pending = False
        self._camera_action_bridge_error = None
        self._failed_live_generation = None
        self._example_workspace = ExampleWorkspace(
            Path(__file__).resolve().parents[1] / "examples"
        )

        Settings.restore()
        self.setWindowTitle(title)
        self.setMinimumSize(960, 640)
        self.resize(*DEFAULT_WINDOW_SIZE)
        self.info_widget = InfoWidget()
        self.notifier = FileWatcher(self)
        self.notifier.changed.connect(self.reopen_current)
        self.init_central_widget()
        self._apply_default_layout()
        if restore_gui:
            self.restore_gui_state()

        from zencad.runtime import (
            CameraActionCoalescer,
            RunnerSupervisor,
            ScenePatchCoalescer,
        )

        self.runner_message.connect(
            self._handle_runner_message,
            QtCore.Qt.QueuedConnection,
        )
        self.scene_patch_ready.connect(
            self._apply_pending_scene_patch,
            QtCore.Qt.QueuedConnection,
        )
        self.camera_action_ready.connect(
            self._apply_pending_camera_action,
            QtCore.Qt.QueuedConnection,
        )
        self._runner_supervisor = RunnerSupervisor(
            on_message=self._queue_runner_message,
            record_scene_patches=False,
        )
        self._scene_patch_coalescer = ScenePatchCoalescer()
        self._camera_action_coalescer = CameraActionCoalescer()
        self.display_widget.set_input_event_sink(self._forward_input_event)
        self.display_widget.set_viewer_event_sink(self._handle_viewer_event)
        self.create_actions()
        self.create_menus()
        self._sync_layout_actions()

    def init_central_widget(self):
        from zencad.gui.display import DisplayWidget

        self.central = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(self.central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.hsplitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal, self.central)
        self.texteditor = CodeEditor()
        self.vsplitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.hsplitter.addWidget(self.texteditor)
        self.hsplitter.addWidget(self.vsplitter)
        self.hsplitter.setStretchFactor(0, 2)
        self.hsplitter.setStretchFactor(1, 3)

        layout.addWidget(self.hsplitter, 1)
        layout.addWidget(self.info_widget, 0)
        self.setCentralWidget(self.central)

        self.console = ConsoleWidget()
        self.vsplitter.addWidget(self.console)

        # Give the child a complete, non-empty parent hierarchy before its
        # first showEvent binds OCCT to the final native Qt window. The console
        # gives the splitter a valid initial extent.
        self.display_widget = DisplayWidget(parent=self.vsplitter)
        self.vsplitter.insertWidget(0, self.display_widget)
        self.calculation_overlay = CalculationOverlay(self.display_widget)
        self.vsplitter.setStretchFactor(0, 4)
        self.vsplitter.setStretchFactor(1, 1)
        self.vsplitter.setCollapsible(0, False)
        self.vsplitter.setCollapsible(1, False)
        self.console.setMinimumHeight(MINIMUM_CONSOLE_HEIGHT)

    def _apply_default_layout(self):
        self.hsplitter.setSizes(list(DEFAULT_HORIZONTAL_SIZES))
        self.vsplitter.setSizes(list(DEFAULT_VERTICAL_SIZES))

    @staticmethod
    def _splitter_sizes(value, expected):
        if not isinstance(value, (list, tuple)) or len(value) < expected:
            return None
        try:
            values = [max(0, int(item)) for item in value]
        except (TypeError, ValueError):
            return None
        if expected == 2 and len(values) > 2:
            values = [values[0], values[-1]]
        return values[:expected]

    def restore_gui_state(self):
        geometry = Settings.get(["memory", "wsize"])
        if isinstance(geometry, QtCore.QRect) and geometry.isValid():
            self.setGeometry(geometry)
        elif isinstance(geometry, (list, tuple)) and len(geometry) == 4:
            try:
                self.setGeometry(*(int(item) for item in geometry))
            except (TypeError, ValueError):
                pass

        horizontal = self._splitter_sizes(
            Settings.get(["memory", "hsplitter_position"]), 2
        )
        vertical = self._splitter_sizes(
            Settings.get(["memory", "vsplitter_position"]), 2
        )
        if horizontal and all(horizontal):
            self.hsplitter.setSizes(horizontal)
        if vertical:
            self.vsplitter.setSizes(vertical)

        editor_hidden = bool(Settings.get(["memory", "texteditor_hidden"]))
        console_hidden = bool(Settings.get(["memory", "console_hidden"]))
        self.texteditor.setHidden(editor_hidden)
        self.console.setHidden(console_hidden)
        if not console_hidden:
            self.ensure_console_visible()

    def store_gui_state(self):
        Settings.set(["memory", "wsize"], self.geometry())
        Settings.set(["memory", "hsplitter_position"], self.hsplitter.sizes())
        Settings.set(["memory", "vsplitter_position"], self.vsplitter.sizes())
        Settings.set(
            ["memory", "texteditor_hidden"], self.texteditor.isHidden()
        )
        Settings.set(["memory", "console_hidden"], self.console.isHidden())
        Settings.store()

    def ensure_console_visible(self):
        if self.console.isHidden():
            return
        viewer_size, console_size = self.vsplitter.sizes()
        if console_size >= MINIMUM_CONSOLE_HEIGHT:
            return
        total = max(
            viewer_size + console_size,
            sum(DEFAULT_VERTICAL_SIZES),
        )
        console_size = max(MINIMUM_CONSOLE_HEIGHT, int(total * 0.24))
        self.vsplitter.setSizes([total - console_size, console_size])

    def _sync_layout_actions(self):
        for action, checked in (
            (self.mHideEditor, self.texteditor.isHidden()),
            (self.mHideConsole, self.console.isHidden()),
        ):
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)

    def current_opened(self):
        return self._current_opened

    def reopen_current(self):
        if self._current_opened is None:
            return None
        try:
            if self.texteditor.document().isModified() and self.texteditor.changed_on_disk():
                self.statusBar().showMessage("File changed on disk. Unsaved edits kept.")
                return None
            self.texteditor.reopen()
        except (OSError, UnicodeError) as error:
            self.statusBar().showMessage(f"Cannot reload script: {error}")
            return None
        return self.open(self._current_opened, update_texteditor=False)

    def open(self, openpath, update_texteditor=True, *, confirmed=False):
        if update_texteditor:
            if not confirmed and not self.confirm_leave_editor():
                return None
            try:
                self.texteditor.open(openpath)
            except (OSError, UnicodeError) as error:
                QtWidgets.QMessageBox.warning(self, "Open file", str(error))
                return None
        self._openlock.lock()
        try:
            self._reopen_mode = openpath == self._current_opened
            self._current_opened = openpath
            self.notifier.clear()
            self.notifier.add_target(openpath)
            self.console.clear()
            example_path = self._example_workspace.relative_path(openpath)
            if example_path is None:
                self.setWindowTitle(openpath)
                self.openStartEvent(openpath)
            else:
                self.setWindowTitle(
                    "{} — editable example copy — ZenCad".format(example_path)
                )
            self.enable_display_changed_mode(reset=True)
            try:
                generation = self._runner_supervisor.start(openpath)
            except Exception:
                self.calculation_overlay.finish()
                raise
            self._pending_snapshots.clear()
            self._generation_statuses.clear()
            with self._scene_patch_lock:
                self._scene_patch_coalescer.clear()
                self._scene_patch_notification_pending = False
                self._scene_patch_bridge_error = None
            with self._camera_action_lock:
                self._camera_action_coalescer.clear()
                self._camera_action_notification_pending = False
                self._camera_action_bridge_error = None
            self.display_widget.reset_camera_actions()
            self._failed_live_generation = None
            return generation
        finally:
            self._openlock.unlock()

    def enable_display_changed_mode(self, reset=False):
        self.statusBar().showMessage("Calculating scene…")
        if reset or not self.calculation_overlay.active:
            self.calculation_overlay.begin(
                capture_background=self._reopen_mode,
            )

    def _queue_runner_message(self, message):
        """Coalesce patches before they can fill the queued Qt event stream."""
        if message.message_type not in {"scene_patch", "camera_action"}:
            self.runner_message.emit(message)
            return
        if message.message_type == "camera_action":
            should_notify = False
            with self._camera_action_lock:
                if (
                    message.generation
                    != self._runner_supervisor.current_generation
                ):
                    return
                try:
                    self._camera_action_coalescer.push(message.camera_action)
                except Exception as exception:
                    self._camera_action_bridge_error = exception
                    self._camera_action_coalescer.clear()
                if not self._camera_action_notification_pending:
                    self._camera_action_notification_pending = True
                    should_notify = True
            if should_notify:
                self.camera_action_ready.emit()
            return
        should_notify = False
        with self._scene_patch_lock:
            if (
                message.generation
                != self._runner_supervisor.current_generation
            ):
                return
            try:
                self._scene_patch_coalescer.push(message.scene_patch)
            except Exception as exception:
                self._scene_patch_bridge_error = exception
                self._scene_patch_coalescer.clear()
            if not self._scene_patch_notification_pending:
                self._scene_patch_notification_pending = True
                should_notify = True
        if should_notify:
            self.scene_patch_ready.emit()

    def _forward_input_event(self, message_type, data):
        try:
            return self._runner_supervisor.send_input(message_type, data)
        except Exception:
            import traceback

            self.console.write(traceback.format_exc())
            self._fail_live_scene("Input transport failed")
            return False

    def _handle_viewer_event(self, event_type, data):
        if event_type in {"qmarker", "wmarker"}:
            self.info_widget.set_marker_data(
                event_type[0], data["x"], data["y"], data["z"]
            )
        elif event_type == "trackinfo":
            self.info_widget.set_tracking_info(data)

    def _progress_text(self, payload):
        if payload.get("phase"):
            return "Calculating scene: {}".format(payload["phase"])
        if payload.get("subcmd") == "progress":
            return "Calculating scene: load {}, evaluate {}".format(
                payload.get("toload", "?"), payload.get("toeval", "?")
            )
        if payload.get("subcmd") == "newtree":
            return "Calculating scene: {} objects".format(
                payload.get("len", "?")
            )
        return "Calculating scene…"

    def _apply_snapshot(self, snapshot, scene_revision=0):
        path = os.path.normcase(os.path.realpath(self._current_opened))
        self.display_widget.apply_snapshot(
            snapshot,
            scene_revision=scene_revision,
            reset_camera=path != self._presented_path,
        )
        # Remember only successful presentations: a failed first run of a new
        # file must still reset the camera when it is fixed and rerun.
        self._presented_path = path

    @QtCore.pyqtSlot(object)
    def _handle_runner_message(self, message):
        message_type = message.message_type
        generation = message.generation
        if generation != self._runner_supervisor.current_generation:
            # A callback can already be queued in Qt when a new generation is
            # started.  Recheck freshness on the GUI side before staging or
            # committing anything.
            return
        if (
            generation == self._failed_live_generation
            and message_type in {
                "scene", "ready", "scene_patch", "camera_action"
            }
        ):
            return

        if message_type == "run":
            self.enable_display_changed_mode()
        elif message_type == "progress":
            self.statusBar().showMessage(self._progress_text(message.payload))
            self.calculation_overlay.update_progress(message.payload)
        elif message_type == "output":
            self.console.write(message.payload.get("text", ""))
        elif message_type == "scene":
            self._pending_snapshots[generation] = message.snapshot
            self.calculation_overlay.set_phase("Preparing scene…")
        elif message_type == "ready":
            snapshot = self._pending_snapshots.get(generation)
            if snapshot is None:
                self._fail_live_scene(
                    "Runner became ready without an initial scene"
                )
                return
            if not message.payload.get("animated"):
                self.statusBar().showMessage("Finalizing scene…")
                self.calculation_overlay.set_phase("Finalizing scene…")
                return
            self._pending_snapshots.pop(generation, None)
            try:
                self._apply_snapshot(
                    snapshot,
                    scene_revision=message.payload.get("scene_revision", 0),
                )
            except Exception:
                import traceback

                self.console.write(traceback.format_exc())
                self._fail_live_scene("Scene presentation failed")
                return
            self.statusBar().showMessage("Animation running")
            self.calculation_overlay.finish()
        elif message_type == "error":
            self._apply_pending_scene_patch()
            self._apply_pending_camera_action()
            details = message.payload.get("traceback")
            if not details:
                details = "{}: {}\n".format(
                    message.payload.get("exception_type", "RunnerError"),
                    message.payload.get("message", ""),
                )
            self.console.write(details)
            if (
                self.display_widget.scene_presenter.committed_generation
                == generation
            ):
                self.statusBar().showMessage("Animation failed; last frame retained")
            else:
                self.statusBar().showMessage("Scene calculation failed")
        elif message_type == "finished":
            status = message.payload.get("status")
            snapshot = self._pending_snapshots.pop(generation, None)
            if status == "success" and snapshot is not None:
                try:
                    self._apply_snapshot(snapshot)
                except Exception:
                    import traceback

                    self.console.write(traceback.format_exc())
                    self.statusBar().showMessage("Scene presentation failed")
                else:
                    self.statusBar().showMessage("Scene ready", 2000)
            elif (
                status == "success"
                and self.display_widget.scene_presenter.committed_generation
                == generation
            ):
                self.statusBar().showMessage("Scene ready", 2000)
            elif status == "success":
                self.statusBar().showMessage("Script produced no scene", 3000)
            elif (
                status == "cancelled"
                and generation != self._failed_live_generation
            ):
                self.statusBar().showMessage("Scene calculation cancelled", 2000)
            self._generation_statuses[generation] = status
            self.calculation_overlay.finish()

    @QtCore.pyqtSlot()
    def _apply_pending_scene_patch(self):
        with self._scene_patch_lock:
            error = self._scene_patch_bridge_error
            self._scene_patch_bridge_error = None
            patch = self._scene_patch_coalescer.drain()
            self._scene_patch_notification_pending = False
        if error is not None:
            self.console.write(
                "{}: {}\n".format(type(error).__name__, error)
            )
            self._fail_live_scene("Invalid ScenePatch")
            return
        if patch is None:
            return
        if patch.generation != self._runner_supervisor.current_generation:
            return
        try:
            self.display_widget.apply_scene_patch(patch)
        except Exception:
            import traceback

            self.console.write(traceback.format_exc())
            self._fail_live_scene("ScenePatch presentation failed")

    @QtCore.pyqtSlot()
    def _apply_pending_camera_action(self):
        with self._camera_action_lock:
            error = self._camera_action_bridge_error
            self._camera_action_bridge_error = None
            action = self._camera_action_coalescer.drain()
            self._camera_action_notification_pending = False
        if error is not None:
            self.console.write(
                "{}: {}\n".format(type(error).__name__, error)
            )
            self._fail_live_scene("Invalid CameraAction")
            return
        if action is None:
            return
        if action.generation != self._runner_supervisor.current_generation:
            return
        try:
            self.display_widget.apply_camera_action(action)
        except Exception:
            import traceback

            self.console.write(traceback.format_exc())
            self._fail_live_scene("CameraAction presentation failed")

    def _fail_live_scene(self, message):
        self._failed_live_generation = self._runner_supervisor.current_generation
        with self._scene_patch_lock:
            self._scene_patch_coalescer.clear()
            self._scene_patch_notification_pending = False
            self._scene_patch_bridge_error = None
        with self._camera_action_lock:
            self._camera_action_coalescer.clear()
            self._camera_action_notification_pending = False
            self._camera_action_bridge_error = None
        self.display_widget.reset_camera_actions()
        self.statusBar().showMessage(message)
        self.calculation_overlay.finish()
        self._runner_supervisor.cancel_current()

    def closeEvent(self, event):
        if not self.confirm_leave_editor():
            event.ignore()
            return
        if self._persist_gui_state:
            self.store_gui_state()
        self._runner_supervisor.shutdown()
        self.notifier.stop()
        self.console.restore_stdout()
        self.display_widget.close_viewer()
        self._example_workspace.cleanup()
        super().closeEvent(event)
