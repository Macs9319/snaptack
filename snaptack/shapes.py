"""Annotations. Each shape draws itself in image pixel coordinates."""
import math
from dataclasses import dataclass, field

import cairo

from . import native


@dataclass
class Shape:
    kind: str
    color: tuple
    width: float
    points: list = field(default_factory=list)
    text: str = ""

    def extend(self, x, y, constrain=False):
        """Follow the pointer while the shape is being dragged out."""
        if self.kind in ("pen", "marker") and not constrain:
            self.points.append((x, y))
            return
        x0, y0 = self.points[0]
        if constrain:
            x, y = self._constrained(x0, y0, x, y)
        self.points[1:] = [(x, y)]

    def _constrained(self, x0, y0, x, y):
        dx, dy = x - x0, y - y0
        if self.kind in ("rect", "ellipse", "mosaic"):      # square / circle
            side = max(abs(dx), abs(dy))
            return x0 + math.copysign(side, dx), y0 + math.copysign(side, dy)
        step = math.pi / 12                                 # 15 degree steps
        angle = round(math.atan2(dy, dx) / step) * step
        length = math.hypot(dx, dy)
        return x0 + length * math.cos(angle), y0 + length * math.sin(angle)

    @property
    def is_empty(self):
        if self.kind == "text":
            return not self.text.strip()
        if self.kind == "step":
            return False
        if len(self.points) < 2:
            return self.kind not in ("pen", "marker")
        x0, y0 = self.points[0]
        return all(math.hypot(x - x0, y - y0) < 3 for x, y in self.points)

    def draw(self, ctx, base):
        ctx.save()
        ctx.new_path()
        ctx.set_source_rgb(*self.color)
        ctx.set_line_width(self.width)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        getattr(self, "_draw_" + self.kind)(ctx, base)
        ctx.restore()

    def _box(self):
        (x0, y0), (x1, y1) = self.points[0], self.points[-1]
        return min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)

    def _path(self, ctx):
        ctx.move_to(*self.points[0])
        for p in self.points[1:] or self.points:
            ctx.line_to(*p)

    def _draw_rect(self, ctx, base):
        ctx.set_line_join(cairo.LINE_JOIN_MITER)
        ctx.rectangle(*self._box())
        ctx.stroke()

    def _draw_ellipse(self, ctx, base):
        x, y, w, h = self._box()
        if w < 1 or h < 1:
            return
        matrix = ctx.get_matrix()
        ctx.translate(x + w / 2, y + h / 2)
        ctx.scale(w / 2, h / 2)
        ctx.arc(0, 0, 1, 0, 2 * math.pi)
        ctx.set_matrix(matrix)
        ctx.stroke()

    def _draw_line(self, ctx, base):
        self._path(ctx)
        ctx.stroke()

    _draw_pen = _draw_line

    def _draw_marker(self, ctx, base):
        ctx.set_operator(cairo.OPERATOR_MULTIPLY)
        ctx.set_source_rgba(*self.color, 0.55)
        ctx.set_line_width(self.width * 5)
        self._path(ctx)
        ctx.stroke()

    def _draw_arrow(self, ctx, base):
        if len(self.points) < 2:
            return
        (x0, y0), (x1, y1) = self.points[0], self.points[-1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1:
            return
        head = min(self.width * 4 + 8, length)
        half, neck = head * 0.5, head * 0.8
        ctx.translate(x0, y0)
        ctx.rotate(math.atan2(y1 - y0, x1 - x0))
        # Tapered shaft running into a swept-back head.
        ctx.move_to(0, -self.width * 0.2)
        ctx.line_to(length - neck, -self.width * 0.6)
        ctx.line_to(length - head, -half)
        ctx.line_to(length, 0)
        ctx.line_to(length - head, half)
        ctx.line_to(length - neck, self.width * 0.6)
        ctx.line_to(0, self.width * 0.2)
        ctx.close_path()
        ctx.fill()

    def _draw_mosaic(self, ctx, base):
        x, y, w, h = (round(v) for v in self._box())
        if w < 1 or h < 1:
            return
        cell = max(10, round(self.width * 4))
        cols, rows = math.ceil(w / cell), math.ceil(h / cell)
        # Average each cell into one pixel, then blow it back up.
        small = cairo.ImageSurface(cairo.FORMAT_RGB24, cols, rows)
        sctx = cairo.Context(small)
        sctx.scale(1 / cell, 1 / cell)
        sctx.set_source_surface(base, -x, -y)
        sctx.get_source().set_filter(cairo.FILTER_GOOD)
        sctx.get_source().set_extend(cairo.EXTEND_PAD)
        sctx.paint()
        ctx.rectangle(x, y, w, h)
        ctx.clip()
        ctx.translate(x, y)
        ctx.scale(cell, cell)
        ctx.set_source_surface(small, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST)
        ctx.paint()

    @staticmethod
    def font_px(width):
        return round(12 + width * 3)

    def _draw_text(self, ctx, base):
        ctx.move_to(*self.points[0])
        native.text(ctx, self.text, f"Sans Bold {self.font_px(self.width)}px")

    def _draw_step(self, ctx, base):
        x, y = self.points[0]
        radius = 10 + self.width * 2
        ctx.arc(x, y, radius, 0, 2 * math.pi)
        ctx.fill()
        light = sum(c * k for c, k in zip(self.color, (0.3, 0.59, 0.11))) > 0.6
        ctx.set_source_rgb(*((0.1,) * 3 if light else (1,) * 3))
        font = f"Sans Bold {round(radius * 1.1)}px"
        w, h = native.text(ctx, self.text, font, draw=False)
        ctx.move_to(x - w / 2, y - h / 2)
        native.text(ctx, self.text, font)


def render(base, shapes, rect=None):
    """Flatten shapes over base and return the cropped RGB24 surface."""
    x, y = (rect.x, rect.y) if rect else (0, 0)
    w, h = (rect.w, rect.h) if rect else (base.get_width(), base.get_height())
    out = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    ctx = cairo.Context(out)
    ctx.translate(-x, -y)
    ctx.set_source_surface(base, 0, 0)
    ctx.paint()
    for shape in shapes:
        shape.draw(ctx, base)
    return out
