import json
import os
import struct
import tempfile
import unittest
import zlib
from unittest import mock

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")

from install import normal
from snaptack import native, output
from snaptack.app import unsupported
from snaptack.geometry import Rect, on_screen
from snaptack.shapes import Shape, render


def canvas(w=100, h=80, color=(1, 1, 1)):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    c = cairo.Context(s)
    c.set_source_rgb(*color)
    c.paint()
    return s


def pixel(surface, x, y):
    surface.flush()
    i = y * surface.get_stride() + x * 4
    b, g, r = surface.get_data()[i:i + 3]
    return r, g, b


class Geometry(unittest.TestCase):
    B = (100, 80)

    def test_from_points_any_direction_and_clamped(self):
        self.assertEqual(Rect.from_points((50, 60), (-5, 10), self.B),
                         Rect(0, 10, 50, 50))

    def test_move_stays_inside(self):
        r = Rect(10, 10, 20, 20)
        self.assertEqual(r.moved(500, -500, self.B), Rect(80, 0, 20, 20))

    def test_resize_edges_and_flip(self):
        r = Rect(10, 10, 20, 20)
        self.assertEqual(r.resized("se", 5, 6, self.B), Rect(10, 10, 25, 26))
        self.assertEqual(r.resized("w", 30, 9, self.B), Rect(30, 10, 10, 20))
        self.assertEqual(r.resized("w", 20, 0, self.B), r)      # never empty

    def test_handles(self):
        r = Rect(10, 10, 20, 20)
        self.assertEqual(r.handle_at(30, 20, 3), "e")
        self.assertEqual(r.handle_at(11, 9, 3), "nw")
        self.assertIsNone(r.handle_at(20, 20, 3))


class OnScreen(unittest.TestCase):
    """Two monitors side by side; the left one has a 30 px bar at the top."""
    LEFT = Rect(0, 30, 1000, 770)
    RIGHT = Rect(1000, 0, 1000, 800)

    def test_pin_on_a_connected_monitor_does_not_move(self):
        for x, y in ((10, 50), (950, 50), (1500, 700), (-80, 50), (10, 0)):
            self.assertEqual(
                on_screen(Rect(x, y, 100, 100), [self.LEFT, self.RIGHT]), (x, y))

    def test_pin_from_a_missing_monitor_moves_fully_inside_the_nearest(self):
        for start, end in (((1500, 300), (900, 300)),       # was on the right
                           ((-700, -900), (0, 30)),         # above and left
                           ((400, 5000), (400, 700)),
                           ((995, 300), (900, 300)),        # a sliver is left
                           ((400, -75), (400, 30))):        # behind the bar
            self.assertEqual(
                on_screen(Rect(*start, 100, 100), [self.LEFT]), end)
        for order in ([self.LEFT, self.RIGHT], [self.RIGHT, self.LEFT]):
            self.assertEqual(
                on_screen(Rect(2500, 300, 100, 100), order), (1900, 300))
            self.assertEqual(
                on_screen(Rect(-500, 300, 100, 100), order), (0, 300))

    def test_pin_larger_than_the_monitor_shows_its_top_left_corner(self):
        self.assertEqual(
            on_screen(Rect(1500, 900, 3000, 2000), [self.LEFT]), (0, 30))

    def test_no_monitors(self):
        self.assertEqual(on_screen(Rect(5, 6, 10, 10), []), (5, 6))


class Rendering(unittest.TestCase):
    RED = (1, 0, 0)

    def test_every_shape_changes_the_image(self):
        base = canvas()
        c = cairo.Context(base)
        c.set_source_rgb(0, 0, 0)
        c.rectangle(0, 0, 47, 80)
        c.fill()
        before = bytes(base.get_data())
        for kind in ("rect", "ellipse", "line", "arrow", "pen", "marker",
                     "mosaic", "text", "step"):
            with self.subTest(kind):
                shape = Shape(kind, self.RED, 4, [(20, 20), (80, 60)], "1")
                self.assertNotEqual(bytes(render(base, [shape]).get_data()), before)
        self.assertEqual(bytes(base.get_data()), before)        # base untouched

    def test_crop_offset(self):
        base = canvas()
        c = cairo.Context(base)
        c.set_source_rgb(0, 0, 1)
        c.rectangle(30, 20, 1, 1)
        c.fill()
        out = render(base, [], Rect(30, 20, 10, 5))
        self.assertEqual((out.get_width(), out.get_height()), (10, 5))
        self.assertEqual(pixel(out, 0, 0), (0, 0, 255))
        self.assertEqual(pixel(out, 1, 0), (255, 255, 255))

    def test_mosaic_hides_single_pixels(self):
        base = canvas()
        c = cairo.Context(base)
        c.set_source_rgb(0, 0, 0)
        c.rectangle(24, 24, 1, 1)
        c.fill()
        out = render(base, [Shape("mosaic", self.RED, 4, [(16, 16), (64, 64)])])
        self.assertEqual(pixel(out, 24, 24), pixel(out, 28, 28))

    def test_constrained_shapes(self):
        s = Shape("rect", self.RED, 2, [(0, 0)])
        s.extend(30, -10, True)
        self.assertEqual(s.points[1], (30, -30))
        s = Shape("line", self.RED, 2, [(0, 0)])
        s.extend(50, 2, True)
        self.assertAlmostEqual(s.points[1][1], 0)

    def test_empty(self):
        self.assertTrue(Shape("rect", self.RED, 2, [(1, 1)]).is_empty)
        self.assertTrue(Shape("text", self.RED, 2, [(1, 1)], "  ").is_empty)
        self.assertFalse(Shape("step", self.RED, 2, [(1, 1)], "1").is_empty)


class Native(unittest.TestCase):
    def test_pixbuf_round_trip(self):
        s = canvas(7, 3, (1, 0.5, 0))
        p = native.surface_to_pixbuf(s)
        self.assertEqual(tuple(p.get_pixels()[:4]), (255, 128, 0, 255))
        self.assertEqual(pixel(native.pixbuf_to_surface(p), 6, 2), (255, 128, 0))

    def test_text_measures_unicode(self):
        ctx = cairo.Context(canvas())
        w1, h1 = native.text(ctx, "你好 é", "Sans 20px", draw=False)
        w2, h2 = native.text(ctx, "你好 é\nx", "Sans 20px", draw=False)
        self.assertGreater(w1, 20)
        self.assertGreater(h2, h1)


class UntrustedInput(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "x.png")

    def test_normal_image_opens(self):
        canvas(7, 3).write_to_png(self.path)
        self.assertEqual(output.load_image(self.path).get_width(), 7)

    def test_pipe_does_not_hang(self):
        os.mkfifo(self.path)
        with self.assertRaisesRegex(ValueError, "regular file"):
            output.load_image(self.path)

    def test_huge_dimensions_refused(self):
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data)))
        header = struct.pack(">IIBBBBB", 20000, 20000, 1, 0, 0, 0, 0)
        rows = zlib.compress(bytes(2501) * 20000)
        with open(self.path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                    + chunk(b"IDAT", rows) + chunk(b"IEND", b""))
        with self.assertRaisesRegex(ValueError, "too many pixels"):
            output.load_image(self.path)

    def test_size_limit_applies_to_clipboard_images_too(self):
        output.check_dimensions(10000, 10000)
        with self.assertRaisesRegex(ValueError, "too many pixels"):
            output.check_dimensions(12000, 9000)

    def test_not_an_image_or_missing(self):
        with self.assertRaises(ValueError):
            output.load_image(self.path)
        with open(self.path, "w") as f:
            f.write("hello")
        with self.assertRaises(ValueError):
            output.load_image(self.path)

    def test_state_is_clamped(self):
        for saved in ({"width": 10**9, "color": -7}, {"width": "x"}, [1]):
            with open(self.path, "w") as f:
                json.dump(saved, f)
            with mock.patch.object(output, "CONFIG", self.path):
                state = output.load_state()
            self.assertIn(state["width"], range(1, 21))
            self.assertIn(state["color"], range(8))


class Shortcuts(unittest.TestCase):
    def test_equivalent_spellings(self):
        self.assertEqual(normal("<Primary><Alt>S"), normal("<Alt><Control>s"))
        self.assertNotEqual(normal("F1"), normal("<Shift>F1"))
        normal("")


class Session(unittest.TestCase):
    def test_only_wayland_sessions_are_supported(self):
        self.assertIsNone(unsupported({"WAYLAND_DISPLAY": "wayland-0"}))
        self.assertIn("Wayland", unsupported({"DISPLAY": ":0"}))
        self.assertIn("Wayland", unsupported({"WAYLAND_DISPLAY": ""}))


if __name__ == "__main__":
    unittest.main()
