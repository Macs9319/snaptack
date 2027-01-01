import os
import tempfile
import unittest
from unittest import mock

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")

from snaptack import output, sharing
from snaptack.geometry import Rect
from snaptack.sharing import FasterSnips, Outcome

MONITORS = [Rect(1536, 0, 3072, 1728), Rect(0, 0, 1536, 864)]


class Streams(unittest.TestCase):
    def test_streams_are_matched_to_monitors_by_position(self):
        streams = [(41, {"position": (0, 0), "size": (1536, 864)}),
                   (42, {"position": (1536, 0), "size": (3072, 1728)})]
        self.assertEqual(sharing.match(streams, MONITORS), [42, 41])

    def test_every_monitor_must_be_shared(self):
        one = (41, {"position": (0, 0), "size": (1536, 864)})
        for streams in ([], [one], [one, one], [one, (42, {})],
                        [one, (42, {"position": (1536, 9), "size": (3072, 1728)})]):
            self.assertIsNone(sharing.match(streams, MONITORS))

    def test_frame_becomes_a_picture(self):
        pixels = bytes(range(4 * 2 * 3))
        picture = sharing.to_surface(2, 3, pixels)
        self.assertEqual((picture.get_width(), picture.get_height()), (2, 3))
        self.assertEqual(bytes(picture.get_data()), pixels)

    def test_padded_rows_are_read_correctly(self):
        rows = [bytes([n] * 8) for n in (1, 2, 3)]
        picture = sharing.to_surface(2, 3, b"".join(r + b"padding!" for r in rows))
        stride = picture.get_stride()
        data = bytes(picture.get_data())
        self.assertEqual([data[y * stride:y * stride + 8] for y in range(3)], rows)

    def test_impossible_frames_are_refused(self):
        for width, height, size in ((2, 3, 23), (0, 3, 0), (2, 3, 25),
                                    (100_000, 100_000, 8)):
            with self.assertRaises(ValueError):
                sharing.to_surface(width, height, bytes(size))


class Switch(unittest.TestCase):
    """FasterSnips with the desktop services replaced."""
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.setup, self.outcomes, self.tokens = "home", [], []

        def share(_bus, token, done):
            self.tokens.append(token)
            done(self.outcomes.pop(0))

        for target, name, value in (
                (output, "CONFIG", os.path.join(home.name, "state.json")),
                (sharing, "shared_capture", share),
                (sharing, "monitor_setup", lambda: self.setup),
                (sharing.capture, "screenshot_capture",
                 lambda _bus, done: done(["screenshot"], None))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.notify, self.changed = mock.Mock(), mock.Mock()
        self.restart()

    def restart(self):
        self.faster = FasterSnips(
            None, output.load_state(), self.notify, self.changed)

    def snip(self):
        done = mock.Mock()
        self.faster.grab(done)
        done.assert_called_once()
        return done.call_args.args

    def turn_on(self, outcome=Outcome(["shared"], "token 1")):
        self.outcomes.append(outcome)
        self.faster.toggle()

    def test_off_by_default_and_never_asks(self):
        self.assertFalse(self.faster.on)
        self.assertEqual(self.snip(), (["screenshot"], None))
        self.assertEqual(self.tokens, [])

    def test_permission_is_remembered_and_renewed(self):
        self.turn_on()
        self.assertTrue(self.faster.on)
        self.changed.assert_called()
        self.restart()
        for n in (2, 3):
            self.outcomes.append(Outcome(["shared"], f"token {n}"))
            self.assertEqual(self.snip(), (["shared"], None))
            self.restart()
        self.assertEqual(self.tokens, ["", "token 1", "token 2"])
        self.notify.assert_not_called()

    def test_failure_still_snips_and_keeps_a_valid_permission(self):
        self.turn_on()
        self.outcomes.append(Outcome(None, "token 2"))
        self.assertEqual(self.snip(), (["screenshot"], None))
        self.assertTrue(self.faster.on)

    def test_withdrawn_permission_turns_it_off_and_says_so(self):
        self.turn_on()
        self.outcomes.append(Outcome(None, ""))
        self.assertEqual(self.snip(), (["screenshot"], None))
        self.assertFalse(self.faster.on)
        self.notify.assert_called_once()
        self.snip()
        self.assertEqual(len(self.tokens), 2)       # did not ask again

    def test_each_monitor_setup_has_its_own_permission(self):
        self.turn_on()
        self.setup = "office"
        self.assertFalse(self.faster.on)
        self.assertEqual(self.snip(), (["screenshot"], None))
        self.setup = "home"
        self.assertTrue(self.faster.on)

    def test_refusing_leaves_it_off(self):
        self.turn_on(Outcome(None, "", "Choose every monitor."))
        self.assertFalse(self.faster.on)
        self.assertIn("Choose every monitor.", self.notify.call_args.args)

    def test_setup_that_delivers_no_picture_stays_off(self):
        self.turn_on(Outcome(None, "token 1", "No picture."))
        self.assertFalse(self.faster.on)

    def test_turning_off_forgets_every_permission(self):
        self.turn_on()
        self.setup = "office"
        self.turn_on()
        self.faster.toggle()
        self.assertEqual(output.load_state()["sharing"], {})

    def test_snipping_while_the_permission_dialog_is_open(self):
        with mock.patch.object(sharing, "shared_capture") as share:
            self.faster.toggle()
            self.faster.toggle()                    # no second dialog
            self.assertEqual(share.call_count, 1)
            self.assertEqual(self.snip(), (["screenshot"], None))

    def test_permissions_are_private(self):
        self.turn_on()
        self.assertEqual(os.stat(output.CONFIG).st_mode & 0o777, 0o600)

    def test_damaged_state_counts_as_off(self):
        for saved in ({"home": 5}, {"home": ""}):
            output.save_state({**output.DEFAULTS, "sharing": saved})
            self.restart()
            self.assertFalse(self.faster.on)


if __name__ == "__main__":
    unittest.main()
