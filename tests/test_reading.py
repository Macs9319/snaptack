import os
import stat
import tempfile
import time
import unittest
import warnings
from unittest import mock

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import GLib

from snaptack import native, reading
from snaptack.shapes import Shape, render

HEADER = "level page block par line word left top width height conf text".split()


def spread(*words):
    """Tesseract's table for one line, from (left, text); all 50 wide, 20 high."""
    return "\n".join(["\t".join(HEADER)] + [
        f"5\t1\t1\t1\t1\t{number}\t{left}\t0\t50\t20\t95\t{text}"
        for number, (left, text) in enumerate(words, 1)])


def rows(*words):
    """Tesseract's table, from (block, line, top, confidence, text)."""
    table = ["\t".join(HEADER), "1\t1\t0\t0\t0\t0\t0\t0\t900\t900\t-1\t"]
    for number, (block, line, top, sure, text) in enumerate(words, 1):
        table.append(f"5\t1\t{block}\t1\t{line}\t{number}\t10\t{top}\t50\t20"
                     f"\t{sure}\t{text}")
    return "\n".join(table) + "\n"


def picture(text, font="Sans 14px", ink=(0, 0, 0), paper=(1, 1, 1)):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 500, 160)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(*paper)
    ctx.paint()
    ctx.set_source_rgb(*ink)
    ctx.move_to(12, 12)
    native.text(ctx, text, font)
    return surface


def wait(until, seconds=25):
    """Run the main loop until something is true."""
    end = time.monotonic() + seconds
    with warnings.catch_warnings():         # PyGObject's own, on Python 3.14
        warnings.simplefilter("ignore", DeprecationWarning)
        while not until() and time.monotonic() < end:
            GLib.MainContext.default().iteration(False) or time.sleep(0.005)
    return until()


class Table(unittest.TestCase):
    def test_words_and_lines_are_kept(self):
        self.assertEqual(reading.text_of(rows(
            (1, 1, 0, 95, "one"), (1, 1, 0, 95, "two"), (1, 2, 30, 95, "three"))),
            "one two\nthree")

    def test_a_wide_gap_is_a_blank_line_and_a_new_block_alone_is_not(self):
        self.assertEqual(reading.text_of(rows(
            (1, 1, 0, 95, "one"), (2, 1, 30, 95, "two"), (2, 2, 90, 95, "three"))),
            "one\ntwo\n\nthree")

    def test_the_next_column_starts_after_a_blank_line(self):
        self.assertEqual(reading.text_of(rows(
            (1, 1, 0, 95, "left"), (1, 2, 30, 95, "left"), (2, 1, 0, 95, "right"))),
            "left\nleft\n\nright")

    def test_noise_is_not_text(self):
        self.assertEqual(reading.text_of(rows((1, 1, 0, 7, "ODOVYTAnN"))), "")
        self.assertEqual(reading.text_of(rows((1, 1, 0, 91, "|"))), "")
        self.assertEqual(reading.text_of(rows()), "")
        self.assertEqual(reading.text_of(""), "")

    def test_a_noisy_line_does_not_spoil_the_others(self):
        self.assertEqual(reading.text_of(rows(
            (1, 1, 0, 9, "@~x"), (1, 2, 30, 95, "Settings"))), "Settings")

    def test_an_unsure_word_in_a_good_line_is_kept(self):
        self.assertEqual(reading.text_of(rows(
            (1, 1, 0, 95, "cannot"), (1, 1, 0, 95, "open"), (1, 1, 0, 20, "/etc"))),
            "cannot open /etc")

    def test_quotes_are_ordinary_characters(self):
        self.assertEqual(reading.text_of(rows((1, 1, 0, 95, '"a'))), '"a')


class Spaces(unittest.TestCase):
    """Tesseract splits words in scripts that it cannot divide."""

    def test_only_a_real_gap_is_a_space_in_unspaced_scripts(self):
        self.assertEqual(reading.text_of(spread(
            (0, "图"), (52, "片"), (112, "保存"))), "图片 保存")
        self.assertEqual(reading.text_of(spread((0, "ก"), (51, "าร"))), "การ")
        self.assertEqual(reading.text_of(spread((0, "설"), (52, "정을"))), "설정을")

    def test_right_to_left_gaps_count_too(self):
        self.assertEqual(reading.text_of(spread((112, "图"), (0, "片"))), "图 片")

    def test_spaces_next_to_latin_letters_stay(self):
        self.assertEqual(reading.text_of(spread(
            (0, "文件"), (52, "Settings"), (104, "now"))), "文件 Settings now")


class Amount(unittest.TestCase):
    def test_words(self):
        self.assertEqual(reading.amount("one"), "1 word")
        self.assertEqual(reading.amount("one\n\ntwo three"), "3 words")
        self.assertEqual(reading.amount("설정을 저장"), "2 words")

    def test_characters_where_words_have_no_spaces(self):
        self.assertEqual(reading.amount("保存\n图片"), "4 characters")
        self.assertEqual(reading.amount("字"), "1 character")
        self.assertEqual(reading.amount("ที่"), "1 character")    # with two marks

    def test_mostly_latin_text_is_counted_in_words(self):
        self.assertEqual(reading.amount("press 保存 to continue"), "4 words")


class Languages(unittest.TestCase):
    def test_english_is_always_read(self):
        for name in ("en_US.UTF-8", "en", "C", "C.UTF-8", "POSIX", "xx_YY", ""):
            self.assertEqual(reading.languages(name), "eng", name)

    def test_the_language_of_the_desktop_comes_first(self):
        for name, expected in (
                ("de_DE.UTF-8", "deu"), ("de", "deu"), ("fr_CA", "fra"),
                ("nb_NO.UTF-8", "nor"), ("nn_NO", "nor"), ("ms_MY", "msa"),
                ("ca_ES@valencia", "cat"), ("fil_PH", "fil")):
            self.assertEqual(reading.languages(name), f"{expected}+eng")

    def test_regional_forms(self):
        for name, expected in (
                ("zh_CN.UTF-8", "chi_sim"), ("zh_SG", "chi_sim"), ("zh", "chi_sim"),
                ("zh_TW.UTF-8", "chi_tra"), ("zh_HK", "chi_tra"),
                ("zh_MO", "chi_tra"), ("zh_Hant", "chi_tra"),
                ("sr_RS.UTF-8", "srp"), ("sr_RS.UTF-8@latin", "srp_latn"),
                ("sr_RS@latin", "srp_latn"), ("uz_UZ.UTF-8", "uzb"),
                ("uz_UZ@cyrillic", "uzb_cyrl")):
            self.assertEqual(reading.languages(name), f"{expected}+eng", name)

    def test_the_first_choice_of_the_desktop_is_used(self):
        with mock.patch.object(GLib, "get_language_names",
                               return_value=["de_DE.UTF-8", "de", "fr", "C"]):
            self.assertEqual(reading.languages(), "deu+eng")


class Enlarging(unittest.TestCase):
    def test_small_images_are_doubled_and_huge_ones_are_not(self):
        self.assertTrue(reading.image_data(
            cairo.ImageSurface(cairo.FORMAT_RGB24, 30, 20)).startswith(
                b"P6\n60 40\n255\n"))
        self.assertTrue(reading.image_data(
            cairo.ImageSurface(cairo.FORMAT_RGB24, 3840, 2160)).startswith(
                b"P6\n3840 2160\n255\n"))

    def test_long_images_stay_within_what_cairo_can_hold(self):
        self.assertTrue(reading.image_data(
            cairo.ImageSurface(cairo.FORMAT_RGB24, 20, 20000)).startswith(
                b"P6\n20 20000\n255\n"))

    def test_colours_survive(self):
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 3, 2)
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(1, 0.5, 0)
        ctx.paint()
        data = reading.image_data(surface)
        self.assertEqual(data[-3:], bytes((255, 128, 0)))
        self.assertEqual(len(data), len(b"P6\n6 4\n255\n") + 6 * 4 * 3)


class Program(unittest.TestCase):
    """How the separate program is handled, with a stand-in for it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.results = folder.name, []

    def program(self, script):
        path = os.path.join(self.folder, "tesseract")
        with open(path, "w") as f:
            f.write(f"#!/bin/sh\necho $$ > {self.folder}/pid\n{script}\n")
        os.chmod(path, stat.S_IRWXU)
        patch = mock.patch.object(reading, "PROGRAM", path)
        patch.start()
        self.addCleanup(patch.stop)

    def read(self):
        return reading.read(picture("x"), lambda *r: self.results.append(r))

    def running(self):
        try:
            with open(f"{self.folder}/pid") as f:
                os.kill(int(f.read()), 0)
            return True
        except (OSError, ValueError):
            return False

    def test_text_is_delivered(self):
        table = rows((1, 1, 0, 95, "hello")).replace("\t", "\\t").replace("\n", "\\n")
        self.program(f"cat >/dev/null; printf '{table}'")
        self.read()
        self.assertTrue(wait(lambda: self.results))
        self.assertEqual(self.results, [("hello", None)])

    def test_missing_program_names_the_packages(self):
        with mock.patch.object(reading, "PROGRAM", "no-such-program"):
            self.read()
            self.assertEqual(self.results, [])      # never before read() returns
            self.assertTrue(wait(lambda: self.results))
        text, error = self.results[0]
        self.assertIsNone(text)
        self.assertIn("tesseract-ocr-eng", error)

    def test_failure_is_reported_without_what_the_program_said(self):
        self.program("cat >/dev/null; echo secret >&2; exit 1")
        self.read()
        self.assertTrue(wait(lambda: self.results))
        self.assertIsNone(self.results[0][0])
        self.assertNotIn("secret", self.results[0][1])

    def test_cancelling_stops_the_program_and_reports_nothing(self):
        self.program("exec sleep 60")
        job = self.read()
        self.assertTrue(wait(self.running))
        job.cancel()
        self.assertTrue(wait(lambda: not self.running(), 5))
        wait(lambda: self.results, 0.2)
        self.assertEqual(self.results, [])

    def test_it_gives_up_after_a_while(self):
        self.program("exec sleep 60")
        with mock.patch.object(reading, "MAX_SECONDS", 0.3):
            self.read()
            self.assertTrue(wait(lambda: self.results, 5))
        self.assertIsNone(self.results[0][0])
        self.assertIn("too long", self.results[0][1])
        self.assertTrue(wait(lambda: not self.running(), 5))


@unittest.skipUnless(GLib.find_program_in_path("tesseract"), "needs Tesseract")
class RealText(unittest.TestCase):
    TEXT = "Updates arrive through\nthe normal updater.\n\nNothing is sent online."

    def read(self, surface):
        results = []
        reading.read(surface, lambda *r: results.append(r))
        self.assertTrue(wait(lambda: results))
        self.assertIsNone(results[0][1])
        return results[0][0]

    def test_light_and_dark(self):
        self.assertEqual(self.read(picture(self.TEXT)), self.TEXT)
        self.assertEqual(self.read(picture(
            self.TEXT, ink=(.85, .85, .87), paper=(.12, .12, .14))), self.TEXT)

    def test_a_language_that_is_not_installed_is_no_error(self):
        with mock.patch.object(reading, "languages", return_value="xyz+eng"):
            self.assertEqual(self.read(picture(self.TEXT)), self.TEXT)

    def test_pictures_without_text(self):
        self.assertEqual(self.read(picture("")), "")

    def test_pixelated_text_stays_hidden(self):
        hide = Shape("mosaic", (1, 0, 0), 4, [(95, 0), (400, 60)])
        text = self.read(render(picture("password: hunter2secret"), [hide]))
        self.assertIn("password", text)
        self.assertNotIn("hunter", text)


if __name__ == "__main__":
    unittest.main()
