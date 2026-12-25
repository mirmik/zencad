import math
import unittest

import zencad
import zencad.assemble as assemble
from zencad.axis import Axis
from zencad.scene import Scene
from zencad.scene_draft import SceneDraft


class AssemblyKinematics(unittest.TestCase):
    def assertPointAlmostEqual(self, point, expected):
        for actual, wanted in zip(point, expected):
            self.assertAlmostEqual(actual, wanted, places=8)

    def test_copy_owns_its_parts_and_tree_at_the_original_world_placement(self):
        parent = assemble.unit(location=zencad.right(10))
        root = assemble.unit(parent=parent, parts=[zencad.box(2)], location=zencad.up(3))
        child = assemble.unit(parent=root, parts=[zencad.box(1)], location=zencad.forw(2))
        root.set_color(1, 0, 0)
        root.dispobjects[0].hide(True)
        shallow = root.copy(deep=False)
        clone = root.copy()
        self.assertEqual(parent.childs, {root})
        self.assertEqual(root.childs, {child})
        self.assertIsNone(clone.parent)
        self.assertEqual(shallow.childs, set())
        self.assertEqual(len(shallow.dispobjects), 1)
        self.assertTrue(shallow.dispobjects[0]._hide)
        copied_child, = clone.childs
        self.assertIs(copied_child.parent, clone)
        self.assertPointAlmostEqual(copied_child.global_location.translation(), (10, 2, 3))
        clone.relocate(zencad.left(4), deep=True)
        clone.set_color(0, 1, 0)
        clone.dispobjects[0].hide(False)
        self.assertPointAlmostEqual(copied_child.global_location.translation(), (-4, 2, 0))
        self.assertPointAlmostEqual(root.location.translation(), (0, 0, 3))
        self.assertEqual(root.dispobjects[0].color().r, 1)
        self.assertTrue(root.dispobjects[0]._hide)

    def test_bound_copy_has_fresh_presentations_and_one_registration_per_part(self):
        root = assemble.unit(parts=[
            zencad.box(1), zencad.point3(1, 2, 3), zencad.box(1).to_mesh(), Axis(0, 0, 1),
        ])
        root.dispobjects[2].set_mesh_display_mode("wireframe")
        root.add_triedron(length=4, width=2, arrlen=0.5)
        assemble.unit(parent=root, parts=[zencad.box(2)])
        scene = Scene()
        scene.add(root)
        clone = root.copy()
        self.assertEqual(len(scene.interactives), 16)
        self.assertIs(clone.scene, scene)
        self.assertIs(clone.xaxis, clone.dispobjects[4])
        self.assertEqual(clone.xaxis.arrow_length, 0.5)
        self.assertEqual(clone.xaxis.width, 2)
        self.assertEqual(clone.dispobjects[2].mesh_display_mode, "wireframe")
        clone.relocate(zencad.up(5), deep=True)
        for original, copied in zip(root.dispobjects, clone.dispobjects):
            self.assertIsNot(copied.ais_object, original.ais_object)
            self.assertIsNot(copied.color(), original.color())
            self.assertPointAlmostEqual(original.location().translation(), (0, 0, 0))
            self.assertPointAlmostEqual(copied.location().translation(), (0, 0, 5))

    def test_copy_of_managed_assembly_has_independent_view_references(self):
        draft = SceneDraft(1)
        root = assemble.unit(parts=[zencad.box(1)])
        root.set_color(1, 0, 0)
        draft.add(root)
        clone = root.copy()
        self.assertFalse(clone.views)
        draft.add(clone)
        clone.set_color(0, 1, 0)
        clone.relocate(zencad.right(4))
        source, = root.views
        copied, = clone.views
        self.assertEqual(source.color().r, 1)
        self.assertEqual(copied.color().g, 1)
        self.assertPointAlmostEqual(source.location().translation(), (0, 0, 0))
        self.assertPointAlmostEqual(copied.location().translation(), (4, 0, 0))

    def test_subclass_attributes_refer_to_the_copied_tree(self):
        class Robot(assemble.unit):
            def __init__(self):
                super().__init__()
                self.joint = assemble.actuator(axis=(1, 0, 0), parent=self)
                self.tip = assemble.unit(parent=self.joint.output)
                self.part = self.tip.add(zencad.box(2))

        source = Robot()
        clone = source.copy()
        self.assertIs(type(clone), Robot)
        self.assertIn(clone.joint, clone.childs)
        self.assertIs(clone.tip.parent, clone.joint.output)
        self.assertIs(clone.part, clone.tip.dispobjects[0])
        self.assertIsNot(clone.part, source.part)
        clone.joint.set_coord(3)
        self.assertPointAlmostEqual(clone.tip.global_location.translation(), (3, 0, 0))
        self.assertPointAlmostEqual(source.tip.global_location.translation(), (0, 0, 0))

    def test_joint_copies_own_their_output_and_coordinates(self):
        for joint in (
            assemble.rotator(axis=(0, 0, 1)), assemble.actuator(axis=(1, 0, 0), mul=2),
            assemble.planemover(), assemble.spherical_rotator(),
        ):
            with self.subTest(joint=type(joint)):
                joint.set_coords((0.3,) * joint.dim())
                payload = assemble.unit(parts=[zencad.box(1)])
                joint.link(payload)
                clone = joint.copy()
                shallow = joint.copy(deep=False)
                self.assertIs(type(clone), type(joint))
                self.assertEqual(clone.childs, {clone.output})
                self.assertIsNot(clone.output, joint.output)
                self.assertEqual(len(clone.output.childs), 1)
                self.assertEqual(shallow.output.childs, set())
                self.assertEqual(clone.get_coords(), joint.get_coords())
                clone.set_coords((1,) * clone.dim())
                shallow.set_coords((0,) * shallow.dim())
                self.assertEqual(joint.get_coords(), (0.3,) * joint.dim())
                self.assertEqual(joint.output.childs, {payload})
                self.assertIs(payload.parent, joint.output)

    def test_unit_tree_local_and_global_locations(self):
        root = assemble.unit(location=zencad.translate(1, 0, 0))
        child = assemble.unit(
            parent=root, location=zencad.translate(0, 2, 0)
        )
        leaf = assemble.unit(
            parent=child, location=zencad.translate(0, 0, 3)
        )

        root.location_update(deep=True, view=False)

        self.assertIn(child, root.childs)
        self.assertIn(leaf, root.deep_childs_list())
        self.assertPointAlmostEqual(
            leaf.global_location.translation(), (1, 2, 3)
        )

    def test_rotator_updates_linked_subtree(self):
        root = assemble.unit(location=zencad.translate(10, 0, 0))
        joint = assemble.rotator(
            axis=(0, 0, 1),
            parent=root,
            location=zencad.translate(0, 5, 0),
        )
        payload = assemble.unit(location=zencad.translate(2, 0, 0))
        joint.link(payload)
        root.location_update(deep=True, view=False)

        joint.set_coord(math.pi / 2, view=False)

        self.assertAlmostEqual(joint.coord, math.pi / 2)
        self.assertPointAlmostEqual(
            payload.global_location.translation(), (10, 7, 0)
        )

    def test_actuator_updates_linked_subtree(self):
        joint = assemble.actuator(axis=(1, 0, 0), mul=2)
        payload = assemble.unit(location=zencad.translate(0, 3, 0))
        joint.link(payload)
        joint.location_update(deep=True, view=False)

        joint.set_coord(4, view=False)

        self.assertEqual(joint.coord, 4)
        self.assertPointAlmostEqual(
            payload.global_location.translation(), (8, 3, 0)
        )


if __name__ == "__main__":
    unittest.main()
