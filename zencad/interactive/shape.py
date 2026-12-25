from zencad.interactive.interactive_object import InteractiveObject
from zencad.color import Color

from OCP.AIS import AIS_Shape
from zencad.bbox import BoundaryBox


class ShapeInteractiveObject(InteractiveObject):
    def __init__(self, shape, color, border_color=Color(0, 0, 0), wire_color=None):
        self.shape = shape
        super().__init__(AIS_Shape(self.shape._shp),
                         color=color,
                         border_color=border_color,
                         wire_color=wire_color)

    def _copy_presentation(self):
        return ShapeInteractiveObject(self.shape, self._color)

    def boundbox(self):
        bbox = self.ais_object.BoundingBox()
        return BoundaryBox(bbox)
