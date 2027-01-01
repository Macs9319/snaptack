"""Pinned images: small always-on-top windows."""
import time

import cairo
from gi.repository import Gdk, GdkPixbuf, GdkX11, GLib, Gtk

from . import native, output
from .store import Placement

BORDER = 1
SETTLE_MS = 250     # store a pin once it has stopped changing for this long


class Pin(Gtk.Window):
    def __init__(self, manager, key, pixbuf, position=None, density=1.0,
                 returning=None):
        """returning: the Placement of a kept pin that is coming back."""
        super().__init__(title="Snaptack pin")
        self.key = key
        self.manager, self.pixbuf = manager, pixbuf
        self.density = density      # image pixels per logical pixel at 100%
        self.zoom = 1.0
        self.click_through = False
        self.marked_temporary = False      # the user ticked "Don't keep this pin"
        self.hidden_position = None       # position while hidden
        self.raised_at = time.time()
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.stick()
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.get_style_context().add_class("snaptack-pin")
        self.image = Gtk.Image()
        self.add(self.image)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.SCROLL_MASK)
        self.connect("button-press-event", self.on_press)
        self.connect("scroll-event", self.on_scroll)
        self.connect("key-press-event", self.on_key)
        self.connect("configure-event", self.on_moved)
        self.connect("focus-in-event", self.on_raised)
        self.connect("delete-event", lambda *_: self.dismiss() or True)
        if returning:
            position = returning.x, returning.y
            self.density = max(0.1, min(10, returning.density))
            self.raised_at = returning.raised_at
            self.set_zoom(returning.zoom)
            self.fade_to(returning.opacity)
        else:
            self.refresh()
        self.image.show()
        if position:
            self.move(round(position[0]) - BORDER, round(position[1]) - BORDER)
        else:
            self.set_position(Gtk.WindowPosition.CENTER)
        if returning:       # don't take the keyboard focus at login
            self.set_focus_on_map(False)
            if manager.hidden:
                self.hidden_position = (round(position[0]) - BORDER,
                                        round(position[1]) - BORDER)
            else:
                self.show()
            return
        self.realize()
        # A current timestamp puts the new pin above the existing ones.
        self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))

    def placement(self):
        """Where the image is, which is BORDER inside the window."""
        x, y = self.hidden_position or self.get_position()
        return Placement(x + BORDER, y + BORDER, self.zoom,
                         self.get_opacity(), self.density, self.raised_at)

    def dismiss(self):
        """Close the pin for good, as opposed to Snaptack stopping."""
        self.manager.forget(self)
        self.destroy()

    def on_moved(self, _widget, _event):
        self.manager.placed(self)
        return False

    def on_raised(self, _widget, _event):
        self.raised_at = time.time()
        self.manager.placed(self)
        return False

    def logical_size(self):
        k = self.zoom / self.density
        return (max(1, round(self.pixbuf.get_width() * k)),
                max(1, round(self.pixbuf.get_height() * k)))

    def refresh(self):
        w, h = self.logical_size()
        scale = self.get_scale_factor()
        surface = cairo.ImageSurface(
            cairo.FORMAT_ARGB32, (w + 2 * BORDER) * scale, (h + 2 * BORDER) * scale)
        surface.set_device_scale(scale, scale)
        ctx = cairo.Context(surface)
        ctx.set_source_rgba(1.0, 0.48, 0.35, 0.9)
        ctx.set_line_width(BORDER)
        if not self.manager.keeps(self):
            ctx.set_dash([6, 4])
        ctx.rectangle(BORDER / 2, BORDER / 2, w + BORDER, h + BORDER)
        ctx.stroke()
        ctx.rectangle(BORDER, BORDER, w, h)
        ctx.clip()
        ctx.translate(BORDER, BORDER)
        ctx.scale(w / self.pixbuf.get_width(), h / self.pixbuf.get_height())
        native.set_source_pixbuf(ctx, self.pixbuf)
        ctx.get_source().set_extend(cairo.EXTEND_PAD)
        ctx.paint()
        native.show_surface(self.image, surface)

    def set_zoom(self, zoom):
        longest = max(self.pixbuf.get_width(), self.pixbuf.get_height())
        # Keep the window between 24 and 4000 logical pixels.
        low, high = 24 * self.density / longest, 4000 * self.density / longest
        self.zoom = max(min(low, 1), min(max(high, 1), min(zoom, 8)))
        self.refresh()
        self.manager.placed(self)

    def transform(self, pixbuf):
        self.pixbuf = pixbuf
        self.refresh()
        self.manager.keep(self)

    def rotate(self, clockwise):
        turn = GdkPixbuf.PixbufRotation
        self.transform(self.pixbuf.rotate_simple(
            turn.CLOCKWISE if clockwise else turn.COUNTERCLOCKWISE))

    def fade(self, step):
        self.fade_to(self.get_opacity() + step)

    def fade_to(self, opacity):
        self.set_opacity(max(0.15, min(1.0, opacity)))
        self.manager.placed(self)

    def set_click_through(self, enabled):
        self.click_through = enabled
        native.set_click_through(self, enabled)

    # ---- input ---------------------------------------------------------

    def on_press(self, _widget, event):
        if event.button == 3 and event.type == Gdk.EventType.BUTTON_PRESS:
            self.menu().popup_at_pointer(event)
        elif event.button == 2:
            self.set_zoom(1.0)
        elif event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            self.dismiss()
        elif event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            self.present_with_time(event.time)
            self.begin_move_drag(1, int(event.x_root), int(event.y_root),
                                 event.time)
        return True

    def on_scroll(self, _widget, event):
        up = event.direction == Gdk.ScrollDirection.UP
        if not up and event.direction != Gdk.ScrollDirection.DOWN:
            return True
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            self.fade(0.08 if up else -0.08)
        else:
            self.set_zoom(self.zoom * (1.1 if up else 1 / 1.1))
        return True

    def on_key(self, _widget, event):
        key = Gdk.keyval_to_lower(event.keyval)
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        if key in (Gdk.KEY_Escape, Gdk.KEY_Delete):
            self.dismiss()
        elif ctrl and key == Gdk.KEY_c:
            output.copy_image(self.pixbuf)
        elif ctrl and key == Gdk.KEY_s:
            self.save()
        elif key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.set_zoom(self.zoom * 1.1)
        elif key in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.set_zoom(self.zoom / 1.1)
        elif key in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_zoom(1.0)
        elif key in (Gdk.KEY_1, Gdk.KEY_2):
            self.rotate(key == Gdk.KEY_2)
        elif key in (Gdk.KEY_3, Gdk.KEY_4):
            self.transform(self.pixbuf.flip(key == Gdk.KEY_3))
        elif key in ARROW_KEYS:
            x, y = self.get_position()
            dx, dy = ARROW_KEYS[key]
            self.move(x + dx, y + dy)
        return True

    def save(self):
        output.save_dialog(self, self.pixbuf, self.manager.state)

    def menu(self):
        menu = Gtk.Menu()
        entries = [
            ("Copy", lambda: output.copy_image(self.pixbuf)),
            ("Save as…", self.save), None,
            ("Original size", lambda: self.set_zoom(1.0)),
            ("Rotate left", lambda: self.rotate(False)),
            ("Rotate right", lambda: self.rotate(True)),
            ("Flip horizontally", lambda: self.transform(self.pixbuf.flip(True))),
            ("Flip vertically", lambda: self.transform(self.pixbuf.flip(False))),
            None,
            ("50% opacity", lambda: self.fade_to(0.5)),
            ("100% opacity", lambda: self.fade_to(1.0)),
            ("Click-through (undo from the tray)",
             lambda: self.set_click_through(True)),
            ("Don't keep this pin",
             lambda: self.manager.set_temporary(self, not self.marked_temporary),
             self.marked_temporary),
            None, ("Close", self.dismiss)]
        for entry in entries:
            if entry is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            if len(entry) > 2:      # a tick-box; the third item is its state
                item = Gtk.CheckMenuItem(label=entry[0], active=entry[2])
            else:
                item = Gtk.MenuItem(label=entry[0])
            item.connect("activate", lambda _i, run=entry[1]: run())
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(self)
        return menu


ARROW_KEYS = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
              Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}


class PinManager:
    def __init__(self, state, store, on_shown=lambda: None):
        """on_shown: called when hidden pins are shown again."""
        self.state, self.store, self.on_shown = state, store, on_shown
        self.pins = []
        self._settling = {}     # pin -> timer that will store its placement

    @property
    def hidden(self):
        return self.state["hidden"]

    @property
    def keeping(self):
        """Whether pins are kept unless the user makes them temporary."""
        return self.state["keep_pins"]

    def _remember(self, name, value):
        if self.state[name] != value:
            self.state[name] = value
            output.save_state(self.state)

    def keeps(self, pin):
        return self.keeping and not pin.marked_temporary

    def set_temporary(self, pin, temporary):
        pin.marked_temporary = temporary
        if temporary:
            self._stop_settling(pin)
            self.store.remove(pin.key)
        else:
            self.keep(pin)
        pin.refresh()       # the border shows whether it is kept

    def set_keeping(self, keeping):
        self._remember("keep_pins", keeping)
        if not keeping:
            self.store.clear()
        for pin in self.pins:
            self.keep(pin)
            pin.refresh()

    def add(self, pixbuf, position=None, density=1.0):
        if self.hidden:
            self.toggle()
        pin = Pin(self, str(time.time_ns()), pixbuf, position, density)
        self.pins.append(pin)
        self.keep(pin)
        return pin

    def bring_back(self):
        """Bring back the kept pins from the last run, hidden if they were."""
        if not self.keeping:
            self.store.clear()      # in case it stopped before deleting them
        for kept in self.store.load():
            self.pins.append(Pin(self, kept.key, kept.pixbuf,
                                 returning=kept.placement))
        self._remember("hidden", self.hidden and bool(self.pins))

    def placed(self, pin):
        """A pin moved, zoomed or faded: store that once it settles."""
        if pin not in self.pins or pin.hidden_position or not self.keeps(pin):
            return
        self._stop_settling(pin)
        self._settling[pin] = GLib.timeout_add(SETTLE_MS, self._settled, pin)

    def keep(self, pin):
        """Store a pin's image and placement, unless it is temporary."""
        if self.keeps(pin):
            self.store.save(pin.key, pin.pixbuf, pin.placement())

    def _stop_settling(self, pin):
        if pin in self._settling:
            GLib.source_remove(self._settling.pop(pin))

    def _settled(self, pin):
        del self._settling[pin]
        self.store.update(pin.key, pin.placement())
        return False

    def finish_storing(self):
        for pin, timer in list(self._settling.items()):
            GLib.source_remove(timer)
            self._settled(pin)
        self.store.flush(10)

    def forget(self, pin):
        """Drop a closed pin and its stored copy."""
        if pin in self.pins:
            self.pins.remove(pin)
            self._stop_settling(pin)
            self.store.remove(pin.key)
            if self.hidden and not self.pins:
                self.toggle()       # nothing is left to be hidden

    def toggle(self):
        was_hidden = self.hidden
        self._remember("hidden", not was_hidden and bool(self.pins))
        for pin in self.pins:
            if self.hidden:
                pin.hidden_position = pin.get_position()
                pin.hide()
            else:
                position, pin.hidden_position = pin.hidden_position, None
                pin.show()
                pin.move(*position)
        if was_hidden:
            self.on_shown()

    def restore_input(self):
        for pin in self.pins:
            pin.set_click_through(False)

    def close_all(self):
        for pin in list(self.pins):
            pin.dismiss()

    def paste(self, density):
        """Pin whatever is on the clipboard. Returns False if unusable.

        Raises ValueError if the image is too large.
        """
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        for uri in clipboard.wait_for_uris() or []:
            try:
                path = GLib.filename_from_uri(uri)[0]
                self.add(output.load_image(path), None, density)
                return True
            except (GLib.Error, ValueError):
                continue
        pixbuf = clipboard.wait_for_image()
        if pixbuf:
            output.check_dimensions(pixbuf.get_width(), pixbuf.get_height())
            self.add(pixbuf, None, density)
            return True
        text = clipboard.wait_for_text()
        if text and text.strip():
            self.add(text_image(text[:5000], 2), None, 2)
            return True
        return False


def text_image(text, scale):
    """Render a plain-text note, scale image pixels per logical pixel."""
    font, pad = f"Sans {14 * scale}px", 14 * scale
    probe = cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 1, 1))
    limit = 560 * scale
    w, h = native.text(probe, text, font, draw=False)
    wrap = limit if w > limit else None
    if wrap:
        w, h = native.text(probe, text, font, wrap, draw=False)
    h = min(h, 4000 * scale)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, w + 2 * pad, h + 2 * pad)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(0.99, 0.97, 0.92)
    ctx.paint()
    ctx.set_source_rgb(0.13, 0.13, 0.16)
    ctx.move_to(pad, pad)
    native.text(ctx, text, font, wrap)
    return native.surface_to_pixbuf(surface)
