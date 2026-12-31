"""Pinned images: small always-on-top windows."""
import cairo
from gi.repository import Gdk, GdkPixbuf, GdkX11, GLib, Gtk

from . import native, output

BORDER = 1


class Pin(Gtk.Window):
    def __init__(self, manager, pixbuf, position=None, density=1.0):
        super().__init__(title="Snaptack pin")
        self.manager, self.pixbuf = manager, pixbuf
        self.density = density      # image pixels per logical pixel at 100%
        self.zoom = 1.0
        self.click_through = False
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
        self.connect("destroy", lambda *_: manager.forget(self))
        self.refresh()
        self.image.show()
        if position:
            self.move(round(position[0]) - BORDER, round(position[1]) - BORDER)
        else:
            self.set_position(Gtk.WindowPosition.CENTER)
        self.realize()
        # A current timestamp puts the new pin above the existing ones.
        self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))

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

    def transform(self, pixbuf):
        self.pixbuf = pixbuf
        self.refresh()

    def rotate(self, clockwise):
        turn = GdkPixbuf.PixbufRotation
        self.transform(self.pixbuf.rotate_simple(
            turn.CLOCKWISE if clockwise else turn.COUNTERCLOCKWISE))

    def fade(self, step):
        self.set_opacity(max(0.15, min(1.0, self.get_opacity() + step)))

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
            self.destroy()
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
            self.destroy()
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
            ("50% opacity", lambda: self.set_opacity(0.5)),
            ("100% opacity", lambda: self.set_opacity(1.0)),
            ("Click-through (undo from the tray)",
             lambda: self.set_click_through(True)),
            None, ("Close", self.destroy)]
        for entry in entries:
            if entry is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            item = Gtk.MenuItem(label=entry[0])
            item.connect("activate", lambda _i, run=entry[1]: run())
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(self)
        return menu


ARROW_KEYS = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
              Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}


class PinManager:
    def __init__(self, state):
        self.state = state
        self.pins = []
        self.hidden = False

    def add(self, pixbuf, position=None, density=1.0):
        if self.hidden:
            self.toggle()
        pin = Pin(self, pixbuf, position, density)
        self.pins.append(pin)
        return pin

    def forget(self, pin):
        if pin in self.pins:
            self.pins.remove(pin)

    def toggle(self):
        self.hidden = not self.hidden and bool(self.pins)
        for pin in self.pins:
            if self.hidden:
                pin.position = pin.get_position()
                pin.hide()
            else:
                pin.show()
                pin.move(*pin.position)

    def restore_input(self):
        for pin in self.pins:
            pin.set_click_through(False)

    def close_all(self):
        for pin in list(self.pins):
            pin.destroy()

    def paste(self, density):
        """Pin whatever is on the clipboard. Returns False if unusable."""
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
