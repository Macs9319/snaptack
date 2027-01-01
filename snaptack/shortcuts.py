"""Find the keyboard shortcuts the user has set up for Snaptack's commands."""
import os
import shlex

from gi.repository import Gio, Gtk

MEDIA = "org.gnome.settings-daemon.plugins.media-keys"


def label(command):
    """Return the shortcut for a command, such as "Ctrl+Alt+H", or None."""
    return label_for(command, _custom_shortcuts())


def label_for(command, custom_shortcuts):
    """custom_shortcuts: (command line, accelerator) pairs."""
    for line, accelerator in custom_shortcuts:
        try:
            program, *arguments = shlex.split(line)
        except ValueError:      # empty or badly quoted
            continue
        if accelerator and arguments == [command] \
                and os.path.basename(program) == "snaptack":
            key, modifiers = Gtk.accelerator_parse(accelerator)
            return (Gtk.accelerator_get_label(key, modifiers) if key
                    else accelerator)
    return None


def _custom_shortcuts():
    source = Gio.SettingsSchemaSource.get_default()
    entry = MEDIA + ".custom-keybinding"
    if not source or not all(source.lookup(s, True) for s in (MEDIA, entry)):
        return
    for path in Gio.Settings.new(MEDIA).get_strv("custom-keybindings"):
        # GLib aborts the program if a path is malformed.
        if path.startswith("/") and path.endswith("/") and "//" not in path:
            shortcut = Gio.Settings.new_with_path(entry, path)
            yield shortcut.get_string("command"), shortcut.get_string("binding")
