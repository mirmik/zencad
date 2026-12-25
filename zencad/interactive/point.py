from zencad.interactive.interactive_object import InteractiveObject

from OCP.Geom import Geom_CartesianPoint
from OCP.AIS import AIS_Point

from zencad.geombase import point3
from zencad.color import default_point_color

class PointInteractiveObject(InteractiveObject):
    def __init__(self, point, color):
        if isinstance(point, point3):
            pnt = point.Pnt()
            point = Geom_CartesianPoint(pnt)

        if color is None:
            color = default_point_color()

        self.point = point
        super().__init__(AIS_Point(point), color=color)

    def _copy_presentation(self):
        return PointInteractiveObject(Geom_CartesianPoint(self.point.Pnt()), self._color)
