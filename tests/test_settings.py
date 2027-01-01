import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, Gio

from snaptack import __version__, report
from snaptack.desktop import QuietExtension
from snaptack.settings import SettingsWindow, ShortcutEntry
from snaptack.shortcuts import COMMANDS, DEFAULTS
from tests.test_shortcuts import SHELL, UI, Memory


class Switch:
    def __init__(self, on=False):
        self.on, self.installed, self.asking = on, True, False

    def set(self, on):
        self.on = on

    def toggle(self):
        self.asking = True      # the permission dialog is open


class Pins:
    def __init__(self):
        self.keeping, self.pins = True, []

    def set_keeping(self, keeping):
        self.keeping = keeping


@unittest.skipUnless(Gdk.Display.get_default(), "needs a desktop")
class Window(Memory):
    def setUp(self):
        super().setUp()
        self.pins, self.faster = Pins(), Switch()
        self.login, self.quiet = Switch(), Switch()
        self.on_delete = mock.Mock()

    def open(self, welcome=False, agree=True):
        window = SettingsWindow(
            self.pins, self.faster, self.login, self.quiet, self.shortcuts,
            self.on_delete, mock.Mock(), welcome)
        self.above = []
        window.set_keep_above = self.above.append
        window.confirm = mock.Mock(return_value=agree)
        self.addCleanup(window.destroy)
        return window

    def switch(self, window, title):
        return next(b for b, _ in window.switches
                    if title in b.get_label().replace("_", ""))

    def shown(self, window):
        return [window.rows[c][0].get_text() for c in COMMANDS]

    def test_switches_show_and_change_the_settings(self):
        window = self.open()
        for title, get in (("Keep pins", lambda: self.pins.keeping),
                           ("Start at login", lambda: self.login.on),
                           ("Quiet snips", lambda: self.quiet.on)):
            button = self.switch(window, title)
            for _ in range(2):
                self.assertEqual(button.get_active(), get())
                button.set_active(not button.get_active())
                self.assertEqual(button.get_active(), get())

    def test_changes_made_elsewhere_appear(self):
        window = self.open()
        self.login.on = True
        self.shortcuts.set("snip", "F7")
        window.refresh()
        self.assertTrue(self.switch(window, "Start at login").get_active())
        self.assertEqual(self.shown(window), ["F7", "None", "None"])

    def test_faster_snips_is_ticked_only_once_it_is_allowed(self):
        window = self.open()
        button = self.switch(window, "Faster snips")
        button.set_active(True)
        self.assertFalse(button.get_active())
        self.assertFalse(button.get_sensitive())
        self.assertFalse(self.above[-1])            # not over Ubuntu's dialog
        self.faster.asking, self.faster.on = False, True
        window.refresh()
        self.assertTrue(button.get_active() and button.get_sensitive())
        self.assertTrue(self.above[-1])

    def test_missing_extension_cannot_be_turned_on(self):
        self.quiet.installed = False
        button = self.switch(self.open(), "Quiet snips")
        self.assertFalse(button.get_sensitive())

    def test_used_shortcut_is_taken_over_only_if_the_user_agrees(self):
        shell = self.settings(SHELL)
        shell.set_strv(UI, ["F1"])
        window = self.open(agree=False)
        window.set_shortcut("snip", "F1")
        self.assertIn("Take a screenshot interactively",
                      window.confirm.call_args.args[1])
        self.assertEqual(shell.get_strv(UI), ["F1"])
        self.assertEqual(self.shown(window)[0], "None")
        window.confirm.return_value = True
        window.set_shortcut("snip", "F1")
        self.assertEqual(shell.get_strv(UI), [])
        self.assertEqual(self.shown(window)[0], "F1")
        window.rows["snip"][2].clicked()            # Remove
        self.assertEqual(shell.get_strv(UI), ["F1"])

    def test_welcome_changes_nothing_until_confirmed(self):
        window = self.open(welcome=True)
        self.assertEqual(self.shown(window),
                         ["Ctrl+Alt+S", "Ctrl+Alt+V", "Ctrl+Alt+H"])
        window.set_shortcut("toggle", "F8")
        window.set_shortcut("paste", "")
        self.assertTrue(self.switch(window, "Start at login").get_active())
        self.switch(window, "Quiet snips").set_active(False)
        self.assertEqual(self.paths(), [])
        self.assertFalse(self.login.on or self.quiet.on)
        window.confirm_welcome()
        self.assertEqual([self.shortcuts.current(c) for c in COMMANDS],
                         [[DEFAULTS["snip"]], [], ["F8"]])
        self.assertTrue(self.login.on)
        self.assertFalse(self.quiet.on)

    def test_closing_the_welcome_changes_nothing(self):
        self.open(welcome=True).destroy()
        self.assertEqual(self.paths(), [])
        self.assertFalse(self.login.on or self.quiet.on)

    def test_welcome_names_conflicts_and_asks_about_them(self):
        self.settings(SHELL).set_strv(UI, [DEFAULTS["snip"]])
        window = self.open(welcome=True, agree=False)
        self.assertIn("Take a screenshot", window.rows["snip"][3].get_text())
        window.confirm_welcome()
        self.assertEqual(self.shortcuts.current("snip"), [])
        self.assertEqual(self.shortcuts.current("paste"), [DEFAULTS["paste"]])

    def test_deleting_needs_confirmation(self):
        window = self.open(agree=False)
        window.delete()
        self.on_delete.assert_not_called()
        window.confirm.return_value = True
        window.delete()
        self.on_delete.assert_called_once_with()

    def test_every_control_has_its_own_name(self):
        window = self.open()
        names = [b.get_accessible().get_name()
                 for row in window.rows.values() for b in row[1:3]]
        self.assertEqual(len(set(names)), 6)

    def test_shortcut_can_be_pressed_or_typed(self):
        entry = ShortcutEntry()
        control_alt = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK
        self.assertTrue(entry.press(Gdk.KEY_s, control_alt))
        self.assertEqual(entry.get_text(), "Ctrl+Alt+S")
        self.assertEqual(entry.shortcut(), DEFAULTS["snip"].replace(
            "<Control>", "<Primary>"))
        for key in (Gdk.KEY_s, Gdk.KEY_Tab, Gdk.KEY_Return, Gdk.KEY_Left):
            self.assertFalse(entry.press(key, Gdk.ModifierType(0)))
        entry.set_text("super+f2")
        self.assertEqual(entry.shortcut(), "<Super>F2")


class Report(unittest.TestCase):
    def test_only_versions_are_filled_in(self):
        address = urlsplit(report.address("50.1"))
        self.assertEqual(address.netloc, "github.com")
        fields = {k: v[0] for k, v in parse_qs(address.query).items()}
        self.assertEqual(set(fields), {"template", "snaptack", "ubuntu", "gnome"})
        self.assertEqual((fields["snaptack"], fields["gnome"]),
                         (__version__, "50.1"))


if __name__ == "__main__":
    unittest.main()
