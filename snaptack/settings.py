"""The Settings window, which also welcomes the user on the first start."""
from gi.repository import Atk, Gdk, GdkX11, Gtk

from . import output, shortcuts

WELCOME = ("Snaptack lives in the top bar. Use its menu or the shortcuts below "
           "to snip part of the screen, draw on it, and copy, save or pin it. "
           "Nothing is set up until you choose Start using Snaptack.")


class Choice:
    """A switch that waits for the user to confirm the welcome."""
    def __init__(self, on):
        self.on = on

    def set(self, on):
        self.on = on


class ChosenShortcuts:
    """Shortcuts that wait for the user to confirm the welcome."""
    def __init__(self, real):
        self.real = real
        self.chosen = {c: next(iter(real.current(c)), shortcuts.DEFAULTS[c])
                       for c in shortcuts.COMMANDS}

    def label(self, command):
        accel = self.chosen[command]
        return accel and shortcuts.label(accel)

    def set(self, command, accel):
        for other, chosen in self.chosen.items():
            if accel and shortcuts.normal(chosen) == shortcuts.normal(accel):
                self.chosen[other] = ""     # it can only do one thing
        self.chosen[command] = accel

    def note(self, command):
        accel = self.chosen[command]
        users = accel and [u for u in self.real.conflicts(accel, command)
                           if not u.ours]
        return f"Already used for \u201c{users[0].label}\u201d" if users else ""


class SettingsWindow(Gtk.Window):
    def __init__(self, pins, faster, login, quiet, keys, on_delete, on_report,
                 welcome=False):
        """pins: PinManager. faster: FasterSnips. login: LoginStart.
        quiet: QuietExtension. keys: Shortcuts.
        on_delete: deletes all data, after the user confirmed it.
        on_report: opens the form for reporting a problem.
        welcome: only change shortcuts and the desktop once the user confirms.
        """
        super().__init__(
            title="Welcome to Snaptack" if welcome else "Snaptack Settings")
        self.pins, self.faster = pins, faster
        self.on_delete, self.on_report = on_delete, on_report
        self.real_login, self.real_quiet, self.real_keys = login, quiet, keys
        self.login, self.quiet, self.keys = login, quiet, keys
        if welcome:
            self.login, self.quiet = Choice(True), Choice(quiet.installed)
            self.keys = ChosenShortcuts(keys)
        self.welcome = welcome
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.connect("key-press-event", self.on_key)
        # Shortcuts and other settings can be changed elsewhere meanwhile.
        self.connect("focus-in-event", lambda *_: self.refresh() or False)

        self.switches = []      # (button, function that says if it is on)
        self.rows = {}          # command -> (label, change, remove, note)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                           border_width=20)
        self.add(self.box)
        if welcome:
            self.box.add(self.text(WELCOME))
        self.heading("Shortcuts")
        self.add_shortcuts()
        self.heading("Snips and pins")
        self.add_switch(
            "_Keep pins after restart",
            "Stores pins unencrypted on this computer. Turning it off deletes "
            "the stored copies at once; open pins stay until Snaptack stops.",
            lambda: pins.keeping, pins.set_keeping)
        self.faster_button = self.add_switch(
            "_Faster snips (uses screen sharing)",
            "Helps with several or very large monitors. Ubuntu asks which ones "
            "to share: choose all, and let it remember your choice.",
            lambda: faster.on, lambda _on: faster.toggle())
        self.heading("Desktop")
        self.add_switch(
            "Start at _login",
            "Shortcuts answer faster, and kept pins come back by themselves.",
            lambda: self.login.on, lambda on: self.set_login(self.login, on))
        quiet_button = self.add_switch(
            "_Quiet snips",
            "A small GNOME extension that skips the flash and shutter sound "
            "for Snaptack only. Log out and back in once after first turning "
            "it on." + ("" if quiet.installed else
                        " It is not installed on this computer."),
            lambda: self.quiet.on, lambda on: self.quiet.set(on))
        quiet_button.set_sensitive(quiet.installed)
        buttons = Gtk.Box(spacing=8, margin_top=12)
        if welcome:
            start = self.button("_Start using Snaptack", self.confirm_welcome)
            start.get_style_context().add_class("suggested-action")
            buttons.pack_end(start, False, False, 0)
        else:
            buttons.pack_start(
                self.button("_Report a problem\u2026", self.report), False, False, 0)
            delete = self.button("_Delete all my Snaptack data\u2026", self.delete)
            delete.get_style_context().add_class("destructive-action")
            buttons.pack_end(delete, False, False, 0)
        self.box.add(buttons)
        self.refresh()
        self.box.show_all()
        if welcome:
            start.grab_focus()

    def open(self):
        """Show the window in front, also if it is already open."""
        self.realize()
        self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))

    def on_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    # ---- building ------------------------------------------------------

    @staticmethod
    def text(content, **options):
        return Gtk.Label(label=content, xalign=0, wrap=True, max_width_chars=60,
                         **options)

    def heading(self, title):
        label = self.text("", margin_top=10)
        label.set_markup(f"<b>{title}</b>")
        label.get_accessible().set_role(Atk.Role.HEADING)
        self.box.add(label)

    @staticmethod
    def button(title, run):
        button = Gtk.Button(label=title, use_underline=True)
        button.connect("clicked", lambda _b: run())
        return button

    def add_switch(self, title, explanation, is_on, change):
        button = Gtk.CheckButton(label=title, use_underline=True)
        button.get_accessible().set_description(explanation)

        def toggled(_button):
            if button.get_active() != is_on():
                change(button.get_active())
                self.refresh()

        button.connect("toggled", toggled)
        self.switches.append((button, is_on))
        details = self.text(explanation, margin_start=26)
        details.get_style_context().add_class("dim-label")
        pair = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pair.add(button)
        pair.add(details)
        self.box.add(pair)
        return button

    def add_shortcuts(self):
        if not self.real_keys.available:
            self.box.add(self.text(
                "GNOME\u2019s shortcuts are not available in this session."))
            return
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        for row, (command, title) in enumerate(shortcuts.COMMANDS.items()):
            shown = Gtk.Label(xalign=0, hexpand=True)
            change = self.button(
                "Change\u2026", lambda c=command: self.change_shortcut(c))
            remove = self.button(
                "Remove", lambda c=command: self.set_shortcut(c, ""))
            note = self.text("", no_show_all=True)
            grid.attach(Gtk.Label(label=title, xalign=0), 0, 2 * row, 1, 1)
            for column, widget in enumerate((shown, change, remove), 1):
                grid.attach(widget, column, 2 * row, 1, 1)
            grid.attach(note, 1, 2 * row + 1, 3, 1)
            self.rows[command] = shown, change, remove, note
        self.box.add(grid)

    def refresh(self):
        """Show the settings as they are now."""
        # Stay above pins, but not above Ubuntu's permission dialog.
        self.set_keep_above(not self.faster.asking)
        for button, is_on in self.switches:
            button.set_active(is_on())
        self.faster_button.set_sensitive(not self.faster.asking)
        for command, (shown, change, remove, note) in self.rows.items():
            title, keys = shortcuts.COMMANDS[command], self.keys.label(command)
            shown.set_text(keys or "None")
            remove.set_sensitive(bool(keys))
            change.get_accessible().set_name(
                f"Change the shortcut for {title}, now {keys or 'none'}")
            remove.get_accessible().set_name(f"Remove the shortcut for {title}")
            warning = self.keys.note(command) if self.welcome else ""
            note.set_text(warning)
            note.set_visible(bool(warning))

    # ---- changing ------------------------------------------------------

    def set_login(self, login, on):
        try:
            login.set(on)
        except OSError as error:
            output.show_error(self, "Could not change starting at login",
                              error.strerror or str(error))

    def change_shortcut(self, command):
        accel = self.ask_shortcut(command)
        if accel:
            self.set_shortcut(command, accel)

    def set_shortcut(self, command, accel):
        # During the welcome, the user is asked when confirming it.
        if self.welcome or self.may_use(command, accel):
            self.keys.set(command, accel)
        self.refresh()

    def may_use(self, command, accel):
        """Whether a shortcut is free, or the user agrees to take it over."""
        users = self.real_keys.conflicts(accel, command) if accel else []
        if not users:
            return True
        names = " and ".join(f"\u201c{other.label}\u201d" for other in users)
        return self.confirm(
            f"{shortcuts.label(accel)} is already used",
            f"It is used for {names}. Use it for "
            f"\u201c{shortcuts.COMMANDS[command]}\u201d instead? "
            "If Snaptack stops using it, it goes back.",
            "_Leave it", "_Use it here")

    def confirm_welcome(self):
        for command, accel in self.keys.chosen.items():
            if not accel or self.may_use(command, accel):
                self.real_keys.set(command, accel)
        self.real_quiet.set(self.quiet.on)
        self.set_login(self.real_login, self.login.on)
        self.destroy()

    def report(self):
        self.set_keep_above(False)      # until the user comes back to it
        self.on_report()

    def delete(self):
        count = len(self.pins.pins)
        pins = {0: "All stored pins", 1: "The open pin and all stored pins"}.get(
            count, f"All {count} open pins and all stored pins")
        if self.confirm(
                "Delete all your Snaptack data?",
                f"{pins}, your settings and Snaptack\u2019s shortcuts will be "
                "deleted. This cannot be undone. Snips that you saved as files "
                "stay. Snaptack then quits.",
                "_Cancel", "_Delete", destructive=True):
            self.on_delete()

    # ---- dialogs -------------------------------------------------------

    def confirm(self, question, details, no, yes, destructive=False):
        box = Gtk.MessageDialog(
            transient_for=self, modal=True, text=question,
            message_type=Gtk.MessageType.QUESTION, secondary_text=details)
        box.set_keep_above(True)
        box.add_button(no, Gtk.ResponseType.CANCEL)
        accept = box.add_button(yes, Gtk.ResponseType.ACCEPT)
        if destructive:
            accept.get_style_context().add_class("destructive-action")
        box.set_default_response(Gtk.ResponseType.CANCEL)
        try:
            return box.run() == Gtk.ResponseType.ACCEPT
        finally:
            box.destroy()

    def ask_shortcut(self, command):
        """Let the user press or type a shortcut. Returns None if cancelled."""
        box = Gtk.Dialog(title=f"Shortcut for {shortcuts.COMMANDS[command]}",
                         transient_for=self, modal=True, resizable=False)
        box.set_keep_above(True)
        box.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        box.add_button("_Set shortcut", Gtk.ResponseType.ACCEPT)
        box.set_default_response(Gtk.ResponseType.ACCEPT)
        entry = ShortcutEntry(activates_default=True)
        hint = self.text(
            "Press the _new shortcut, or type it, for example Ctrl+Alt+S or F1. "
            "Type it if pressing it does something else.",
            use_underline=True, mnemonic_widget=entry)
        problem = self.text("")
        problem.get_accessible().set_role(Atk.Role.ALERT)
        area = box.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        for widget in (hint, entry, problem):
            area.add(widget)
        area.show_all()
        entry.grab_focus()
        try:
            while box.run() == Gtk.ResponseType.ACCEPT:
                try:
                    return entry.shortcut()
                except ValueError as error:
                    problem.set_text(str(error))
                    entry.get_accessible().set_description(str(error))
                    entry.grab_focus()
            return None
        finally:
            box.destroy()


class ShortcutEntry(Gtk.Entry):
    """Takes a shortcut that is pressed in it, or typed like normal text."""
    def __init__(self, **options):
        super().__init__(**options)
        self.pressed = None     # (text, shortcut) of the last one pressed
        self.connect("key-press-event", self.on_key)

    def on_key(self, _widget, event):
        keymap = Gdk.Keymap.get_for_display(self.get_display())
        # Without modifiers, so that Shift+1 is not read as an exclamation mark.
        found, key, *_ = keymap.translate_keyboard_state(
            event.hardware_keycode, Gdk.ModifierType(0), event.group)
        if not found or event.is_modifier:
            return False
        state = keymap.add_virtual_modifiers(event.state)
        return self.press(key, state & Gtk.accelerator_get_default_mod_mask())

    def press(self, key, modifiers):
        """Returns False if it is not a shortcut, but normal typing."""
        try:
            accel = shortcuts.checked(
                Gtk.accelerator_name(Gdk.keyval_to_lower(key), modifiers))
        except ValueError:
            return False
        self.pressed = shortcuts.label(accel), accel
        self.set_text(self.pressed[0])
        self.set_position(-1)
        return True

    def shortcut(self):
        """Raises ValueError with a message for the user."""
        if self.pressed and self.get_text() == self.pressed[0]:
            return self.pressed[1]
        return shortcuts.parse(self.get_text())
