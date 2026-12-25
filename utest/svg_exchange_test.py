import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

import zencad as z


class SvgExchangeTest(unittest.TestCase):
    def test_legacy_conversion_keywords_and_shape_alias(self):
        with TemporaryDirectory() as directory:
            brep = Path(directory) / "part.brep"
            svg = Path(directory) / "profile.svg"
            z.to_brep(model=z.box(3), path=brep)
            self.assertAlmostEqual(float(z.from_brep(path=brep).mass()), 27)
            face = z.rectangle(3, 4)
            z.to_svg(model=face, path=svg)
            self.assertAlmostEqual(float(z.from_svg(path=svg).SurfaceProperties().mass), 12)
            text = z.to_svg_string(model=face)
            self.assertEqual(text, z.to_svg_string(shape=face))
            self.assertEqual(len(z.from_svg_string(string=text).edges()), 4)
            with self.assertRaisesRegex(TypeError, "model and shape"):
                z.to_svg_string(model=face, shape=face)

    def test_empty_or_incomplete_svg_fails_explicitly(self):
        for text in ('<svg/>', '<svg><path d=""/></svg>', '<svg><path d="M 1"/></svg>'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                z.from_svg_string(text)

    def test_scale_and_repeated_closing_point(self):
        for scale, area in (("2,3", 36), ("2", 24), ("1 1", 6), ("-1,1", 6)):
            with self.subTest(scale=scale):
                face = z.from_svg_string(
                    f'<svg><path transform="scale({scale})" fill="blue" '
                    'd="M 0 0 L 3 0 L 3 2 L 0 2 L 0 0 Z"/></svg>'
                )
                self.assertAlmostEqual(float(face.SurfaceProperties().mass), area)

    def test_wire_paths_stay_open_and_visible_in_the_viewport(self):
        for shape in (z.segment((1, 2), (3, 4)), z.polysegment([(1, 2), (2, 3), (3, 4)])):
            text = z.to_svg_string(shape)
            root = ElementTree.fromstring(text)
            left, top, width, height = map(float, root.attrib["viewBox"].replace(",", " ").split())
            self.assertLessEqual(left, 1)
            self.assertLessEqual(top, -4)
            self.assertGreaterEqual(left + width, 3)
            self.assertGreaterEqual(top + height, -2)
            result = z.from_svg_string(text)
            self.assertTrue(result.is_wire())
            self.assertFalse(result.is_closed())
            self.assertEqual(len(result.edges()), len(shape.edges()))

    def test_arc_direction_ellipse_axes_and_holes_survive_round_trip(self):
        for shape in (
            z.circle(6, angle=math.pi),
            z.ellipse(6, 4).rotateZ(0.5),
            z.circle(6) - z.circle(2),
        ):
            text = z.to_svg_string(shape)
            restored = z.from_svg_string(text)
            self.assertTrue(restored.is_valid())
            self.assertEqual(len(restored.wires()), len(shape.wires()))
            self.assertAlmostEqual(
                float(restored.SurfaceProperties().mass), float(shape.SurfaceProperties().mass),
                places=5,
            )
            for point in ("minimum", "maximum"):
                expected = getattr(shape.bbox(), point).value()
                observed = getattr(restored.bbox(), point).value()
                for actual, target in zip(observed, expected):
                    self.assertAlmostEqual(actual, target, places=5)
        self.assertIn('fill-rule="evenodd"', text)
        self.assertEqual(restored.edges()[0].curvetype(), "circle")
