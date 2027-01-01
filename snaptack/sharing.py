"""Shared capture, which users know as "Faster snips".

GNOME's screenshots arrive as PNG files, and compressing several large monitors
takes seconds. Screen sharing hands over plain pixels instead. It needs its own
permission, so it is used only after the user turns it on, and a failed attempt
falls back to a screenshot capture.
"""
import os
import threading
from dataclasses import dataclass

import cairo
from gi.repository import Gdk, Gio, GLib

from . import capture, output
from .geometry import Rect

CAST = "org.freedesktop.portal.ScreenCast"
SESSION = "org.freedesktop.portal.Session"
TIMEOUT_MS = 3000       # a screenshot capture is faster than waiting longer
MAX_FAILURES = 3        # in a row, before the option turns itself off
SLOW_SECONDS = 1        # a screenshot capture this slow is worth a suggestion
MONITORS, HIDE_CURSOR, UNTIL_REVOKED = 1, 1, 2      # values from the portal API


@dataclass(frozen=True)
class Outcome:
    shots: list         # one capture.MonitorShot per monitor, or None
    token: str          # lets the next capture skip the dialog, or ""
    error: str = ""


def monitor_setup():
    """Describe the connected monitors; each setup needs its own permission."""
    return " ".join(f"{m.get_model()}:{r.x},{r.y},{r.w}x{r.h}"
                    for m, r in zip(_monitors(), _geometries()))


def _monitors():
    display = Gdk.Display.get_default()
    return [display.get_monitor(i) for i in range(display.get_n_monitors())]


def _geometries():
    return [Rect(g.x, g.y, g.width, g.height)
            for g in (m.get_geometry() for m in _monitors())]


def match(streams, monitors):
    """Return the stream id for each monitor, or None if any is not shared."""
    shared = {(properties.get("position"), properties.get("size")): node
              for node, properties in streams}
    nodes = [shared.get(((m.x, m.y), (m.w, m.h))) for m in monitors]
    return None if None in nodes else nodes


def to_surface(width, height, pixels):
    """Copy BGRx pixels, whose rows may be padded, into a cairo surface."""
    stride = len(pixels) // height if height > 0 else 0
    if width < 1 or stride < width * 4 or stride * height != len(pixels):
        raise ValueError("The shared picture has an unexpected size.")
    output.check_dimensions(width, height)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    target, step = surface.get_data(), surface.get_stride()
    if step == stride:
        target[:] = pixels
    else:
        source = memoryview(pixels)
        for y in range(height):
            target[y * step:y * step + width * 4] = \
                source[y * stride:y * stride + width * 4]
    surface.mark_dirty()
    return surface


def load_gstreamer():
    """Load what reads the pictures. Raises ValueError or ImportError."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    if not all(Gst.ElementFactory.find(n) for n in ("pipewiresrc", "appsink")):
        raise ValueError("GStreamer's PipeWire support is not installed.")
    return Gst


def shared_capture(bus, token, done):
    """Take one picture of every monitor, then call done(Outcome).

    Without a token from an earlier call, GNOME asks the user for permission.
    """
    _SharedCapture(bus, token, done).begin()


class _SharedCapture:
    def __init__(self, bus, token, done):
        self.bus, self.token, self.done = bus, token, done
        self.session = None
        self.request = None     # the portal request being answered
        self.timer = 0
        self.finished = threading.Event()
        self.pictures = {}      # monitor index -> surface
        self.monitors = _geometries()
        self.new_token = token      # stays valid until the portal has used it

    def begin(self):
        try:
            self.gst = load_gstreamer()
        except (ImportError, ValueError, GLib.Error) as error:
            self.finish(error=str(error))
            return
        if self.token:          # no dialog to wait for
            self.start_timer()
        capture.register(self.bus, self.registered)

    def start_timer(self):
        self.stop_timer()
        self.timer = GLib.timeout_add(TIMEOUT_MS, self.timed_out)

    def stop_timer(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def timed_out(self):
        self.timer = 0
        self.finish(error="Screen sharing did not answer in time.")
        return False

    def ask(self, method, arguments, options, then):
        """Call the portal; then(results) runs only if it succeeded."""
        def answered(code, results, error):
            if not self.done:
                return
            self.request = None
            if code == 0:
                then(results)
            else:
                self.finish(error=error or "Screen sharing was not allowed.")

        self.request = capture.Request(
            self.bus, CAST, method, arguments, options, answered)

    def registered(self, available):
        if not self.done:
            return
        if not available:
            self.finish(error="The screen sharing service is not responding.")
            return
        name = f"snaptack{GLib.random_int()}"
        self.ask("CreateSession", [],
                 {"session_handle_token": GLib.Variant("s", name)}, self.created)

    def created(self, results):
        self.session = GLib.Variant("o", results["session_handle"])
        options = {"types": GLib.Variant("u", MONITORS),
                   "multiple": GLib.Variant("b", True),
                   "cursor_mode": GLib.Variant("u", HIDE_CURSOR),
                   "persist_mode": GLib.Variant("u", UNTIL_REVOKED)}
        if self.token:
            options["restore_token"] = GLib.Variant("s", self.token)
        self.new_token = ""     # each token works only once
        self.ask("SelectSources", [self.session], options, self.selected)

    def selected(self, _results):
        self.ask("Start", [self.session, GLib.Variant("s", "")], {}, self.started)

    def started(self, results):
        self.start_timer()
        nodes = match(results.get("streams", []), self.monitors)
        if not nodes:
            self.finish(error="Choose every monitor when Ubuntu asks.")
            return
        self.new_token = results.get("restore_token", "")
        if not self.new_token:
            self.finish(error="Let Ubuntu remember your choice when it asks.")
            return
        self.bus.call_with_unix_fd_list(
            capture.PORTAL, capture.PORTAL_PATH, CAST, "OpenPipeWireRemote",
            GLib.Variant.new_tuple(self.session, GLib.Variant("a{sv}", {})),
            None, Gio.DBusCallFlags.NONE, TIMEOUT_MS, None, None,
            self.opened, nodes)

    def opened(self, bus, result, nodes):
        try:
            handle, fds = bus.call_with_unix_fd_list_finish(result)
            fd = fds.get(handle.unpack()[0])
        except GLib.Error as error:
            self.finish(error=error.message)
            return
        # Connecting can block for a long time, which must not freeze Snaptack.
        threading.Thread(target=self.play, args=(nodes, fd), daemon=True).start()

    def play(self, nodes, fd):
        """Runs in its own thread until the capture is finished."""
        pipelines = []
        try:
            for index, node in enumerate(nodes):
                pipeline = self.gst.parse_launch(
                    f"pipewiresrc fd={fd} path={int(node)} num-buffers=1 "
                    "! video/x-raw,format=BGRx "
                    "! appsink name=sink emit-signals=true sync=false")
                pipelines.append(pipeline)
                pipeline.get_by_name("sink").connect(
                    "new-sample", self.arrived, index)
                pipeline.set_state(self.gst.State.PLAYING)
        except GLib.Error as error:
            GLib.idle_add(self.failed, error.message)
        self.finished.wait()
        for pipeline in pipelines:
            pipeline.set_state(self.gst.State.NULL)
        os.close(fd)        # only now, because the pipelines share it by number

    def arrived(self, sink, index):
        """Runs in a GStreamer thread."""
        sample = sink.emit("pull-sample")
        size = sample.get_caps().get_structure(0)
        buffer = sample.get_buffer()
        surface = None
        ok, mapped = buffer.map(self.gst.MapFlags.READ)
        if ok:
            try:
                surface = to_surface(
                    size.get_value("width"), size.get_value("height"), mapped.data)
            except ValueError as error:
                GLib.idle_add(self.failed, str(error))
            finally:
                buffer.unmap(mapped)
        if surface:
            GLib.idle_add(self.collect, index, surface,
                          priority=GLib.PRIORITY_DEFAULT)
        return self.gst.FlowReturn.OK

    def failed(self, error):
        self.finish(error=error)
        return False

    def collect(self, index, surface):
        self.pictures[index] = surface
        if self.done and len(self.pictures) == len(self.monitors):
            self.finish([
                capture.MonitorShot(i, m.x, m.y, m.w, m.h, self.pictures[i])
                for i, m in enumerate(self.monitors)])
        return False

    def finish(self, shots=None, error=""):
        """Stop sharing, then report. Later events are ignored."""
        if not self.done:
            return
        done, self.done = self.done, None
        self.stop_timer()
        if self.request:        # takes down a dialog that is still open
            self.request.close()
        if self.session:
            self.bus.call(capture.PORTAL, self.session.unpack(), SESSION,
                          "Close", None, None, Gio.DBusCallFlags.NONE, -1, None, None)
        self.finished.set()
        done(Outcome(shots, self.new_token, error))


class FasterSnips:
    """The switch in the Settings window, and the capture that depends on it."""
    def __init__(self, bus, state, notify, changed):
        """notify: called with a title, a text, and perhaps kind and button.
        changed: called when `on` or `asking` may have changed.
        """
        self.bus, self.state = bus, state
        self.notify, self.changed = notify, changed
        self.asking = False
        self._slow = None       # monitor setup of the last snip, if it was slow

    def _token(self):
        token = self.state["shared_capture"].get(monitor_setup())
        return token if isinstance(token, str) else ""

    def _remember(self, setup, token, failures=0):
        for name, value in (("shared_capture", token), ("failures", failures)):
            others = {k: v for k, v in self.state[name].items() if k != setup}
            self.state[name] = {**others, setup: value} if value else others
        self._no_suggestion(setup)
        output.save_state(self.state)
        self.changed()

    def _no_suggestion(self, *setups):
        """The user knows the option there, so never suggest it again."""
        known = self.state["suggested"]
        self.state["suggested"] = known + [s for s in setups if s not in known]

    @property
    def on(self):
        """Whether the monitors connected now can be captured this way."""
        return bool(self._token())

    def prepare(self):
        """Load what the first snip would otherwise have to wait for."""
        if self.on:
            try:
                load_gstreamer()
            except (ImportError, ValueError, GLib.Error):
                pass        # the snip reports it
        return False

    def toggle(self):
        if self.asking:
            return
        if self.on:
            self._no_suggestion(*self.state["shared_capture"])
            self.state["shared_capture"], self.state["failures"] = {}, {}
            output.save_state(self.state)
            self.changed()
        else:
            self.turn_on()

    def turn_on(self):
        """Ask for the permission, unless it is already there."""
        if self.asking or self.on:
            return
        self.asking, setup = True, monitor_setup()
        self.changed()

        def answered(outcome):
            self.asking = False
            self._remember(setup, outcome.token if outcome.shots else "")
            if not outcome.shots:
                self.notify("Faster snips are still off", outcome.error)

        shared_capture(self.bus, "", answered)

    def grab(self, done):
        """Capture the desktop, then call done(shots, error_message)."""
        token, setup = self._token(), monitor_setup()
        self._slow = None
        if not token:
            self._screenshot(setup, done)
            return

        def answered(outcome):
            failures = 0 if outcome.shots else self._failures(setup) + 1
            keep = outcome.token and failures < MAX_FAILURES
            self._remember(setup, outcome.token if keep else "",
                           failures if keep else 0)
            if not keep:
                reason = (f"They failed {failures} times in a row."
                          if outcome.token else outcome.error)
                self.notify("Faster snips were turned off",
                            f"{reason} Snips still work, only slower. "
                            "You can turn it on again in Snaptack\u2019s settings.")
            if outcome.shots:
                done(outcome.shots, None)
            else:
                self._screenshot(setup, done)

        shared_capture(self.bus, token, answered)

    def _failures(self, setup):
        count = self.state["failures"].get(setup)
        return count if isinstance(count, int) else 0

    def _screenshot(self, setup, done):
        def took(seconds):
            if seconds > SLOW_SECONDS:
                self._slow = setup

        capture.screenshot_capture(self.bus, done, took)

    def suggest(self):
        """After a snip: mention the option if it would have been faster."""
        setup, self._slow = self._slow, None
        if not setup or setup != monitor_setup() or self.on or self.asking \
                or setup in self.state["suggested"]:
            return
        try:
            load_gstreamer()
        except (ImportError, ValueError, GLib.Error):
            return              # it cannot work on this computer
        self._no_suggestion(setup)
        output.save_state(self.state)
        self.notify("Snips can appear faster",
                    "Screenshots of these monitors are slow. Faster snips use "
                    "screen sharing instead, which needs your permission.",
                    kind="faster", button=("Turn on", "app.faster-snips"))
