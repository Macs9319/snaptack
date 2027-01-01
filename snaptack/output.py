"""Clipboard, file saving and remembered preferences."""
import copy
import json
import os
import stat
import time

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

CONFIG = os.path.join(GLib.get_user_config_dir(), "snaptack", "state.json")
PINS = os.path.join(GLib.get_user_state_dir(), "snaptack", "pins")
DEFAULTS = {"color": 0, "width": 4, "folder": "",
            "keep_pins": True, "hidden": False,
            "taken": [],            # shortcuts to give back, see shortcuts.py
            # The next three are about shared capture, by monitor setup.
            # A permission belongs to the app's ID, so "sharing", which held
            # those of the earlier ID, must not be read again.
            "shared_capture": {},   # setup -> screen sharing permission
            "failures": {},         # setup -> failures in a row
            "suggested": []}        # setups whose user knows the option
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_PIXELS = 100_000_000        # about 400 MB once decoded


def load_state():
    state = copy.deepcopy(DEFAULTS)
    try:
        with open(CONFIG) as f:
            saved = json.load(f)
        state.update({k: saved[k] for k in DEFAULTS
                      if type(saved.get(k)) is type(DEFAULTS[k])})
    except (OSError, ValueError, AttributeError):
        pass
    state["width"] = max(1, min(20, state["width"]))
    state["color"] = max(0, min(7, state["color"]))
    return state


def check_dimensions(width, height):
    """Refuse sizes that would exhaust memory: small files can hold gigabytes."""
    if width * height > MAX_PIXELS:
        raise ValueError(f"The image has too many pixels ({width} x {height}).")


def load_image(path, max_bytes=None):
    """Open an image file, refusing ones that would hang or exhaust memory.

    Raises ValueError or GLib.Error with a message for the user.
    """
    try:
        info = os.stat(path)
    except OSError as error:
        raise ValueError(f"{path}: {error.strerror}") from error
    if not stat.S_ISREG(info.st_mode):      # pipes and devices block forever
        raise ValueError(f"{path} is not a regular file.")
    if info.st_size > (max_bytes or MAX_FILE_BYTES):
        raise ValueError(f"{path} is too large.")
    kind, width, height = GdkPixbuf.Pixbuf.get_file_info(path)
    if kind is None:
        raise ValueError(f"{path} is not a supported image.")
    check_dimensions(width, height)
    return GdkPixbuf.Pixbuf.new_from_file(path)


def delete_state(state):
    """Remove the stored preferences, and never store these again.

    Raises OSError if something could not be removed.
    """
    state["deleted"] = True
    for path in (CONFIG, CONFIG + ".tmp"):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
    try:
        os.rmdir(os.path.dirname(CONFIG))
    except OSError:         # never existed, or holds something of the user's
        pass


def save_state(state):
    if state.get("deleted"):
        return
    try:
        os.makedirs(os.path.dirname(CONFIG), mode=0o700, exist_ok=True)
        # Replace the file whole: losing it would turn keeping pins back on.
        private = lambda path, flags: os.open(path, flags, 0o600)
        with open(CONFIG + ".tmp", "w", opener=private) as f:
            json.dump(state, f)
        os.replace(CONFIG + ".tmp", CONFIG)
    except OSError:
        pass


def default_folder(state):
    if state["folder"] and os.path.isdir(state["folder"]):
        return state["folder"]
    return (GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            or os.path.expanduser("~"))


def copy_image(pixbuf):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(pixbuf)


def copy_text(text):
    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)


def write(pixbuf, path):
    """Save as PNG or JPEG depending on the extension."""
    if path.lower().endswith((".jpg", ".jpeg")):
        pixbuf.savev(path, "jpeg", ["quality"], ["92"])
    else:
        pixbuf.savev(path, "png", [], [])


def save_dialog(parent, pixbuf, state):
    """Ask for a file name and save. Returns True once the file is written."""
    dialog = Gtk.FileChooserDialog(
        title="Save image", transient_for=parent, modal=True,
        action=Gtk.FileChooserAction.SAVE)
    dialog.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                       "_Save", Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.ACCEPT)
    dialog.set_do_overwrite_confirmation(True)
    dialog.set_keep_above(True)
    dialog.set_current_folder(default_folder(state))
    dialog.set_current_name(time.strftime("snap-%Y%m%d-%H%M%S.png"))
    try:
        while dialog.run() == Gtk.ResponseType.ACCEPT:
            path = dialog.get_filename()
            if not path.lower().endswith((".png", ".jpg", ".jpeg")):
                path += ".png"
                if os.path.exists(path):
                    # The dialog only checked the name without the extension.
                    dialog.set_current_name(os.path.basename(path))
                    continue
            try:
                write(pixbuf, path)
            except GLib.Error as error:
                show_error(dialog, "Could not save the image", error.message)
                continue
            state["folder"] = os.path.dirname(path)
            save_state(state)
            return True
        return False
    finally:
        dialog.destroy()


def show_error(parent, title, detail):
    box = Gtk.MessageDialog(
        transient_for=parent, modal=True, message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.CLOSE, text=title, secondary_text=detail)
    box.set_keep_above(True)
    box.run()
    box.destroy()
