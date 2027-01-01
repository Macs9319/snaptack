"""Screenshot capture: one image per monitor, from the desktop's portal."""
import os
import time
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import cairo
from gi.repository import Gdk, Gio, GLib

from . import APP_ID

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
REQUEST = "org.freedesktop.portal.Request"
DENIED = "Snaptack is not allowed to take screenshots yet."


@dataclass
class MonitorShot:
    index: int
    x: int              # logical position and size, as GTK sees them
    y: int
    width: int
    height: int
    surface: cairo.ImageSurface

    @property
    def scale(self):
        """Image pixels per logical pixel."""
        return self.surface.get_width() / self.width


def split_monitors(surface):
    display = Gdk.Display.get_default()
    geoms = [display.get_monitor(i).get_geometry()
             for i in range(display.get_n_monitors())]
    left, top = min(g.x for g in geoms), min(g.y for g in geoms)
    f = surface.get_width() / (max(g.x + g.width for g in geoms) - left)
    shots = []
    for i, g in enumerate(geoms):
        part = cairo.ImageSurface(
            cairo.FORMAT_RGB24, round(g.width * f), round(g.height * f))
        ctx = cairo.Context(part)
        ctx.set_source_surface(
            surface, -round((g.x - left) * f), -round((g.y - top) * f))
        ctx.paint()
        shots.append(MonitorShot(i, g.x, g.y, g.width, g.height, part))
    return shots


def wake_portal(bus):
    """Start GNOME's half of the portal in case it is stuck.

    If anything uses the portal while nobody is logged in, that half fails to
    start and the portal then hangs for two minutes into the next session.
    Starting it directly releases the portal at once; otherwise it is a no-op.
    """
    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", ""):
        bus.call("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                 "org.freedesktop.systemd1.Manager", "StartUnit",
                 GLib.Variant("(ss)", ("xdg-desktop-portal-gnome.service", "fail")),
                 None, Gio.DBusCallFlags.NO_AUTO_START, -1, None, None)


def register(bus, then):
    """Tell the portal who we are, then call then(available).

    Permission is remembered by name, and a restarted portal forgets us, so
    this runs before every capture. Repeating it only gives a harmless error.
    """
    def on_reply(source, result):
        available = True
        try:
            source.call_finish(result)
        except GLib.Error as error:
            available = not (
                error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT)
                or any(error.matches(Gio.dbus_error_quark(), code) for code in (
                    Gio.DBusError.TIMED_OUT, Gio.DBusError.TIMEOUT,
                    Gio.DBusError.NO_REPLY, Gio.DBusError.SERVICE_UNKNOWN)))
        then(available)

    bus.call(PORTAL, PORTAL_PATH, "org.freedesktop.host.portal.Registry",
             "Register", GLib.Variant("(sa{sv})", (APP_ID, {})),
             None, Gio.DBusCallFlags.NONE, 6000, None, on_reply)


def screenshot_capture(bus, done, took=lambda seconds: None):
    """Capture every monitor, then call done(shots, error_message).

    shots: a MonitorShot for each monitor, or None.
    took: called just before a successful done() with the time the capture
    needed, unless part of that may have been spent waiting for the user.
    """
    def registered(available):
        if available:
            _ask_portal(bus, done, took)
        else:
            wake_portal(bus)
            done(None, "Ubuntu's screenshot service is not responding yet. "
                       "Please try again in a moment.")

    register(bus, registered)


class Request:
    """A portal call, answered later through then(code, results, error).

    code is 0 on success, and None if the call itself failed.
    """
    def __init__(self, bus, interface, method, arguments, options, then):
        self.bus, self.then = bus, then
        token = f"snaptack{GLib.random_int()}"
        sender = bus.get_unique_name()[1:].replace(".", "_")
        self.path = f"{PORTAL_PATH}/request/{sender}/{token}"
        self.subscription = bus.signal_subscribe(
            PORTAL, REQUEST, "Response", self.path, None,
            Gio.DBusSignalFlags.NONE,
            lambda *args: self._answer(*args[5].unpack(), None))
        options = {**options, "handle_token": GLib.Variant("s", token)}
        bus.call(PORTAL, PORTAL_PATH, interface, method,
                 GLib.Variant.new_tuple(*arguments, GLib.Variant("a{sv}", options)),
                 None, Gio.DBusCallFlags.NONE, -1, None, self._called)

    def _called(self, source, result):
        try:
            source.call_finish(result)
        except GLib.Error as error:
            self._answer(None, {}, error.message)

    def _answer(self, code, results, error):
        if self.subscription:
            self.bus.signal_unsubscribe(self.subscription)
            self.subscription = 0
            self.then(code, results, error)

    def close(self):
        """Give up; then() will not be called."""
        if self.subscription:
            self.bus.signal_unsubscribe(self.subscription)
            self.subscription = 0
            self.bus.call(PORTAL, self.path, REQUEST, "Close", None, None,
                          Gio.DBusCallFlags.NONE, -1, None, None)


def _look_up_permission(bus, allowed):
    """Call allowed() if the user has already allowed screenshots."""
    def on_reply(source, result):
        try:
            permissions = source.call_finish(result).unpack()[0]
        except GLib.Error:      # nobody was ever asked
            return
        if "yes" in permissions.get(APP_ID, []):
            allowed()

    store = "org.freedesktop.impl.portal.PermissionStore"
    bus.call(store, "/org/freedesktop/impl/portal/PermissionStore", store,
             "Lookup", GLib.Variant("(ss)", ("screenshot", "screenshot")),
             None, Gio.DBusCallFlags.NONE, -1, None, on_reply)


def _ask_portal(bus, done, took):
    def answered(code, results, error):
        if code is None:
            done(None, f"The screenshot service failed: {error}")
            return
        if code != 0:
            done(None, DENIED)
            return
        uri = urlparse(results.get("uri", ""))
        if uri.scheme != "file" or uri.netloc:
            done(None, "The screenshot service returned no local file.")
            return
        filename = unquote(uri.path)
        try:
            surface = cairo.ImageSurface.create_from_png(filename)
        except (OSError, cairo.Error) as error:
            done(None, f"Could not read the screenshot: {error}")
            return
        finally:
            # The portal wrote this file only for us; don't leave it behind.
            try:
                os.unlink(filename)
            except OSError:
                pass
        shots = split_monitors(surface)
        if no_dialog:
            took(time.monotonic() - started)
        done(shots, None)

    # Ask our shell extension to skip the flash and shutter sound. Calls to the
    # shell are ordered, and without the extension this simply does nothing.
    try:
        bus.call_sync("org.gnome.Shell", "/io/github/macs9319/Snaptack/Quiet",
                      "io.github.macs9319.Snaptack.Quiet", "QuietNext", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 500, None)
    except GLib.Error:
        pass
    # Without a stored permission, the portal shows a dialog first. This is asked
    # before the capture, so the answer cannot come from that dialog.
    no_dialog = []
    _look_up_permission(bus, lambda: no_dialog.append(True))
    started = time.monotonic()
    Request(bus, "org.freedesktop.portal.Screenshot", "Screenshot",
            [GLib.Variant("s", "")], {"interactive": GLib.Variant("b", False)},
            answered)
