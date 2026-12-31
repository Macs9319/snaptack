"""Clipboard, file saving and remembered preferences."""
import json
import os
import time

from gi.repository import Gdk, GLib, Gtk

CONFIG = os.path.join(GLib.get_user_config_dir(), "snaptack", "state.json")
DEFAULTS = {"color": 0, "width": 4, "folder": ""}


def load_state():
    state = dict(DEFAULTS)
    try:
        with open(CONFIG) as f:
            saved = json.load(f)
        state.update({k: saved[k] for k in DEFAULTS
                      if type(saved.get(k)) is type(DEFAULTS[k])})
    except (OSError, ValueError, AttributeError):
        pass
    return state


def save_state(state):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump(state, f)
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
