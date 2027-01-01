#!/usr/bin/python3
"""Install Snaptack for the current user (no root needed), or --uninstall it."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from gi.repository import Gio, GLib

APP_ID = "local.snaptack.App"
HERE = Path(__file__).resolve().parent
DATA = Path(GLib.get_user_data_dir())
LIB = DATA / "snaptack"
BIN = Path.home() / ".local/bin/snaptack"
DESKTOP = DATA / f"applications/{APP_ID}.desktop"
ICON = DATA / f"icons/hicolor/scalable/apps/{APP_ID}.svg"
AUTOSTART = Path(GLib.get_user_config_dir()) / f"autostart/{APP_ID}.desktop"
EXTENSION_ID = "quiet@snaptack.local"
EXTENSION = DATA / "gnome-shell/extensions" / EXTENSION_ID
STATE = Path(GLib.get_user_state_dir()) / "snaptack"    # holds the kept pins
TAKEN = LIB / "replaced-keys.json"
MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
SCHEMAS = (MEDIA, "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
           "org.gnome.mutter.wayland.keybindings",
           "org.gnome.desktop.wm.keybindings")

# Plain commands go straight to the running instance, which is much faster than
# starting Python. If it is not running, or for anything else, start normally.
# Python runs isolated (-I) so that it never imports modules from the current
# folder, PYTHONPATH or the user's site-packages.
LAUNCHER = """#!/bin/sh
if [ $# -eq 1 ]; then
    case "$1" in snip|paste|toggle)
        /usr/bin/gdbus call --session --timeout 5 --dest local.snaptack.App \\
            --object-path /local/snaptack/App \\
            --method org.gtk.Actions.Activate "$1" "[]" "{{}}" \\
            >/dev/null 2>&1 && exit 0 ;;
    esac
fi
exec /usr/bin/python3 -I {run} "$@"
"""
RUN = """import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snaptack.__main__  # noqa: E402,F401
"""


def settings(schema, path=None):
    if not Gio.SettingsSchemaSource.get_default().lookup(schema, True):
        return None
    return (Gio.Settings.new_with_path(schema, path) if path
            else Gio.Settings.new(schema))


def normal(accel):
    accel = accel.lower().replace("<primary>", "<control>").replace("<ctrl>", "<control>")
    *mods, key = accel.replace("<", " <").replace(">", "> ").split() or [""]
    return tuple(sorted(mods)), key


def users_of(accel):
    """Yield (settings, key, label) for every shortcut already using accel."""
    for schema in SCHEMAS:
        s = settings(schema)
        for key in s.props.settings_schema.list_keys() if s else []:
            value = s.get_value(key)
            if value.get_type_string() == "as" and key != "custom-keybindings" \
                    and any(normal(a) == normal(accel) for a in value.unpack()):
                yield s, key, f"{schema} {key}"
    media = settings(MEDIA)
    for path in media.get_strv("custom-keybindings") if media else []:
        if "/snaptack-" not in path:
            s = settings(MEDIA + ".custom-keybinding", path)
            if normal(s.get_string("binding")) == normal(accel):
                yield s, "binding", f"custom shortcut '{s.get_string('name')}'"


def bind(name, label, accel, command, replace):
    media = settings(MEDIA)
    if not media:
        print(f"  GNOME shortcuts not available; bind '{command}' yourself.")
        return
    users = list(users_of(accel))
    if users and not replace:
        print(f"  {label}: {accel} is already used by {users[0][2]}; NOT bound.")
        print("    Pick another key, or rerun with --replace-keys.")
        return
    taken = json.loads(TAKEN.read_text()) if TAKEN.exists() else []
    for s, key, _label in users:
        old = s.get_value(key)
        taken.append([s.props.schema_id, s.props.path, key, old.print_(True)])
        if old.get_type_string() == "as":
            s.set_strv(key, [a for a in old.unpack() if normal(a) != normal(accel)])
        else:
            s.set_string(key, "")
    if taken:
        TAKEN.write_text(json.dumps(taken))
    path = f"{KEY_PATH}snaptack-{name}/"
    paths = media.get_strv("custom-keybindings")
    if path not in paths:
        media.set_strv("custom-keybindings", paths + [path])
    s = settings(MEDIA + ".custom-keybinding", path)
    s.set_string("name", f"Snaptack: {label}")
    s.set_string("command", command)
    s.set_string("binding", accel)
    print(f"  {label}: {accel}")


def enable_extension(enabled):
    s = settings("org.gnome.shell")
    if s:
        others = [e for e in s.get_strv("enabled-extensions") if e != EXTENSION_ID]
        s.set_strv("enabled-extensions", others + [EXTENSION_ID] * enabled)


def install(args):
    LIB.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(LIB / "snaptack", ignore_errors=True)
    shutil.copytree(HERE / "snaptack", LIB / "snaptack",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (LIB / "run.py").write_text(RUN)
    for f in (BIN, DESKTOP, ICON, AUTOSTART):
        f.parent.mkdir(parents=True, exist_ok=True)
    BIN.write_text(LAUNCHER.format(run=shlex.quote(str(LIB / "run.py"))))
    BIN.chmod(0o755)
    shutil.copy(HERE / "snaptack/data/snaptack.svg", ICON)
    entry = (f"[Desktop Entry]\nType=Application\nName=Snaptack\n"
             f"Comment=Snip, annotate and pin screenshots\nIcon={APP_ID}\n"
             f"Categories=Utility;GTK;\nStartupNotify=false\n")
    DESKTOP.write_text(entry + f'Exec="{BIN}" snip\n')
    if args.no_autostart:
        AUTOSTART.unlink(missing_ok=True)
    else:
        AUTOSTART.write_text(entry + f'Exec="{BIN}"\n')
    new = not EXTENSION.exists()
    shutil.copytree(HERE / "shell-extension", EXTENSION, dirs_exist_ok=True)
    enable_extension(True)
    subprocess.run(["update-desktop-database", DESKTOP.parent], check=False)
    print(f"Installed {BIN}\nShortcuts:")
    program = shlex.quote(str(BIN))
    bind("snip", "Snip", args.snip_key, f"{program} snip", args.replace_keys)
    bind("paste", "Pin clipboard", args.pin_key, f"{program} paste", args.replace_keys)
    bind("toggle", "Hide or show pins", args.toggle_key, f"{program} toggle",
         args.replace_keys)
    Gio.Settings.sync()
    if new:
        print("Log out and back in once to silence the flash and shutter sound.")


def stop_running_instance():
    """Quit Snaptack and wait, so that it cannot store pins after we delete them."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    running = lambda: bus.call_sync(
        "org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner",
        GLib.Variant("(s)", (APP_ID,)), None, 0, 5000, None).unpack()[0]
    if BIN.exists() and running():
        subprocess.run([BIN, "quit"], check=False)
        for _ in range(150):
            if not running():
                return
            time.sleep(0.1)


def uninstall():
    try:
        stop_running_instance()
    except GLib.Error as error:     # no session bus, for example over SSH
        print(f"Could not check for a running Snaptack: {error.message}")
    media = settings(MEDIA)
    if media:
        paths = media.get_strv("custom-keybindings")
        for path in (p for p in paths if "/snaptack-" in p):
            s = settings(MEDIA + ".custom-keybinding", path)
            for key in ("name", "command", "binding"):
                s.reset(key)
        media.set_strv("custom-keybindings",
                       [p for p in paths if "/snaptack-" not in p])
    # Newest first, so the oldest saved value wins.
    for schema, path, key, old in reversed(
            json.loads(TAKEN.read_text()) if TAKEN.exists() else []):
        relocatable = schema.endswith(".custom-keybinding")
        s = settings(schema, path if relocatable else None)
        if s:
            s.set_value(key, GLib.Variant.parse(None, old, None, None))
    enable_extension(False)
    Gio.Settings.sync()
    shutil.rmtree(LIB, ignore_errors=True)
    shutil.rmtree(EXTENSION, ignore_errors=True)
    shutil.rmtree(STATE, ignore_errors=True)
    for f in (BIN, DESKTOP, ICON, AUTOSTART):
        f.unlink(missing_ok=True)
    print("Snaptack and its kept pins removed, and replaced shortcuts restored.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snip-key", default="<Control><Alt>s")
    p.add_argument("--pin-key", default="<Control><Alt>v")
    p.add_argument("--toggle-key", default="<Control><Alt>h")
    p.add_argument("--replace-keys", action="store_true",
                   help="take over shortcuts that something else uses")
    p.add_argument("--no-autostart", action="store_true")
    p.add_argument("--uninstall", action="store_true")
    options = p.parse_args()
    uninstall() if options.uninstall else install(options)
