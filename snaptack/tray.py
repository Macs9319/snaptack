"""Tray icon using the StatusNotifierItem and dbusmenu D-Bus protocols."""
import os

from gi.repository import Gio, GLib

from . import APP_ID, APP_NAME

ITEM_PATH, MENU_PATH = "/StatusNotifierItem", "/MenuBar"
ITEM_XML = """<node><interface name="org.kde.StatusNotifierItem">
<property name="Category" type="s" access="read"/>
<property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/>
<property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/>
<property name="IconThemePath" type="s" access="read"/>
<property name="Menu" type="o" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
MENU_XML = """<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/>
<property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/>
<property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/><arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
<signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
</interface></node>"""


class Tray:
    def __init__(self, bus, entries, on_activate):
        """entries: list of (label, callback), or None for a separator.

        A third item makes a tick-box: a function that says if it is ticked.
        """
        self.bus, self.entries, self.on_activate = bus, entries, on_activate
        icons = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        self.item_props = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", APP_ID),
            "Title": GLib.Variant("s", APP_NAME),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", "snaptack-symbolic"),
            "IconThemePath": GLib.Variant("s", icons),
            "Menu": GLib.Variant("o", MENU_PATH),
            "ItemIsMenu": GLib.Variant("b", False)}
        self.menu_props = {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", [])}
        for path, xml, call, props in (
                (ITEM_PATH, ITEM_XML, self._item_call, self.item_props),
                (MENU_PATH, MENU_XML, self._menu_call, self.menu_props)):
            bus.register_object(
                path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], call,
                lambda _c, _s, _p, _i, name, props=props: props[name], None)
        # Registers now, and again whenever the shell restarts its tray.
        Gio.bus_watch_name_on_connection(
            bus, "org.kde.StatusNotifierWatcher", Gio.BusNameWatcherFlags.NONE,
            self._register, None)

    def _register(self, bus, _name, _owner):
        bus.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                 "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                 GLib.Variant("(s)", (bus.get_unique_name(),)),
                 None, Gio.DBusCallFlags.NONE, -1, None, None)

    def _item_call(self, _c, _s, _p, _i, method, _params, invocation):
        invocation.return_value(None)
        if method == "Activate":
            self.on_activate()

    def _props(self, item_id):
        if item_id == 0:
            return {"children-display": GLib.Variant("s", "submenu")}
        entry = self.entries[item_id - 1]
        if entry is None:
            return {"type": GLib.Variant("s", "separator")}
        props = {"label": GLib.Variant("s", entry[0])}
        if len(entry) > 2:
            props["toggle-type"] = GLib.Variant("s", "checkmark")
            props["toggle-state"] = GLib.Variant("i", int(entry[2]()))
        return props

    def _valid(self, item_id):
        return 0 <= item_id <= len(self.entries)

    def _run(self, item_id, event):
        if event == "clicked" and item_id and self._valid(item_id) \
                and self.entries[item_id - 1]:
            GLib.idle_add(self._choose, item_id)

    def _choose(self, item_id):
        self.entries[item_id - 1][1]()
        self.refresh()
        return False

    def refresh(self):
        """Show the current ticks; the shell caches them until told otherwise."""
        ticks = [(i, self._props(i)) for i, entry in enumerate(self.entries, 1)
                 if entry and len(entry) > 2]
        self.bus.emit_signal(
            None, MENU_PATH, "com.canonical.dbusmenu", "ItemsPropertiesUpdated",
            GLib.Variant("(a(ia{sv})a(ias))", (ticks, [])))

    def _menu_call(self, _c, _s, _p, _i, method, params, invocation):
        args = params.unpack()
        reply = None
        if method == "GetLayout":
            children = []
            if args[0] == 0:
                children = [GLib.Variant("(ia{sv}av)", (i, self._props(i), []))
                            for i in range(1, len(self.entries) + 1)]
            root = args[0] if self._valid(args[0]) else 0
            reply = GLib.Variant("(u(ia{sv}av))",
                                 (1, (root, self._props(root), children)))
        elif method == "GetGroupProperties":
            ids = args[0] or range(len(self.entries) + 1)
            reply = GLib.Variant("(a(ia{sv}))", ([
                (i, self._props(i)) for i in ids if self._valid(i)],))
        elif method == "GetProperty":
            props = self._props(args[0]) if self._valid(args[0]) else {}
            reply = GLib.Variant(
                "(v)", (props.get(args[1], GLib.Variant("s", "")),))
        elif method == "Event":
            self._run(args[0], args[1])
        elif method == "EventGroup":
            for item_id, event, _data, _time in args[0]:
                self._run(item_id, event)
            reply = GLib.Variant("(ai)", ([],))
        elif method == "AboutToShow":
            reply = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            reply = GLib.Variant("(aiai)", ([], []))
        invocation.return_value(reply)
