import os
import tempfile
import unittest
from unittest import mock

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio

from snaptack import output, shortcuts
from snaptack.shortcuts import CUSTOM, CUSTOM_PATH, MEDIA, Shortcuts, normal, parse

SHELL = "org.gnome.shell.keybindings"
UI = "show-screenshot-ui"


class Memory(unittest.TestCase):
    """Settings in memory, so that tests never change the user's own."""
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patch = mock.patch.object(
            output, "CONFIG", os.path.join(home.name, "state.json"))
        patch.start()
        self.addCleanup(patch.stop)
        self.backend = Gio.memory_settings_backend_new()
        self.restart()

    def restart(self):
        self.shortcuts = Shortcuts(
            output.load_state(), "/usr/bin/snaptack", self.backend)

    def settings(self, schema, path=None):
        source = Gio.SettingsSchemaSource.get_default()
        return Gio.Settings.new_full(
            source.lookup(schema, True), self.backend, path)

    def add_custom(self, name, command, binding):
        media = self.settings(MEDIA)
        path = f"{CUSTOM_PATH}{name}/"
        media.set_strv("custom-keybindings",
                       media.get_strv("custom-keybindings") + [path])
        entry = self.settings(CUSTOM, path)
        entry.set_string("name", name)
        entry.set_string("command", command)
        entry.set_string("binding", binding)
        return entry

    def paths(self):
        return self.settings(MEDIA).get_strv("custom-keybindings")


class Setting(Memory):
    def test_set_change_and_remove(self):
        self.assertEqual(self.shortcuts.label("snip"), "")
        self.shortcuts.set("snip", "<Control><Alt>s")
        self.assertEqual(self.shortcuts.label("snip"), "Ctrl+Alt+S")
        entry = self.settings(CUSTOM, self.paths()[0])
        self.assertEqual(entry.get_string("command"), "/usr/bin/snaptack snip")
        self.shortcuts.set("snip", "F1")
        self.assertEqual(self.shortcuts.current("snip"), ["F1"])
        self.assertEqual(len(self.paths()), 1)
        self.shortcuts.set("snip", "")
        self.assertEqual(self.shortcuts.current("snip"), [])
        self.assertEqual((self.paths(), entry.get_string("command")), ([], ""))

    def test_shortcuts_made_in_gnome_settings_are_shown(self):
        self.add_custom("custom0", "/home/a/.local/bin/snaptack snip", "F2")
        self.add_custom("custom1", "'/home/a b/snaptack' toggle", "<Shift>F4")
        self.add_custom("custom2", "it's", "F5")
        self.add_custom("custom3", "snaptack snip --delay 3", "F6")
        self.add_custom("custom4", "snaptack paste", "")
        self.assertEqual(self.shortcuts.label("snip"), "F2")
        self.assertEqual(self.shortcuts.label("toggle"), "Shift+F4")
        self.assertEqual(self.shortcuts.label("paste"), "")

    def test_changing_replaces_everything_that_was_shown(self):
        mine = self.add_custom("custom0", "snaptack snip", "F2")
        self.add_custom("custom1", "snaptack snip", "F3")
        self.assertEqual(self.shortcuts.label("snip"), "F2 or F3")
        self.shortcuts.set("snip", "F7")
        self.assertEqual(self.shortcuts.label("snip"), "F7")
        self.assertEqual(mine.get_string("binding"), "F7")
        self.assertEqual(mine.get_string("command"), "/usr/bin/snaptack snip")
        self.assertEqual(self.paths(), [CUSTOM_PATH + "custom0/"])

    def test_malformed_paths_are_ignored(self):
        self.settings(MEDIA).set_strv("custom-keybindings", ["", "x", "//", "/a"])
        self.shortcuts.set("snip", "F1")
        self.assertEqual(self.shortcuts.label("snip"), "F1")


class TakingOver(Memory):
    def setUp(self):
        super().setUp()
        self.shell = self.settings(SHELL)
        self.shell.set_strv(UI, ["Print", "F1", "<Super>p"])

    def test_says_what_uses_a_shortcut(self):
        self.add_custom("Terminal", "kgx", "F9")
        self.shortcuts.set("paste", "F8")
        [other] = self.shortcuts.conflicts("F1", "snip")
        self.assertEqual((other.label, other.ours),
                         ("Take a screenshot interactively", False))
        self.assertEqual(self.shortcuts.conflicts("F9")[0].label, "Terminal")
        [own] = self.shortcuts.conflicts("F8", "snip")
        self.assertEqual((own.label, own.ours), ("Snaptack: Pin clipboard", True))
        self.assertEqual(self.shortcuts.conflicts("F8", "paste"), [])
        self.assertEqual(self.shortcuts.conflicts("F10"), [])

    def test_goes_back_to_its_earlier_use(self):
        for give_up in (lambda s: s.set("snip", "F7"),
                        lambda s: s.set("snip", ""),
                        Shortcuts.remove_all):
            self.shortcuts.set("snip", "F1")
            self.assertEqual(self.shell.get_strv(UI), ["Print", "<Super>p"])
            self.restart()
            give_up(self.shortcuts)
            self.assertEqual(self.shell.get_strv(UI), ["Print", "F1", "<Super>p"])
            self.assertEqual(self.shortcuts.state["taken"], [])

    def test_custom_shortcut_goes_back_unless_it_changed_meanwhile(self):
        entry = self.add_custom("Terminal", "kgx", "F9")
        self.shortcuts.set("snip", "F9")
        self.assertEqual(entry.get_string("binding"), "")
        self.shortcuts.set("snip", "F7")
        self.assertEqual(entry.get_string("binding"), "F9")
        self.shortcuts.set("snip", "F9")
        entry.set_string("binding", "F10")
        self.shortcuts.set("snip", "")
        self.assertEqual(entry.get_string("binding"), "F10")

    def test_other_changes_to_the_same_setting_survive(self):
        self.shortcuts.set("snip", "F1")
        self.shell.set_strv(UI, ["<Super>p", "F12"])
        self.shortcuts.set("snip", "")
        self.assertEqual(self.shell.get_strv(UI), ["<Super>p", "F1", "F12"])

    def test_not_given_back_if_something_else_uses_it_now(self):
        self.shortcuts.set("snip", "F1")
        self.add_custom("Terminal", "kgx", "F1")
        self.shortcuts.set("snip", "")
        self.assertEqual(self.shell.get_strv(UI), ["Print", "<Super>p"])

    def test_moving_between_snaptacks_commands(self):
        self.shortcuts.set("snip", "F1")
        self.shortcuts.set("paste", "F1")
        self.assertEqual(self.shortcuts.label("snip"), "")
        self.assertEqual(self.shortcuts.label("paste"), "F1")
        self.assertEqual(self.shell.get_strv(UI), ["Print", "<Super>p"])
        self.shortcuts.set("paste", "")
        self.assertEqual(self.shell.get_strv(UI), ["Print", "F1", "<Super>p"])

    def test_removing_all_includes_the_users_own(self):
        self.add_custom("custom0", "snaptack snip --delay 3", "F6")
        self.shortcuts.set("snip", "F1")
        other = self.add_custom("Terminal", "kgx", "F9")
        self.shortcuts.remove_all()
        self.assertEqual(self.paths(), [other.props.path])
        self.assertEqual(self.shell.get_strv(UI), ["Print", "F1", "<Super>p"])

    def test_damaged_records_are_dropped(self):
        self.shortcuts.state["taken"] = [
            5, [1, 2, 3, 4, 5], ["no.such.schema", "/", UI, "F1", 0],
            [SHELL, "/x/", "no-such-key", "F2", 0], [SHELL, "", UI, "F3", "x"]]
        self.shortcuts.set("snip", "F7")
        self.assertEqual(self.shortcuts.state["taken"], [])


class Writing(unittest.TestCase):
    def test_equivalent_spellings(self):
        self.assertEqual(normal("<Primary><Alt>S"), normal("<Alt><Control>s"))
        self.assertNotEqual(normal("F1"), normal("<Shift>F1"))
        normal("")

    def test_typed_shortcuts(self):
        for text, accel in (("Ctrl+Alt+S", "<Control><Alt>s"), ("f1", "F1"),
                            (" super + shift + a ", "<Super><Shift>a"),
                            ("Print", "Print"), ("Ctrl+page up", "<Control>Page_Up"),
                            ("Ctrl++", "<Control>plus"), ("PrtSc", "Print")):
            with self.subTest(text):
                self.assertEqual(normal(parse(text)), normal(accel))
                self.assertTrue(shortcuts.label(parse(text)))

    def test_unusable_shortcuts_are_explained(self):
        for text, message in (("s", "Add Ctrl"), ("Shift+s", "Add Ctrl"),
                              ("Return", "Add Ctrl"), ("", "no key"),
                              ("Foo+s", "Foo"), ("Ctrl+nonsense", "nonsense")):
            with self.subTest(text):
                with self.assertRaisesRegex(ValueError, message):
                    parse(text)


if __name__ == "__main__":
    unittest.main()
