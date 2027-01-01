import unittest
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk

from snaptack import output, pin, reading
from snaptack.pin import PinManager
from tests.test_core import pixel
from tests.test_overlay import CTRL, ESC, SHIFT, Press
from tests.test_store import image


@unittest.skipUnless(Gdk.Display.get_default(), "needs a desktop")
class CopyText(unittest.TestCase):
    def setUp(self):
        self.jobs, self.on_read = [], mock.Mock()
        for patch in (mock.patch.object(reading, "read", self.read),
                      # Never shown, so the tests stay invisible.
                      mock.patch.object(pin.Pin, "present_with_time"),
                      mock.patch.object(pin, "GdkX11")):
            patch.start()
            self.addCleanup(patch.stop)
        self.manager = PinManager(dict(output.DEFAULTS), mock.Mock(),
                                  on_read=self.on_read)
        self.pin = self.manager.add(image(40, 30), (0, 0))
        self.addCleanup(self.pin.destroy)

    def read(self, surface, done):
        job = mock.Mock()
        self.jobs.append((surface, done, job))
        return job

    def press(self, *args):
        self.pin.on_key(None, Press(*args))

    def copy_text(self):
        self.press(Gdk.KEY_C, CTRL | SHIFT)
        return self.jobs[-1]

    def test_the_result_is_reported_and_the_pin_stays(self):
        for result in (("hello", None), ("", None), (None, "It failed.")):
            self.copy_text()[1](*result)
            self.on_read.assert_called_with(*result)
        self.assertEqual(self.manager.pins, [self.pin])

    def test_it_is_in_the_menu(self):
        item = next(i for i in self.pin.menu().get_children()
                    if i.get_label() == "Copy text")
        item.activate()
        self.assertEqual(len(self.jobs), 1)

    def test_it_reads_the_turned_image_at_full_size(self):
        self.pin.rotate(True)
        self.pin.set_zoom(0.8)
        self.pin.fade_to(0.3)
        surface = self.copy_text()[0]
        self.assertEqual((surface.get_width(), surface.get_height()), (30, 40))
        self.assertEqual(pixel(surface, 5, 5), (0x33, 0x66, 0x99))

    def test_transparent_images_get_white_paper(self):
        self.pin.transform(image(40, 30, 0x00000000))
        self.assertEqual(pixel(self.copy_text()[0], 5, 5), (255, 255, 255))

    def test_an_image_that_is_too_long_is_an_error(self):
        self.pin.pixbuf = image(40_000, 2)
        self.press(Gdk.KEY_C, CTRL | SHIFT)
        self.assertEqual(self.jobs, [])
        text, error = self.on_read.call_args.args
        self.assertIsNone(text)
        self.assertIn("too large", error)

    def test_the_pin_can_be_used_meanwhile(self):
        job = self.copy_text()[2]
        self.pin.set_zoom(0.9)
        self.pin.rotate(True)
        job.cancel.assert_not_called()

    def test_asking_again_starts_over(self):
        first, second = self.copy_text()[2], self.copy_text()[2]
        first.cancel.assert_called_once()
        second.cancel.assert_not_called()

    def test_closing_the_pin_stops_the_reading(self):
        job = self.copy_text()[2]
        self.pin.on_key(None, ESC)
        job.cancel.assert_called_once()

    def test_a_finished_reading_is_not_cancelled(self):
        _image, done, job = self.copy_text()
        done("hello", None)
        self.pin.dismiss()
        job.cancel.assert_not_called()

    def test_stopping_snaptack_stops_the_reading(self):
        job = self.copy_text()[2]
        self.manager.stop_reading()
        job.cancel.assert_called_once()
        self.assertEqual(self.manager.pins, [self.pin])

    def test_temporary_pins_work_the_same(self):
        self.manager.set_temporary(self.pin, True)
        self.copy_text()[1]("hello", None)
        self.on_read.assert_called_once_with("hello", None)

    def test_ctrl_c_still_copies_the_image(self):
        with mock.patch.object(output, "copy_image") as copy:
            self.press(Gdk.KEY_c, CTRL)
        copy.assert_called_once_with(self.pin.pixbuf)
        self.assertEqual(self.jobs, [])


if __name__ == "__main__":
    unittest.main()
