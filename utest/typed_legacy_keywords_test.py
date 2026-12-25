"""Public 1.1 keyword calls must build the same geometry as positional calls."""

import math
import unittest
from unittest.mock import patch

from evalcache.v2 import EvaluationEventKind, EvaluationMode, MemoryCacheStore

import zencad as z
from zencad import geom
from zencad.operation import using_context


class LegacyGeometryKeywordsTest(unittest.TestCase):
    def assertSameShape(self, actual, expected):
        self.assertIs(type(actual), type(expected))
        self.assertIs(actual.context, expected.context)
        self.assertEqual(actual.native().ShapeType(), expected.native().ShapeType())
        self.assertEqual(len(actual.edges()), len(expected.edges()))
        self.assertAlmostEqual(float(actual.mass()), float(expected.mass()), places=6)
        for corner in ("minimum", "maximum"):
            for a, b in zip(
                getattr(actual.bbox(), corner).value(),
                getattr(expected.bbox(), corner).value(),
            ):
                self.assertAlmostEqual(a, b, places=6)

    def test_curves_faces_and_shells(self):
        for mode in EvaluationMode:
            with (
                self.subTest(mode=mode),
                using_context(geom.Context(mode=mode, cache=False)),
            ):
                points = [(0, 0), (3, 0), (3, 2), (0, 2)]
                edge = z.segment(a=points[0], b=points[1])
                self.assertSameShape(edge, z.segment(*points[:2]))
                self.assertSameShape(z.segment(points[0], b=points[1]), edge)
                line = z.line(pnt=(1, 2), dir=(1, 0))
                self.assertSameShape(
                    z.make_edge(crv=line, interval=(0, 3)),
                    z.make_edge(z.line((1, 2), (1, 0)), (0, 3)),
                )
                self.assertSameShape(z.bezier(poles=points), z.bezier(points))
                self.assertSameShape(
                    z.circle_arc(p1=(0, 0), p2=(1, 1), p3=(2, 0)),
                    z.circle_arc((0, 0), (1, 1), (2, 0)),
                )
                self.assertSameShape(
                    z.circle(radius=3, wire=True), z.circle(3, wire=True)
                )
                wire = z.polysegment(pnts=points, closed=True)
                self.assertSameShape(wire, z.polysegment(points, closed=True))
                face = z.polygon(pnts=points)
                self.assertSameShape(face, z.polygon(points))
                self.assertSameShape(z.fill(shp=wire), z.fill(wire))
                self.assertSameShape(z.fix_face(shp=face), z.fix_face(face))
                self.assertSameShape(
                    z.ruled(a=edge, b=edge.up(4)), z.ruled(edge, edge.up(4))
                )
                parts = (edge, z.segment((3, 0), (3, 2)))
                self.assertSameShape(z.sew(lst=parts, sort=False), z.sew(parts, False))
                mesh = z.triangulate(shp=face, deflection=0.1)
                self.assertEqual(mesh.triangles, z.triangulate(face, 0.1).triangles)
                body = z.box(3)
                shell = body.shells()[0]
                self.assertSameShape(
                    z.make_solid(shells=[shell]), z.make_solid([shell])
                )
                self.assertSameShape(z.fill3d(shp=shell), z.fill3d(shell))
                faces = list(body.faces())
                self.assertSameShape(z.make_shell(vec=faces), z.make_shell(faces))

    def test_booleans_modeling_and_sweeps(self):
        for mode in EvaluationMode:
            with (
                self.subTest(mode=mode),
                using_context(geom.Context(mode=mode, cache=False)),
            ):
                body = z.box(4)
                pair = [body, body.right(1)]
                for operation in (z.union, z.intersect, z.difference):
                    with self.subTest(operation=operation.__name__):
                        self.assertSameShape(operation(lst=pair), operation(*pair))
                self.assertSameShape(z.section(a=body, b=1), z.section(body, 1))
                self.assertSameShape(z.fillet(body, r=0.3), z.fillet(body, 0.3))
                for operation in (z.fillet, z.chamfer):
                    self.assertSameShape(
                        operation(shp=body, r=0.2, refs=[(0, 0, 2)]),
                        operation(body, 0.2, [z.point3(0, 0, 2)]),
                    )
                face = z.rectangle(2, 3)
                self.assertSameShape(
                    z.fillet2d(shp=face, r=0.1, refs=[(0, 0)]),
                    z.fillet2d(face, 0.1, [z.point3()]),
                )
                self.assertSameShape(z.unify(proto=body), z.unify(body))
                self.assertSameShape(z.shapefix_solid(shp=body), z.shapefix_solid(body))
                self.assertSameShape(
                    z.restore_shapetype(shp=body), z.restore_shapetype(body)
                )
                self.assertSameShape(z.offset(shp=body, off=0.2), z.offset(body, 0.2))
                self.assertSameShape(
                    z.thicksolid(proto=body, t=-0.2, refs=[(2, 2, 4)]),
                    z.thicksolid(body, -0.2, [(2, 2, 4)]),
                )
                for operation in (z.extrude, z.linear_extrude):
                    self.assertSameShape(operation(shp=face, vec=3), operation(face, 3))
                self.assertSameShape(z.revol(shp=face, r=3), z.revol(face, 3))
                sections = (z.circle(1, wire=True), z.circle(2, wire=True).up(4))
                self.assertSameShape(
                    z.loft(arr=sections, shell=True), z.loft(sections, shell=True)
                )
                spine = z.segment((0, 0), (0, 0, 4))
                self.assertSameShape(
                    z.sweep(proto=sections[0], path=spine), z.sweep(sections[0], spine)
                )
                self.assertSameShape(
                    z.revol2(profile=face, r=3, n=8, yaw=(0, math.pi), nparts=1),
                    z.revol2(face, 3, sections=8, yaw=(0, math.pi), parts=1),
                )

    def test_nearest_topology_and_projections(self):
        for mode in EvaluationMode:
            with (
                self.subTest(mode=mode),
                using_context(geom.Context(mode=mode, cache=False)),
            ):
                body = z.box(5)
                point = z.point3(1, 2, 3)
                for operation in (
                    z.near_vertex,
                    z.near_edge,
                    z.near_wire,
                    z.near_face,
                    z.near_shell,
                    z.near_solid,
                ):
                    with self.subTest(operation=operation.__name__):
                        self.assertSameShape(
                            operation(shp=body, pnt=(1, 2, 3)), operation(body, point)
                        )
                for operation in (z.near_compound, z.near_compsolid):
                    with self.assertRaisesRegex(ValueError, "no .* topology"):
                        operation(shp=body, pnt=point).native()
                edge = z.segment((0, 0), (5, 0))
                projection = z.project(point, edge).value()
                self.assertEqual(z.project(pnt=(1, 2, 3), tgt=edge).value(), projection)
                self.assertEqual(
                    z.project_point_on_curve(pnt=point, crv=edge).value(), projection
                )

    def test_transforms_and_aliases(self):
        for mode in EvaluationMode:
            with (
                self.subTest(mode=mode),
                using_context(geom.Context(mode=mode, cache=False)),
            ):
                for axis, directions in zip(
                    "XYZ", (("right", "left"), ("forw", "back"), ("up", "down"))
                ):
                    for name in (
                        "move" + axis,
                        "mov" + axis,
                        "translate" + axis,
                        *directions,
                    ):
                        op = getattr(z, name)
                        self.assertEqual(
                            op(**{axis.lower(): 2}).matrix(), op(2).matrix()
                        )
                    for prefix in ("rotate", "scale"):
                        op = getattr(z, prefix + axis)
                        self.assertEqual(op(a=0.5).matrix(), op(0.5).matrix())
                for old, current in (
                    (z.scaleXYZ(x=2, y=3, z=4), z.scaleXYZ(2, 3, 4)),
                    (
                        z.scale(s=2, center=(1, 0, 0)),
                        z.scale(2, center=z.point3(1, 0, 0)),
                    ),
                    (z.rotate(axis=(1, 0, 0), angle=0.5), z.rotate((1, 0, 0), 0.5)),
                    (
                        z.short_rotate(f=(1, 0, 0), t=(0, 1, 0)),
                        z.short_rotate((1, 0, 0), (0, 1, 0)),
                    ),
                    (z.mirror_plane(ax=1, ay=2, az=3), z.mirror_plane((1, 2, 3))),
                    (z.mirror_axis(1, ay=2, az=3), z.mirror_axis(z.vector3(1, 2, 3))),
                    (z.mirrorO(y=1), z.mirrorO(0, 1, 0)),
                    (z.mirrorO(x=1, y=2, z=3), z.mirrorO(z.point3(1, 2, 3))),
                ):
                    self.assertEqual(old.matrix(), current.matrix())

    def test_aliases_preserve_context_graph_and_cache_keys(self):
        store = MemoryCacheStore()
        with using_context(geom.Context.deferred(cache_store=store)):
            body = z.box(4)
            expected = float(z.fillet(body, body.mass() / 256).mass())
        events = []
        context = geom.Context.deferred(
            cache_store=store, progress_hooks=(events.append,)
        )
        with using_context(context):
            body = z.box(4)
            radius = body.mass() / 256
            legacy = z.fillet(shp=body, r=radius)
            self.assertEqual(events, [])
            legacy.native()
            self.assertIn(
                "zencad.geom.shape.fillet",
                {
                    event.operation_id
                    for event in events
                    if event.kind is EvaluationEventKind.CACHE_HIT
                },
            )
            self.assertAlmostEqual(float(legacy.mass()), expected)
        with self.assertRaisesRegex(ValueError, "different contexts"):
            z.fillet(shp=body, r=geom.Context.deferred().call(z.box, 1).mass())

    def test_duplicate_and_unknown_arguments_are_rejected(self):
        body = z.box(4)
        for invoke in (
            lambda: z.fillet(body, 0.1, r=0.2),
            lambda: z.segment(start=(0, 0), a=(1, 1), b=(2, 2)),
            lambda: z.union([body], lst=[body]),
            lambda: z.polygon(pnts=[], points=[]),
            lambda: z.rotateZ(angle=1, a=2),
            lambda: z.moveX(1, x=2),
            lambda: z.scale(s=2, factor=3),
            lambda: z.mirror_plane(1, ax=2, ay=0, az=0),
            lambda: z.rotateZ(typo=2),
            lambda: z.fillet(shp=body, typo=0.2),
        ):
            with self.subTest(invoke=invoke), self.assertRaises(TypeError):
                invoke()

    def test_register_font_keeps_legacy_path_spelling(self):
        with patch("zencad.geom.text.text_ops.register_font") as register:
            z.register_font(fontpath="example.ttf")
        register.assert_called_once_with("example.ttf", z.FontAspect.UNDEFINED.value)


if __name__ == "__main__":
    unittest.main()
