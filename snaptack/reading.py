"""Recognised text: read the text in an image with Tesseract.

Everything stays on this computer, see docs/adr/0004. Tesseract runs as a
separate program. It gets plain pixels through a pipe and returns a table of
words the same way, so neither the image nor the text is ever in a file.
"""
import re
import statistics
import unicodedata
from typing import NamedTuple

import cairo
from gi.repository import Gio, GLib, GObject

PROGRAM = "tesseract"
MAX_SECONDS = 20
LARGE = 4_000_000       # pixels; enlarging more than this takes too long
MAX_SIDE = 32_767       # pixels; cairo cannot hold longer images
GAP = 0.25              # of the line's height; a narrower gap is not a space
SURE = 50               # Tesseract gives real text about 90 and icons below 30
MISSING = ("Reading text needs the packages tesseract-ocr and "
           "tesseract-ocr-eng. Please install them.")
FAILED = ("Tesseract could not read the image. Check that the package "
          "tesseract-ocr-eng is installed.")
SLOW = "Reading the text took too long. Try a smaller image."
TOO_LARGE = "The image is too large to read."

# Scripts that do not put spaces between words: Thai, Lao, Tibetan, Burmese,
# Khmer, and Chinese and Japanese with their punctuation.
UNSPACED = "\u0e00-\u109f\u1780-\u17ff\u3000-\u30ff\u3400-\u9fff" \
           "\uf900-\ufaff\uff00-\uffef\U00020000-\U0003ffff"
# Tesseract also splits words in these and in Korean, which does use spaces.
SPLIT = UNSPACED + "\uac00-\ud7a3"

# What Tesseract calls the language of a locale.
CODES = dict(pair.split(":") for pair in """
    af:afr am:amh ar:ara as:asm az:aze be:bel bg:bul bn:ben bo:bod br:bre bs:bos
    ca:cat ceb:ceb chr:chr cs:ces cy:cym da:dan de:deu dv:div dz:dzo el:ell eo:epo
    es:spa et:est eu:eus fa:fas fi:fin fil:fil fo:fao fr:fra fy:fry ga:gle gd:gla
    gl:glg gu:guj he:heb hi:hin hr:hrv ht:hat hu:hun hy:hye id:ind is:isl it:ita
    iu:iku ja:jpn jv:jav ka:kat kk:kaz km:khm kn:kan ko:kor ku:kmr ky:kir lb:ltz
    lo:lao lt:lit lv:lav mi:mri mk:mkd ml:mal mn:mon mr:mar ms:msa mt:mlt my:mya
    nb:nor ne:nep nl:nld nn:nor no:nor oc:oci or:ori pa:pan pl:pol ps:pus pt:por
    quz:que ro:ron ru:rus sa:san sd:snd si:sin sk:slk sl:slv sq:sqi sr:srp su:sun
    sv:swe sw:swa syr:syr ta:tam te:tel tg:tgk th:tha ti:tir tl:fil to:ton tr:tur
    tt:tat ug:uig uk:ukr ur:urd uz:uzb vi:vie yi:yid yo:yor zh:chi_sim
    zh_TW:chi_tra zh_HK:chi_tra zh_MO:chi_tra zh_Hant:chi_tra
    sr@latin:srp_latn uz@cyrillic:uzb_cyrl
    """.split())


def languages(locale=None):
    """What to read: the language of the desktop, if it has one, and English.

    Tesseract skips languages whose package is not installed.
    """
    locale = locale if locale is not None else GLib.get_language_names()[0]
    # For example sr_RS.UTF-8@latin
    place, _, variant = re.sub(r"\.[^@]*", "", locale).partition("@")
    language = place.partition("_")[0]
    code = (CODES.get(f"{language}@{variant}") or CODES.get(place)
            or CODES.get(language))
    return f"{code}+eng" if code else "eng"


def amount(text):
    """How much text there is, for a notification."""
    letters = [c for c in text
               if not c.isspace() and unicodedata.category(c) != "Mn"]
    if 2 * len(re.findall(f"[{UNSPACED}]", "".join(letters))) > len(letters):
        number, unit = len(letters), "character"
    else:
        number, unit = len(text.split()), "word"
    return f"{number} {unit}" + ("" if number == 1 else "s")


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


class Word(NamedTuple):
    text: str
    sure: float     # percent
    left: int
    top: int
    right: int
    bottom: int


def joined(words):
    """One line of text, without the spaces Tesseract puts inside words."""
    height = max(word.bottom for word in words) - min(word.top for word in words)
    line = words[0].text
    for last, word in zip(words, words[1:]):
        gap = max(word.left - last.right, last.left - word.right)
        split = re.fullmatch(f"[{SPLIT}]{{2}}", last.text[-1] + word.text[0])
        line += word.text if split and gap < GAP * height else " " + word.text
    return line


def text_of(table):
    """Put the lines of Tesseract's table together, without the noise."""
    lines = {}
    for row in table.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) == 12 and cells[0] == "5" and cells[11].strip():
            left, top, width, height = map(int, cells[6:10])
            lines.setdefault(tuple(map(int, cells[2:5])), []).append(
                Word(cells[11], float(cells[10]),
                     left, top, left + width, top + height))
    found = []          # (text, top, bottom) of each line
    for words in lines.values():
        letters = sum(len(word.text) for word in words)
        if sum(len(word.text) * word.sure for word in words) >= SURE * letters:
            found.append((joined(words), min(word.top for word in words),
                          max(word.bottom for word in words)))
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
            [path, "-", "-", "-l", languages(), "--psm", "3",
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
