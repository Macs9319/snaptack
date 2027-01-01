"""Snaptack's own toolbar icons, drawn on a 20x20 grid."""
import math

import cairo

INK = (0.93, 0.93, 0.95)


def _lines(ctx, *polylines):
    for first, *rest in polylines:
        ctx.move_to(*first)
        for p in rest:
            ctx.line_to(*p)
    ctx.stroke()


def _rect(c):
    c.rectangle(3.5, 5, 13, 10)
    c.stroke()


def _ellipse(c):
    c.arc(10, 10, 6.5, 0, 2 * math.pi)
    c.stroke()


def _line(c):
    _lines(c, [(4, 16), (16, 4)])


def _arrow(c):
    _lines(c, [(4, 16), (16, 4)], [(9, 4), (16, 4), (16, 11)])


def _pen(c):
    c.move_to(3, 13)
    c.curve_to(6, 2, 9, 5, 9, 10)
    c.curve_to(9, 17, 13, 16, 17, 7)
    c.stroke()


def _marker(c):
    c.set_line_width(6)
    c.set_line_cap(cairo.LINE_CAP_BUTT)
    _lines(c, [(3, 10), (17, 10)])


def _mosaic(c):
    for row in range(3):
        for col in range(3):
            if (row + col) % 2 == 0:
                c.rectangle(3.5 + col * 4.4, 3.5 + row * 4.4, 4.2, 4.2)
    c.fill()


def _text(c):
    _lines(c, [(4, 7), (4, 4), (16, 4), (16, 7)], [(10, 4), (10, 16)],
           [(7.5, 16), (12.5, 16)])


def _step(c):
    c.arc(10, 10, 7, 0, 2 * math.pi)
    c.stroke()
    _lines(c, [(8.5, 8), (10.5, 6.5), (10.5, 13.5)])


def _undo(c):
    _lines(c, [(7, 4), (3.5, 7.5), (7, 11)])
    c.move_to(3.5, 7.5)
    c.line_to(12, 7.5)
    c.arc(12, 11.5, 4, -math.pi / 2, math.pi / 2)
    c.line_to(8, 15.5)
    c.stroke()


def _redo(c):
    c.translate(20, 0)
    c.scale(-1, 1)
    _undo(c)


def _close(c):
    _lines(c, [(5, 5), (15, 15)], [(15, 5), (5, 15)])


def _save(c):
    _lines(c, [(10, 3), (10, 12)], [(6, 8.5), (10, 12.5), (14, 8.5)],
           [(4, 13), (4, 16.5), (16, 16.5), (16, 13)])


def _pin(c):
    c.arc(10, 6.5, 3.5, 0, 2 * math.pi)
    c.fill()
    _lines(c, [(10, 9), (10, 17)], [(6.5, 17), (13.5, 17)])


def _read(c):
    _lines(c, [(3, 6), (3, 3), (6, 3)], [(14, 3), (17, 3), (17, 6)],
           [(3, 14), (3, 17), (6, 17)], [(14, 17), (17, 17), (17, 14)],
           [(6, 7.5), (14, 7.5)], [(6, 10), (14, 10)], [(6, 12.5), (11, 12.5)])


def _copy(c):
    c.rectangle(7, 7, 9.5, 9.5)
    c.stroke()
    _lines(c, [(4, 13), (3.5, 13), (3.5, 3.5), (13, 3.5), (13, 4)])


def _dot(c, radius):
    c.arc(10, 10, radius, 0, 2 * math.pi)
    c.fill()


DRAW = {
    "rect": _rect, "ellipse": _ellipse, "line": _line, "arrow": _arrow,
    "pen": _pen, "marker": _marker, "mosaic": _mosaic, "text": _text,
    "step": _step, "undo": _undo, "redo": _redo, "cancel": _close,
    "save": _save, "pin": _pin, "copy": _copy, "read": _read,
    "small": lambda c: _dot(c, 2), "medium": lambda c: _dot(c, 3.5),
    "large": lambda c: _dot(c, 5.5),
}


def icon(name, color=INK, size=20, scale=2):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * scale, size * scale)
    surface.set_device_scale(scale, scale)
    ctx = cairo.Context(surface)
    ctx.scale(size / 20, size / 20)
    ctx.set_source_rgb(*color)
    ctx.set_line_width(1.6)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if name == "swatch":
        ctx.arc(10, 10, 6.5, 0, 2 * math.pi)
        ctx.fill_preserve()
        ctx.set_source_rgba(1, 1, 1, 0.45)
        ctx.set_line_width(1)
        ctx.stroke()
    else:
        DRAW[name](ctx)
    return surface
