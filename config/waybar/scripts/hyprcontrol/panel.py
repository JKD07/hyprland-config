#!/usr/bin/env python3
import json
import subprocess
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell, Pango

from audio import Audio
from bluetooth import Bluetooth
from notifications import Notifications
from sleep_blockers import SleepBlockers
from system_panel import System
from wifi import Wifi

POWER = "org.freedesktop.UPower.PowerProfiles"
POWER_PATH = "/org/freedesktop/UPower/PowerProfiles"
PROFILES = {
    "power-saver": "Power Saver",
    "balanced": "Balanced",
    "performance": "Performance",
}

CSS = b"""
@define-color panel_bg #1c1c1c;
@define-color panel_fg #d5d0ce;
@define-color panel_muted #9b9391;
@define-color panel_accent #d3200a;
@define-color status_green #6b8b74;

window.hypr-control { background: transparent; }
#quick-settings {
    background: @panel_bg;
    color: @panel_fg;
    border-radius: 9px;
}
#media-meter {
    background: @panel_bg;
    color: @panel_fg;
    border-radius: 9px;
    padding: 9px 12px;
}
#media-meter trough, #media-meter progress {
    min-height: 5px;
    border: 0;
    border-radius: 3px;
}
#media-meter trough { background: alpha(@panel_fg, 0.22); }
#media-meter progress { background: @panel_fg; }
#media-meter trough.empty progress { background: transparent; }
#quick-settings, #quick-settings * {
    font-family: "Adwaita Sans", sans-serif;
    font-size: 12px;
    font-weight: 400;
}
#quick-settings .section-title { color: @panel_fg; font-size: 13px; font-weight: 600; }
#quick-settings .primary { color: @panel_fg; font-weight: 500; }
#quick-settings .tabs button {
    min-height: 28px;
    padding: 2px 8px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    box-shadow: none;
    color: @panel_muted;
}
#quick-settings .tabs button:hover { color: @panel_fg; }
#quick-settings .tabs button:checked {
    background-color: alpha(@panel_fg, 0.13);
    color: @panel_fg;
}
#quick-settings .panel-icon { font-family: "Phosphor"; }
#quick-settings .tabs .panel-icon, #quick-settings label.signal-icon { font-size: 15px; }
#quick-settings .muted { color: @panel_muted; }
#quick-settings label.muted { font-size: 11px; }
#quick-settings .error { color: #ffacac; }
#quick-settings button, #quick-settings entry {
    color: inherit;
    background: alpha(@panel_fg, 0.06);
    border: 0;
    border-radius: 4px;
    box-shadow: none;
    text-shadow: none;
}
#quick-settings button { min-height: 0; padding: 3px 7px; }
#quick-settings button:hover {
    background: alpha(@panel_fg, 0.13);
    color: @panel_fg;
}
#quick-settings button:checked {
    background: alpha(@panel_accent, 0.18);
    color: @panel_fg;
}
#quick-settings button:disabled { color: alpha(@panel_muted, 0.7); }
#quick-settings .now-playing {
    background: alpha(@panel_fg, 0.06);
    border-radius: 9px;
    padding: 12px;
}
#quick-settings .now-playing .track { font-size: 16px; font-weight: 600; }
#quick-settings button.playback {
    background: @panel_fg;
    color: @panel_bg;
    border-radius: 50%;
    min-width: 38px;
    min-height: 38px;
    padding: 0;
}
#quick-settings button.playback:hover { background: white; }
#quick-settings button.playback:disabled { opacity: 0.35; }
#quick-settings .output-volume label { font-weight: 600; }
#quick-settings .output-volume trough, #quick-settings .output-volume progress {
    min-height: 9px;
    border: 0;
    border-radius: 3px;
    background: alpha(@panel_fg, 0.22);
}
#quick-settings .output-volume progress { background: @panel_fg; }
#quick-settings .output-volume progress:disabled { background: @panel_muted; }
#quick-settings .output-volume trough.empty progress { background: transparent; }
#quick-settings .system-card {
    background: alpha(@panel_fg, 0.06);
    border-radius: 8px;
}
#quick-settings .system-summary { padding: 10px 11px; }
#quick-settings .system-card button {
    padding: 0;
    background: transparent;
    border-radius: 8px;
}
#quick-settings .system-card button:hover { background-color: alpha(@panel_fg, 0.06); }
#quick-settings .system-card .panel-icon { color: @panel_muted; font-size: 14px; }
#quick-settings .system-card button:hover .panel-icon { color: @panel_fg; }
#quick-settings .memory-users {
    border-top: 1px solid alpha(@panel_fg, 0.12);
    padding: 8px 0 11px;
}
#quick-settings .memory-users trough, #quick-settings .memory-users progress {
    min-height: 4px;
    min-width: 0;
    border: 0;
    border-radius: 2px;
    background: alpha(@panel_fg, 0.12);
}
#quick-settings .memory-users trough { min-width: 64px; }
#quick-settings .memory-users progress { background: alpha(@panel_fg, 0.78); }
#quick-settings .memory-users label {
    font-feature-settings: "tnum";
}
#quick-settings .system-reading { font-size: 14px; font-weight: 600; font-feature-settings: "tnum"; }
#quick-settings .system-meter trough, #quick-settings .system-meter progress {
    min-height: 5px;
    border: 0;
    border-radius: 3px;
}
#quick-settings .system-meter trough { background: alpha(@panel_fg, 0.14); }
#quick-settings .system-meter progress { background: @panel_fg; }
#quick-settings .system-meter.critical progress { background: #e87578; }
#quick-settings list, #quick-settings viewport {
    background: transparent;
    color: inherit;
}
#quick-settings list > placeholder { padding: 4px 6px; }
#quick-settings list row { background: transparent; border-radius: 3px; }
#quick-settings list row:hover { background-color: alpha(@panel_fg, 0.08); }
#quick-settings button.disclosure {
    background: transparent;
    color: @panel_muted;
    padding: 5px 6px;
}
#quick-settings button.disclosure label { font-weight: 500; }
#quick-settings button.disclosure:hover,
#quick-settings button.disclosure:checked { background-color: alpha(@panel_fg, 0.06); }
#quick-settings .connection-dot { border-radius: 50%; }
#quick-settings .connection-dot.disconnected { background-color: #e87578; }
#quick-settings .connection-dot.connected { background-color: #7ed99a; }
#quick-settings .compact-radio {
    min-width: 28px;
    min-height: 14px;
    padding: 0;
    border: 0;
    border-radius: 12px;
    background: alpha(@panel_fg, 0.42);
    color: transparent;
    box-shadow: none;
}
#quick-settings .compact-radio:checked { background-color: @status_green; }
#quick-settings .compact-radio slider {
    min-width: 10px;
    min-height: 10px;
    margin: 2px;
    border: 0;
    border-radius: 50%;
    background: @panel_fg;
    box-shadow: none;
}
#quick-settings .compact-radio:checked slider { background: @panel_bg; }
#quick-settings .compact-radio:disabled { opacity: 0.55; }
popover.power-menu {
    background: @panel_bg;
    color: @panel_fg;
    border-color: alpha(@panel_fg, 0.15);
}
popover.power-menu modelbutton { font: 12px "Adwaita Sans", sans-serif; color: @panel_fg; }
#quick-settings button.power-trigger:checked { background-color: alpha(@panel_fg, 0.13); }
popover.power-menu modelbutton check:checked {
    color: @panel_fg;
    background: transparent;
    border-color: transparent;
}
#quick-settings .notification-toolbar { padding: 1px 0 2px; }
#quick-settings .notification-app, #quick-settings .notification-time,
#quick-settings .notification-status { color: @panel_muted; font-size: 11px; }
#quick-settings .notification-done { color: #7ed99a; font-size: 11px; font-weight: 600; }
#quick-settings .notification-summary { font-weight: 600; }
#quick-settings .notification-body { color: @panel_fg; }
#quick-settings .notification-list > row.notification-row { padding: 7px 4px; }
#quick-settings .notification-list > row.notification-row + row.notification-row {
    border-top: 1px solid alpha(@panel_fg, 0.13);
    border-radius: 0;
}
#quick-settings .notification-row:hover { background-color: alpha(@panel_fg, 0.045); }
#quick-settings button.notification-dismiss { background: transparent; color: @panel_muted; }
#quick-settings button.notification-dismiss:hover { color: @panel_fg; background-color: alpha(@panel_fg, 0.13); }
#quick-settings button:focus, #quick-settings entry:focus,
#quick-settings row:focus, #quick-settings flowboxchild:focus,
popover.power-menu modelbutton:focus {
    outline: none;
    background-image: linear-gradient(alpha(@panel_fg, 0.17), alpha(@panel_fg, 0.17));
}
#quick-settings .compact-radio:focus {
    outline: 1px solid @panel_fg;
    outline-offset: 1px;
}
"""


class Power(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.proxy = None
        self.pending = False
        row = Gtk.Box(spacing=8)
        title = Gtk.Label(label="Power mode", xalign=0)
        title.get_style_context().add_class("section-title")
        row.pack_start(title, True, True, 0)
        self.menu = Gtk.MenuButton(sensitive=False, valign=Gtk.Align.CENTER)
        self.menu.get_style_context().add_class("power-trigger")
        self.menu.get_accessible().set_name("Power mode")
        self.mode = Gtk.Label(label="Unavailable", ellipsize=Pango.EllipsizeMode.END)
        trigger = Gtk.Box(spacing=6)
        trigger.add(self.mode)
        trigger.add(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU))
        self.menu.add(trigger)
        self.popover = Gtk.Popover.new(self.menu)
        self.popover.get_style_context().add_class("power-menu")
        self.menu.set_popover(self.popover)
        self.options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=4)
        self.popover.add(self.options)
        row.pack_end(self.menu, False, False, 0)
        self.pack_start(row, False, False, 0)
        self.status = Gtk.Label(label="Loading power profiles…", xalign=0, wrap=True,
                                no_show_all=True, visible=True)
        self.status.get_style_context().add_class("muted")
        self.pack_start(self.status, False, False, 0)
        self.blockers = SleepBlockers()
        self.pack_start(self.blockers, False, False, 0)
        self.current = None
        self.choices = {}
        self.cancel = Gio.Cancellable()
        self.connect("destroy", lambda *_: self.cancel.cancel())
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START,
            None, POWER, POWER_PATH, POWER, self.cancel, self.ready,
        )

    def set_active(self, active):
        self.blockers.set_active(active)

    def ready(self, _source, result):
        if self.cancel.is_cancelled():
            return
        try:
            self.proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error as error:
            self.render(f"Power profiles unavailable: {error.message}")
            return
        handlers = (
            self.proxy.connect("g-properties-changed", self.refresh),
            self.proxy.connect("notify::g-name-owner", self.refresh),
        )
        self.connect("destroy", self.disconnect_proxy, handlers)
        self.render()

    def refresh(self, *_):
        self.render()

    def disconnect_proxy(self, _widget, handlers):
        for handler in handlers:
            self.proxy.disconnect(handler)

    def render(self, error=None):
        connected = self.proxy and self.proxy.get_name_owner()
        profiles = self.proxy.get_cached_property("Profiles") if connected else None
        active = self.proxy.get_cached_property("ActiveProfile") if connected else None
        supported = {item["Profile"] for item in profiles.unpack()} if profiles else set()
        self.current = active.unpack() if active else None
        options = [profile for profile in PROFILES if profile in supported]
        if options != list(self.choices):
            for item in self.choices.values():
                item.destroy()
            self.choices.clear()
            for profile in options:
                item = Gtk.ModelButton(text=PROFILES[profile], role=Gtk.ButtonRole.CHECK)
                item.connect("clicked", self.choose, profile)
                self.options.add(item)
                self.choices[profile] = item
            self.options.show_all()
        for profile, item in self.choices.items():
            item.set_property("active", profile == self.current)
        self.mode.set_text(PROFILES.get(self.current, "Unavailable"))
        self.menu.get_accessible().set_description(self.mode.get_text())
        self.menu.set_sensitive(len(options) > 1 and self.current in supported and not self.pending)
        text = error or ("Power profiles are unavailable." if not options else
                         "Current power profile unavailable." if self.current not in supported else "")
        self.status.set_text(text)
        self.status.set_visible(bool(text))
        styles = self.status.get_style_context()
        (styles.add_class if error else styles.remove_class)("error")

    def choose(self, _item, profile):
        self.popover.popdown()
        if not self.menu.get_sensitive() or profile == self.current:
            return
        self.pending = True
        self.menu.set_sensitive(False)
        self.status.set_text(f"Switching to {PROFILES[profile]}…")
        self.status.show()
        value = GLib.Variant("(ssv)", (POWER, "ActiveProfile", GLib.Variant("s", profile)))
        self.proxy.call("org.freedesktop.DBus.Properties.Set", value,
                        Gio.DBusCallFlags.NONE, 8000, self.cancel, self.changed)

    def changed(self, proxy, result):
        if self.cancel.is_cancelled():
            return
        self.pending = False
        try:
            proxy.call_finish(result)
        except GLib.Error as error:
            self.render(f"Could not change profile: {error.message}")
        else:
            self.render()


def hyprctl(command):
    return json.loads(subprocess.check_output(["hyprctl", "-j", command], text=True, timeout=1))


def placement(display):
    cursor = hyprctl("cursorpos")
    monitors = hyprctl("monitors")
    layers = hyprctl("layers")
    focused = next(monitor for monitor in monitors if monitor["focused"])
    x, y = cursor["x"], cursor["y"]
    for i in range(display.get_n_monitors()):
        output = display.get_monitor(i)
        bounds = output.get_geometry()
        if bounds.x <= x < bounds.x + bounds.width and bounds.y <= y < bounds.y + bounds.height:
            break
    else:
        output = display.get_primary_monitor() or display.get_monitor(0)
        bounds = output.get_geometry()
    name = next((monitor["name"] for monitor in monitors
                 if (monitor["x"], monitor["y"]) == (bounds.x, bounds.y)), focused["name"])
    surfaces = layers.get(name, {}).get("levels", {})
    bars = [layer for level in surfaces.values() for layer in level if layer["namespace"] == "waybar"]
    if not bars:
        return output, 6, 24
    # Hyprland reports layer geometry in monitor-local logical coordinates.
    bar = min(bars, key=lambda layer: abs(layer["y"] + layer["h"] / 2 - (y - bounds.y)))
    right = bounds.width - (bar["x"] + bar["w"])
    top = bar["y"] + bar["h"]
    return output, max(0, right), max(0, top) + 4


def overlay_placement():
    display = Gdk.Display.get_default()
    if display is None or not GtkLayerShell.is_supported():
        raise RuntimeError("Hyprland's Wayland layer shell is unavailable")
    return placement(display)


def media_level(kind):
    if kind == "volume":
        _, volume, *flags = subprocess.check_output(
            ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], text=True, timeout=1).split()
        return round(float(volume) * 100), "[MUTED]" in flags
    _, _, _, percentage, _ = subprocess.check_output(
        ["brightnessctl", "-c", "backlight", "-e4", "-m", "info"],
        text=True, timeout=1).strip().split(",")
    return int(percentage.removesuffix("%")), False


class MediaMeter(Gtk.Window):
    def __init__(self, monitor, right, top):
        super().__init__(decorated=False, accept_focus=False)
        self.get_style_context().add_class("hypr-control")
        self.set_app_paintable(True)
        self.set_visual(self.get_screen().get_rgba_visual() or self.get_screen().get_system_visual())
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "hypr-control-meter")
        GtkLayerShell.set_monitor(self, monitor)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_exclusive_zone(self, -1)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        for edge, margin in ((GtkLayerShell.Edge.RIGHT, right), (GtkLayerShell.Edge.TOP, top)):
            GtkLayerShell.set_anchor(self, edge, True)
            GtkLayerShell.set_margin(self, edge, margin)
        self.connect("realize", lambda window: window.input_shape_combine_region(cairo.Region()))

        card = Gtk.Box(spacing=10, width_request=230)
        card.set_name("media-meter")
        self.add(card)
        self.icon = Gtk.Image()
        card.pack_start(self.icon, False, False, 0)
        self.bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        card.pack_start(self.bar, True, True, 0)
        self.dismissal = 0
        self.connect("destroy", self.cancel_dismissal)

    def cancel_dismissal(self, *_):
        if self.dismissal:
            GLib.source_remove(self.dismissal)
            self.dismissal = 0

    def expire(self):
        self.dismissal = 0
        self.destroy()
        return GLib.SOURCE_REMOVE

    def update(self, kind, percentage, muted):
        if kind == "brightness":
            icon = "display-brightness-symbolic"
        else:
            icon = "audio-volume-muted-symbolic" if muted else "audio-volume-high-symbolic"
        self.icon.set_from_icon_name(icon, Gtk.IconSize.MENU)
        title = kind.title()
        self.bar.get_accessible().set_name(f"{title} muted" if muted else title)
        self.bar.set_fraction(0 if muted else min(100, max(0, percentage)) / 100)
        self.show_all()
        self.cancel_dismissal()
        self.dismissal = GLib.timeout_add(1400, self.expire)


def show_meter(app, kind):
    try:
        percentage, muted = media_level(kind)
        if app.meter is None:
            app.meter = MediaMeter(*overlay_placement())
            app.hold()

            def closed(_window):
                app.meter = None
                app.release()

            app.meter.connect("destroy", closed)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Media meter: {error}", file=sys.stderr)
        return 1
    app.meter.update(kind, percentage, muted)
    return 0


class Panel(Gtk.ApplicationWindow):
    def __init__(self, app, monitor, right, top, page=None):
        super().__init__(application=app, title="Quick Settings", decorated=False)
        self.opened_from = page
        self.get_style_context().add_class("hypr-control")
        self.set_app_paintable(True)
        screen = self.get_screen()
        self.set_visual(screen.get_rgba_visual() or screen.get_system_visual())
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "hypr-control")
        GtkLayerShell.set_monitor(self, monitor)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        # Cover the bar too: a second click on the launcher follows the outside-click path.
        GtkLayerShell.set_exclusive_zone(self, -1)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM,
                     GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self, edge, True)

        overlay = Gtk.Overlay()
        backdrop = Gtk.EventBox(visible_window=False)
        backdrop.connect("button-press-event", self.dismiss)
        overlay.add(backdrop)
        card = Gtk.EventBox(halign=Gtk.Align.END, valign=Gtk.Align.START,
                            margin_end=right, margin_top=top, width_request=336)
        card.set_name("quick-settings")
        overlay.add_overlay(card)
        self.add(overlay)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=12)
        card.add(body)

        self.current = None
        self.pages = {}
        self.tabs = []
        self.page_tabs = {}
        switcher = Gtk.Box(homogeneous=True, spacing=6)
        switcher.get_style_context().add_class("tabs")
        body.pack_start(switcher, False, False, 0)
        self.stack = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        body.pack_start(self.stack, False, False, 0)
        group = None
        for title, icon, factory in (("Wi-Fi", "\ue4ea", Wifi), ("Bluetooth", "\ue0da", Bluetooth),
                                     ("Battery", "\ue0c6", Power),
                                     ("Notifications", "\ue0d0", Notifications),
                                     ("Audio", "\ue44a", Audio), ("System", "\ue610", System)):
            button = Gtk.RadioButton.new_from_widget(group)
            label = Gtk.Label(label=icon, xalign=0.5, yalign=0.5)
            label.get_style_context().add_class("panel-icon")
            button.add(label)
            button.get_accessible().set_name(title)
            button.set_tooltip_text(title)
            button.set_mode(False)
            button.connect("toggled", self.select, factory)
            self.tabs.append(button)
            self.page_tabs[factory] = button
            switcher.pack_start(button, True, True, 0)
            if group is None:
                group = button
        initial = self.page_tabs[page or Bluetooth]
        initial.set_active(True)
        # GTK preselects the first tab without emitting toggled.
        self.select(initial, page or Bluetooth)
        self.connect("destroy", self.deactivate)
        self.connect("key-press-event", self.key_pressed)
        self.show_all()
        initial.grab_focus()

    def navigate(self, offset):
        index = next(i for i, button in enumerate(self.tabs) if button.get_active())
        tab = self.tabs[(index + offset) % len(self.tabs)]
        tab.set_active(True)
        tab.grab_focus()

    def select(self, button, factory):
        if not button.get_active() or self.current is self.pages.get(factory, False):
            return
        self.deactivate()
        if factory not in self.pages:
            page = factory()
            page.show()
            self.stack.add_named(page, factory.__name__)
            self.pages[factory] = page
        self.current = self.pages[factory]
        self.stack.set_visible_child(self.current)
        self.current.show_all()
        if hasattr(self.current, "set_active"):
            self.current.set_active(True)

    def deactivate(self, *_):
        if hasattr(self.current, "set_active"):
            self.current.set_active(False)

    def dismiss(self, *_):
        self.destroy()
        return True

    def key_pressed(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            return self.dismiss()
        return False


def activate(app, page=None):
    opened = app.get_active_window()
    if opened:
        tab = opened.page_tabs.get(page)
        if tab is not None and page is not opened.opened_from and not tab.get_active():
            tab.set_active(True)
            tab.grab_focus()
        else:
            opened.destroy()
        return
    try:
        output, right, top = overlay_placement()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Quick Settings: {error}", file=sys.stderr)
        return
    Panel(app, output, right, top, page)


def install_css(_app):
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


if __name__ == "__main__":
    app = Gtk.Application(application_id="dev.hyprcontrol.QuickSettings",
                          flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    app.meter = None
    meters = {"volume": "volume-meter", "brightness": "brightness-meter"}
    for kind, option in meters.items():
        app.add_main_option(option, 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                            f"Show the current {kind} level", None)
    shortcuts = {"notifications": Notifications, "audio": Audio}
    for option in shortcuts:
        app.add_main_option(option, 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                            f"Open the {option.title()} tab", None)

    def command_line(application, command):
        options = command.get_options_dict()
        for kind, option in meters.items():
            if options.contains(option):
                return show_meter(application, kind)
        activate(application, next((page for option, page in shortcuts.items()
                                    if options.contains(option)), None))
        return 0

    def navigate(_action, _parameter, offset):
        window = app.get_active_window()
        if window is not None:
            window.navigate(offset)

    for name, offset in (("previous-tab", -1), ("next-tab", 1)):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", navigate, offset)
        app.add_action(action)
    app.connect("activate", activate)
    app.connect("startup", install_css)
    app.connect("command-line", command_line)
    sys.exit(app.run(sys.argv))
