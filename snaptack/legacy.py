"""Take over from a copy that install.py set up before there was a package."""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

from . import output
from .desktop import LoginStart
from .shortcuts import CUSTOM

APP_ID = "local.snaptack.App"
EXTENSION_ID = "quiet@snaptack.local"


class ScriptInstall:
    def __init__(self, home=None, data=None, config=None):
        data = Path(data or GLib.get_user_data_dir())
        self.code = data / "snaptack"
        self.launcher = Path(home or Path.home(), ".local/bin/snaptack")
        self.taken = self.code / "replaced-keys.json"
        self.login = LoginStart(
            Path(config or GLib.get_user_config_dir(), "autostart"), APP_ID)
        self.extension = data / "gnome-shell/extensions" / EXTENSION_ID
        self.files = [
            self.launcher, self.login.path,
            data / f"applications/{APP_ID}.desktop",
            data / f"icons/hicolor/scalable/apps/{APP_ID}.svg"]

    @property
    def found(self):
        return (self.code / "run.py").is_file()

    def stop(self):
        """Quit the old copy if it is running. Returns False if it goes on."""
        if not self.found:
            return True
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            if self._running(bus):
                subprocess.run([self.launcher, "quit"], check=False, timeout=15)
            for _ in range(150):        # it may still be storing pins
                if not self._running(bus):
                    return True
                time.sleep(0.1)
        except (GLib.Error, OSError, subprocess.TimeoutExpired):
            pass
        return False

    @staticmethod
    def _running(bus):
        return bus.call_sync(
            "org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner",
            GLib.Variant("(s)", (APP_ID,)), None, Gio.DBusCallFlags.NONE,
            5000, None).unpack()[0]

    def replace(self, state, shortcuts, login, quiet):
        """Carry over what the user set up, then remove the old copy.

        The code goes last, so that an interrupted attempt is repeated.
        Returns False if something could not be removed.
        """
        shortcuts.adopt(str(self.launcher), self._taken(shortcuts))
        output.save_state(state)
        quiet.replace(EXTENSION_ID)
        Gio.Settings.sync()
        try:
            if self.login.on:
                login.set(True)
            for path in self.files:
                path.unlink(missing_ok=True)
            for folder in (self.extension, self.code):
                if folder.exists():
                    shutil.rmtree(folder)
        except OSError as error:        # tried again at the next start
            print(f"snaptack: could not remove the old copy: {error}", file=sys.stderr)
            return False
        return True

    def _taken(self, shortcuts):
        """What the old copy took over, one shortcut at a time.

        It stored whole settings as they were before. Whatever is missing from
        them now is what it took.
        """
        try:
            records = json.loads(self.taken.read_text())
        except (OSError, ValueError):
            return []
        found = []
        for record in records if isinstance(records, list) else []:
            try:
                schema, path, key, stored = record
                before = GLib.Variant.parse(None, stored, None, None).unpack()
            except (TypeError, ValueError, GLib.Error):
                continue
            now = shortcuts.value(schema, path if schema == CUSTOM else None, key)
            if now is None:
                continue
            if isinstance(before, str):
                before, now = [before], [now]
            found += [[schema, path, key, accel, place]
                      for place, accel in enumerate(before)
                      if accel and accel not in now]
        return found
