import unittest
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk

from snaptack import app, output, overlay, reading
from snaptack.capture import MonitorShot
from snaptack.geometry import Rect
from tests.test_core import canvas


class Press:
    """A key press, or a click when it has a button."""

    def __init__(self, key=0, state=0, button=0, x=0, y=0):
        self.keyval, self.state, self.button = key, state, button
        self.x, self.y, self.type = x, y, Gdk.EventType.BUTTON_PRESS


CTRL, SHIFT = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK
ESC = Press(Gdk.KEY_Escape)


@unittest.skipUnless(Gdk.Display.get_default(), "needs a desktop")
class CopyText(unittest.TestCase):
    def setUp(self):
        self.done, self.jobs = [], []
        for patch in (mock.patch.object(reading, "read", self.read),
                      mock.patch.object(output, "save_state"),
                      # The window is never shown, so the tests stay invisible.
                      mock.patch.object(overlay.OverlayWindow, "open")):
            patch.start()
            self.addCleanup(patch.stop)
        self.session = overlay.SnipSession(
            [MonitorShot(0, 0, 0, 100, 80, canvas())], dict(output.DEFAULTS),
            lambda *result: self.done.append(result))
        self.window = self.session.windows[0]
        self.addCleanup(self.window.destroy)

    def read(self, image, done):
        job = mock.Mock()
        self.jobs.append((image, done, job))
        return job

    def copy_text(self):
        self.window.on_key(None, Press(Gdk.KEY_C, CTRL | SHIFT))

    def start(self):
        self.window.select(Rect(10, 10, 50, 40))
        self.copy_text()
        return self.jobs[-1]

    def test_nothing_happens_without_a_selection(self):
        self.copy_text()
        self.assertEqual((self.jobs, self.done), ([], []))

    def test_found_text_ends_the_snip(self):
        image, done, _job = self.start()
        self.assertEqual((image.get_width(), image.get_height()), (50, 40))
        self.assertEqual(self.window.message, overlay.READING)
        self.assertEqual(self.done, [])
        done("hello there", None)
        self.assertEqual(self.done[0][:2], ("read", "hello there"))

    def test_no_text_keeps_the_snip_open(self):
        self.start()[1]("", None)
        self.assertEqual(self.done, [])
        self.assertEqual(self.window.message, overlay.NO_TEXT)
        self.assertTrue(self.window.toolbar.get_sensitive())
        self.window.select(Rect(0, 0, 90, 70))
        self.assertIsNone(self.window.message)

    def test_an_error_is_shown_on_the_snip(self):
        self.start()[1](None, "It failed.")
        self.assertEqual(self.done, [])
        self.assertEqual(self.window.message, "It failed.")

    def test_escape_stops_the_reading_first_and_then_the_snip(self):
        job = self.start()[2]
        self.window.on_key(None, ESC)
        job.cancel.assert_called_once()
        self.assertEqual((self.done, self.window.message), ([], None))
        self.assertEqual(self.window.sel, Rect(10, 10, 50, 40))
        self.window.on_key(None, ESC)
        self.assertEqual(self.done[0][0], None)

    def test_the_selection_cannot_change_while_it_is_read(self):
        job = self.start()[2]
        self.window.on_key(None, Press(Gdk.KEY_Right))
        self.window.on_press(None, Press(button=1, x=30, y=30))
        self.copy_text()
        self.assertEqual(self.window.sel, Rect(10, 10, 50, 40))
        self.assertIsNone(self.window.drag)
        self.assertEqual(len(self.jobs), 1)
        job.cancel.assert_not_called()

    def test_a_drag_ends_when_reading_starts(self):
        self.window.set_cursor = mock.Mock()    # needs a visible window
        self.window.select(Rect(10, 10, 50, 40))
        self.window.on_press(None, Press(button=1, x=30, y=30))
        self.copy_text()
        self.window.on_motion(None, Press(x=60, y=60))
        self.window.on_release(None, Press(button=1, x=60, y=60))
        self.assertEqual(self.window.sel, Rect(10, 10, 50, 40))

    def test_closing_the_snip_stops_the_reading(self):
        job = self.start()[2]
        self.session.finish()
        job.cancel.assert_called_once()

    def test_ctrl_c_still_copies_the_image(self):
        self.window.select(Rect(10, 10, 50, 40))
        self.window.on_key(None, Press(Gdk.KEY_c, CTRL))
        self.assertEqual(self.done[0][0], "copy")
        self.assertEqual(self.jobs, [])


class Notification(unittest.TestCase):
    def test_it_gives_the_number_of_words_and_never_the_text(self):
        for text, body in (("secret", "1 word"), ("my\n\nsecret", "2 words")):
            with mock.patch.object(output, "copy_text") as copy:
                me = mock.Mock()
                app.App.on_read(me, text, None)
            copy.assert_called_once_with(text)
            me.notify.assert_called_once_with("Text copied", body)

    def test_without_text_the_clipboard_does_not_change(self):
        for result, title in ((("", None), "No text found"),
                              ((None, "It failed."), "Could not read the text")):
            me = mock.Mock()
            with mock.patch.object(output, "copy_text") as copy:
                app.App.on_read(me, *result)
            copy.assert_not_called()
            self.assertEqual(me.notify.call_args.args[0], title)


if __name__ == "__main__":
    unittest.main()
