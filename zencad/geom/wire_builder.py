"""Fluent typed wire authoring over immutable expression handles."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast, overload

from evalcache import Expression

from zencad.occ_compat import confusion
from zencad.operation import resolve_context, using_context

from . import curve_constructors as curve_api
from . import transforms as transform_api
from ._core import require_same_context
from .context import Context
from .topology import Edge, Wire
from .values import Point3, ScalarInput, Vector3, point3, vector3


PointInput = Point3 | Vector3 | Sequence[ScalarInput]
VectorInput = Point3 | Vector3 | Sequence[ScalarInput]


class WireBuilder:
    """A mutable cursor that only assembles immutable typed graph handles."""

    def __init__(
        self,
        start: PointInput = (0, 0, 0),
        defrel: bool = False,
        *,
        context: Context | None = None,
    ) -> None:
        if context is None:
            context = resolve_context(start)
        if not isinstance(context, Context):
            raise TypeError("WireBuilder context must be Context")
        if not isinstance(defrel, bool):
            raise TypeError("WireBuilder defrel must be bool")
        self.context = context
        self._closed: Wire | None = None
        self._edges: list[Edge] = []
        self.current = self._point(start)
        self.start = self.current
        self.default_rel = defrel
        self._at_start = True

    @property
    def edges(self) -> list[Edge]:
        if self._closed is None:
            return self._edges
        return [*self._closed.edges(), *self._edges]

    def _boundary_edge(self, index: int) -> Edge:
        if self._closed is not None and (index == 0 or not self._edges):
            return self._closed.edges()[index]
        return self._edges[index]

    def _point(self, value: PointInput) -> Point3:
        if isinstance(value, Point3):
            require_same_context(self.context, value)
        elif isinstance(value, Vector3):
            require_same_context(self.context, value)
        with using_context(self.context):
            return point3(value)

    def _vector(self, value: VectorInput) -> Vector3:
        if isinstance(value, Point3):
            require_same_context(self.context, value)
        elif isinstance(value, Vector3):
            require_same_context(self.context, value)
        with using_context(self.context):
            return vector3(value)

    @staticmethod
    def collect_point(
        pnt: ScalarInput | PointInput,
        y: ScalarInput | None = None,
        z: ScalarInput | None = None,
    ) -> ScalarInput | PointInput:
        if z is not None:
            if y is None:
                raise TypeError("z coordinate requires y coordinate")
            return (cast(ScalarInput, pnt), y, z)
        if y is not None:
            return (cast(ScalarInput, pnt), y)
        return pnt

    def prepare(
        self,
        pnts: Sequence[PointInput],
        rel: bool | None = None,
    ) -> list[Point3]:
        relative = self.default_rel if rel is None else rel
        if not isinstance(relative, bool):
            raise TypeError("WireBuilder rel must be bool or None")
        if relative:
            return [self.current + self._vector(point) for point in pnts]
        return [self._point(point) for point in pnts]

    @overload
    def restart(self, pnt: PointInput) -> WireBuilder: ...

    @overload
    def restart(
        self,
        pnt: ScalarInput,
        y: ScalarInput,
        z: ScalarInput | None = None,
    ) -> WireBuilder: ...

    def restart(
        self,
        pnt: ScalarInput | PointInput,
        y: ScalarInput | None = None,
        z: ScalarInput | None = None,
    ) -> WireBuilder:
        value = self.collect_point(pnt, y, z)
        self._closed = None
        self._edges = []
        self.current = self._point(cast(PointInput, value))
        self.start = self.current
        self._at_start = True
        return self

    @overload
    def segment(
        self,
        pnt: PointInput,
        *,
        rel: bool | None = None,
    ) -> WireBuilder: ...

    @overload
    def segment(
        self,
        pnt: ScalarInput,
        y: ScalarInput,
        z: ScalarInput | None = None,
        rel: bool | None = None,
    ) -> WireBuilder: ...

    def segment(
        self,
        pnt: ScalarInput | PointInput,
        y: ScalarInput | None = None,
        z: ScalarInput | None = None,
        rel: bool | None = None,
    ) -> WireBuilder:
        value = self.collect_point(pnt, y, z)
        target = self.prepare((cast(PointInput, value),), rel)[0]
        self._edges.append(curve_api.segment(self.current, target))
        self.current = target
        self._at_start = target is self.start
        return self

    line = segment
    l = segment  # noqa: E741

    def arc_by_points(
        self,
        a: PointInput,
        b: PointInput,
        rel: bool | None = None,
    ) -> WireBuilder:
        middle, target = self.prepare((a, b), rel)
        self._edges.append(curve_api.circle_arc(self.current, middle, target))
        self.current = target
        self._at_start = target is self.start
        return self

    def arc(
        self,
        center: PointInput,
        radius: ScalarInput,
        angle: ScalarInput,
        rel: bool | None = None,
    ) -> WireBuilder:
        resolved_center = self.prepare((center,), rel)[0]
        with using_context(self.context):
            curve = curve_api.circle_curve(radius).transform(
                transform_api.translation(resolved_center.to_vector3())
            )
        first = curve.lower_distance_parameter(self.current)
        last = first + angle
        self._edges.append(curve.edge((first, last)))
        self.current = curve.point(last)
        self._at_start = False
        return self

    def elliptic_arc(
        self,
        center: PointInput,
        radius1: ScalarInput,
        radius2: ScalarInput,
        angle: ScalarInput,
        rotate: ScalarInput = 0,
        rel: bool | None = None,
    ) -> WireBuilder:
        resolved_center = self.prepare((center,), rel)[0]
        with using_context(self.context):
            curve = (
                curve_api.ellipse_curve(radius1, radius2)
                .transform(transform_api.rotateZ(rotate))
                .transform(transform_api.translation(resolved_center.to_vector3()))
            )
        first = curve.lower_distance_parameter(self.current)
        last = first + angle
        self._edges.append(curve.edge((first, last)))
        self.current = curve.point(last)
        self._at_start = False
        return self

    def interpolate(
        self,
        pnts: Sequence[PointInput],
        tangs: Sequence[VectorInput | None] | None = None,
        curtang: VectorInput = (0, 0, 0),
        approx: bool = False,
        rel: bool | None = None,
    ) -> WireBuilder:
        if not isinstance(approx, bool):
            raise TypeError("WireBuilder interpolate approx must be bool")
        points = self.prepare(pnts, rel)
        if not points:
            raise ValueError("WireBuilder interpolate requires at least one point")
        if tangs is None:
            resolved_tangents: list[Vector3 | None] = [self._vector(()) for _ in points]
        else:
            if len(tangs) != len(points):
                raise ValueError("WireBuilder tangents must match point count")
            resolved_tangents = [
                None if tangent is None else self._vector(tangent) for tangent in tangs
            ]
        if approx:
            if not self._edges and self._closed is None:
                raise ValueError("WireBuilder approximate interpolation needs an edge")
            last = self._boundary_edge(-1)
            current_tangent = last.d1(last.range().upper)
        else:
            current_tangent = self._vector(curtang)
        self._edges.append(
            curve_api.interpolate(
                (self.current, *points),
                (current_tangent, *resolved_tangents),
            )
        )
        self.current = points[-1]
        self._at_start = self.current is self.start
        return self

    def close(self, approx_a: bool = False, approx_b: bool = False) -> WireBuilder:
        if not isinstance(approx_a, bool) or not isinstance(approx_b, bool):
            raise TypeError("WireBuilder close approximation flags must be bool")
        if self._at_start:
            return self
        if not self._edges:
            raise ValueError("WireBuilder cannot close without edges")
        # Literal points fold without evaluating the graph. They can coincide
        # even when the caller supplied a fresh tuple for the last endpoint.
        gap = self.current.distance(self.start)
        if not isinstance(gap._state, Expression) and gap.value() <= confusion():
            self.current = self.start
            self._at_start = True
            return self
        tangents = None
        if approx_a or approx_b:
            last, first = self._boundary_edge(-1), self._boundary_edge(0)
            tangents = (
                last.d1(last.range().upper) if approx_a else self._vector(()),
                first.d1(first.range().lower) if approx_b else self._vector(()),
            )
        if isinstance(gap._state, Expression):
            # Keep the conditional closing edge inside the deferred graph.
            self._closed = curve_api._close_wire(self.build(), self.current, self.start, tangents)
            self._edges = []
        elif tangents is None:
            self._edges.append(curve_api.segment(self.current, self.start))
        else:
            self._edges.append(curve_api.interpolate((self.current, self.start), tangents))
        self.current = self.start
        self._at_start = True
        return self

    def svg_elliptic_arc(
        self,
        radius_x: ScalarInput,
        radius_y: ScalarInput,
        x_axis_angle: ScalarInput,
        large: bool,
        sweep: bool,
        x: ScalarInput,
        y: ScalarInput,
    ) -> WireBuilder:
        with using_context(self.context):
            target = point3(x, y, 0)
        self._edges.append(
            curve_api._svg_elliptic_arc(
                self.current,
                target,
                radius_x,
                radius_y,
                x_axis_angle,
                large,
                sweep,
            )
        )
        self.current = target
        self._at_start = target is self.start
        return self

    def svg_circle_arc(
        self,
        radius: ScalarInput,
        x_axis_angle: ScalarInput,
        large: bool,
        sweep: bool,
        x: ScalarInput,
        y: ScalarInput,
    ) -> WireBuilder:
        return self.svg_elliptic_arc(
            radius,
            radius,
            x_axis_angle,
            large,
            sweep,
            x,
            y,
        )

    def plane_circle_arc(
        self,
        radius: ScalarInput,
        angle: ScalarInput,
        large: bool,
        sweep: bool,
        x: ScalarInput,
        y: ScalarInput,
    ) -> WireBuilder:
        del angle
        return self.svg_circle_arc(radius, 0, large, sweep, x, y)

    def build(self) -> Wire:
        if self._closed is not None:
            if not self._edges:
                return self._closed
            return curve_api.make_wire(self._closed, *self._edges)
        if not self._edges:
            raise ValueError("WireBuilder has no edges")
        return curve_api.make_wire(self._edges)

    def doit(self) -> Wire:
        return self.build()


wire_builder = WireBuilder


__all__ = ["WireBuilder", "wire_builder"]
