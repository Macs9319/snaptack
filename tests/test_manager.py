import json
import os
import tempfile
import unittest
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")

from snaptack import output, pin, shortcuts, tray
from snaptack.pin import PinManager
from snaptack.store import Placement, PinStore
from tests.test_store import image

RealPin = pin.Pin


class Window:
    """Stands in for a pin's window, so that tests do not need a screen."""
    largest_x = None        # a smaller monitor moves returning pins left
    broken = None           # key of a pin that fails to appear

    def __init__(self, manager, key, pixbuf, position=None, density=1.0,
                 returning=None):
        if key == self.broken:
            raise ValueError("cannot be drawn")
        self.manager, self.key, self.pixbuf = manager, key, pixbuf
        self.marked_temporary = False
        self.position = position or (0, 0)
        if returning:
            self.position = returning.x, returning.y
        if self.largest_x is not None:
            self.position = min(self.position[0], self.largest_x), \
                self.position[1]
        self.returned_to = self.position
        self.hidden_position = self.position if manager.hidden else None
        self.visible = self.was_visible = not manager.hidden

    def placement(self):
        x, y = self.hidden_position or self.position
        return Placement(x, y, 1, 1, 1, int(self.key))

    def refresh(self):
        pass

    def get_position(self):
        return self.position

    def move(self, x, y):
        self.position = x, y

    def show_at(self, x, y):
        self.move(x, y)
        self.visible = self.was_visible = True

    def hide(self):
        self.visible = False

    def dismiss(self):
        self.manager.forget(self)


class ManagerTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.folder = os.path.join(home.name, "pins")
        for target, name, value in (
                (output, "CONFIG", os.path.join(home.name, "state.json")),
                (pin, "Pin", Window)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.start()
        self.addCleanup(lambda: self.manager.finish_storing())

    def start(self):
        self.manager = PinManager(output.load_state(), PinStore(self.folder))
        self.manager.bring_back()

    def restart(self):
        self.manager.finish_storing()
        self.start()

    def stored(self):
        self.manager.finish_storing()
        return {os.path.splitext(name)[0] for name in os.listdir(self.folder)}


class TemporaryPins(ManagerTest):
    def test_temporary_pin_stays_open_but_leaves_nothing_on_disk(self):
        kept, temporary = self.manager.add(image()), self.manager.add(image())
        self.stored()
        self.manager.set_temporary(temporary, True)
        names = os.listdir(self.folder)             # at once, without a flush
        self.assertEqual({n.split(".")[0] for n in names}, {kept.key})
        self.assertIn(temporary, self.manager.pins)
        self.assertFalse(self.manager.keeps(temporary))
        self.manager.placed(temporary)              # moved
        self.manager.keep(temporary)             # rotated
        self.assertEqual(self.stored(), {kept.key})
        self.restart()
        self.assertEqual([p.key for p in self.manager.pins], [kept.key])

    def test_moving_just_before_making_temporary_stores_nothing(self):
        moved = self.manager.add(image())
        self.manager.placed(moved)
        self.manager.set_temporary(moved, True)
        self.assertEqual(self.stored(), set())

    def test_unticking_keeps_the_pin_as_it_is_now(self):
        changed = self.manager.add(image(4, 3))
        self.manager.set_temporary(changed, True)
        changed.pixbuf = image(3, 4)
        changed.move(70, 80)
        self.manager.set_temporary(changed, False)
        self.assertTrue(self.manager.keeps(changed))
        self.restart()
        [back] = self.manager.pins
        self.assertEqual(back.position, (70, 80))
        self.assertEqual(back.pixbuf.get_width(), 3)


class KeepingSwitch(ManagerTest):
    def test_on_by_default(self):
        self.assertTrue(self.manager.keeping)

    def test_turning_off_deletes_copies_and_keeps_pins_open(self):
        pins = [self.manager.add(image()), self.manager.add(image())]
        self.stored()
        with open(os.path.join(self.folder, "9.json"), "w") as f:
            f.write("a damaged pin that could not be shown")
        self.manager.set_keeping(False)
        self.assertEqual(os.listdir(self.folder), [])
        self.assertEqual(self.manager.pins, pins)
        self.assertFalse(any(map(self.manager.keeps, pins)))

    def test_choice_survives_a_restart_and_new_pins_are_temporary(self):
        self.manager.set_keeping(False)
        self.restart()
        self.assertFalse(self.manager.keeping)
        new = self.manager.add(image())
        self.manager.placed(new)
        self.assertFalse(self.manager.keeps(new))
        self.assertEqual(self.stored(), set())

    def test_copies_left_behind_are_deleted_at_start_while_off(self):
        self.manager.add(image())
        self.stored()
        self.manager.state["keep_pins"] = False     # stopped before deleting
        self.manager.bring_back()
        self.assertEqual(os.listdir(self.folder), [])

    def test_turning_on_keeps_all_but_pins_the_user_made_temporary(self):
        old, ticked = self.manager.add(image()), self.manager.add(image())
        self.manager.set_temporary(ticked, True)
        self.manager.set_keeping(False)
        new = self.manager.add(image())
        ticked_while_off = self.manager.add(image())
        self.manager.set_temporary(ticked_while_off, True)
        self.manager.set_temporary(new, False)
        self.assertEqual(self.stored(), set())
        self.manager.set_keeping(True)
        self.assertEqual(self.stored(), {old.key, new.key})


class HiddenPins(ManagerTest):
    def test_hidden_pins_return_hidden_and_go_back_to_their_place(self):
        self.manager.add(image(), (30, 40))
        self.manager.add(image(), (-50, 60))
        self.manager.toggle()
        self.restart()
        self.assertTrue(self.manager.hidden)
        self.assertEqual([p.was_visible for p in self.manager.pins], [False] * 2)
        self.restart()                              # still hidden next time
        self.assertTrue(self.manager.hidden)
        self.manager.toggle()
        self.assertTrue(all(p.visible for p in self.manager.pins))
        self.assertEqual([p.position for p in self.manager.pins],
                         [(30, 40), (-50, 60)])

    def test_hidden_state_is_stored_without_a_clean_stop(self):
        self.manager.add(image())
        self.stored()
        self.manager.toggle()
        self.start()                                # no finish_storing
        self.assertTrue(self.manager.hidden)

    def test_visible_pins_return_visible(self):
        self.manager.add(image())
        self.manager.toggle()
        self.manager.toggle()
        self.restart()
        self.assertFalse(self.manager.hidden)
        self.assertTrue(self.manager.pins[0].visible)

    def test_nothing_is_hidden_when_no_pins_return(self):
        self.manager.set_temporary(self.manager.add(image()), True)
        self.manager.toggle()
        self.restart()
        self.assertFalse(self.manager.hidden)
        self.assertFalse(output.load_state()["hidden"])

    def test_reminder_can_be_withdrawn_once_pins_are_shown(self):
        self.manager.on_shown = mock.Mock()
        self.manager.add(image())
        self.manager.toggle()
        self.manager.on_shown.assert_not_called()
        self.manager.add(image())                   # shows the others too
        self.manager.on_shown.assert_called_once_with()


    def test_closing_hidden_pins_withdraws_the_reminder(self):
        self.manager.on_shown = mock.Mock()
        self.manager.add(image())
        self.manager.add(image())
        self.manager.toggle()
        self.manager.close_all()
        self.manager.on_shown.assert_called_once_with()
        self.assertFalse(self.manager.hidden)


class MissingMonitor(ManagerTest):
    def test_new_position_is_kept_when_the_monitor_comes_back(self):
        for hidden in (False, True):
            with self.subTest(hidden=hidden):
                self.manager.close_all()
                self.manager.add(image(), (1500, 40))
                if hidden:
                    self.manager.toggle()
                with mock.patch.object(Window, "largest_x", 900):
                    self.restart()
                self.restart()
                [back] = self.manager.pins
                self.assertEqual(back.position, (900, 40))


class DamagedPins(ManagerTest):
    def test_pin_that_cannot_be_shown_does_not_stop_the_others(self):
        first, bad, last = (self.manager.add(image()) for _ in range(3))
        with mock.patch.object(Window, "broken", bad.key):
            self.restart()
        self.assertEqual([p.key for p in self.manager.pins], [first.key, last.key])


class PinSize(unittest.TestCase):
    def test_every_zoom_can_be_drawn(self):
        for width, height, density, zoom, scale in (
                (3840, 1080, 0.1, 1, 1), (20_000, 10, 1, 1, 2),
                (10, 90_000, 1, 8, 3), (4, 3, 10, 0, 1), (4, 3, 0.1, 8, 2)):
            with self.subTest(width=width, density=density, scale=scale):
                window = mock.Mock(density=density, pixbuf=image(width, height))
                window.get_scale_factor.return_value = scale
                RealPin.set_zoom(window, zoom)
                longest = max(RealPin.logical_size(window))
                self.assertLess((longest + 2) * scale, 32767)

    def test_usual_zooms_are_exact(self):
        window = mock.Mock(density=1, pixbuf=image(5000, 100))
        window.get_scale_factor.return_value = 1
        RealPin.set_zoom(window, 1)
        self.assertEqual(window.zoom, 1)


class ToggleShortcut(unittest.TestCase):
    def test_finds_the_shortcut_the_user_has(self):
        find = shortcuts.label_for
        others = [("/home/a/.local/bin/snaptack snip", "F1"), ("it's", "F2")]
        self.assertEqual(
            find("toggle", others + [("'/home/a b/snaptack' toggle", "<Shift>F4")]),
            "Shift+F4")
        self.assertEqual(
            find("toggle", [("snaptack toggle", "<Primary><Alt>h")]), "Ctrl+Alt+H")
        self.assertIsNone(find("toggle", others))
        self.assertIsNone(find("toggle", [("snaptack toggle", "")]))


class TrayMenu(unittest.TestCase):
    @mock.patch.object(tray.Gio, "bus_watch_name_on_connection", mock.Mock())
    def test_tick_box_follows_its_setting(self):
        on = [True]
        menu = tray.Tray(mock.Mock(), [
            ("Plain", None), ("Switch", None, lambda: on[0])], None)
        props = lambda i: {k: v.unpack() for k, v in menu._props(i).items()}
        self.assertEqual(props(1), {"label": "Plain"})
        self.assertEqual(props(2), {"label": "Switch", "toggle-type": "checkmark",
                                    "toggle-state": 1})
        on[0] = False
        self.assertEqual(props(2)["toggle-state"], 0)


class RememberedState(ManagerTest):
    def test_failed_save_leaves_the_old_choices(self):
        output.save_state({**output.DEFAULTS, "keep_pins": False})
        with mock.patch.object(json, "dump", side_effect=OSError):
            output.save_state(dict(output.DEFAULTS))
        self.assertFalse(output.load_state()["keep_pins"])


if __name__ == "__main__":
    unittest.main()
