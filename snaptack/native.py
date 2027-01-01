"""Small ctypes bridge between pycairo and GTK/Pango.

PyGObject needs the extra package python3-gi-cairo to pass cairo objects to
GTK. Calling the few C functions we need directly avoids that dependency.
Both pycairo objects and GObject wrappers store their C pointer in the first
field after the Python object header, which is what _ptr() reads.
"""
import ctypes
from ctypes import POINTER, byref, c_char_p, c_double, c_int, c_void_p

import cairo
from gi.repository import GdkPixbuf, GLib


def _load(name, functions):
    lib = ctypes.CDLL(name)
    for fn, (restype, *argtypes) in functions.items():
        f = getattr(lib, fn)
        f.restype, f.argtypes = restype, argtypes
    return lib


_P = c_void_p
_gtk = _load("libgtk-3.so.0", {
    "gtk_image_set_from_surface": (None, _P, _P),
    "gtk_widget_input_shape_combine_region": (None, _P, _P),
})
_gdk = _load("libgdk-3.so.0", {
    "gdk_cairo_set_source_pixbuf": (None, _P, _P, c_double, c_double),
})
_cairo = _load("libcairo.so.2", {
    "cairo_region_create": (_P,),
    "cairo_region_destroy": (None, _P),
})
_gobject = _load("libgobject-2.0.so.0", {"g_object_unref": (None, _P)})
_pango = _load("libpango-1.0.so.0", {
    "pango_layout_set_text": (None, _P, c_char_p, c_int),
    "pango_layout_set_width": (None, _P, c_int),
    "pango_layout_set_font_description": (None, _P, _P),
    "pango_layout_get_pixel_size": (None, _P, POINTER(c_int), POINTER(c_int)),
    "pango_font_description_from_string": (_P, c_char_p),
    "pango_font_description_free": (None, _P),
})
_pangocairo = _load("libpangocairo-1.0.so.0", {
    "pango_cairo_create_layout": (_P, _P),
    "pango_cairo_show_layout": (None, _P, _P),
})


def _ptr(obj):
    return c_void_p.from_address(id(obj) + object.__basicsize__).value


def show_surface(image, surface):
    """Display a cairo surface in a Gtk.Image (the image keeps a reference)."""
    surface.flush()
    _gtk.gtk_image_set_from_surface(_ptr(image), _ptr(surface))


def set_click_through(window, enabled):
    """Let mouse input fall through a realized toplevel window."""
    region = _cairo.cairo_region_create() if enabled else None
    _gtk.gtk_widget_input_shape_combine_region(_ptr(window), region)
    if region:
        _cairo.cairo_region_destroy(region)


def set_source_pixbuf(ctx, pixbuf, x=0, y=0):
    _gdk.gdk_cairo_set_source_pixbuf(_ptr(ctx), _ptr(pixbuf), x, y)


def text(ctx, content, font, width=None, draw=True):
    """Draw text at the current point with full Pango shaping.

    Returns the (width, height) it occupies; draw=False only measures.
    """
    cr = _ptr(ctx)
    layout = _pangocairo.pango_cairo_create_layout(cr)
    desc = _pango.pango_font_description_from_string(font.encode())
    try:
        _pango.pango_layout_set_font_description(layout, desc)
        if width:
            _pango.pango_layout_set_width(layout, int(width * 1024))
        _pango.pango_layout_set_text(layout, content.encode(), -1)
        w, h = c_int(), c_int()
        _pango.pango_layout_get_pixel_size(layout, byref(w), byref(h))
        if draw:
            _pangocairo.pango_cairo_show_layout(cr, layout)
        return w.value, h.value
    finally:
        _pango.pango_font_description_free(desc)
        _gobject.g_object_unref(layout)


def surface_to_pixbuf(surface):
    """Convert an opaque RGB24 image surface to a GdkPixbuf."""
    surface.flush()
    w, h, stride = surface.get_width(), surface.get_height(), surface.get_stride()
    data = bytearray(surface.get_data())
    data[0::4], data[2::4] = data[2::4], data[0::4]     # BGRX -> RGBX
    data[3::4] = b"\xff" * (len(data) // 4)
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, w, h, stride)


def pixbuf_to_surface(pixbuf, paper=(0, 0, 0)):
    """paper: the colour behind transparent images."""
    surface = cairo.ImageSurface(
        cairo.FORMAT_RGB24, pixbuf.get_width(), pixbuf.get_height())
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(*paper)
    ctx.paint()
    set_source_pixbuf(ctx, pixbuf)
    ctx.paint()
    return surface
