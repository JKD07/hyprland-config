#!/usr/bin/env python3
import hashlib
import os
import re
import signal
import subprocess
import sys
from collections import OrderedDict


MAX_TEXT_BYTES = 64 * 1024
MAX_ENTRIES = 50
MAX_PINS = 20

CSS = b"""
#clipboard-picker {
    background: #1c1c1c;
    color: #d5d0ce;
    border-radius: 9px;
    font: 12px "Adwaita Sans", sans-serif;
}
#clipboard-picker .title { font-size: 13px; font-weight: 600; }
#clipboard-picker .dim-label { color: #9b9391; }
#clipboard-picker entry, #clipboard-picker button {
    color: #d5d0ce;
    background: #282828;
    border: 0;
    border-radius: 4px;
    box-shadow: none;
}
#clipboard-picker entry:focus, #clipboard-picker button:focus, #clipboard-picker button:hover {
    outline: none;
    background: #383838;
}
#clipboard-picker button:disabled { color: #9b9391; }
#clipboard-picker treeview {
    background: #1c1c1c;
    color: #d5d0ce;
}
#clipboard-picker treeview:selected {
    background: #383838;
    color: #d5d0ce;
    outline: none;
}
"""


class History(OrderedDict):
    def add(self, text):
        if text in self:
            self.move_to_end(text)
        else:
            self[text] = False
            if len(self) > MAX_ENTRIES:
                del self[next(item for item in self if not self[item])]

    def toggle_pin(self, text):
        if not self[text] and sum(self.values()) >= MAX_PINS:
            return False
        self[text] = not self[text]
        return True


def _app_id():
    signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not signature:
        raise SystemExit("Clipboard history requires a Hyprland session.")
    return "local.hyprcontrol.Clipboard.s" + hashlib.sha256(signature.encode()).hexdigest()


def _offer():
    if os.environ.get("CLIPBOARD_STATE") in {"sensitive", "nil", "clear"}:
        return
    data = sys.stdin.buffer.read(MAX_TEXT_BYTES + 1)
    if not data or len(data) > MAX_TEXT_BYTES or b"\0" in data:
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return

    from gi.repository import Gio, GLib

    app_id = _app_id()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    # Forward via the session bus so clipboard contents stay out of argv and off disk.
    bus.call_sync(
        app_id, "/" + app_id.replace(".", "/"), "org.gtk.Actions", "Activate",
        GLib.Variant("(sava{sv})", ("offer", [GLib.Variant("s", text)], {})),
        None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None,
    )


def _run():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import Gdk, Gio, GLib, GLibUnix, Gtk, GtkLayerShell, Pango

    app = Gtk.Application(application_id=_app_id(), flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    history = History()
    watcher = None

    class Picker(Gtk.ApplicationWindow):
        def __init__(self):
            super().__init__(application=app, title="Clipboard History", decorated=False,
                             default_width=460, default_height=350, resizable=False)
            Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
            self.set_name("clipboard-picker")
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            screen = self.get_screen()
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.connect("destroy", lambda *_: Gtk.StyleContext.remove_provider_for_screen(screen, provider))
            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, "hypr-clipboard")
            GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            self.connect("key-press-event", self._key)

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
            self.add(body)
            title = Gtk.Label(label="Clipboard History", xalign=0)
            title.get_style_context().add_class("title")
            body.pack_start(title, False, False, 0)
            self.search = Gtk.SearchEntry(placeholder_text="Search clipboard history")
            body.pack_start(self.search, False, False, 0)
            self.search.connect("changed", self.refresh)
            self.search.connect("activate", self._copy)

            self.rows = Gtk.ListStore(object, str, str)
            self.list = Gtk.TreeView(model=self.rows, headers_visible=False, enable_search=False)
            self.list.set_activate_on_single_click(True)
            preview = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
            column = Gtk.TreeViewColumn("Text", preview, text=1)
            column.set_expand(True)
            self.list.append_column(column)
            self.list.append_column(Gtk.TreeViewColumn("Pin status", Gtk.CellRendererText(), text=2))
            self.list.connect("row-activated", self._copy)
            self.selection = self.list.get_selection()
            self.selection.connect("changed", self._selection_changed)
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        vscrollbar_policy=Gtk.PolicyType.EXTERNAL)
            scroll.add(self.list)
            body.pack_start(scroll, True, True, 0)

            footer = Gtk.Box(spacing=8)
            body.pack_start(footer, False, False, 0)
            self.status = Gtk.Label(xalign=0, wrap=True)
            self.status.set_max_width_chars(38)
            self.status.get_style_context().add_class("dim-label")
            footer.pack_start(self.status, True, True, 0)
            self.pin = Gtk.Button(label="Pin", sensitive=False)
            self.pin.connect("clicked", self._toggle_pin)
            footer.pack_start(self.pin, False, False, 0)
            self.copy = Gtk.Button(label="Copy", sensitive=False)
            self.copy.connect("clicked", self._copy)
            footer.pack_start(self.copy, False, False, 0)
            self.delete = Gtk.Button(label="Delete", sensitive=False)
            self.delete.connect("clicked", self._delete)
            footer.pack_start(self.delete, False, False, 0)

            self.refresh()
            self.show_all()
            self.search.grab_focus()

        def _selected(self):
            model, row = self.selection.get_selected()
            return model[row][0] if row is not None else None

        def _select(self, path):
            self.list.set_cursor(path)
            self.list.scroll_to_cell(path)

        def refresh(self, *_):
            if not self.get_sensitive():
                return
            selected = self._selected()
            query = self.search.get_text()
            query = re.compile(re.escape(query), re.IGNORECASE) if query else None
            self.rows.clear()
            target = None
            for text in sorted(reversed(history), key=history.__getitem__, reverse=True):
                if query is not None and not query.search(text):
                    continue
                preview = " ".join(text[:160].split()) or "(Whitespace)"
                if len(text) > 160:
                    preview += "…"
                row = self.rows.append((text, preview, "Pinned" if history[text] else ""))
                if text == selected:
                    target = row
            if target is None:
                target = self.rows.get_iter_first()
            if target is not None:
                self._select(self.rows.get_path(target))
                self.status.set_text("Click or Enter to copy · Ctrl+P Pin/unpin · Ctrl+D Delete · Esc Close")
            elif watcher is None:
                self.status.set_text("Clipboard watcher is not running.")
            else:
                self.status.set_text("No matching entries." if history else "No clipboard history yet.")

        def _selection_changed(self, _):
            text = self._selected()
            self.pin.set_sensitive(text is not None)
            self.pin.set_label("Unpin" if history.get(text) else "Pin")
            self.copy.set_sensitive(text is not None)
            self.delete.set_sensitive(text is not None)

        def _toggle_pin(self, *_):
            text = self._selected()
            if text is not None:
                if history.toggle_pin(text):
                    self.refresh()
                else:
                    self.status.set_text(f"Unpin an item first (limit: {MAX_PINS}).")

        def _delete(self, *_):
            model, row = self.selection.get_selected()
            if row is None:
                return
            index = model.get_path(row).get_indices()[0]
            del history[model[row][0]]
            self.refresh()
            if len(self.rows):
                self._select(Gtk.TreePath.new_from_indices([min(index, len(self.rows) - 1)]))

        def _copy(self, *_):
            text = self._selected()
            if text is None:
                return
            try:
                subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"],
                               input=text.encode("utf-8"), check=True, timeout=2)
            except (OSError, subprocess.SubprocessError):
                self.status.set_text("Could not copy to the clipboard.")
            else:
                self.status.set_text("Copied")
                self.set_sensitive(False)
                GLib.timeout_add(450, self.destroy)

        def _key(self, _, event):
            if event.keyval == Gdk.KEY_Escape:
                self.destroy()
            elif event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval in (Gdk.KEY_p, Gdk.KEY_P):
                self._toggle_pin()
            elif event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval in (Gdk.KEY_d, Gdk.KEY_D):
                self._delete()
            elif self.search.is_focus() and event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
                model, row = self.selection.get_selected()
                if row is not None:
                    path = model.get_path(row)
                    next_index = path.get_indices()[0] + (1 if event.keyval == Gdk.KEY_Down else -1)
                    if 0 <= next_index < len(model):
                        self._select(Gtk.TreePath.new_from_indices([next_index]))
            else:
                return False
            return True

    def offer(_, value):
        # A GVariant string's serialized size includes its terminating NUL.
        if watcher is not None and 1 < value.get_size() <= MAX_TEXT_BYTES + 1:
            history.add(value.get_string())
            window = app.get_active_window()
            if window is not None:
                window.refresh()

    def stopped(process, result, *_):
        nonlocal watcher
        watcher = None
        try:
            process.wait_check_finish(result)
        except GLib.Error as error:
            print(f"Clipboard watcher stopped: {error.message}", file=sys.stderr)
        app.quit()

    def command_line(_, command):
        nonlocal watcher
        args = command.get_arguments()[1:]
        if args == ["watch"] and watcher is None:
            if app.get_dbus_connection() is None:
                print("Clipboard history requires a session D-Bus connection.", file=sys.stderr)
                return 1
            try:
                watcher = Gio.Subprocess.new(
                    ["wl-paste", "--type", "text", "--no-newline", "--watch",
                     sys.executable, os.path.abspath(__file__), "_offer"], Gio.SubprocessFlags.NONE,
                )
            except GLib.Error as error:
                print(f"Could not start clipboard watcher: {error.message}", file=sys.stderr)
                return 1
            app.hold()
            watcher.wait_check_async(None, stopped)
            for sig in (signal.SIGINT, signal.SIGTERM):
                GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, app.quit)
            window = app.get_active_window()
            if window is not None:
                window.refresh()
        elif args == ["pick"]:
            window = app.get_active_window()
            if window is None:
                Picker()
            else:
                window.destroy()
        return 0

    action = Gio.SimpleAction.new("offer", GLib.VariantType.new("s"))
    action.connect("activate", offer)
    app.add_action(action)
    app.connect("command-line", command_line)
    try:
        return app.run(sys.argv)
    finally:
        if watcher is not None:
            watcher.force_exit()


if __name__ == "__main__":
    if sys.argv[1:] == ["_offer"]:
        _offer()
    elif sys.argv[1:] in (["watch"], ["pick"]):
        raise SystemExit(_run())
    else:
        raise SystemExit("Usage: clipboard_history.py {watch|pick}")
