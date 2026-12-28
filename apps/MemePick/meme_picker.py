#!/usr/bin/env python3
import hashlib
import os
import re
import subprocess
import sys
from threading import Event, Thread

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell, Pango

import meme_media


COLUMNS = 4
MOVES = {Gdk.KEY_h: (0, -1), Gdk.KEY_j: (1, 0), Gdk.KEY_k: (-1, 0), Gdk.KEY_l: (0, 1)}

CSS = b"""
#meme-picker {
    background: #1c1c1c;
    color: #d5d0ce;
    border-radius: 9px;
    font: 12px "Adwaita Sans", sans-serif;
}
#meme-picker .title { font-size: 13px; font-weight: 600; }
#meme-picker .dim-label { color: #9b9391; }
#meme-picker entry, #meme-picker flowboxchild {
    color: #d5d0ce;
    background: #282828;
    border: 0;
    border-radius: 4px;
    box-shadow: none;
    padding: 6px;
}
#meme-picker entry:focus, #meme-picker flowboxchild:hover { background: #383838; }
#meme-picker flowboxchild:selected, #meme-picker flowboxchild:focus {
    background: #424242;
    box-shadow: inset 0 0 0 1px #9b9391;
    outline: none;
}
"""


def _paste():
    target = os.environ.get("HYPRCONTROL_MEME_TARGET", "")
    if not re.fullmatch(r"[0-9a-fA-F]+", target):
        return False
    # Check and dispatch together. Never paste into a new window or an overlay.
    command = f"""
        local w = hl.get_active_window()
        assert(w and w.stable_id == '{target}' and w.mapped and w.visible and not w.hidden)
        for _, layer in ipairs(hl.get_layers()) do
            assert(not layer.mapped or layer.keyboard_interactivity == 0)
        end
        local terminal = w.class == 'kitty' or w.class == 'Alacritty' or w.class == 'org.kde.konsole'
        local result = hl.dispatch(hl.dsp.send_shortcut({{
            mods = terminal and 'CTRL SHIFT' or 'CTRL', key = 'v', window = 'address:' .. w.address
        }}))
        assert(result.ok, result.error)
    """
    try:
        result = subprocess.run(["hyprctl", "eval", command], capture_output=True, timeout=1)
        return result.returncode == 0 and result.stdout.strip() == b"ok"
    except (OSError, subprocess.TimeoutExpired):
        return False


class Picker(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Memes", decorated=False,
                         default_width=600, resizable=False)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        self.set_name("meme-picker")
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = self.get_screen()
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.connect("destroy", lambda *_: Gtk.StyleContext.remove_provider_for_screen(screen, provider))
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "hypr-memes")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        self.connect("key-press-event", self._key)
        self.closed = Event()
        self.connect("destroy", lambda *_: self.closed.set())

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        self.add(body)
        title = Gtk.Label(label="Memes", xalign=0)
        title.get_style_context().add_class("title")
        body.pack_start(title, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Search memes by name")
        body.pack_start(self.search, False, False, 0)
        self.search.connect("changed", self._filter)
        self.search.connect("activate", self._activate)

        self.grid = Gtk.FlowBox(homogeneous=True, min_children_per_line=COLUMNS, max_children_per_line=COLUMNS,
                                column_spacing=6, row_spacing=6, valign=Gtk.Align.START,
                                selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        self.grid.connect("child-activated", self._copy)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=132,
                                    max_content_height=396, propagate_natural_height=True)
        scroll.add(self.grid)
        self.adjustment = scroll.get_vadjustment()
        self.grid.set_vadjustment(self.adjustment)
        body.pack_start(scroll, True, True, 0)
        self.status = Gtk.Label(label="Loading memes…", xalign=0)
        self.status.get_style_context().add_class("dim-label")
        body.pack_start(self.status, False, False, 0)
        self.show_all()
        self.search.grab_focus()
        Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            paths = meme_media.files()
        except OSError:
            paths = None
        GLib.idle_add(self._populate, paths)

    def _populate(self, paths):
        if self.closed.is_set():
            return
        if not paths:
            self.status.set_text("Could not read ~/Documents/memes." if paths is None else
                                 "No memes yet. Add images or videos to ~/Documents/memes.")
            return
        previews = []
        for path in paths:
            tile = Gtk.FlowBoxChild()
            tile.path = path
            name = os.fsencode(path.name).decode("utf-8", "replace")
            tile.get_accessible().set_name(name)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            tile.add(box)
            video = path.suffix.lower() in meme_media.VIDEO_EXTENSIONS
            icon = "video-x-generic-symbolic" if video else "image-x-generic-symbolic"
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DIALOG)
            image.set_size_request(120, 88)
            box.add(image)
            box.add(Gtk.Label(label=name, single_line_mode=True, ellipsize=Pango.EllipsizeMode.MIDDLE))
            self.grid.add(tile)
            previews.append((path, image))
        self.grid.show_all()
        self._filter()
        Thread(target=self._previews, args=(previews,), daemon=True).start()

    def _previews(self, previews):
        for path, image in previews:
            if self.closed.is_set():
                break
            pixbuf = meme_media.thumbnail(path, 120, 88)
            if pixbuf is not None:
                GLib.idle_add(image.set_from_pixbuf, pixbuf)

    def _filter(self, *_):
        if not self.grid.get_child_at_index(0):
            return
        query = self.search.get_text().casefold()
        self.grid.set_filter_func(lambda tile: query in tile.path.name.casefold())
        self.grid.unselect_all()
        self.adjustment.set_value(0)
        for tile in self.grid.get_children():
            if tile.get_child_visible():
                self.grid.select_child(tile)
                self.status.set_text("Alt+H/J/K/L navigate · Enter to paste · Esc close")
                return
        self.status.set_text("No matching memes.")

    def _move(self, dy, dx):
        tiles = [tile for tile in self.grid.get_children() if tile.get_child_visible()]
        selected = self.grid.get_selected_children()
        if not selected:
            return
        row, column = divmod(tiles.index(selected[0]), COLUMNS)
        if not (0 <= column + dx < COLUMNS and 0 <= (row + dy) * COLUMNS < len(tiles)):
            return
        index = min((row + dy) * COLUMNS + column + dx, len(tiles) - 1)
        tile = tiles[index]
        self.grid.select_child(tile)
        tile.grab_focus()

    def _key(self, _, event):
        alt = event.state & Gtk.accelerator_get_default_mod_mask() == Gdk.ModifierType.MOD1_MASK
        key = Gdk.keyval_to_lower(event.keyval)
        if alt and key in MOVES:
            self._move(*MOVES[key])
            return True
        if event.keyval == Gdk.KEY_Escape or (alt and key == Gdk.KEY_m):
            self.destroy()
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._activate()
            return True
        if self.search.is_focus() and event.keyval == Gdk.KEY_Down:
            for tile in self.grid.get_selected_children():
                tile.grab_focus()
            return True
        return False

    def _activate(self, *_):
        for tile in self.grid.get_selected_children():
            self._copy(self.grid, tile)

    def _copy(self, _, tile):
        if not self.get_sensitive():
            return
        self.status.set_text("Pasting…")
        self.set_sensitive(False)
        Thread(target=self._transfer, args=(tile.path,), daemon=True).start()

    def _transfer(self, path):
        GLib.idle_add(self._finish, meme_media.copy_meme(path))

    def _finish(self, copied):
        if self.closed.is_set():
            return
        if copied:
            display = self.get_display()
            self.destroy()
            display.sync()
            if not _paste():
                subprocess.Popen(["notify-send", "--transient", "-a", "Memes", "Copied · Paste manually"])
        else:
            self.status.set_text("Could not copy this meme to the clipboard.")
            self.set_sensitive(True)
            self.search.grab_focus()


def activate(app):
    window = app.get_active_window()
    if window is None:
        Picker(app)
    else:
        window.destroy()


if __name__ == "__main__":
    signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not signature:
        raise SystemExit("The meme picker requires a Hyprland session.")
    app_id = "local.hyprcontrol.Memes.s" + hashlib.sha256(signature.encode()).hexdigest()
    app = Gtk.Application(application_id=app_id)
    app.connect("activate", activate)
    raise SystemExit(app.run(sys.argv))
