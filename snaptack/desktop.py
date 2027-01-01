"""What Snaptack sets up on the desktop for one user, besides shortcuts."""
import os
from pathlib import Path

from gi.repository import Gio, GLib

from . import APP_ID, APP_NAME

EXTENSION_ID = "quiet@macs9319.github.io"
CODE = Path(__file__).resolve().parent.parent
PACKAGED = CODE == Path("/usr/share/snaptack")      # not a checkout
# The command that starts this copy.
PROGRAM = "/usr/bin/snaptack" if PACKAGED else str(CODE / "bin/snaptack")


class LoginStart:
    """Starting when the user logs in."""
    def __init__(self, folder=None, app_id=APP_ID):
        folder = folder or os.path.join(GLib.get_user_config_dir(), "autostart")
        self.path = Path(folder, f"{app_id}.desktop")

    @property
    def on(self):
        entry = GLib.KeyFile()
        try:
            entry.load_from_file(str(self.path), GLib.KeyFileFlags.NONE)
        except GLib.Error:
            return False
        try:        # GNOME skips an entry whose program is gone
            if not os.access(entry.get_string("Desktop Entry", "TryExec"), os.X_OK):
                return False
        except GLib.Error:
            pass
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

    def _listed(self, key, extension=EXTENSION_ID):
        return extension in self.settings.get_strv(key)

    def _list(self, key, listed, extension=EXTENSION_ID):
        if listed != self._listed(key, extension):
            others = [e for e in self.settings.get_strv(key) if e != extension]
            self.settings.set_strv(key, others + [extension] * listed)

    @property
    def on(self):
        return bool(self.settings) and self._listed("enabled-extensions") \
            and not self._listed("disabled-extensions")

    def set(self, on):
        if self.settings:
            self._list("disabled-extensions", False)
            self._list("enabled-extensions", on)

    def replace(self, old):
        """Take over from the extension that had this ID before."""
        if not self.settings:
            return
        if self._listed("enabled-extensions", old):
            self.set(not self._listed("disabled-extensions", old))
        for key in ("enabled-extensions", "disabled-extensions"):
            self._list(key, False, old)
