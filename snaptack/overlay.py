"""The overlay on the frozen screen: select a region, annotate it, choose an action."""
import cairo
from gi.repository import Gdk, GdkX11, GLib, Gtk

from . import icons, native, output, reading
from .geometry import Rect
from .shapes import Shape, render

ACCENT = (1.0, 0.48, 0.35)
COLORS = [(0.93, 0.22, 0.25), (1.0, 0.62, 0.11), (0.99, 0.85, 0.2),
          (0.2, 0.73, 0.4), (0.18, 0.55, 0.95), (0.6, 0.35, 0.85),
          (1, 1, 1), (0.1, 0.1, 0.12)]
WIDTHS = {"small": 2, "medium": 4, "large": 8}
TOOLS = [("rect", "Rectangle (1)"), ("ellipse", "Ellipse (2)"),
         ("line", "Line (3)"), ("arrow", "Arrow (4)"), ("pen", "Pen (5)"),
         ("marker", "Highlighter (6)"), ("mosaic", "Pixelate (7)"),
         ("text", "Text (8)"), ("step", "Numbered step (9)")]
ACTIONS = [("undo", "Undo (Ctrl+Z)"), ("redo", "Redo (Ctrl+Y)"),
           ("cancel", "Cancel (Esc)"), ("save", "Save (Ctrl+S)"),
           ("pin", "Pin to screen (Ctrl+T)"),
           ("read", "Copy text (Ctrl+Shift+C)"), ("copy", "Copy (Enter)")]
READING = "Reading text…   ·   Esc stop"
NO_TEXT = "No text found"
HINT = ("Drag to select   ·   Click for the whole monitor   ·   "
        "R last region   ·   C copy colour   ·   Esc cancel")
CURSORS = {"nw": "nw-resize", "n": "n-resize", "ne": "ne-resize",
           "e": "e-resize", "se": "se-resize", "s": "s-resize",
           "sw": "sw-resize", "w": "w-resize"}
ARROWS = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
          Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}


class SnipSession:
    """One overlay per monitor; only one of them holds a selection."""

    last_region = None      # (monitor index, Rect), kept between snips

    def __init__(self, shots, state, on_done):
        self.state = state
        self.on_done = on_done
        self.windows = [OverlayWindow(self, shot) for shot in shots]
        for w in self.windows:
            w.open()

    def claim(self, window):
        for other in self.windows:
            if other is not window:
                other.reset()

    def finish(self, action=None, result=None, origin=None, scale=1.0):
        """result: the recognised text for "read", else the image."""
        output.save_state(self.state)
        windows, self.windows = self.windows, []
        for w in windows:
            w.destroy()
        self.on_done(action, result, origin, scale)


class OverlayWindow(Gtk.Window):
    def __init__(self, session, shot):
        super().__init__(title="Snaptack snip")
        self.session, self.shot = session, shot
        self.base = shot.surface
        self.size = (self.base.get_width(), self.base.get_height())
        self.f = shot.scale
        self.sel = None
        self.shapes, self.redo_stack = [], []
        self.tool = None
        self.drag = None            # (mode, start x, start y, original)
        self.current = None         # shape being dragged out
        self.pointer = None
        self.editor = None          # live Gtk.TextView for the text tool
        self.hex_mode = True
        self.job = None             # cancels the reading of text under way
        self.message = None         # shown on the selection
        self._pending = 0

        self.dimmed = cairo.ImageSurface(cairo.FORMAT_RGB24, *self.size)
        ctx = cairo.Context(self.dimmed)
        ctx.set_source_surface(self.base, 0, 0)
        ctx.paint()
        ctx.set_source_rgba(0.05, 0.05, 0.08, 0.5)
        ctx.paint()
        self.frame = cairo.ImageSurface(cairo.FORMAT_RGB24, *self.size)
        self.frame.set_device_scale(self.f, self.f)

        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        # The shell animates normal windows but shows utility ones instantly.
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.get_style_context().add_class("snaptack-overlay")
        self.stack = Gtk.Overlay()
        self.canvas = Gtk.EventBox()
        self.canvas.set_above_child(True)
        self.image = Gtk.Image(halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.canvas.add(self.image)
        self.stack.add(self.canvas)
        self.add(self.stack)
        self.toolbar = self._build_toolbar()
        self.stack.add_overlay(self.toolbar)

        self.canvas.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.canvas.connect("button-press-event", self.on_press)
        self.canvas.connect("button-release-event", self.on_release)
        self.canvas.connect("motion-notify-event", self.on_motion)
        self.canvas.connect("leave-notify-event", self.on_leave)
        self.canvas.connect("scroll-event", self.on_scroll)
        self.connect("key-press-event", self.on_key)
        self.connect("delete-event", lambda *_: self.session.finish() or True)
        self.connect("destroy", self.on_destroy)
        self.connect("map-event", self.on_mapped)

    def open(self):
        self.paint()
        native.show_surface(self.image, self.frame)
        self.stack.show_all()
        self.toolbar.hide()
        self.set_default_size(self.shot.width, self.shot.height)
        self.move(self.shot.x, self.shot.y)
        self.realize()
        self.fullscreen_on_monitor(self.get_screen(), self.shot.index)
        window = self.get_window()
        # A fresh timestamp stops the shell from treating us as a focus thief.
        self.present_with_time(GdkX11.x11_get_server_time(window))
        self.set_cursor("crosshair")

    def on_mapped(self, _widget, _event):
        # Utility windows are not focused when they appear, so ask for it.
        window = self.get_window()
        window.focus(GdkX11.x11_get_server_time(window))
        return False

    def on_destroy(self, _widget):
        self.stop_reading()
        if self._pending:
            GLib.source_remove(self._pending)
            self._pending = 0

    # ---- toolbar -------------------------------------------------------

    def _build_toolbar(self):
        bar = Gtk.EventBox(halign=Gtk.Align.START, valign=Gtk.Align.START)
        bar.get_style_context().add_class("snaptack-bar")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        top, bottom = Gtk.Box(spacing=1), Gtk.Box(spacing=1)
        self.tool_buttons, self.width_buttons, self.color_buttons = {}, {}, {}
        self.action_buttons = {}
        for name, tip in TOOLS:
            self.tool_buttons[name] = self._button(
                top, name, tip, lambda n=name: self.choose_tool(n))
        top.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL),
                       False, False, 4)
        for name, tip in ACTIONS:
            self.action_buttons[name] = self._button(
                top, name, tip, lambda n=name: self.act(n))
        self.action_buttons["copy"].get_style_context().add_class("primary")
        for name, width in WIDTHS.items():
            self.width_buttons[width] = self._button(
                bottom, name, f"{name.title()} stroke (or scroll)",
                lambda w=width: self.set_width(w))
        bottom.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL),
                          False, False, 4)
        for i, color in enumerate(COLORS):
            self.color_buttons[i] = self._button(
                bottom, "swatch", "Colour", lambda i=i: self.set_color(i), color)
        rows.add(top)
        rows.add(bottom)
        bar.add(rows)
        self.style_row = bottom
        self.refresh_toolbar()
        return bar

    @staticmethod
    def _button(box, icon_name, tip, action, color=icons.INK):
        image = Gtk.Image()
        native.show_surface(image, icons.icon(icon_name, color))
        button = Gtk.Button(image=image, relief=Gtk.ReliefStyle.NONE,
                            can_focus=False, tooltip_text=tip)
        button.get_accessible().set_name(tip)
        button.connect("clicked", lambda _b: action())
        box.pack_start(button, False, False, 0)
        return button

    def refresh_toolbar(self):
        def mark(buttons, active):
            for key, button in buttons.items():
                style = button.get_style_context()
                (style.add_class if key == active
                 else style.remove_class)("active")
        mark(self.tool_buttons, self.tool)
        mark(self.width_buttons, self.width)
        mark(self.color_buttons, self.session.state["color"])
        self.action_buttons["undo"].set_sensitive(bool(self.shapes))
        self.action_buttons["redo"].set_sensitive(bool(self.redo_stack))

    def place_toolbar(self):
        """Below the selection if it fits, else above, else inside."""
        busy = self.drag and self.drag[0] != "draw"
        if not self.sel or busy:
            self.toolbar.hide()
            return
        self.toolbar.show()
        # Margins count towards the preferred size, so clear them first.
        self.toolbar.set_margin_start(0)
        self.toolbar.set_margin_top(0)
        size = self.toolbar.get_preferred_size()[1]
        s, f, gap = self.sel, self.f, 8
        x = min(max(s.right / f - size.width, 4), self.shot.width - size.width - 4)
        y = s.bottom / f + gap
        if y + size.height > self.shot.height:
            y = s.y / f - gap - size.height
        if y < 0:
            y = s.bottom / f - gap - size.height
        self.toolbar.set_margin_start(max(0, int(x)))
        self.toolbar.set_margin_top(max(0, int(y)))

    # ---- state ---------------------------------------------------------

    @property
    def width(self):
        return self.session.state["width"]

    @property
    def color(self):
        return COLORS[self.session.state["color"] % len(COLORS)]

    def set_width(self, width):
        self.session.state["width"] = max(1, min(20, width))
        self.style_editor()
        self.refresh_toolbar()
        self.redraw()

    def set_color(self, index):
        self.session.state["color"] = index
        self.style_editor()
        self.refresh_toolbar()

    def choose_tool(self, name):
        self.commit_text()
        self.tool = None if self.tool == name else name
        self.refresh_toolbar()
        self.redraw()

    def reset(self):
        self.stop_reading()
        self.drop_editor()
        self.sel = self.tool = self.drag = self.current = None
        self.shapes.clear()
        self.redo_stack.clear()
        self.toolbar.hide()
        self.refresh_toolbar()
        self.redraw()

    def select(self, rect):
        self.sel, self.message = rect, None
        self.place_toolbar()
        self.redraw()

    def add_shape(self, shape):
        self.shapes.append(shape)
        self.redo_stack.clear()
        self.refresh_toolbar()
        self.redraw()

    def act(self, name):
        if name == "cancel":
            self.session.finish()
            return
        self.message = None
        self.commit_text()
        if name in ("undo", "redo"):
            source, target = ((self.shapes, self.redo_stack) if name == "undo"
                              else (self.redo_stack, self.shapes))
            if source:
                target.append(source.pop())
            self.refresh_toolbar()
            self.redraw()
            return
        if not self.sel:
            return
        image = render(self.base, self.shapes, self.sel)
        SnipSession.last_region = (self.shot.index, self.sel)
        if name == "read":
            self.start_reading(image)
            return
        pixbuf = native.surface_to_pixbuf(image)
        if name == "save" and not output.save_dialog(
                self, pixbuf, self.session.state):
            return
        origin = (self.shot.x + self.sel.x / self.f,
                  self.shot.y + self.sel.y / self.f)
        self.session.finish(name, pixbuf, origin, self.f)

    # ---- recognised text -----------------------------------------------

    def start_reading(self, image):
        self.drag = self.current = None     # the selection stays as it is now
        self.place_toolbar()
        self.toolbar.set_sensitive(False)
        self.message = READING
        self.job = reading.read(image, self.on_read)
        self.redraw()

    def on_read(self, text, error):
        self.job = None
        if text:
            self.session.finish("read", text)
            return
        self.stop_reading()
        self.message = error or NO_TEXT

    def stop_reading(self):
        """Back to the selection, whether or not it was being read."""
        if self.job:
            self.job.cancel()
        self.job = self.message = None
        self.toolbar.set_sensitive(True)
        self.redraw()

    # ---- text tool -----------------------------------------------------

    def start_text(self, x, y):
        self.editor = Gtk.TextView(halign=Gtk.Align.START,
                                   valign=Gtk.Align.START)
        self.editor.set_size_request(40, -1)
        self.editor.set_margin_start(int(x / self.f))
        self.editor.set_margin_top(int(y / self.f))
        self.editor.get_style_context().add_class("snaptack-text")
        self.editor_css = Gtk.CssProvider()
        self.editor.get_style_context().add_provider(
            self.editor_css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.editor_at = (x, y)
        self.style_editor()
        self.stack.add_overlay(self.editor)
        self.editor.show()
        self.editor.grab_focus()

    def style_editor(self):
        if not self.editor:
            return
        r, g, b = (round(c * 255) for c in self.color)
        size = Shape.font_px(self.width * self.f) / self.f
        self.editor_css.load_from_data(
            f"textview, textview text {{ color: rgb({r},{g},{b});"
            f" caret-color: rgb({r},{g},{b});"
            f" font: bold {size:.2f}px Sans; }}".encode())

    def commit_text(self):
        if not self.editor:
            return
        content = self.editor.get_buffer().props.text
        shape = Shape("text", self.color, self.width * self.f,
                      [self.editor_at], content)
        self.drop_editor()
        if not shape.is_empty:
            self.add_shape(shape)

    def drop_editor(self):
        if self.editor:
            editor, self.editor = self.editor, None
            editor.destroy()

    # ---- pointer -------------------------------------------------------

    def position(self, event):
        return event.x * self.f, event.y * self.f

    def on_press(self, _widget, event):
        x, y = self.position(event)
        if self.job:
            if event.button == 3:
                self.stop_reading()
            return True
        self.message = None
        if event.button == 3:
            # Step back: selection first, then the whole snip.
            if self.sel:
                self.reset()
            else:
                self.session.finish()
            return True
        if event.button != 1:
            return True
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            if self.sel and not self.tool and self.sel.contains(x, y):
                self.act("copy")
            return True
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if self.editor:
            self.commit_text()
            return True
        handle = self.sel and self.sel.handle_at(x, y, 7 * self.f)
        inside = self.sel and self.sel.contains(x, y)
        if handle:
            self.drag = (handle, x, y, self.sel)
        elif self.tool and inside:
            self.begin_shape(x, y)
        elif inside:
            self.drag = ("move", x, y, self.sel)
        elif not self.sel:
            self.session.claim(self)
            self.drag = ("select", x, y, None)
        self.place_toolbar()
        return True

    def begin_shape(self, x, y):
        width = self.width * self.f
        if self.tool == "text":
            self.start_text(x, y)
        elif self.tool == "step":
            number = sum(s.kind == "step" for s in self.shapes) + 1
            self.add_shape(Shape("step", self.color, width, [(x, y)], str(number)))
        else:
            self.current = Shape(self.tool, self.color, width, [(x, y)])
            self.drag = ("draw", x, y, None)

    def on_motion(self, _widget, event):
        x, y = self.pointer = self.position(event)
        if self.drag:
            mode, x0, y0, original = self.drag
            if mode == "select":
                rect = Rect.from_points((x0, y0), (x, y), self.size)
                self.sel = rect if rect.w and rect.h else None
            elif mode == "draw":
                shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
                self.current.extend(x, y, shift)
            elif mode == "move":
                self.sel = original.moved(x - x0, y - y0, self.size)
            else:
                self.sel = original.resized(mode, x - x0, y - y0, self.size)
            self.redraw()
        else:
            self.update_cursor(x, y)
            if not self.sel:
                self.redraw()
        return True

    def on_release(self, _widget, event):
        if event.button != 1 or not self.drag:
            return True
        mode, x0, y0, _original = self.drag
        self.drag = None
        if mode == "draw":
            shape, self.current = self.current, None
            if not shape.is_empty:
                self.add_shape(shape)
        elif mode == "select":
            x, y = self.position(event)
            if max(abs(x - x0), abs(y - y0)) < 4 * self.f:
                self.sel = Rect(0, 0, *self.size)       # plain click
        self.place_toolbar()
        self.redraw()
        return True

    def on_leave(self, _widget, _event):
        if not self.drag:
            self.pointer = None
            self.redraw()
        return False

    def on_scroll(self, _widget, event):
        if self.job:
            return True
        if self.sel and event.direction == Gdk.ScrollDirection.UP:
            self.set_width(self.width + 1)
        elif self.sel and event.direction == Gdk.ScrollDirection.DOWN:
            self.set_width(self.width - 1)
        return True

    def update_cursor(self, x, y):
        name = "crosshair"
        if self.sel:
            handle = self.sel.handle_at(x, y, 7 * self.f)
            if handle:
                name = CURSORS[handle]
            elif not self.sel.contains(x, y):
                name = "default"
            elif not self.tool:
                name = "move"
            elif self.tool == "text":
                name = "text"
        self.set_cursor(name)

    def set_cursor(self, name):
        if getattr(self, "_cursor", None) != name:
            self._cursor = name
            self.get_window().set_cursor(
                Gdk.Cursor.new_from_name(self.get_display(), name))

    # ---- keyboard ------------------------------------------------------

    def on_key(self, _widget, event):
        key = Gdk.keyval_to_lower(event.keyval)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        enter = key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
        if self.job:
            if key == Gdk.KEY_Escape:
                self.stop_reading()
            return True
        if self.editor:
            if key == Gdk.KEY_Escape:
                self.drop_editor()
                return True
            if ctrl and enter:
                self.commit_text()
                return True
            return False        # everything else is typing
        if key == Gdk.KEY_Escape:
            self.act("cancel")
        elif ctrl and shift and key == Gdk.KEY_c:
            self.act("read")
        elif enter or (ctrl and key == Gdk.KEY_c):
            self.act("copy")
        elif ctrl and key == Gdk.KEY_s:
            self.act("save")
        elif ctrl and key == Gdk.KEY_t:
            self.act("pin")
        elif ctrl and (key == Gdk.KEY_y or (key == Gdk.KEY_z and shift)):
            self.act("redo")
        elif ctrl and key == Gdk.KEY_z:
            self.act("undo")
        elif ctrl and key == Gdk.KEY_a:
            self.session.claim(self)
            self.select(Rect(0, 0, *self.size))
        elif key in ARROWS and self.sel:
            self.nudge(*ARROWS[key], ctrl, shift)
        elif key == Gdk.KEY_c and self.pointer:
            output.copy_text(self.pixel_text())
            self.session.finish()
        elif key == Gdk.KEY_x:
            self.hex_mode = not self.hex_mode
            self.redraw()
        elif key == Gdk.KEY_r and not self.sel:
            self.recall_region()
        elif self.sel and Gdk.KEY_1 <= key <= Gdk.KEY_9:
            self.choose_tool(TOOLS[key - Gdk.KEY_1][0])
        return True

    def nudge(self, dx, dy, grow, shrink):
        """Arrows move by one pixel; Ctrl grows that edge, Shift shrinks it."""
        if grow or shrink:
            edge = {(-1, 0): "w", (1, 0): "e", (0, -1): "n", (0, 1): "s"}[dx, dy]
            sign = 1 if grow else -1
            self.select(self.sel.resized(edge, dx * sign, dy * sign, self.size))
        else:
            self.select(self.sel.moved(dx, dy, self.size))

    def recall_region(self):
        if not SnipSession.last_region:
            return
        index, rect = SnipSession.last_region
        for window in self.session.windows:
            if window.shot.index == index and rect.right <= window.size[0] \
                    and rect.bottom <= window.size[1]:
                self.session.claim(window)
                window.select(rect)

    # ---- painting ------------------------------------------------------

    def pixel(self):
        x = max(0, min(self.size[0] - 1, int(self.pointer[0])))
        y = max(0, min(self.size[1] - 1, int(self.pointer[1])))
        data = self.base.get_data()
        i = y * self.base.get_stride() + x * 4
        return x, y, (data[i + 2], data[i + 1], data[i])

    def pixel_text(self):
        rgb = self.pixel()[2]
        return ("#%02X%02X%02X" if self.hex_mode else "rgb(%d, %d, %d)") % rgb

    def redraw(self):
        if not self._pending:
            self._pending = GLib.idle_add(
                self._redraw_now, priority=GLib.PRIORITY_HIGH_IDLE + 10)

    def _redraw_now(self):
        self._pending = 0
        self.paint()
        self.image.queue_draw()
        return False

    def paint(self):
        ctx = cairo.Context(self.frame)
        ctx.scale(1 / self.f, 1 / self.f)       # draw in image pixels
        ctx.set_source_surface(self.dimmed, 0, 0)
        ctx.paint()
        if self.sel:
            self._paint_selection(ctx)
        else:
            self._paint_hint(ctx)
        if self.pointer and (not self.sel
                             or (self.drag and self.drag[0] != "draw")):
            self._paint_loupe(ctx)
        self.frame.flush()

    def _paint_selection(self, ctx):
        s, f = self.sel, self.f
        ctx.save()
        ctx.rectangle(s.x, s.y, s.w, s.h)
        ctx.clip()
        ctx.set_source_surface(self.base, 0, 0)
        ctx.paint()
        for shape in self.shapes + ([self.current] if self.current else []):
            shape.draw(ctx, self.base)
        ctx.restore()
        ctx.set_source_rgb(*ACCENT)
        ctx.set_line_width(1.5 * f)
        ctx.rectangle(s.x, s.y, s.w, s.h)
        ctx.stroke()
        for hx, hy in s.handle_points().values():
            ctx.arc(hx, hy, 4 * f, 0, 6.2832)
            ctx.set_source_rgb(1, 1, 1)
            ctx.fill_preserve()
            ctx.set_source_rgb(*ACCENT)
            ctx.stroke()
        y = s.y - 28 * f
        self._label(ctx, f"{s.w} × {s.h}", s.x, y if y > 0 else s.y + 6 * f)
        if self.message:
            self._label(ctx, self.message, s.x + s.w / 2,
                        s.y + s.h / 2 - 11 * f, centered=True)

    def _label(self, ctx, content, x, y, centered=False):
        f, pad = self.f, 6 * self.f
        font = f"Sans {round(12 * f)}px"
        w, h = native.text(ctx, content, font, draw=False)
        if centered:
            x = max(0, min(x - w / 2 - pad, self.size[0] - w - 2 * pad))
        ctx.set_source_rgba(0.1, 0.1, 0.13, 0.88)
        ctx.rectangle(x, y, w + 2 * pad, h + pad)
        ctx.fill()
        ctx.set_source_rgb(1, 1, 1)
        ctx.move_to(x + pad, y + pad / 2)
        native.text(ctx, content, font)

    def _paint_hint(self, ctx):
        self._label(ctx, HINT, self.size[0] / 2,
                    self.size[1] - 60 * self.f, centered=True)

    def _paint_loupe(self, ctx):
        """Magnified pixels with the position and colour under the pointer."""
        f, cells, cell = self.f, 15, round(8 * self.f)
        x, y, _rgb = self.pixel()
        side = cells * cell
        gap, label = 18 * f, 44 * f
        left = x + gap if x + gap + side < self.size[0] else x - gap - side
        top = (y + gap if y + gap + side + label < self.size[1]
               else y - gap - side - label)
        ctx.save()
        ctx.rectangle(left, top, side, side)
        ctx.clip()
        ctx.set_source_rgb(0.1, 0.1, 0.13)
        ctx.paint()
        ctx.translate(left, top)
        ctx.scale(cell, cell)
        ctx.set_source_surface(self.base, cells // 2 - x, cells // 2 - y)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST)
        ctx.paint()
        ctx.restore()
        ctx.set_source_rgb(*ACCENT)
        ctx.set_line_width(1.5 * f)
        ctx.rectangle(left, top, side, side)
        ctx.stroke()
        mid = cells // 2 * cell
        ctx.rectangle(left + mid, top + mid, cell, cell)
        ctx.stroke()
        self._label(ctx, f"{x}, {y}\n{self.pixel_text()}", left, top + side)
