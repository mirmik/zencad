from zencad.interactive.interactive_object import InteractiveObject
from zencad.color import Color as color
from zencad.util import to_Pnt, to_Vec, point3

from OCP.Geom import Geom_CartesianPoint
from OCP.Prs3d import Prs3d_Drawer, Prs3d_ArrowAspect, Prs3d_LineAspect
from OCP.AIS import AIS_Line
from OCP.Aspect import Aspect_TOL_SOLID


class LineInteractiveObject(InteractiveObject):
    def __init__(self, p1, p2, width, color):
        self.p1 = point3(p1)
        self.p2 = point3(p2)
        self.arrow_length = None

        super().__init__(self.make_ais(), color)

        self.width = width if width else 1
        self.set_line_aspect(self.width)

    def make_ais(self):
        p1 = Geom_CartesianPoint(to_Pnt(self.p1))
        p2 = Geom_CartesianPoint(to_Pnt(self.p2))
        return AIS_Line(p1, p2)

    def _copy_presentation(self):
        result = LineInteractiveObject(self.p1, self.p2, self.width, self._color)
        result.set_line_aspect(self.width, self.aspect_type)
        if self.arrow_length is not None:
            result.set_arrow_aspect(self.arrow_length)
        return result

    def set_points(self, p1, p2):
        self.p1 = point3(p1)
        self.p2 = point3(p2)
        p1 = Geom_CartesianPoint(to_Pnt(self.p1))
        p2 = Geom_CartesianPoint(to_Pnt(self.p2))
        self.ais_object.SetPoints(p1, p2)
        self.ais_object.Redisplay()

    def set_line_aspect(self, width, aspect_type=Aspect_TOL_SOLID):
        self.width = width
        self.aspect_type = aspect_type

        lineAspect = Prs3d_LineAspect(
            self._color.to_Quantity_Color(),
            aspect_type,
            self.width)

        self.ais_object.Attributes().SetLineAspect(lineAspect)

    def set_arrow_aspect(self, arrlen):
        self.arrow_length = arrlen
        arrowAspect = Prs3d_ArrowAspect()
        arrowAspect.SetLength(arrlen)
        self.ais_object.Attributes().SetArrowAspect(arrowAspect)
        self.ais_object.Attributes().SetLineArrowDraw(True)


def line(p1, p2, color=color(1, 1, 1), width=1) -> LineInteractiveObject:
    iobj = LineInteractiveObject(p1, p2, color=color, width=width)
    return iobj


def arrow(p1, p2, color=color(1, 1, 1), arrlen=1, width=1) -> LineInteractiveObject:
    iobj = LineInteractiveObject(p1, p2, color=color, width=width)
    iobj.set_arrow_aspect(arrlen)
    return iobj
