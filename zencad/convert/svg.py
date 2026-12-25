#!/usr/bin/env python3

from zencad._native.unify import _unify
from zencad._native.operations import _restore_shapetype
from zencad._native.face import _fix_face, _fill
from zencad._native.boolops import _union
from zencad._native.general_transformation import scaleXYZ
from zencad._native.shape import Shape
from zencad._native.trans import mirrorX, mirrorY, scale
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.TopAbs import TopAbs_REVERSED
import xml.etree.ElementTree as ET
import math
import re
import evalcache


def _oriented_edges(wire):
    if wire.is_edge():
        return [(wire, wire.Edge().Orientation() == TopAbs_REVERSED)]

    explorer = BRepTools_WireExplorer(wire.Wire())
    edges = []
    while explorer.More():
        edge = explorer.Current()
        edges.append((Shape(edge), edge.Orientation() == TopAbs_REVERSED))
        explorer.Next()
    if not edges or len(edges) != len(wire.edges()):
        raise ValueError("SVG export requires a connected wire")
    return edges


def sort_wires_by_face_area(cycles):
    return sorted(cycles, key=lambda c: c.fill().SurfaceProperties().Mass(), reverse=True)


def color_convert(zclr):
    import svgwrite
    import zencad.color
    zclr = zencad.color.Color(zclr)
    r, g, b, a = zclr.r, zclr.g, zclr.b, zclr.a
    r, g, b, a = (x * 100 for x in (r, g, b, a))
    return svgwrite.rgb(r, g, b, '%')


def box_size(shape, mapping):
    shape = evalcache.unlazy_if_need(shape)
    box = shape.bbox()

    if mapping:
        off = (box.xmin, -box.ymax)
    else:
        off = (0, 0)

    return (
        str(box.xmax - box.xmin),
        str(box.ymax - box.ymin),
    ), off


class SvgWriter:
    def __init__(self, fpath=None, size=None, off=None, **extras):
        import svgwrite

        if fpath is None:
            self.dwg = svgwrite.Drawing(size=size, **extras)
        else:
            self.dwg = svgwrite.Drawing(fpath, size=size, **extras)

        self.off_x = off[0]
        self.off_y = off[1]

    def proj(self, pnt):
        epsillon = 1e-5
        if abs(pnt.z) > epsillon:
            raise Exception("z coord is not zero")
        return pnt.x - self.off_x, pnt.y - self.off_y

    def begin(self):
        pass

    def save(self):
        self.dwg.save()

    def add_edge_to_path(self):
        pass

    def push_edge(self, edge):
        self.push_wire(edge)

    def push_wire(self, wire):
        edges = _oriented_edges(wire)

        strt = edges[0][0].endpoints()[1 if edges[0][1] else 0]
        strt = self.proj(strt)

        self.path.push(f"M {strt[0]} {strt[1]}")
        for e, rev in edges:
            s, f = e.endpoints()
            s, f = self.proj(s), self.proj(f)

            if rev:
                s, f = f, s

            if e.curvetype() == "line":
                self.path.push(f"L {f[0]} {f[1]}")

            elif e.curvetype() == "circle" or e.curvetype() == "ellipse":
                angle = e.range()[1] - e.range()[0]

                if e.curvetype() == "circle":
                    c, r, x, y = e.circle_parameters()
                    r1 = r2 = r
                elif e.curvetype() == "ellipse":
                    c, r1, r2, x, y = e.ellipse_parameters()

                sweep = int((x.cross(y).z > 0) != rev)
                rotation = math.degrees(math.atan2(x.y, x.x)) if r1 != r2 else 0

                c = self.proj(c)

                if (abs(angle - math.pi * 2) < 1e-5):
                    d = (f[0] - c[0], f[1] - c[1])
                    self.path.push(
                        f"A {r1} {r2} {rotation} {0} {sweep} {c[0] - d[0]} {c[1] - d[1]}")
                    self.path.push(
                        f"A {r1} {r2} {rotation} {0} {sweep} {f[0]} {f[1]}")

                else:
                    large_arc = 1 if angle > math.pi else 0
                    self.path.push(
                        f"A {r1} {r2} {rotation} {large_arc} {sweep} {f[0]} {f[1]}")

            else:
                raise Exception(
                    f"svg:wire : curvetype is not supported: {e.curvetype()} ")

    def push_face(self, face):
        face = _fix_face(face)
        wires = sort_wires_by_face_area(face.wires())
        for w in wires:
            self.push_wire(w)

    def push_shape(self, shp, color):
        box = shp.bbox()
        # Preserve model coordinates without clipping paths in negative SVG Y.
        self.dwg.viewbox(
            box.xmin - self.off_x, -box.ymax - self.off_y,
            box.xlength(), box.ylength(),
        )
        if not shp.is_wire_or_edge():
            shp = _restore_shapetype(_unify(shp))
        shp = shp.mirrorX()

        if shp.shapetype() == "face":
            self.path = self.dwg.path(stroke="none", fill=color, fill_rule="evenodd")
            self.push_face(shp)

        elif shp.shapetype() == "edge":
            self.path = self.dwg.path(stroke=color, fill="none")
            self.push_edge(shp)

        elif shp.shapetype() == "wire":
            self.path = self.dwg.path(stroke=color, fill="none")
            self.push_wire(shp)

        else:
            raise Exception(f"shapetype is not supported: {shp.shapetype()} ")

        self.dwg.add(self.path)


class SvgReader:
    def __init__(self):
        pass

    def read_path_final_wb(self):
        if self.wb is not None:
            self.wires.append(Shape(self.wb.build().native()))
            self.wb = None

    def read_path_M(self):
        self.read_path_final_wb()

        from zencad.geom.wire_builder import WireBuilder

        self.wb = WireBuilder(start=(
            float(next(self.iter)),
            float(next(self.iter)))
        )

    def read_path_A(self):
        rx = float(next(self.iter))
        ry = float(next(self.iter))
        x_axis_rotation = float(next(self.iter))
        large_arc_flag = float(next(self.iter)) > 0.5
        sweep_flag = float(next(self.iter)) > 0.5
        x = float(next(self.iter))
        y = float(next(self.iter))

        if self.wb.current.value() == (x, y, 0):
            return
        if rx == 0 or ry == 0:
            self.wb.l(x, y)
        else:
            self.wb.svg_elliptic_arc(
                rx, ry, math.radians(x_axis_rotation), large_arc_flag, sweep_flag, x, y
            )

    def read_path_Z(self):
        self.wb.close()

    def read_path_L(self):
        x = float(next(self.iter))
        y = float(next(self.iter))

        self.wb.l(x, y)

    def read_path(self, el):
        d = el["d"]

        fill = el.get("fill")
        tokens = d.replace(",", " ").split()
        self.wb = None
        self.wires = []
        self.iter = iter(tokens)

        try:
            for cmd in self.iter:
                if cmd == "M":
                    self.read_path_M()
                elif self.wb is None:
                    raise ValueError("SVG path must start with M")
                elif cmd == "A":
                    self.read_path_A()
                elif cmd == "L":
                    self.read_path_L()
                elif cmd in ("Z", "z"):
                    self.read_path_Z()
                else:
                    raise ValueError(f"unsupported SVG path command: {cmd}")
        except StopIteration as error:
            raise ValueError(f"missing arguments for SVG command {cmd}") from error

        self.read_path_final_wb()
        if not self.wires:
            raise ValueError("SVG path has no geometry")
        if fill and fill != "none":
            return _fill(self.wires)
        return _union(self.wires)

    def read_string(self, svgstring):
        self.root = ET.fromstring(svgstring)
        self.shapes = []

        for a in self.root:
            shp = None
            if a.tag.split("}")[-1] == "path":
                shp = self.read_path(a.attrib)

            if shp is not None:
                if "transform" in a.attrib:
                    transform = a.attrib["transform"]
                    match = re.fullmatch(r"\s*scale\s*\(([^()]*)\)\s*", transform)
                    if match is None:
                        raise ValueError(f"unsupported SVG transform: {transform}")
                    factors = [float(v) for v in match[1].replace(",", " ").split()]
                    if len(factors) not in (1, 2) or not all(
                        math.isfinite(v) and v != 0 for v in factors
                    ):
                        raise ValueError("SVG scale requires one or two finite non-zero factors")
                    x, y = factors[0], factors[-1]
                    if abs(x) != abs(y):
                        shp = scaleXYZ(x, y, 1)(shp)
                    else:
                        if abs(x) != 1:
                            shp = scale(abs(x))(shp)
                        if x < 0:
                            shp = mirrorY()(shp)
                        if y < 0:
                            shp = mirrorX()(shp)

                shp = shp.mirrorX()  # svg coord system is reversed by Y
                self.shapes.append(shp)

        if not self.shapes:
            raise ValueError("SVG contains no supported paths")
        return _union(self.shapes)


def shape_to_svg(fpath, shape, color, mapping):
    shape = evalcache.unlazy_if_need(shape)
    color = color_convert(color)
    size, off = box_size(shape, mapping)
    writer = SvgWriter(fpath=fpath, off=off, size=size)

    writer.begin()
    writer.push_shape(shape, color=color)

    writer.save()


def shape_to_svg_string(shape, color, mapping):
    shape = evalcache.unlazy_if_need(shape)
    color = color_convert(color)
    size, off = box_size(shape, mapping)
    writer = SvgWriter(size=size, off=off)

    writer.begin()
    writer.push_shape(shape, color=color)

    return writer.dwg.tostring()


def svg_to_shape(path):
    reader = SvgReader()
    return reader.read_string(open(path, "r").read())


if __name__ == "__main__":
    import zencad
    import zencad.gutil

    shp = \
        (
            zencad.rectangle(10, 20)
            + zencad.rectangle(10, 20, center=True)
            + zencad.ellipse(10, 8)
            - zencad.circle(3)
        )

    zencad.hl(shp.down(2))

    clr = zencad.color.Color(0.5, 0, 0.5)

    mapping = False

    shape_to_svg("test.svg", shp, color=clr, mapping=mapping)

    m = svg_to_shape("test.svg")
    zencad.disp(m)
    zencad.show()
