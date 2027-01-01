// Lets Snaptack ask for its next capture to skip the flash and shutter sound.
// It takes no screenshots itself: the desktop portal's permission still applies.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {ScreenshotService} from 'resource:///org/gnome/shell/ui/screenshot.js';

const APP = 'io.github.macs9319.Snaptack';
const PATH = '/io/github/macs9319/Snaptack/Quiet';
const WINDOW_US = 3 * GLib.USEC_PER_SEC;
const IFACE = `<node><interface name="io.github.macs9319.Snaptack.Quiet">
  <method name="QuietNext"/>
</interface></node>`;

export default class QuietCapture extends Extension {
    enable() {
        this._quietUntil = 0;
        this._owner = null;
        this._watch = Gio.bus_watch_name(
            Gio.BusType.SESSION, APP, Gio.BusNameWatcherFlags.NONE,
            (_bus, _name, owner) => (this._owner = owner),
            () => {
                this._owner = null;
                this._quietUntil = 0;
            });

        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, PATH);

        const isQuiet = () => {
            const quiet = GLib.get_monotonic_time() < this._quietUntil;
            this._quietUntil = 0;       // good for one capture only
            return quiet;
        };
        this._injections = new InjectionManager();
        this._injections.overrideMethod(
            ScreenshotService.prototype, '_flashAsync',
            original => function (...args) {
                return isQuiet() ? Promise.resolve() : original.apply(this, args);
            });
    }

    disable() {
        this._injections.clear();
        this._injections = null;
        this._dbus.unexport();
        this._dbus = null;
        Gio.bus_unwatch_name(this._watch);
        this._owner = null;
    }

    QuietNextAsync(_params, invocation) {
        if (invocation.get_sender() !== this._owner) {
            invocation.return_dbus_error(
                'org.freedesktop.DBus.Error.AccessDenied', 'Only Snaptack may call this');
            return;
        }
        this._quietUntil = GLib.get_monotonic_time() + WINDOW_US;
        invocation.return_value(null);
    }
}
