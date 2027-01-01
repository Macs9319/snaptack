"""What Snaptack sets up on the desktop for one user, besides shortcuts."""
import os
from pathlib import Path

from gi.repository import Gio, GLib

from . import APP_ID, APP_NAME

EXTENSION_ID = "quiet@snaptack.local"
CODE = Path(__file__).resolve().parent.parent
PACKAGED = CODE == Path("/usr/share/snaptack")      # not a checkout
# The command that starts this copy.
PROGRAM = "/usr/bin/snaptack" if PACKAGED else str(CODE / "bin/snaptack")


class LoginStart:
    """Starting when the user logs in."""
    def __init__(self, folder=None):
        folder = folder or os.path.join(GLib.get_user_config_dir(), "autostart")
        self.path = Path(folder, f"{APP_ID}.desktop")

    @property
    def on(self):
        entry = GLib.KeyFile()
        try:
            entry.load_from_file(str(self.path), GLib.KeyFileFlags.NONE)
        except GLib.Error:
            return False
        # Other programs switch an entry off with one of these.
        return not (self._flag(entry, "Hidden", False)
                    or not self._flag(entry, "X-GNOME-Autostart-enabled", True))

    @staticmethod
    def _flag(entry, name, default):
        try:
            return entry.get_boolean("Desktop Entry", name)
        except GLib.Error:
            return default

    def set(self, on):
        """Raises OSError if the entry cannot be changed."""
        if not on:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # TryExec: do nothing once the package is removed.
        self.path.write_text(
            f"[Desktop Entry]\nType=Application\nName={APP_NAME}\n"
            f"Comment=Snip, annotate and pin screenshots\nIcon={APP_ID}\n"
            f'StartupNotify=false\nTryExec={PROGRAM}\nExec="{PROGRAM}"\n')


class QuietExtension:
    """The GNOME Shell extension that skips the flash and shutter sound."""
    def __init__(self, backend=None):
        source = Gio.SettingsSchemaSource.get_default()
        schema = source and source.lookup("org.gnome.shell", True)
        self.settings = schema and Gio.Settings.new_full(schema, backend, None)

    @property
    def installed(self):
        return bool(self.settings) and any(
            os.path.isdir(os.path.join(
                folder, "gnome-shell/extensions", EXTENSION_ID))
            for folder in (GLib.get_user_data_dir(), *GLib.get_system_data_dirs()))

    def _listed(self, key):
        return EXTENSION_ID in self.settings.get_strv(key)

    @property
    def on(self):
        return bool(self.settings) and self._listed("enabled-extensions") \
            and not self._listed("disabled-extensions")

    def set(self, on):
        if not self.settings:
            return
        for key, listed in (("disabled-extensions", False),
                            ("enabled-extensions", on)):
            others = [e for e in self.settings.get_strv(key) if e != EXTENSION_ID]
            if listed != self._listed(key):
                self.settings.set_strv(key, others + [EXTENSION_ID] * listed)
