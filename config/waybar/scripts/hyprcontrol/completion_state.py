"""Share the latest seen SwayNC notification between the panel and Waybar."""

import json
from pathlib import Path
import sys

from gi.repository import Gio, GLib


_NAME = "org.erikreider.swaync.cc"
_PATH = "/org/erikreider/swaync/cc"
_HISTORY = GLib.VariantType.new("((ba(usssxxa(ss))))")
_SEEN = Path(GLib.get_user_runtime_dir()) / "hyprcontrol-completion-seen"


def matches_completion(app, summary, body):
    return (app == "omp" and body == "Complete"
            and summary.removeprefix("🔔 ").strip().startswith("NOTIF:"))


def _latest(rows):
    """Include every app and use revisions so replacements count as new.

    >>> _latest([(1, 'omp', '🔔 NOTIF: Finished', 'Complete', 0, 20, []),
    ...          (2, 'omp', 'NOTIF: Earlier', 'Complete', 0, 10, []),
    ...          (3, 'Other', 'NOTIF: Unrelated', 'Complete', 0, 30, [])])
    30
    >>> _latest([])
    0
    """
    return max((row[5] for row in rows), default=0)


def _seen():
    try:
        return int(_SEEN.read_text(encoding="ascii"))
    except FileNotFoundError:
        return 0


def acknowledge(rows):
    """Acknowledge only the history snapshot rendered by Notifications."""
    latest = _latest(rows)
    if not latest:
        return
    try:
        if latest > _seen():
            Gio.File.new_for_path(str(_SEEN)).replace_contents(
                str(latest).encode("ascii"), None, False, Gio.FileCreateFlags.PRIVATE, None,
            )
    except (OSError, ValueError, GLib.Error) as error:
        print(f"Cannot save notification acknowledgement: {error}", file=sys.stderr)


def _waybar():
    proxy = Gio.DBusProxy.new_for_bus_sync(
        Gio.BusType.SESSION,
        Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
        None, _NAME, _PATH, _NAME, None,
    )
    latest = 0
    displayed = None

    def publish(*_):
        nonlocal displayed
        try:
            unread = latest > _seen()
        except (OSError, ValueError):
            unread = bool(latest)
        if displayed != unread:
            displayed = unread
            tooltip = "Control panel (Alt+I)"
            if unread:
                tooltip += " — Unread notifications"
            print(json.dumps({"text": "\uf013", "class": "unread" if unread else "read",
                              "tooltip": tooltip}), flush=True)

    def refresh(*_):
        nonlocal latest
        latest = 0
        if proxy.get_name_owner():
            try:
                reply = proxy.call_sync("GetHistory", None, Gio.DBusCallFlags.NO_AUTO_START,
                                        5_000, None)
            except GLib.Error:
                pass
            else:
                if reply.is_of_type(_HISTORY):
                    latest = _latest(reply.unpack()[0][1])
        publish()

    monitor = Gio.File.new_for_path(str(_SEEN)).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
    monitor.connect("changed", publish)
    proxy.connect("notify::g-name-owner", refresh)
    proxy.connect("g-signal", lambda _, sender, name, args: refresh() if name == "SubscribeV2" else None)
    refresh()
    GLib.MainLoop().run()


if __name__ == "__main__":
    _waybar()
