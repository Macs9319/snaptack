"""Recognised text: read the text in an image with Tesseract.

Everything stays on this computer, see docs/adr/0004. Tesseract runs as a
separate program. It gets plain pixels through a pipe and returns a table of
words the same way, so neither the image nor the text is ever in a file.
"""
import statistics

import cairo
from gi.repository import Gio, GLib, GObject

PROGRAM = "tesseract"
MAX_SECONDS = 20
LARGE = 4_000_000       # pixels; enlarging more than this takes too long
MAX_SIDE = 32_767       # pixels; cairo cannot hold longer images
SURE = 50               # Tesseract gives real text about 90 and icons below 30
MISSING = ("Reading text needs the packages tesseract-ocr and "
           "tesseract-ocr-eng. Please install them.")
FAILED = ("Tesseract could not read the image. Check that the package "
          "tesseract-ocr-eng is installed.")
SLOW = "Reading the text took too long. Try a smaller image."
TOO_LARGE = "The image is too large to read."


def image_data(surface):
    """The image as a PPM file, enlarged because screen text is small."""
    w, h = surface.get_width(), surface.get_height()
    factor = 2 if w * h <= LARGE and 2 * max(w, h) <= MAX_SIDE else 1
    w, h = w * factor, h * factor
    large = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    ctx = cairo.Context(large)
    ctx.scale(factor, factor)
    ctx.set_source_surface(surface, 0, 0)
    ctx.get_source().set_filter(cairo.FILTER_GOOD)
    ctx.get_source().set_extend(cairo.EXTEND_PAD)       # no dark border
    ctx.paint()
    large.flush()
    pixels = bytes(large.get_data())                    # BGRX
    data = bytearray(w * h * 3)
    for channel in range(3):
        data[channel::3] = pixels[2 - channel::4]
    return b"P6\n%d %d\n255\n" % (w, h) + data


def text_of(table):
    """Put the lines of Tesseract's table together, without the noise."""
    lines = {}
    for row in table.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) == 12 and cells[0] == "5" and cells[11].strip():
            lines.setdefault(tuple(map(int, cells[2:5])), []).append(
                (cells[11], float(cells[10]), int(cells[7]), int(cells[9])))
    found = []          # (text, top, bottom) of each line
    for words in lines.values():
        letters = sum(len(text) for text, *_ in words)
        if sum(len(text) * sure for text, sure, *_ in words) >= SURE * letters:
            found.append((" ".join(text for text, *_ in words),
                          min(top for *_, top, _ in words),
                          max(top + height for *_, top, height in words)))
    if not any(c.isalnum() for text, *_ in found for c in text):
        return ""
    usual = statistics.median(bottom - top for _, top, bottom in found)
    result, last = "", None
    for text, top, bottom in found:
        if last is not None:
            gap = top - last
            # A line further up belongs to the next column.
            result += "\n\n" if gap > 1.25 * usual or gap < -usual else "\n"
        result, last = result + text, bottom
    return result


def read(surface, done):
    """Read the text in an opaque surface, in the background.

    Calls done(text, error) once: the text is "" if there is none, and None if
    there was an error. Cancelling the returned Gio.Cancellable stops the
    program, and done is then never called.
    """
    job = Gio.Cancellable()

    def report(text, error):
        if not job.is_cancelled():
            done(text, error)
        return False

    path = GLib.find_program_in_path(PROGRAM)
    if not path:
        GLib.idle_add(report, None, MISSING)
        return job
    try:
        process = Gio.Subprocess.new(
            [path, "-", "-", "-l", "eng", "--psm", "3",
             "-c", "tessedit_create_tsv=1"],
            Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
            | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error:
        GLib.idle_add(report, None, FAILED)
        return job
    # At once, because the app may be about to quit.
    GObject.Object.connect(job, "cancelled", lambda _job: process.force_exit())
    late = []

    def give_up():
        late.append(True)
        process.force_exit()
        return False

    timer = GLib.timeout_add(int(MAX_SECONDS * 1000), give_up)

    def finished(_process, result):
        if not late:
            GLib.source_remove(timer)
        if job.is_cancelled():
            return
        try:
            _ok, table, _ = process.communicate_finish(result)
            success = process.get_successful()
        except GLib.Error:          # it stopped before taking the whole image
            success = False
        if late:
            report(None, SLOW)
        elif success:
            report(text_of(table.get_data().decode(errors="replace")), None)
        else:
            report(None, FAILED)

    process.communicate_async(
        GLib.Bytes.new(image_data(surface)), job, finished)
    return job
