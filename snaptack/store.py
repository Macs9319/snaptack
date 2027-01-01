"""Kept pins on disk, so that they come back after Snaptack restarts.

Logging out gives no warning, so every change is written as it happens. A
background thread does the writing, because encoding a large image is slow.
"""
import json
import math
import os
import shutil
import sys
import threading
from dataclasses import asdict, dataclass

from gi.repository import GdkPixbuf, GLib

from . import output

# Any image small enough to pin must fit, however badly it compresses.
MAX_IMAGE_BYTES = 2 * 4 * output.MAX_PIXELS
MAX_PLACEMENT_BYTES = 4096


@dataclass(frozen=True)
class Placement:
    """Where a pin is and how it is shown."""
    x: float
    y: float
    zoom: float
    opacity: float
    density: float      # image pixels per logical pixel at 100% zoom
    raised_at: float    # when the pin last came to the front, in Unix time

    @classmethod
    def read(cls, path):
        """Load a stored placement, or raise an error if it is damaged."""
        if not os.path.isfile(path):        # opening a pipe would block forever
            raise ValueError(f"{path} is not a regular file")
        with open(path, "rb") as f:
            values = json.loads(f.read(MAX_PLACEMENT_BYTES))
        placement = cls(**{k: float(v) for k, v in values.items()})
        if not all(map(math.isfinite, asdict(placement).values())):
            raise ValueError(f"{path} has an impossible number")
        return placement


@dataclass(frozen=True)
class KeptPin:
    key: str
    pixbuf: GdkPixbuf.Pixbuf
    placement: Placement


class PinStore:
    def __init__(self, folder, on_failure=lambda reason: None):
        """on_failure: called from another thread when storing stops working,
        with the system's reason, such as "No space left on device", or "".

        It is not called again until everything has been stored.
        """
        self._folder, self._on_failure = folder, on_failure
        try:
            os.makedirs(folder, exist_ok=True)
            os.chmod(folder, 0o700)     # pins can show private things
        except OSError as error:        # pins still work, they just won't return
            print(f"snaptack: cannot keep pins: {error}", file=sys.stderr)
        self._changed = threading.Condition()     # can be locked again inside
        self._pending = {}      # key -> (pixbuf or None, placement)
        self._failed = {}       # like _pending, but waiting for a retry
        self._unstored = set()  # pins whose last write failed
        self._reported = False
        self._keys = set()      # pins that have not been closed
        self._writing = False
        self._deleted = False
        threading.Thread(target=self._work, daemon=True).start()

    def save(self, key, pixbuf, placement):
        """Store a new pin, or replace the image of an existing one."""
        with self._changed:
            if self._deleted:
                return
            self._keys.add(key)
            self._failed.pop(key, None)
            self._pending[key] = (pixbuf, placement)
            self._changed.notify_all()

    def update(self, key, placement):
        """Store a pin's new placement, leaving its image alone."""
        with self._changed:
            if key not in self._keys:
                return
            # Include an image that is still waiting or could not be stored.
            waiting = self._failed.pop(key, None) or self._pending.get(key)
            pixbuf = waiting[0] if waiting else None
            self._pending[key] = (pixbuf, placement)
            self._changed.notify_all()

    def remove(self, key):
        """Delete a pin's stored copy now, even if it is being written."""
        with self._changed:
            self._keys.discard(key)
            for waiting in (self._pending, self._failed):
                waiting.pop(key, None)
            self._unstored.discard(key)
            for extension in (".json", ".png", ".json.tmp", ".png.tmp"):
                self._delete(key + extension)
            self._retry()       # there may be enough space now

    def clear(self):
        """Delete every stored copy now, including any that did not load."""
        with self._changed:
            for known in (self._keys, self._pending, self._failed,
                          self._unstored):
                known.clear()
            try:
                names = os.listdir(self._folder)
            except OSError:         # no usable folder, so nothing is stored
                return
            for name in names:
                self._delete(name)

    def delete(self):
        """Remove every stored copy and the folder, and store nothing more.

        Raises OSError if something could not be removed.
        """
        with self._changed:
            self._deleted = True
            self.clear()
            try:
                shutil.rmtree(self._folder)
            except FileNotFoundError:
                pass
        try:
            os.rmdir(os.path.dirname(self._folder))
        except OSError:     # never existed, or holds something else
            pass

    def flush(self, timeout):
        """Wait until everything is written, trying failed pins once more.

        Returns False on timeout.
        """
        with self._changed:
            self._retry()
            return self._changed.wait_for(
                lambda: not self._pending and not self._writing, timeout)

    def load(self):
        """Return the kept pins, the one in front last."""
        try:
            names = set(os.listdir(self._folder))
        except OSError as error:
            print(f"snaptack: cannot read kept pins: {error}", file=sys.stderr)
            return []
        self._delete_leftovers(names)
        pins = []
        for name in names:
            key, extension = os.path.splitext(name)
            if extension != ".json":
                continue
            try:
                placement = Placement.read(self._path(name))
                pixbuf = output.load_image(
                    self._path(key + ".png"), MAX_IMAGE_BYTES)
            except Exception as error:      # damage can show up in any way
                print(f"snaptack: skipped a kept pin: {error}", file=sys.stderr)
                continue
            self._keys.add(key)
            pins.append(KeptPin(key, pixbuf, placement))
        return sorted(pins, key=lambda pin: (pin.placement.raised_at, pin.key))

    def _delete_leftovers(self, names):
        """Remove files of pins that were never completely stored."""
        for name in names:
            key, extension = os.path.splitext(name)
            if extension == ".tmp" or (
                    extension == ".png" and key + ".json" not in names):
                self._delete(name)

    def _path(self, name):
        return os.path.join(self._folder, name)

    def _work(self):
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._pending)
                key, (pixbuf, placement) = self._pending.popitem()
                self._writing = True
            stored, failure = False, None
            try:
                stored = self._write(key, pixbuf, placement)
            except Exception as error:      # one bad pin must not end storing
                print(f"snaptack: could not store a kept pin: {error}", file=sys.stderr)
                failure = error
            with self._changed:
                report = failure and not self._reported
                if failure:
                    self._reported = True
                    self._keep_for_retry(key, pixbuf, placement)
                elif stored:
                    self._unstored.discard(key)
                    self._reported = self._reported and bool(self._unstored)
                    self._retry()       # the problem may be over
            if report:
                self._on_failure(getattr(failure, "strerror", None) or "")
            with self._changed:
                self._writing = False
                self._changed.notify_all()

    def _keep_for_retry(self, key, pixbuf, placement):
        if key not in self._keys:       # closed meanwhile
            return
        self._unstored.add(key)
        if key not in self._pending:
            self._failed[key] = (pixbuf, placement)
        elif self._pending[key][0] is None:     # moved meanwhile
            self._pending[key] = (pixbuf, self._pending[key][1])

    def _retry(self):
        self._pending.update(self._failed)
        self._failed.clear()
        self._changed.notify_all()

    def _write(self, key, pixbuf, placement):
        """Returns False if the pin was deleted meanwhile."""
        files = {".json": json.dumps(asdict(placement)).encode()}
        if pixbuf:
            _ok, data = pixbuf.save_to_bufferv("png", ["compression"], ["1"])
            files = {".png": data, **files}     # the image must exist first
        # Encoding and writing are slow, so only creating and renaming files
        # take the lock. Deleting a pin then finds every file there is.
        opener = lambda path, flags: os.open(path, flags, 0o600)
        unfinished = {self._path(key + extension + ".tmp"): data
                      for extension, data in files.items()}
        try:
            with self._changed:
                if key not in self._keys:       # deleted while encoding
                    return False
                for path in unfinished:
                    open(path, "wb", opener=opener).close()
            for path, data in unfinished.items():
                with open(path, "r+b") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            with self._changed:
                for path in unfinished:
                    os.replace(path, path.removesuffix(".tmp"))
            return True
        except FileNotFoundError:
            if self._deleted or os.path.isdir(self._folder):    # deleted while writing
                return False
            raise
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
