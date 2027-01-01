"""Single-instance application: commands, tray and wiring."""
import argparse
import os
import sys

from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk

from . import APP_ID, APP_NAME, __version__, capture, native, output, report, sharing
from .desktop import PACKAGED, PROGRAM, LoginStart, QuietExtension
from .legacy import ScriptInstall
from .overlay import SnipSession
from .pin import PinManager
from .settings import SettingsWindow
from .shortcuts import Shortcuts
from .store import PinStore
from .tray import Tray

CSS = b"""
window.snaptack-overlay, window.snaptack-pin { background: transparent; }
.snaptack-bar { background: #1d1f27; border-radius: 9px; padding: 5px; }
.snaptack-bar button { padding: 4px; margin: 0; min-width: 22px; min-height: 22px;
  border: none; border-radius: 6px; background: transparent; box-shadow: none; }
.snaptack-bar button:hover { background: #343846; }
.snaptack-bar button:disabled { opacity: 0.35; }
.snaptack-bar button.active { background: #4a5064; box-shadow: inset 0 -2px #ff7a59; }
.snaptack-bar button.primary { background: #ff7a59; }
.snaptack-bar separator { background: #3a3e4c; min-width: 1px; }
.snaptack-text, .snaptack-text text { background: transparent; }
"""


def parser():
    p = argparse.ArgumentParser(
        prog="snaptack", description="Snip, annotate and pin screenshots.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command")
    snip = sub.add_parser("snip", help="select and annotate a screen region")
    snip.add_argument("--delay", type=int, default=0, metavar="SECONDS")
    snip.add_argument("--image", metavar="FILE",
                      help="use a PNG file instead of capturing the screen")
    sub.add_parser("paste", help="pin the clipboard image or text")
    pin = sub.add_parser("pin", help="pin an image file")
    pin.add_argument("file")
    sub.add_parser("toggle", help="hide or show all pins")
    sub.add_parser("quit", help="stop the running instance")
    return p


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.session = None
        self.capturing = False
        self.window = None      # the Settings window, while it is open
        self.welcoming = False  # the first start, until the welcome is closed

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()     # stay alive for pins, the clipboard and the tray
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        first_start = not os.path.lexists(output.CONFIG)
        self.state = output.load_state()
        self.shortcuts = Shortcuts(self.state, PROGRAM)
        script = ScriptInstall()
        if PACKAGED and script.found:
            first_start = False
            if script.replace(self.state, self.shortcuts, LoginStart(),
                              QuietExtension()):
                GLib.idle_add(self.explain_replacement)
        self.pins = PinManager(
            self.state,
            PinStore(output.PINS, on_failure=lambda reason: GLib.idle_add(
                self.warn_not_stored, reason)),
            on_shown=lambda: self.withdraw_notification("hidden"),
            on_read=self.on_read)
        self.bus = self.get_dbus_connection()
        capture.wake_portal(self.bus)
        # The launcher script triggers these over D-Bus, which skips the cost
        # of starting a second Python process for every key press.
        for name, run in (("snip", self.snip_from_outside), ("paste", self.paste),
                          ("toggle", self.pins.toggle),
                          ("faster-snips", lambda: self.faster.turn_on())):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=run: run())
            self.add_action(action)
        self.faster = sharing.FasterSnips(
            self.bus, self.state, self.notify, self.refresh_settings)
        self.tray = Tray(self.bus, [
            ("Snip", self.snip),
            ("Snip in 3 seconds", lambda: self.snip(3)),
            ("Pin clipboard", self.paste), None,
            ("Hide / show pins", self.pins.toggle),
            ("Make pins clickable again", self.pins.restore_input),
            ("Close all pins", self.pins.close_all), None,
            ("Settings\u2026", self.show_settings),
            ("Quit", self.quit)], self.snip)
        # A permission only counts for the monitors it was given for.
        Gdk.Screen.get_default().connect(
            "monitors-changed", lambda _screen: self.refresh_settings())
        self.pins.bring_back()
        GLib.idle_add(self.faster.prepare)
        # Wait, in case the command that started Snaptack shows the pins.
        GLib.idle_add(self.remind_of_hidden_pins)
        if first_start:
            self.welcoming = True
            GLib.idle_add(self.show_welcome)    # unless this is only "quit"

    def do_shutdown(self):
        if self.session:
            self.session.finish()       # also stops a reading under way
        if hasattr(self, "pins"):
            self.pins.stop_reading()
            self.pins.finish_storing()
        Gtk.Application.do_shutdown(self)

    def do_command_line(self, command_line):
        try:
            args = parser().parse_args(command_line.get_arguments()[1:])
        except SystemExit:      # a bad request must not stop this instance
            return 2
        if args.command == "snip":
            self.snip_from_outside(args.delay, args.image)
        elif args.command == "paste":
            self.paste()
        elif args.command == "pin":
            self.pin_file(args.file)
        elif args.command == "toggle":
            self.pins.toggle()
        elif args.command == "quit":
            self.quit()
        return 0

    def notify(self, title, body, kind="status", button=None):
        """Show a notification, replacing any earlier one of its kind.

        button: its label and the action it starts.
        """
        note = Gio.Notification.new(title)
        note.set_body(body)
        if button:
            note.add_button(*button)
        self.send_notification(kind, note)

    def warn_not_stored(self, reason):
        self.notify("Pins cannot be stored",
                    "They stay on screen, but may be lost when Snaptack stops."
                    + (f"\n{reason}." if reason else ""), "storing")
        return False

    def explain_replacement(self):
        self.notify("The old copy of Snaptack was removed",
                    "Your pins, settings and shortcuts are still here. Ubuntu "
                    "will ask for the screenshot permission once more. Log out "
                    "and back in once to keep snips quiet.", "replaced")
        return False

    def remind_of_hidden_pins(self):
        if self.pins.hidden:
            count = len(self.pins.pins)
            title, them = (("1 pin is hidden", "it") if count == 1
                           else (f"{count} pins are hidden", "them"))
            keys = self.shortcuts.label("toggle")
            how = (f"Press {keys}" if keys
                   else "Choose \u201cHide / show pins\u201d in the tray menu")
            self.notify(title, f"{how} to show {them}.", "hidden")
        return False

    @staticmethod
    def density():
        """Physical pixels per logical pixel, for images of unknown origin."""
        monitor = Gdk.Display.get_default().get_monitor(0)
        return float(monitor.get_scale_factor()) if monitor else 1.0

    def snip_from_outside(self, delay=0, image=None):
        """Snip for a shortcut, a command or the app's icon."""
        if self.welcoming:      # a snip would cover the welcome
            self.show_settings()
        else:
            self.snip(delay, image)

    def snip(self, delay=0, image=None):
        if self.session or self.capturing:
            return
        self.capturing = True
        if image:
            try:
                self.on_captured(capture.split_monitors(
                    native.pixbuf_to_surface(output.load_image(image))), None)
            except (GLib.Error, ValueError) as error:
                self.on_captured(None, getattr(error, "message", str(error)))
            return
        run = lambda: self.faster.grab(self.on_captured) and False
        GLib.timeout_add(min(delay, 3600) * 1000, run) if delay > 0 else run()

    def on_captured(self, shots, error):
        self.capturing = False
        if error == capture.DENIED:
            self.ask_permission()
            return
        if error:
            self.notify("Snip failed", error)
            return
        self.session = SnipSession(shots, self.state, self.on_snipped)

    def ask_permission(self):
        """Request access again from a focused window.

        GNOME can only show its permission dialog while some app has focus,
        so the first request fails when the shortcut is used on an empty desktop.
        """
        self.capturing = True
        box = Gtk.MessageDialog(
            message_type=Gtk.MessageType.INFO, title=APP_NAME,
            text="Allow Snaptack to take screenshots",
            secondary_text="Choose Continue, then allow screenshots when "
                           "Ubuntu asks. You only need to do this once.\n\n"
                           "If you refused earlier, turn it on in "
                           "Settings \u2192 Apps \u2192 Snaptack.")
        box.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                        "Con_tinue", Gtk.ResponseType.ACCEPT)
        box.set_default_response(Gtk.ResponseType.ACCEPT)

        def answered(_shots, error):
            box.destroy()
            self.capturing = False
            if error:
                self.notify("Snip failed", error)
            else:
                # That image shows our own window; take a clean one.
                self.capturing = True
                GLib.timeout_add(
                    400, lambda: self.faster.grab(self.on_captured) and False)

        def respond(_box, response):
            if response == Gtk.ResponseType.ACCEPT:
                box.set_sensitive(False)
                capture.screenshot_capture(self.bus, answered)
            else:
                box.destroy()
                self.capturing = False

        box.connect("response", respond)
        box.realize()
        box.present_with_time(GdkX11.x11_get_server_time(box.get_window()))

    def on_snipped(self, action, result, origin, scale):
        self.session = None
        GLib.idle_add(self.faster.suggest)
        if action == "copy":
            output.copy_image(result)
        elif action == "pin":
            self.pins.add(result, origin, scale)
        elif action == "read":
            self.on_read(result, None)

    def on_read(self, text, error):
        """Copy recognised text, or say why there is none."""
        if error:
            self.notify("Could not read the text", error)
        elif not text:
            self.notify("No text found", "The clipboard has not changed.")
        else:
            output.copy_text(text)
            # Only the amount: notifications stay in a list and can be seen
            # on the lock screen.
            words = len(text.split())
            self.notify("Text copied",
                        "1 word" if words == 1 else f"{words} words")

    def show_welcome(self):
        self.show_settings()
        output.save_state(self.state)       # the next start is not the first
        return False

    def show_settings(self):
        if not self.window:
            self.window = SettingsWindow(
                self.pins, self.faster, LoginStart(), QuietExtension(),
                self.shortcuts, self.delete_everything, self.report_problem,
                self.welcoming)
            self.window.connect("destroy", self.on_settings_closed)
        self.window.open()

    def on_settings_closed(self, _window):
        self.window, self.welcoming = None, False

    def refresh_settings(self):
        if self.window:
            self.window.refresh()

    def report_problem(self):
        address = report.address(report.gnome_version(self.bus))
        try:
            Gio.AppInfo.launch_default_for_uri(address, None)
        except GLib.Error as error:
            output.show_error(self.window, "Could not open the browser",
                              error.message)

    def delete_everything(self):
        """Remove all that Snaptack stored or set up for this user, and quit."""
        problems = []
        for remove in (self.shortcuts.remove_all,
                       lambda: LoginStart().set(False),
                       lambda: QuietExtension().set(False),
                       lambda: output.delete_state(self.state),
                       self.pins.delete_all):
            try:
                remove()
            except OSError as error:
                problems.append(str(error))
        Gio.Settings.sync()
        if problems:
            output.show_error(self.window, "Some data could not be deleted",
                              "\n".join(problems))
        self.quit()

    def paste(self):
        try:
            if not self.pins.paste(self.density()):
                self.notify("Nothing to pin",
                            "The clipboard has no image or text.")
        except ValueError as error:
            self.notify("Could not pin the clipboard", str(error))

    def pin_file(self, path):
        try:
            self.pins.add(output.load_image(path), None,
                          self.density())
        except (GLib.Error, ValueError) as error:
            self.notify("Could not open the image",
                        getattr(error, "message", str(error)))


def unsupported(environ):
    """Say why Snaptack cannot run in this session, or return None."""
    if environ.get("WAYLAND_DISPLAY"):
        return None
    return ("Snaptack needs a Wayland session, which is what Ubuntu 26.04 "
            "starts when you log in. This session is not one.")


def refuse(reason):
    print(f"snaptack: {reason}", file=sys.stderr)
    if Gtk.init_check()[0]:     # started from an icon, nobody sees the above
        box = Gtk.MessageDialog(
            message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
            title=APP_NAME, text="Snaptack cannot start",
            secondary_text=reason)
        box.run()
        box.destroy()
    return 1


def main():
    argv = sys.argv[1:]
    args = parser().parse_args(argv)        # report mistakes in this terminal
    reason = unsupported(os.environ)
    if reason:
        return refuse(reason)
    if PACKAGED and not ScriptInstall().stop():
        # Both copies would store the same pins.
        return refuse("An older copy of Snaptack is still running. Log out and "
                      "back in, then try again.")
    path = getattr(args, "file", None) or getattr(args, "image", None)
    if path:
        # The running instance has another working directory.
        argv = [os.path.abspath(a) if a == path else a for a in argv]
    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    return App().run([sys.argv[0]] + argv)
