import json
import re
import unittest
from pathlib import Path

from gi.repository import Gio

from snaptack import __version__, output
from snaptack.desktop import EXTENSION_ID, LoginStart, QuietExtension
from snaptack.legacy import APP_ID, EXTENSION_ID as OLD_EXTENSION, ScriptInstall
from snaptack.shortcuts import CUSTOM_PATH
from tests.test_shortcuts import SHELL, UI, Memory

ROOT = Path(__file__).resolve().parent.parent


class Replacing(Memory):
    """A computer on which install.py was run with --replace-keys."""
    def setUp(self):
        super().setUp()
        self.home = Path(output.CONFIG).parent
        self.old = ScriptInstall(
            self.home, self.home / "data", self.home / "config")
        self.launcher = str(self.old.launcher)
        for path in (*self.old.files, self.old.code / "run.py",
                     self.old.code / "snaptack/app.py",
                     self.old.extension / "extension.js"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[Desktop Entry]\nType=Application\n")
        self.add_custom("snaptack-snip", f"{self.launcher} snip", "F1")
        self.add_custom("custom0", f"{self.launcher} snip --delay 3", "F2")
        self.shell = self.settings(SHELL)
        self.shell.set_strv(UI, ["Print"])
        self.old.taken.write_text(json.dumps([
            [SHELL, "/org/gnome/shell/keybindings/", UI, "['F1', 'Print']"],
            "damaged", [SHELL, "", "no-such-key", "['F9']"]]))
        self.login = LoginStart(self.home / "config/autostart")
        self.quiet = QuietExtension(self.backend)
        self.quiet.settings.set_strv("enabled-extensions", ["a@b", OLD_EXTENSION])
        output.save_state({**output.DEFAULTS, "color": 3, "sharing": {"home": "t"}})
        self.restart()

    def replace(self):
        return self.old.replace(self.shortcuts.state, self.shortcuts, self.login,
                         self.quiet)

    def test_everything_carries_over_and_nothing_old_remains(self):
        self.assertTrue(self.old.found)
        self.assertTrue(self.replace())
        self.assertFalse(self.old.found)
        left = [p for p in self.home.rglob("*")
                if p.name in ("snaptack", APP_ID, OLD_EXTENSION)
                or APP_ID in p.name]
        self.assertEqual(left, [])
        commands = [e.get_string("command") for e in self.shortcuts._entries()]
        self.assertEqual(commands, ["/usr/bin/snaptack snip",
                                    "/usr/bin/snaptack snip --delay 3"])
        self.assertEqual(self.shortcuts.current("snip"), ["F1"])
        self.assertTrue(self.login.on)
        self.assertEqual(self.quiet.settings.get_strv("enabled-extensions"),
                         ["a@b", EXTENSION_ID])
        state = output.load_state()
        self.assertEqual((state["color"], state["shared_capture"]), (3, {}))

    def test_replaced_shortcut_is_still_given_back(self):
        self.replace()
        self.assertEqual(self.shell.get_strv(UI), ["Print"])
        self.restart()
        self.shortcuts.set("snip", "F7")
        self.assertEqual(self.shell.get_strv(UI), ["F1", "Print"])

    def test_what_was_off_stays_off(self):
        self.old.login.set(False)
        self.quiet.settings.set_strv("enabled-extensions", [])
        self.replace()
        self.assertFalse(self.login.on or self.quiet.on)

    def test_interrupted_replacement_can_be_repeated(self):
        taken = self.old.taken.read_text()
        self.replace()
        self.old.code.mkdir()
        (self.old.code / "run.py").write_text("")
        self.old.taken.write_text(taken)
        self.replace()
        self.assertEqual(len(self.shortcuts.state["taken"]), 1)
        self.assertTrue(self.login.on and self.quiet.on)

    def test_works_without_earlier_settings(self):
        Path(output.CONFIG).unlink()
        self.restart()
        self.replace()
        self.assertTrue(Path(output.CONFIG).exists())       # no welcome


class Package(unittest.TestCase):
    def test_files_agree_with_the_code(self):
        from snaptack import APP_ID as NEW
        changelog = (ROOT / "debian/changelog").read_text()
        self.assertEqual(re.match(r"snaptack \((.*?)\)", changelog)[1], __version__)
        install = (ROOT / "debian/install").read_text()
        self.assertIn(f"extensions/{EXTENSION_ID}", install)
        metadata = json.loads((ROOT / "shell-extension/metadata.json").read_text())
        self.assertEqual(metadata["uuid"], EXTENSION_ID)
        entry = Gio.File.new_for_path(str(ROOT / f"data/{NEW}.desktop"))
        self.assertTrue(entry.query_exists(None))
        for path in ("bin/snaptack", "shell-extension/extension.js"):
            self.assertIn(NEW, (ROOT / path).read_text())


if __name__ == "__main__":
    unittest.main()
