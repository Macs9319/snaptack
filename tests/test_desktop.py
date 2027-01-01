import tempfile
import unittest

from gi.repository import Gio

from snaptack.desktop import EXTENSION_ID, LoginStart, QuietExtension


class Login(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.login = LoginStart(home.name + "/autostart")

    def test_on_and_off(self):
        self.assertFalse(self.login.on)
        self.login.set(False)
        self.login.set(True)
        self.assertTrue(self.login.on)
        self.login.set(False)
        self.assertFalse(self.login.on)
        self.assertFalse(self.login.path.exists())

    def test_switched_off_by_another_program(self):
        for line in ("Hidden=true", "X-GNOME-Autostart-enabled=false"):
            self.login.set(True)
            with open(self.login.path, "a") as f:
                f.write(line + "\n")
            self.assertFalse(self.login.on)
            self.login.set(True)
            self.assertTrue(self.login.on)

    def test_entry_of_a_copy_that_is_gone_counts_as_off(self):
        self.login.set(True)
        text = self.login.path.read_text()
        self.login.path.write_text(text.replace("TryExec=", "TryExec=/gone"))
        self.assertFalse(self.login.on)

    def test_damaged_entry_counts_as_off(self):
        self.login.set(True)
        self.login.path.write_bytes(b"\xff nonsense")
        self.assertFalse(self.login.on)


class Quiet(unittest.TestCase):
    def test_leaves_other_extensions_alone(self):
        quiet = QuietExtension(Gio.memory_settings_backend_new())
        quiet.settings.set_strv("enabled-extensions", ["a@b"])
        quiet.settings.set_strv("disabled-extensions", ["c@d", EXTENSION_ID])
        self.assertFalse(quiet.on)
        quiet.set(True)
        quiet.set(True)
        self.assertTrue(quiet.on)
        self.assertEqual(quiet.settings.get_strv("enabled-extensions"),
                         ["a@b", EXTENSION_ID])
        self.assertEqual(quiet.settings.get_strv("disabled-extensions"), ["c@d"])
        quiet.set(False)
        self.assertFalse(quiet.on)
        self.assertEqual(quiet.settings.get_strv("enabled-extensions"), ["a@b"])


if __name__ == "__main__":
    unittest.main()
