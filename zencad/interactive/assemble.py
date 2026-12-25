from copy import copy as _copy

from zencad._native.transformable import Transformable
from zencad.interactive.interactive_object import _display_transform
from zencad._native.exttrans import nulltrans
from zencad._native.solid import _nullshape
from zencad.interactive.shape import ShapeInteractiveObject
from zencad.interactive.line import arrow
from zencad._native.trans import rotateZ, rotateY, rotate, translate
from zencad.util import vector3, point3
from zencad.color import Color as color
from zencad.interactive import create_interactive_object
from zencad.interactive.displayable import Displayable
from zencad.libs.screw import screw


class unit(Transformable, Displayable):
    """Базовый класс для использования в кинематических цепях и сборках

    Вычисляет свою текущую позицию исходя из дерева построения.
    Держит список наследников, позиция которых считается относительно него.
    """

    def __init__(self,
                 parts=None,
                 parent=None,
                 shape=None,
                 name="unit",
                 location=nulltrans(),
                 transform=None):
        if parts is None:
            parts = []
        self.parent = parent
        self.location = _display_transform(location)
        self.global_location = self.location
        self.name = name
        self.color = None
        self.dispobjects = []
        self.scene = None
        self.shapes_holder = []
        self.views = set()
        self.childs = set()

        if parent is not None:
            parent.add_child(self)

        for obj in parts:
            self.add(obj)

    def add_child(self, child):
        child.parent = self
        self.childs.add(child)

    def deep_childs_list(self):
        childs = []
        childs.extend(self.childs)
        for c in self.childs:
            childs.extend(c.deep_childs_list())
        return childs

    def link(self, child):
        self.add_child(child)

    def location_update(self, deep=True, view=True):
        if self.parent is None:
            self.global_location = self.location

        else:
            self.global_location = self.parent.global_location * self.location

        if deep:
            for c in self.childs:
                c.location_update(deep=True, view=view)

        if view:
            self._apply_view_location(False)

    def update_location_from_transform(self, deep=True):
        """Compatibility hook; local ZenCad transforms are authoritative."""
        self.location_update(deep=False)
        if deep:
            for c in self.childs:
                c.update_location_from_transform(deep=True)

    def relocate(self, location, deep=False, view=True):
        self.location = _display_transform(location)
        self.location_update(deep=deep, view=False)

        if view:
            self._apply_view_location(deep=deep)

    def set_objects(self, objects):
        self.dispobjects = objects

    def add_object(self, d):
        self.dispobjects.append(d)

        if self.scene:
            self.scene.add(d)
            self.views.add(d)

    def add(self, obj, color=None):
        interobj = create_interactive_object(obj, color=color)
        self.add_object(interobj)
        return interobj

    def add_shape(self, obj, color):
        print("'add_shape' is deprecated. use 'add' method instead.")
        self.add(obj, color)

    def add_triedron(self, length=10, width=1, arrlen=1,
                     xcolor=color.red, ycolor=color.green, zcolor=color.blue):
        self.xaxis = arrow(point3(0, 0, 0), vector3(
            length, 0, 0), color=xcolor, arrlen=arrlen, width=width)
        self.yaxis = arrow(point3(0, 0, 0), vector3(
            0, length, 0), color=ycolor, arrlen=arrlen, width=width)
        self.zaxis = arrow(point3(0, 0, 0), vector3(
            0, 0, length), color=zcolor, arrlen=arrlen, width=width)

        self.dispobjects.append(self.xaxis)
        self.dispobjects.append(self.yaxis)
        self.dispobjects.append(self.zaxis)

    def set_color(self, *args, **kwargs):
        self.color = color(*args, **kwargs)

        for o in self.dispobjects:
            o.set_color(self.color)
        # A managed scene uses separate logical references for the parts.
        for view in self.views.difference(self.dispobjects):
            view.set_color(self.color)

    def print_tree(self, tr=0):
        s = "\t" * tr + str(self)
        print(s)

        for c in self.childs:
            c.print_tree(tr+1)

    def __str__(self):
        if self.name:
            return self.name
        else:
            return repr(self)

    def _apply_view_location(self, deep):
        """Перерисовать положения объектов юнита во всех зарегестрированных
        view. Если deep, применить рекурсивно."""

        for v in self.views:
            v.relocate(self.global_location)

        if deep:
            for c in self.childs:
                c._apply_view_location(deep)

    def bind_to_scene(self, scene):
        self.location_update(deep=True)

        for d in self.dispobjects:
            scene.add_interactive_object(d)
            self.views.add(d)

        self._apply_view_location(deep=False)

        for c in self.childs:
            c.bind_to_scene(scene)

        self.scene = scene

    def transform(self, trsf):
        self.relocate(_display_transform(trsf) * self.location, deep=True, view=True)
        return self

    def copy(self, deep=True):
        """Copy this assembly at its world placement, detached from its parent.

        A shallow copy keeps the node's parts and a joint's output frame.
        A deep copy also owns a separate tree of payloads and child joints.
        """
        copies = {}
        result = self._copy_tree(deep, copies)
        # Assemblies often keep named references to a joint, a payload several
        # levels down, or an arrow. Redirect these after cloning the whole tree.
        for node in copies.values():
            if isinstance(node, unit):
                for name, value in vars(node).items():
                    if id(value) in copies:
                        setattr(node, name, copies[id(value)])
        for parent in self.parents_list():
            result.location = parent.location * result.location
        if self.scene is not None:
            result.bind_to_scene(self.scene)
        else:
            result.location_update(view=False)
        return result

    def _copy_tree(self, deep, copies):
        # Constructors of joint subclasses would create an extra output frame.
        result = _copy(self)
        copies[id(self)] = result
        result.parent = None
        result.location = _copy(self.location)
        result.color = _copy(self.color)
        result.scene = None
        result.views = set()
        result.childs = set()
        result.shapes_holder = list(self.shapes_holder)
        result.dispobjects = []
        for part in self.dispobjects:
            copied = part.copy()
            copies[id(part)] = copied
            result.dispobjects.append(copied)

        if isinstance(self, kinematic_unit_one_axis):
            result.axis = _copy(self.axis)
            result.axmul = _copy(self.axmul)
        if deep:
            for child in self.childs:
                result.add_child(child._copy_tree(True, copies))
        elif isinstance(self, kinematic_unit):
            result.output = unit(
                name=self.output.name, location=_copy(self.output.location), parent=result
            )
        return result

    def union_shape(self):
        """ Возвращает union от массива связанных с объектом shape."""
        acc = _nullshape()
        for p in self.dispobjects:
            if isinstance(p, ShapeInteractiveObject):
                s = p.shape
                acc += s
        return acc

    def parents_list(self):
        """Возвращает список родительских кинематических звеньев"""
        if self.parent is None:
            return []
        else:
            return [self.parent] + self.parent.parents_list()


class kinematic_unit(unit):
    """Кинематическое звено задаётся двумя системами координат,
    входной и выходной. Изменение кинематических параметров изменяет
    положение выходной СК относительно входной"""

    def __init__(self, transform=None, **kwargs):
        super().__init__(**kwargs)
        self.output = unit(parent=self, name=self.name+"(output)")

    def dim(self):
        raise NotImplementedError

    def senses(self):
        """Возвращает кортеж тензоров производной по положению
        по набору кинематических координат
        в собственной системе координат в формате (w, v)"""

        raise NotImplementedError

    def set_coords(self, coords, **kwargs):
        """Устанавливает модельное положение звена согласно
        переданным координатам"""

        raise NotImplementedError

    def get_coords(self):
        """Return coordinates in the same order as set_coords() and senses()."""
        raise NotImplementedError

    def _validated_coords(self, coords):
        import math
        values = tuple(float(value) for value in coords)
        if len(values) != self.dim():
            raise ValueError(f"Expected {self.dim()} coordinates")
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Coordinates must be finite")
        return values

    def link(self, arg):
        """Присоединить объект arg к выходной СК.

        Для kinematic_unit метод link переопределяется,
        с тем, чтобы линковка происходила не ко входной,
        а к выходной СК"""

        self.output.link(arg)


class kinematic_unit_one_axis(kinematic_unit):
    """Кинематическое звено специального вида,
    взаимное положение СК которого может быть описано одним 3вектором

    ax - вектор, задающий ось и направление. задаётся с точностью до длины.
    mul - линейный коэффициент масштабирования входной координаты.
    """

    def __init__(self, axis, mul=1, transform=None, **kwargs):
        super().__init__(transform=transform, **kwargs)
        self.coord = 0
        self.axis = vector3(axis)
        self.axis = self.axis.normalize()
        self.mul = mul
        self.axmul = self.axis * self.mul

    # override
    def senses(self):
        return (self.sensivity(),)

    # override
    def set_coords(self, coords, **kwargs):
        self.set_coord(self._validated_coords(coords)[0], **kwargs)

    def get_coords(self):
        return (self.coord,)

    def update_coord(self, coord):
        self.coord = coord

    def sensivity(self):
        raise NotImplementedError

    def set_coord(self, coord, **kwargs):
        raise NotImplementedError

    def dim(self):
        return 1


class rotator(kinematic_unit_one_axis):
    def __init__(self, axis, location=nulltrans(), name="rotator", **kwargs):
        super().__init__(
            axis=axis,
            name=name,
            location=location,
            **kwargs)

    def sensivity(self):
        """Возвращает тензор производной по положению
        в собственной системе координат в формате (w, v)"""
        return screw(ang=self.axmul, lin=vector3())

    def set_coord(self, coord, **kwargs):
        self.coord = coord
        kwargs.setdefault("deep", True)
        self.output.relocate(rotate(self.axis, coord * self.mul), **kwargs)


class actuator(kinematic_unit_one_axis):
    def __init__(self, axis, location=nulltrans(), name="actuator", **kwargs):
        super().__init__(
            axis=axis,
            name=name,
            location=location,
            **kwargs)

    def sensivity(self):
        """Возвращает тензор производной по положению
        в собственной системе координат в формате (w, v)"""
        return screw(ang=vector3(), lin=self.axmul)

    def set_coord(self, coord, **kwargs):
        self.coord = coord
        kwargs.setdefault("deep", True)
        self.output.relocate(translate(self.axis * coord * self.mul), **kwargs)


class planemover(kinematic_unit):
    """Кинематическое звено с двумя степенями свободы для перемещения
    по плоскости"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.x = 0
        self.y = 0

    def senses(self):
        return (
            screw(lin=vector3(1, 0, 0)),
            screw(lin=vector3(0, 1, 0))
        )

    def dim(self):
        return 2

    def set_coords(self, coords, **kwargs):
        kwargs.setdefault("deep", True)
        self.x, self.y = self._validated_coords(coords)
        self.output.relocate(
            translate(vector3(self.x, self.y, 0)), **kwargs)

    def get_coords(self):
        return (self.x, self.y)


class spherical_rotator(kinematic_unit):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._yaw = 0
        self._pitch = 0

    def dim(self):
        return 2

    def get_coords(self):
        return (self._yaw, self._pitch)

    def senses(self):
        return (
            screw(ang=rotateY(-self._pitch).transform_vector(vector3(0, 0, 1))),
            screw(ang=vector3(0, 1, 0)),
        )

    def set_yaw(self, angle, **kwargs):
        self.set_coords((angle, self._pitch), **kwargs)

    def set_pitch(self, angle, **kwargs):
        self.set_coords((self._yaw, angle), **kwargs)

    def set_coords(self, coords, **kwargs):
        self._yaw, self._pitch = self._validated_coords(coords)
        self.update_position(**kwargs)

    def update_position(self, **kwargs):
        kwargs.setdefault("deep", True)
        self.output.relocate(
            rotateZ(self._yaw) * rotateY(self._pitch), **kwargs
        )


def for_each_unit(u, foo):
    foo(u)
    for c in u.childs:
        for_each_unit(c, foo)
