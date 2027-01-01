"""Kept pins on disk, so that they come back after Snaptack restarts.

Logging out gives no warning, so every change is written as it happens. A
background thread does the writing, because encoding a large image is slow.
"""
import json
import os
import sys
import threading
from dataclasses import asdict, dataclass

from gi.repository import GdkPixbuf, GLib

from . import output

# Any image small enough to pin must fit, however badly it compresses.
MAX_IMAGE_BYTES = 2 * 4 * output.MAX_PIXELS


@dataclass(frozen=True)
class Placement:
    """Where a pin is and how it is shown."""
    x: float
    y: float
    zoom: float
    opacity: float
    density: float      # image pixels per logical pixel at 100% zoom
    raised_at: float    # when the pin last came to the front, in Unix time


@dataclass(frozen=True)
class KeptPin:
    key: str
    pixbuf: GdkPixbuf.Pixbuf
    placement: Placement


class PinStore:
    def __init__(self, folder):
        self._folder = folder
        try:
            os.makedirs(folder, exist_ok=True)
            os.chmod(folder, 0o700)     # pins can show private things
        except OSError as error:        # pins still work, they just won't return
            print(f"snaptack: cannot keep pins: {error}", file=sys.stderr)
        self._changed = threading.Condition()
        self._pending = {}      # key -> (pixbuf or None, placement)
        self._keys = set()      # pins that have not been closed
        self._writing = False
        threading.Thread(target=self._work, daemon=True).start()

    def save(self, key, pixbuf, placement):
        """Store a new pin, or replace the image of an existing one."""
        with self._changed:
            self._keys.add(key)
            self._pending[key] = (pixbuf, placement)
            self._changed.notify_all()

    def update(self, key, placement):
        """Store a pin's new placement, leaving its image alone."""
        with self._changed:
            if key not in self._keys:
                return
            pixbuf = self._pending.get(key, (None, None))[0]
            self._pending[key] = (pixbuf, placement)
            self._changed.notify_all()

    def remove(self, key):
        """Delete a pin's stored copy now, even if it is being written."""
        with self._changed:
            self._keys.discard(key)
            self._pending.pop(key, None)
            for extension in (".json", ".png"):
                self._delete(key + extension)

    def flush(self, timeout):
        """Wait until everything is on disk. Returns False on timeout."""
        with self._changed:
            return self._changed.wait_for(
                lambda: not self._pending and not self._writing, timeout)

    def load(self):
        """Return the kept pins, the one in front last."""
        if not os.path.isdir(self._folder):
            return []
        self._delete_leftovers()
        pins = []
        for name in os.listdir(self._folder):
            key, extension = os.path.splitext(name)
            if extension != ".json":
                continue
            try:
                with open(self._path(name)) as f:
                    placement = Placement(**{
                        k: float(v) for k, v in json.load(f).items()})
                pixbuf = output.load_image(
                    self._path(key + ".png"), MAX_IMAGE_BYTES)
            except (OSError, ValueError, TypeError, AttributeError,
                    GLib.Error) as error:
                print(f"snaptack: skipped a kept pin: {error}", file=sys.stderr)
                continue
            self._keys.add(key)
            pins.append(KeptPin(key, pixbuf, placement))
        return sorted(pins, key=lambda pin: pin.placement.raised_at)

    def _delete_leftovers(self):
        """Remove files of pins that were never completely stored."""
        names = set(os.listdir(self._folder))
        for name in names:
            key, extension = os.path.splitext(name)
            if extension == ".tmp" or (
                    extension == ".png" and key + ".json" not in names):
                os.unlink(self._path(name))

    def _path(self, name):
        return os.path.join(self._folder, name)

    def _work(self):
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._pending)
                key, (pixbuf, placement) = self._pending.popitem()
                self._writing = True
            try:
                self._write(key, pixbuf, placement)
            except (OSError, GLib.Error) as error:
                print(f"snaptack: could not store a kept pin: {error}", file=sys.stderr)
            with self._changed:
                self._writing = False
                self._changed.notify_all()

    def _write(self, key, pixbuf, placement):
        files = {".json": json.dumps(asdict(placement)).encode()}
        if pixbuf:
            _ok, data = pixbuf.save_to_bufferv("png", ["compression"], ["1"])
            files = {".png": data, **files}     # the image must exist first
        # Encoding and disk access are slow, so only the renames take the lock.
        opener = lambda path, flags: os.open(path, flags, 0o600)
        try:
            if key not in self._keys:           # closed while encoding
                return
            for extension, data in files.items():
                with open(self._path(key + extension + ".tmp"), "wb",
                          opener=opener) as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            with self._changed:
                if key in self._keys:       # not closed while writing
                    for extension in files:
                        path = self._path(key + extension)
                        os.replace(path + ".tmp", path)
        finally:
            for extension in files:
                self._delete(key + extension + ".tmp")

    def _delete(self, name):
        try:
            os.unlink(self._path(name))
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError as error:
            print(f"snaptack: could not delete {name}: {error}", file=sys.stderr)
