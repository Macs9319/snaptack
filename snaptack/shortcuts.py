"""Keyboard shortcuts for Snaptack's commands, which GNOME stores and handles.

GNOME lets any program add custom shortcuts that run a command. Users can make
the same kind in GNOME's own settings, so what counts is the command that a
shortcut runs, not who made it.
"""
import os
import shlex
from dataclasses import dataclass

from gi.repository import Gdk, Gio, Gtk

from . import output

MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA + ".custom-keybinding"
CUSTOM_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
SCHEMAS = (MEDIA, "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
           "org.gnome.mutter.wayland.keybindings",
           "org.gnome.desktop.wm.keybindings",
           # Extensions that Ubuntu turns on by default.
           "org.gnome.shell.extensions.dash-to-dock",
           "org.gnome.shell.extensions.tiling-assistant")
COMMANDS = {"snip": "Snip", "paste": "Pin clipboard",
            "toggle": "Hide or show pins"}
DEFAULTS = {"snip": "<Control><Alt>s", "paste": "<Control><Alt>v",
            "toggle": "<Control><Alt>h"}
MODIFIERS = {"ctrl": "<Control>", "control": "<Control>", "alt": "<Alt>",
             "shift": "<Shift>", "super": "<Super>", "win": "<Super>",
             "windows": "<Super>"}
KEYS = {"printscreen": "Print", "prtsc": "Print", "print screen": "Print",
        "+": "plus", "-": "minus", "del": "Delete", "esc": "Escape",
        "enter": "Return", "page up": "Page_Up", "page down": "Page_Down"}


def normal(accel):
    """A form in which equal shortcuts are equal, however they are written."""
    accel = accel.lower().replace("<primary>", "<control>").replace("<ctrl>", "<control>")
    *mods, key = accel.replace("<", " <").replace(">", "> ").split() or [""]
    return tuple(sorted(mods)), key


def label(accel):
    """How to show a shortcut to the user, such as "Ctrl+Alt+H"."""
    key, modifiers = Gtk.accelerator_parse(accel)
    return Gtk.accelerator_get_label(key, modifiers) if key else accel


def parse(text):
    """Read a shortcut that the user typed, such as "Ctrl+Alt+H".

    Raises ValueError with a message for the user.
    """
    text = text.strip()
    names = [name.strip() for name in text.split("+")]
    if text.endswith("+"):          # the plus key itself, as in "Ctrl++"
        names = [n for n in names if n] + ["+"]
    *modifiers, key = names
    unknown = [m for m in modifiers if m.lower() not in MODIFIERS]
    if unknown:
        raise ValueError(f"\u201c{unknown[0]}\u201d is not a modifier key. "
                         "Use Ctrl, Alt, Shift or Super.")
    key = KEYS.get(key.lower(), key)
    for name in (key, key.lower(), key.capitalize()):
        value = Gdk.keyval_from_name(name)
        if name and value not in (0, Gdk.KEY_VoidSymbol):
            break
    else:
        raise ValueError(f"There is no key called \u201c{key}\u201d.")
    accel = "".join(MODIFIERS[m.lower()] for m in modifiers)
    return checked(accel + Gdk.keyval_name(Gdk.keyval_to_lower(value)))


def checked(accel):
    """Return the shortcut, or raise ValueError if it would block typing."""
    modifiers, key = normal(accel)
    alone = key[:1] == "f" and key[1:].isdigit() or key.startswith("xf86") \
        or key in ("print", "pause", "scroll_lock")
    if not alone and not {"<control>", "<alt>", "<super>"} & set(modifiers):
        raise ValueError("Add Ctrl, Alt or Super, because this key is needed "
                         "for other things.")
    return accel


@dataclass(frozen=True)
class Conflict:
    """Something that already uses a shortcut."""
    settings: Gio.Settings
    key: str
    label: str
    ours: bool      # another command of Snaptack


class Shortcuts:
    """Reads and changes the shortcuts for the names in COMMANDS."""
    def __init__(self, state, program, backend=None):
        """program: the path that starts Snaptack.
        backend: where GSettings are stored, if not in the usual place.
        """
        self.state, self.program, self.backend = state, program, backend

    @property
    def available(self):
        return bool(self._open(MEDIA))

    def _open(self, schema, path=None):
        source = Gio.SettingsSchemaSource.get_default()
        found = source and source.lookup(schema, True)
        # GLib aborts the program if a path is malformed or does not belong.
        if not found or bool(path) == bool(found.get_path()):
            return None
        if path and not (path[0] == path[-1] == "/" and "//" not in path):
            return None
        return Gio.Settings.new_full(found, self.backend, path)

    def value(self, schema, path, key):
        """The value of a GNOME setting, or None if there is no such setting."""
        s = self._open(schema, path)
        if not s or key not in s.props.settings_schema.list_keys():
            return None
        return s.get_value(key).unpack()

    def _custom(self):
        media = self._open(MEDIA)
        paths = media.get_strv("custom-keybindings") if media else []
        return [s for s in (self._open(CUSTOM, path) for path in paths) if s]

    @staticmethod
    def _arguments(entry):
        """What a custom shortcut passes to Snaptack, or None if it does not."""
        try:
            program, *arguments = shlex.split(entry.get_string("command"))
        except ValueError:      # empty or badly quoted
            return None
        return arguments if os.path.basename(program) == "snaptack" else None

    def _entries(self, command=None):
        """The custom shortcuts for a command, or all that start Snaptack."""
        for entry in self._custom():
            arguments = self._arguments(entry)
            if arguments is not None and command in (None, *arguments[:1]) \
                    and (command is None or len(arguments) == 1):
                yield entry

    def current(self, command):
        """The shortcuts that run a command now; usually one or none."""
        bindings = [e.get_string("binding") for e in self._entries(command)]
        return [b for b in bindings if b]

    def label(self, command):
        """The command's shortcuts as the user should see them, or ""."""
        return " or ".join(map(label, self.current(command)))

    def conflicts(self, accel, command=None):
        """Everything that uses a shortcut, apart from that command itself."""
        found = []
        for schema in SCHEMAS:
            s = self._open(schema)
            for key in s.props.settings_schema.list_keys() if s else []:
                value = s.get_value(key)
                if value.get_type_string() == "as" \
                        and key != "custom-keybindings" \
                        and any(normal(a) == normal(accel) for a in value.unpack()):
                    summary = s.props.settings_schema.get_key(key).get_summary()
                    found.append(Conflict(s, key, summary or key, False))
        for entry in self._custom():
            arguments = self._arguments(entry)
            if normal(entry.get_string("binding")) == normal(accel) \
                    and (command is None or arguments != [command]):
                found.append(Conflict(entry, "binding",
                                  entry.get_string("name") or "a custom shortcut",
                                  arguments is not None))
        return found

    def set(self, command, accel):
        """Give a command this shortcut, taking it from anything else.

        An empty accel leaves the command without a shortcut. Shortcuts that
        were taken over and are no longer needed go back to their earlier use.
        """
        if accel:
            self._take(self.conflicts(accel, command), accel)
        entries = list(self._entries(command))
        if accel:
            entry = entries.pop(0) if entries else self._create(command)
            # It may have been made for another copy, which can be gone.
            entry.set_string("command", self._line(command))
            entry.set_string("binding", accel)
        self._delete(entries)
        self._give_back()

    def remove_all(self):
        """Remove every shortcut that starts Snaptack."""
        self._delete(list(self._entries()))
        self._give_back()

    def adopt(self, old_program, taken):
        """Continue for a copy of Snaptack that was started by old_program.

        taken: what it took over, as in the state.
        """
        new = [r for r in taken if r not in self.state["taken"]]
        self.state["taken"] = self.state["taken"] + new
        output.save_state(self.state)
        for entry in self._entries():
            program, *arguments = shlex.split(entry.get_string("command"))
            if program == old_program:
                entry.set_string("command", self._line(*arguments))
        self._give_back()

    def _line(self, *arguments):
        return shlex.join([self.program, *arguments])

    def _create(self, command):
        path = f"{CUSTOM_PATH}snaptack-{command}/"
        entry = self._open(CUSTOM, path)
        entry.set_string("name", f"Snaptack: {COMMANDS[command]}")
        media = self._open(MEDIA)
        paths = media.get_strv("custom-keybindings")
        if path not in paths:
            media.set_strv("custom-keybindings", paths + [path])
        return entry

    def _delete(self, entries):
        gone = [entry.props.path for entry in entries]
        if not gone:
            return
        media = self._open(MEDIA)
        media.set_strv("custom-keybindings", [
            p for p in media.get_strv("custom-keybindings") if p not in gone])
        for entry in entries:
            for key in ("name", "command", "binding"):
                entry.reset(key)

    def _take(self, users, accel):
        changes = []
        for other in users:
            value = other.settings.get_value(other.key)
            if value.get_type_string() == "as":
                old = value.unpack()
                new = [a for a in old if normal(a) != normal(accel)]
                place = [normal(a) for a in old].index(normal(accel))
                spelling = old[place]
                changes.append((other.settings.set_strv, other.key, new))
            else:
                place, spelling = 0, value.unpack()
                changes.append((other.settings.set_string, other.key, ""))
            if not other.ours:
                self.state["taken"] = self.state["taken"] + [
                    [other.settings.props.schema_id, other.settings.props.path,
                     other.key, spelling, place]]
        # Remember first, so that stopping halfway loses nothing.
        output.save_state(self.state)
        for change, key, value in changes:
            change(key, value)

    def _give_back(self):
        """Restore what was taken over, except shortcuts Snaptack still uses."""
        used = {normal(e.get_string("binding")) for e in self._entries()}
        keep, free = [], {}
        for record in self.state["taken"]:
            try:
                schema, path, key, accel, place = record
                wanted = normal(accel)
                int(place)
            except (TypeError, ValueError, AttributeError):     # damaged
                continue
            if wanted in used:
                keep.append(record)
            else:
                free.setdefault(wanted, []).append(record)
        for records in free.values():
            if not self.conflicts(records[0][3]):    # not in use again meanwhile
                for record in records:
                    self._restore(*record)
        if keep != self.state["taken"]:
            self.state["taken"] = keep
            output.save_state(self.state)

    def _restore(self, schema, path, key, accel, place):
        s = self._open(schema, path if schema == CUSTOM else None)
        if not s or key not in s.props.settings_schema.list_keys():
            return
        kind = s.get_value(key).get_type_string()
        if kind == "as":
            now = s.get_strv(key)
            s.set_strv(key, now[:place] + [accel] + now[place:])
        elif kind == "s" and not s.get_string(key) \
                and path in (e.props.path for e in self._custom()):
            s.set_string(key, accel)
