"""Grab the whole desktop and split it into one image per monitor."""
import os
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import cairo
from gi.repository import Gdk, Gio, GLib

from . import APP_ID, native

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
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


def _register(bus, then):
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


def grab(bus, done):
    """Capture the desktop, then call done(surface, error_message)."""
    if not os.environ.get("WAYLAND_DISPLAY"):
        root = Gdk.get_default_root_window()
        pixbuf = Gdk.pixbuf_get_from_window(
            root, 0, 0, root.get_width(), root.get_height())
        if pixbuf:
            done(native.pixbuf_to_surface(pixbuf), None)
        else:
            done(None, "The X server refused the screen capture.")
        return

    def registered(available):
        if available:
            _grab_portal(bus, done)
        else:
            wake_portal(bus)
            done(None, "Ubuntu's screenshot service is not responding yet. "
                       "Please try again in a moment.")

    _register(bus, registered)


def _grab_portal(bus, done):
    token = f"snaptack{GLib.random_int()}"
    sender = bus.get_unique_name()[1:].replace(".", "_")
    path = f"{PORTAL_PATH}/request/{sender}/{token}"

    def finish(surface, error):
        bus.signal_unsubscribe(subscription)
        done(surface, error)

    def on_response(_bus, _sender, _path, _iface, _signal, params):
        code, results = params.unpack()
        if code != 0:
            finish(None, DENIED)
            return
        uri = urlparse(results.get("uri", ""))
        if uri.scheme != "file" or uri.netloc:
            finish(None, "The screenshot service returned no local file.")
            return
        filename = unquote(uri.path)
        try:
            surface = cairo.ImageSurface.create_from_png(filename)
        except (OSError, cairo.Error) as error:
            finish(None, f"Could not read the screenshot: {error}")
            return
        finally:
            # The portal wrote this file only for us; don't leave it behind.
            try:
                os.unlink(filename)
            except OSError:
                pass
        finish(surface, None)

    def on_called(source, result):
        try:
            source.call_finish(result)
        except GLib.Error as error:
            finish(None, f"The screenshot service failed: {error.message}")

    subscription = bus.signal_subscribe(
        PORTAL, "org.freedesktop.portal.Request", "Response", path, None,
        Gio.DBusSignalFlags.NONE, on_response)
    # Ask our shell extension to skip the flash and shutter sound. Calls to the
    # shell are ordered, and without the extension this simply does nothing.
    try:
        bus.call_sync("org.gnome.Shell", "/local/snaptack/Quiet",
                      "local.snaptack.Quiet", "QuietNext", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 500, None)
    except GLib.Error:
        pass
    options = {"handle_token": GLib.Variant("s", token),
               "interactive": GLib.Variant("b", False)}
    bus.call(PORTAL, PORTAL_PATH, "org.freedesktop.portal.Screenshot",
             "Screenshot", GLib.Variant("(sa{sv})", ("", options)),
             None, Gio.DBusCallFlags.NONE, -1, None, on_called)
