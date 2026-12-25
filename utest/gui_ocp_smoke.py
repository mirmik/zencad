#!/usr/bin/env python3
"""Named native-window smoke for the OCP-backed ZenCad viewer."""

from zencad.gui.qt_backend import configure_qt_platform

configure_qt_platform()

from PyQt5 import QtWidgets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


def main():
    application = QtWidgets.QApplication.instance()
    if application is None:
        application = QtWidgets.QApplication([])

    from zencad.gui.display import DisplayWidget
    from zencad.gui.mainwindow import MainWindow
    import zencad
    from zencad.assemble import unit
    from zencad.scene import Scene
    from OCP.RWStl import RWStl
    from zencad.runtime.scene_patch_protocol import SceneObjectPatch, ScenePatch

    scene = Scene()
    interactive = scene.add(zencad.box(10))

    # The embedded viewer binds OCCT in showEvent, after Qt prepares the
    # native window. On Windows a QGLWidget used to preselect an incompatible
    # pixel format here, even though standalone initialization could succeed.
    main_window = MainWindow(restore_gui=False)
    embedded = main_window.display_widget
    try:
        main_window.show()
        application.processEvents()
        assert embedded._display._window.IsMapped()
        embedded.attach_scene(scene)
        embedded.autoscale()
        native_handle = int(embedded.winId())
        main_window.resize(1100, 750)
        main_window.hide()
        main_window.show()
        application.processEvents()
        assert int(embedded.winId()) == native_handle
        embedded.redraw()
        with TemporaryDirectory() as temporary_directory:
            image_path = Path(temporary_directory) / "embedded.png"
            assert embedded.View.Dump(str(image_path))
            assert image_path.stat().st_size > 0
            interactive.relocate(zencad.right(10))
            stl_path = Path(temporary_directory) / "placed.stl"
            with mock.patch.object(
                QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(stl_path), "*.stl")
            ), mock.patch.object(
                QtWidgets.QInputDialog, "getDouble", return_value=(0.1, True)
            ):
                main_window.mStlExport.trigger()
            mesh = RWStl.ReadFile_s(str(stl_path))
            xs = [mesh.Node(i).X() for i in range(1, mesh.NbNodes() + 1)]
            assert (min(xs), max(xs)) == (10, 20)
        assembly = unit(parts=[zencad.box(1)], location=zencad.right(2))
        scene.add(assembly)
        clone = assembly.copy()
        clone.relocate(zencad.up(5))
        clone.set_color(1, 0, 0)
        source, = assembly.dispobjects
        copied, = clone.dispobjects
        assert embedded.Context.IsDisplayed(copied.ais_object)
        assert tuple(source.location().translation()) == (2, 0, 0)
        assert tuple(copied.location().translation()) == (0, 0, 5)
        copied.hide(True)
        assert embedded.Context.IsDisplayed(source.ais_object)
        assert not embedded.Context.IsDisplayed(copied.ais_object)
    finally:
        main_window.close()
        application.processEvents()
    assert embedded._display._closed

    # Use a fresh interactive object after the embedded context is closed.
    scene = Scene()
    interactive = scene.add(zencad.box(10))

    widget = DisplayWidget()
    widget.resize(640, 480)
    widget.show()
    application.processEvents()

    assert widget._display._window.IsMapped()
    from OCP.AIS import AIS_Line
    from OCP.Aspect import Aspect_TOL_DASH, Aspect_TOTP_LEFT_LOWER

    for axis in (widget.x_axis, widget.y_axis, widget.z_axis):
        assert isinstance(axis, AIS_Line)  # Lines have no axis arrowheads.
        assert axis.IsInfinite()
        assert axis.Attributes().LineAspect().Aspect().Type() == Aspect_TOL_DASH
        assert widget.Context.IsDisplayed(axis)
    assert widget.View.Trihedron(False) is not None
    assert widget.View.Trihedron(False).TransformPersistence().Corner2d() == Aspect_TOTP_LEFT_LOWER
    for axis in widget.camera_center_axes:
        assert isinstance(axis.ais_object, AIS_Line)
        assert axis.ais_object.Attributes().LineAspect().Aspect().Type() == Aspect_TOL_DASH
    widget.enable_axis_triedron(False)
    assert not widget.Context.IsDisplayed(widget.x_axis)
    widget.enable_axis_triedron(True)
    assert widget.Context.IsDisplayed(widget.x_axis)
    assert widget.msaa_samples in (0, 2, 4, 8)
    assert (
        widget.View.RenderingParams().NbMsaaSamples
        == widget.msaa_samples
    )
    widget.set_msaa_samples(2)
    assert widget.View.RenderingParams().NbMsaaSamples == 2
    widget.set_msaa_samples(4)
    assert widget.View.RenderingParams().NbMsaaSamples == 4
    widget.attach_scene(scene)
    assert widget.Context.IsDisplayed(interactive.ais_object)
    assert interactive.ais_object.Attributes().FaceBoundaryDraw()

    widget.Context.SetSelected(interactive.ais_object, True)
    assert widget.Context.IsSelected(interactive.ais_object)
    widget.Context.ClearSelected(False)
    widget.set_perspective(True)
    widget.set_perspective(False)
    widget.zoom_factor(1.05)
    widget.View.Pan(2, -2)
    widget.redraw()

    with TemporaryDirectory() as temporary_directory:
        image_path = Path(temporary_directory) / "viewer.png"
        assert widget.View.Dump(str(image_path))
        assert image_path.stat().st_size > 0

    widget.close()
    application.processEvents()
    assert widget._display._closed
    assert widget.close_viewer() is False

    reopened = DisplayWidget(axis_triedron=False)
    assert reopened.View.Trihedron(False) is None
    reopened.resize(320, 240)
    reopened.show()
    application.processEvents()
    assert reopened._display._window.IsMapped()

    from zencad.gui.scene_presenter import ScenePresentationError
    from zencad.runtime.scene_protocol import SceneObjectRecord, SceneSnapshot
    from zencad.scene_draft import SceneDraft

    window_id = int(reopened.winId())
    viewer = reopened.Viewer
    view = reopened.View
    context = reopened.Context

    first_draft = SceneDraft(1)
    first_ref = first_draft.add(zencad.box(5))
    first_ref.relocate(zencad.right(10))
    reopened.apply_snapshot(first_draft.snapshot())
    first_object = reopened.scene_presenter.objects[0].ais_object
    assert context.IsDisplayed(first_object)
    assert abs(reopened._export_shape().center().x - 12.5) < 1e-6
    reopened.apply_scene_patch(ScenePatch(1, 0, 1, (
        SceneObjectPatch(first_ref.object_id, {"transform": {
            "scale": 1, "translation": (30, 0, 0), "rotation": (0, 0, 0, 1),
        }}),
    )))
    with TemporaryDirectory() as directory:
        path = Path(directory) / "moved.brep"
        with mock.patch.object(
            QtWidgets.QFileDialog, "getSaveFileName", return_value=(str(path), "*.brep")
        ):
            reopened.addon_exportbrep()
        assert abs(float(zencad.from_brep(path).center().x) - 32.5) < 1e-6
    reopened.set_scale(3.5)
    camera = reopened.store_location()
    context.SetSelected(first_object, True)

    second_draft = SceneDraft(2)
    second_draft.add(zencad.sphere(3))
    reopened.apply_snapshot(second_draft.snapshot())
    second_object = reopened.scene_presenter.objects[0].ais_object
    assert not context.IsDisplayed(first_object)
    assert context.IsDisplayed(second_object)
    assert context.NbSelected() == 0
    assert reopened.store_location() == camera
    assert int(reopened.winId()) == window_id
    assert reopened.Viewer is viewer
    assert reopened.View is view
    assert reopened.Context is context

    invalid = SceneSnapshot(
        generation=3,
        objects=(SceneObjectRecord("bad", "unsupported", b"bad"),),
    )
    try:
        reopened.apply_snapshot(invalid)
    except ScenePresentationError:
        pass
    else:
        raise AssertionError("invalid snapshot was accepted")
    assert context.IsDisplayed(second_object)
    assert reopened.store_location() == camera

    reopened.close()
    application.processEvents()
    assert reopened._display._closed
    assert reopened.close_viewer() is False
    print("ZenCad OCP viewer smoke: OK")


if __name__ == "__main__":
    main()
