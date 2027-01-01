"""The address of GitHub's form for reporting a problem.

Only versions are filled in. The browser opens the form, and nothing is sent
until the user submits it there.
"""
from urllib.parse import urlencode

from gi.repository import Gio, GLib

from . import __version__

FORM = "https://github.com/Macs9319/snaptack/issues/new"


def address(gnome):
    return FORM + "?" + urlencode({
        "template": "problem.yml", "snaptack": __version__,
        "ubuntu": GLib.get_os_info("PRETTY_NAME") or "", "gnome": gnome})


def gnome_version(bus):
    """Ask the running GNOME Shell, or return "" if it does not answer."""
    try:
        return bus.call_sync(
            "org.gnome.Shell", "/org/gnome/Shell",
            "org.freedesktop.DBus.Properties", "Get",
            GLib.Variant("(ss)", ("org.gnome.Shell", "ShellVersion")),
            None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()[0]
    except GLib.Error:
        return ""
