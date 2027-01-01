import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GdkPixbuf

from snaptack import output
from snaptack.store import PinStore, Placement


def image(width=4, height=3, color=0x336699FF):
    pixbuf = GdkPixbuf.Pixbuf.new(
        GdkPixbuf.Colorspace.RGB, True, 8, width, height)
    pixbuf.fill(color)
    return pixbuf


PLACE = Placement(x=120, y=-40, zoom=1.5, opacity=0.5, density=1.25, raised_at=10)


class KeptPins(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.folder = os.path.join(home.name, "state", "pins")
        self.store = PinStore(self.folder)

    def after_restart(self):
        self.assertTrue(self.store.flush(20))
        return PinStore(self.folder).load()

    def test_pin_returns_with_its_image_and_placement(self):
        self.store.save("1", image(), PLACE)
        [pin] = self.after_restart()
        self.assertEqual((pin.key, pin.placement), ("1", PLACE))
        self.assertEqual((pin.pixbuf.get_width(), pin.pixbuf.get_height()), (4, 3))
        self.assertEqual(tuple(pin.pixbuf.get_pixels()[:4]), (0x33, 0x66, 0x99, 0xFF))

    def test_latest_placement_returns_without_resending_the_image(self):
        self.store.save("1", image(), PLACE)
        moved = Placement(5, 6, 1, 1, 1.25, 10)
        self.store.update("1", moved)           # image may still be waiting
        self.assertEqual(self.after_restart()[0].placement, moved)
        self.store.update("1", PLACE)           # image already on disk
        [pin] = self.after_restart()
        self.assertEqual((pin.placement, pin.pixbuf.get_width()), (PLACE, 4))

    def test_rotated_image_replaces_the_old_one(self):
        self.store.save("1", image(4, 3), PLACE)
        self.store.flush(20)
        self.store.save("1", image(3, 4), PLACE)
        [pin] = self.after_restart()
        self.assertEqual((pin.pixbuf.get_width(), pin.pixbuf.get_height()), (3, 4))

    def test_closed_pin_leaves_nothing_on_disk(self):
        self.store.save("1", image(), PLACE)
        self.store.save("2", image(), PLACE)
        self.store.flush(20)
        self.store.remove("1")
        self.assertEqual([n for n in os.listdir(self.folder) if "1" in n], [])
        self.assertEqual([p.key for p in self.after_restart()], ["2"])

    def test_pin_closed_while_being_stored_leaves_nothing(self):
        for delay in (0, 0.005, 0.02, 0.05, 0.1, 0.2):
            with self.subTest(delay):
                self.store.save("1", image(1500, 1000), PLACE)
                time.sleep(delay)
                self.store.remove("1")
                self.store.update("1", PLACE)   # a late move must not revive it
                self.assertEqual(self.after_restart(), [])
                self.assertEqual(os.listdir(self.folder), [])

    def test_deleting_takes_half_written_files_too(self):
        for delete in (lambda: self.store.remove("1"), self.store.clear):
            writing, resume = threading.Event(), threading.Event()

            def pause(_fd):
                writing.set()
                resume.wait(20)

            with mock.patch.object(os, "fsync", pause):
                self.store.save("1", image(), PLACE)
                self.assertTrue(writing.wait(20))
                delete()
                left = os.listdir(self.folder)
                self.store.save("1", image(5, 5), PLACE)    # kept again
                resume.set()
                [pin] = self.after_restart()
            self.assertEqual(left, [])
            self.assertEqual(pin.pixbuf.get_width(), 5)
            self.store.remove("1")

    def test_other_accounts_cannot_open_kept_pins(self):
        old = os.umask(0)                       # the most permissive setting
        self.addCleanup(os.umask, old)
        folder = self.folder + "2"
        os.makedirs(folder, mode=0o777)         # left open by something else
        store = PinStore(folder)
        store.save("1", image(), PLACE)
        self.assertTrue(store.flush(20))
        mode = lambda path: stat.S_IMODE(os.stat(path).st_mode)
        self.assertEqual(mode(folder), 0o700)
        for name in os.listdir(folder):
            self.assertEqual(mode(os.path.join(folder, name)), 0o600, name)

    def test_forced_stop_while_storing_loses_no_other_pin(self):
        self.store.save("1", image(), PLACE)
        self.store.flush(20)
        script = (
            "import gi, sys; gi.require_version('Gtk', '3.0');"
            "gi.require_version('Gdk', '3.0');"
            "from tests.test_store import *;"
            "s = PinStore(sys.argv[1]); s.load(); print('ready', flush=True);\n"
            "while True:\n"
            " s.save('1', image(1200, 900), PLACE); s.save('2', image(900, 900), PLACE)\n"
            " time.sleep(0.01)")
        for delay in (0.02, 0.05, 0.09, 0.14, 0.2, 0.3):
            with self.subTest(delay):
                child = subprocess.Popen(
                    [sys.executable, "-W", "ignore", "-c", script, self.folder],
                    stdout=subprocess.PIPE)
                child.stdout.readline()
                time.sleep(delay)
                child.kill()
                child.communicate()
                pins = PinStore(self.folder).load()
                self.assertEqual(pins[0].key, "1")
                complete = {p.key + e for p in pins for e in (".json", ".png")}
                self.assertEqual(set(os.listdir(self.folder)), complete)

    def test_leftovers_of_an_interrupted_write_are_deleted(self):
        self.store.save("1", image(), PLACE)
        self.store.flush(20)
        for name in ("2.png", "3.png.tmp", "1.json.tmp"):
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(b"half a private image")
        self.assertEqual([p.key for p in self.after_restart()], ["1"])
        self.assertEqual(sorted(os.listdir(self.folder)), ["1.json", "1.png"])

    def test_storing_a_large_pin_does_not_make_the_caller_wait(self):
        big = image(3840, 2160)
        start = time.monotonic()
        self.store.save("1", big, PLACE)
        for x in range(200):
            self.store.update("1", Placement(x, 0, 1, 1, 1, 10))
        self.assertLess(time.monotonic() - start, 0.05)
        self.assertEqual(self.after_restart()[0].placement.x, 199)

    def test_pins_return_in_the_order_they_were_last_raised(self):
        for key, raised in (("1", 30), ("2", 10), ("3", 20)):
            self.store.save(key, image(), replace(PLACE, raised_at=raised))
        self.assertEqual([p.key for p in self.after_restart()], ["2", "3", "1"])

    def test_pin_with_a_large_file_still_returns(self):
        self.store.save("1", image(), PLACE)
        with mock.patch.object(output, "MAX_FILE_BYTES", 10):
            self.assertEqual(len(self.after_restart()), 1)

    def test_pins_still_work_when_the_folder_cannot_be_used(self):
        blocked = self.folder + "-file"
        open(blocked, "w").close()              # a file where the folder goes
        store = PinStore(blocked)
        self.assertEqual(store.load(), [])
        store.save("1", image(), PLACE)
        self.assertTrue(store.flush(20))
        store.remove("1")
