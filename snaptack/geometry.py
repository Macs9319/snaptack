"""Rectangle maths for selections (image pixels) and pins (logical pixels)."""
from dataclasses import dataclass

HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
REACH = 10      # a pin showing less than this is too hard to grab


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @classmethod
    def from_points(cls, a, b, bounds):
        """Rectangle spanning two points, clamped to a (width, height)."""
        clamp = lambda v, top: max(0, min(top, round(v)))
        x0, x1 = sorted((clamp(a[0], bounds[0]), clamp(b[0], bounds[0])))
        y0, y1 = sorted((clamp(a[1], bounds[1]), clamp(b[1], bounds[1])))
        return cls(x0, y0, x1 - x0, y1 - y0)

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def contains(self, x, y):
        return self.x <= x < self.right and self.y <= y < self.bottom

    def moved(self, dx, dy, bounds):
        return Rect(max(0, min(bounds[0] - self.w, round(self.x + dx))),
                    max(0, min(bounds[1] - self.h, round(self.y + dy))),
                    self.w, self.h)

    def resized(self, handle, dx, dy, bounds):
        x0, y0, x1, y1 = self.x, self.y, self.right, self.bottom
        if "w" in handle:
            x0 += dx
        if "e" in handle:
            x1 += dx
        if "n" in handle:
            y0 += dy
        if "s" in handle:
            y1 += dy
        r = Rect.from_points((x0, y0), (x1, y1), bounds)
        return r if r.w and r.h else self

    def handle_points(self):
        mx, my = self.x + self.w / 2, self.y + self.h / 2
        xs = {"w": self.x, "e": self.right}
        ys = {"n": self.y, "s": self.bottom}
        return {h: (xs.get(h[-1], mx), ys.get(h[0], my)) for h in HANDLES}

    def handle_at(self, x, y, reach):
        for name, (hx, hy) in self.handle_points().items():
            if abs(hx - x) <= reach and abs(hy - y) <= reach:
                return name
        return None


def on_screen(pin, monitors):
    """Return where to put a pin so that the user can reach it.

    monitors: the Rect of each monitor without its top bar or dock. A pin that
    is already on a monitor stays where it is.
    """
    def showing(monitor):
        return (min(pin.right, monitor.right) - max(pin.x, monitor.x),
                min(pin.bottom, monitor.bottom) - max(pin.y, monitor.y))

    def distance(monitor):
        return sum(max(0, -overlap) ** 2 for overlap in showing(monitor))

    if not monitors or any(
            w >= min(REACH, pin.w) and h >= min(REACH, pin.h)
            for w, h in map(showing, monitors)):
        return pin.x, pin.y
    nearest = min(monitors, key=distance)
    # If it does not fit, the top-left corner is what stays visible.
    return (max(nearest.x, min(pin.x, nearest.right - pin.w)),
            max(nearest.y, min(pin.y, nearest.bottom - pin.h)))
