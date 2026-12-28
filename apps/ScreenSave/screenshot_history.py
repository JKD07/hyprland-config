#!/usr/bin/env python3
import hashlib
import os
from pathlib import Path
import re
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, GtkLayerShell, Pango


COLUMNS = 4
NAMESPACE = "hypr-screenshot-history"
CAPTURE_NAME = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6}_hyprshot)(?:--(.+))?\.png")
MOVES = {Gdk.KEY_h: (0, -1), Gdk.KEY_j: (1, 0), Gdk.KEY_k: (-1, 0), Gdk.KEY_l: (0, 1)}
HINT = "Alt+H/J/K/L navigate · Shift-click preview · Right-click actions · Enter copy · Esc close"

CSS = b"""
#screenshot-history {
    background: #1c1c1c;
    color: #d5d0ce;
    border-radius: 9px;
    font: 12px "Adwaita Sans", sans-serif;
}
#screenshot-history .title { font-size: 13px; font-weight: 600; }
#screenshot-history .dim-label { color: #9b9391; }
#screenshot-history entry, #screenshot-history flowboxchild, #screenshot-history button {
    color: #d5d0ce;
    background: #282828;
    border: 0;
    border-radius: 4px;
    box-shadow: none;
    padding: 6px;
}
#screenshot-history entry:focus, #screenshot-history flowboxchild:hover,
#screenshot-history button:hover { background: #383838; }
#screenshot-history flowboxchild:selected, #screenshot-history flowboxchild:focus,
#screenshot-history button:focus {
    background: #424242;
    box-shadow: inset 0 0 0 1px #9b9391;
    outline: none;
}
#screenshot-history button:disabled { color: #797270; }
"""


def screenshot_directory():
    directory = os.environ.get("HYPRSHOT_DIR") or os.environ.get("XDG_PICTURES_DIR")
    if directory:
        return Path(directory)
    try:
        directory = subprocess.check_output(["xdg-user-dir", "PICTURES"], text=True).rstrip("\n")
    except (OSError, subprocess.CalledProcessError):
        directory = ""
    return Path(directory) if directory else Path.home()


def screenshots(directory):
    try:
        return sorted((path for path in directory.iterdir() if CAPTURE_NAME.fullmatch(path.name)
                       and path.is_file(follow_symlinks=False)), reverse=True)
    except FileNotFoundError:
        return []


def capture_label(path):
    name = path.name
    return f"{name[:10]} · {name[11:13]}:{name[13:15]}:{name[15:17]}"


def _rename_capture(path, title):
    title = title.strip()
    if "/" in title or any(ord(char) < 32 for char in title):
        raise ValueError("Use a name without slashes or control characters.")
    stem = CAPTURE_NAME.fullmatch(path.name)[1]
    name = f"{stem}--{title}.png" if title else f"{stem}.png"
    if name == path.name:
        return path
    renamed = Gio.File.new_for_path(str(path)).set_display_name(name, None)
    return Path(renamed.get_path())


def _copy_to_memes(path):
    directory = Path.home() / "Documents" / "memes"
    directory.mkdir(parents=True, exist_ok=True)
    title = CAPTURE_NAME.fullmatch(path.name)[2]
    name = f"{title}.png" if title else path.name
    Gio.File.new_for_path(str(path)).copy(
        Gio.File.new_for_path(str(directory / name)), Gio.FileCopyFlags.NONE, None, None)


class History(Gtk.ApplicationWindow):
    def __init__(self, app, directory):
        super().__init__(application=app, title="Screenshots", decorated=False,
                         default_width=600, resizable=False)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        self.set_name("screenshot-history")
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = self.get_screen()
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.connect("destroy", lambda *_: Gtk.StyleContext.remove_provider_for_screen(screen, provider))
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, NAMESPACE)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        self.connect("key-press-event", self._key)
        self.popup = None

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        self.add(body)
        header = Gtk.Box(spacing=8)
        title = Gtk.Label(label="Screenshots", xalign=0)
        title.get_style_context().add_class("title")
        header.pack_start(title, True, True, 0)
        self.trash = Gtk.Button(label="Move to Trash", sensitive=False)
        self.trash.connect("clicked", self._trash)
        header.pack_end(self.trash, False, False, 0)
        body.pack_start(header, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Search by name, date or time")
        self.search.get_accessible().set_name("Search screenshots by name, date or time")
        self.search.connect("changed", self._filter)
        self.search.connect("activate", self._copy_selected)
        body.pack_start(self.search, False, False, 0)

        self.grid = Gtk.FlowBox(homogeneous=True, min_children_per_line=COLUMNS, max_children_per_line=COLUMNS,
                                column_spacing=6, row_spacing=6, valign=Gtk.Align.START,
                                selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.grid.connect("child-activated", self._copy)
        self.grid.connect("selected-children-changed",
                          lambda *_: self.trash.set_sensitive(bool(self.grid.get_selected_children())))
        self.tile_click = Gtk.GestureMultiPress.new(self.grid)
        self.tile_click.set_button(0)
        self.tile_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.tile_click.connect("pressed", self._tile_pressed)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=132,
                                    max_content_height=396, propagate_natural_height=True)
        scroll.add(self.grid)
        self.adjustment = scroll.get_vadjustment()
        self.grid.set_vadjustment(self.adjustment)
        body.pack_start(scroll, True, True, 0)
        self.status = Gtk.Label(xalign=0)
        self.status.get_style_context().add_class("dim-label")
        body.pack_start(self.status, False, False, 0)

        self.read_failed = False
        try:
            for path in screenshots(directory):
                self._add_tile(path)
        except OSError:
            self.read_failed = True
        self.show_all()
        self.search.grab_focus()
        self._filter()

    def _add_tile(self, path):
        tile = Gtk.FlowBoxChild()
        tile.path = path
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tile.add(box)
        image = Gtk.Image.new_from_icon_name("image-x-generic-symbolic", Gtk.IconSize.DIALOG)
        image.set_size_request(120, 88)
        # Decode only tiles GTK actually draws, at thumbnail size.
        def preview(widget, _):
            widget.disconnect(draw)
            try:
                widget.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(tile.path), 120, 88, True))
            except GLib.Error:
                pass
            return False
        draw = image.connect("draw", preview)
        box.add(image)
        tile.caption = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)
        box.add(tile.caption)
        self._label_tile(tile)
        self.grid.add(tile)

    def _label_tile(self, tile):
        tile.title = CAPTURE_NAME.fullmatch(tile.path.name)[2] or ""
        date = capture_label(tile.path)
        label = f"{tile.title} · {date}" if tile.title else date
        tile.caption.set_text(tile.title or date)
        tile.set_tooltip_text(label)
        tile.get_accessible().set_name(label)

    def _tile_pressed(self, gesture, _, x, y):
        button = gesture.get_current_button()
        event = gesture.get_last_event(gesture.get_current_sequence())
        _, state = event.get_state()
        preview = button == Gdk.BUTTON_PRIMARY and state & Gdk.ModifierType.SHIFT_MASK
        if not preview and button != Gdk.BUTTON_SECONDARY:
            return
        tile = self.grid.get_child_at_pos(int(x), int(y))
        if tile is None:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.grid.select_child(tile)
        if preview:
            self._preview(tile)
        else:
            self._actions(tile)

    def _popover(self, tile, content, position=Gtk.PositionType.TOP):
        if self.popup is not None:
            self.popup.popdown()
        popup = Gtk.Popover.new(tile)
        popup.set_position(position)
        popup.set_constrain_to(Gtk.PopoverConstraint.NONE)
        popup.add(content)
        self.popup = popup

        def closed(widget):
            if self.popup is widget:
                self.popup = None
            widget.destroy()

        popup.connect("closed", closed)
        content.show_all()
        popup.popup()
        return popup

    def _actions(self, tile):
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=6)
        rename = Gtk.Button(label="Rename…")
        copy = Gtk.Button(label="Copy to Memes")
        body.add(rename)
        body.add(copy)
        self._popover(tile, body)
        rename.connect("clicked", lambda *_: self._rename(tile))
        copy.connect("clicked", lambda *_: self._export(tile))

    def _export(self, tile):
        self.popup.popdown()
        try:
            _copy_to_memes(tile.path)
        except GLib.Error as exc:
            if exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.EXISTS):
                self.status.set_text("A file with that name is already in Memes.")
            else:
                self.status.set_text("Could not copy this screenshot to Memes.")
        except OSError:
            self.status.set_text("Could not copy this screenshot to Memes.")
        else:
            self.status.set_text("Copied to Memes.")

    def _preview(self, tile):
        position = Gtk.PositionType.TOP
        height = 240
        if tile in self._visible()[:COLUMNS]:
            position = Gtk.PositionType.BOTTOM
            monitor = self.get_display().get_monitor_at_window(self.get_window())
            _, y = tile.translate_coordinates(self, 0, tile.get_allocated_height())
            # The layer is centered; leave room for the popover frame and arrow.
            bottom = (monitor.get_geometry().height + self.get_allocated_height()) // 2
            height = max(1, min(height, bottom - y - 48))
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(tile.path), 400, height, True)
        except GLib.Error:
            self.status.set_text("Could not preview this screenshot.")
            return
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        image.get_accessible().set_name(tile.get_accessible().get_name())
        image.set_margin_start(8)
        image.set_margin_end(8)
        image.set_margin_top(8)
        image.set_margin_bottom(8)
        self._popover(tile, image, position)

    def _rename(self, tile):
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
        row = Gtk.Box(spacing=6)
        entry = Gtk.Entry(text=tile.title, width_chars=23, placeholder_text="Screenshot name")
        entry.get_accessible().set_name("Screenshot name")
        button = Gtk.Button(label="Rename")
        row.pack_start(entry, True, True, 0)
        row.pack_end(button, False, False, 0)
        body.add(row)
        error = Gtk.Label(xalign=0, wrap=True, max_width_chars=30, no_show_all=True)
        body.add(error)
        popup = self._popover(tile, body)

        def submit(*_):
            try:
                tile.path = _rename_capture(tile.path, entry.get_text())
            except ValueError as exc:
                error.set_text(str(exc))
            except GLib.Error as exc:
                if exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.EXISTS):
                    error.set_text("A screenshot already has that filename.")
                else:
                    error.set_text("Could not rename this screenshot.")
            else:
                self._label_tile(tile)
                popup.popdown()
                self.grid.invalidate_filter()
                if tile.get_child_visible():
                    self.grid.select_child(tile)
                else:
                    self._filter()
                return
            error.show()

        entry.connect("activate", submit)
        button.connect("clicked", submit)
        entry.grab_focus()
        entry.select_region(0, -1)

    def _visible(self):
        return [tile for tile in self.grid.get_children() if tile.get_child_visible()]

    def _filter(self, *_):
        query = self.search.get_text().strip().casefold()
        self.grid.set_filter_func(lambda tile: query in tile.title.casefold()
                                  or query in capture_label(tile.path) or query in tile.path.name.casefold())
        self.adjustment.set_value(0)
        self.grid.unselect_all()
        visible = self._visible()
        if visible:
            self.grid.select_child(visible[0])
            self.status.set_text(HINT)
        elif self.read_failed:
            self.status.set_text("Could not read the screenshot folder.")
        elif self.grid.get_child_at_index(0):
            self.status.set_text("No matching screenshots.")
        else:
            self.status.set_text("No screenshots yet. Use Print or Shift+Print to capture one.")

    def _move(self, dy, dx):
        tiles = self._visible()
        selected = self.grid.get_selected_children()
        if not selected:
            return
        row, column = divmod(tiles.index(selected[0]), COLUMNS)
        if 0 <= column + dx < COLUMNS and 0 <= (row + dy) * COLUMNS < len(tiles):
            tile = tiles[min((row + dy) * COLUMNS + column + dx, len(tiles) - 1)]
            self.grid.select_child(tile)
            tile.grab_focus()

    def _key(self, _, event):
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        alt = Gdk.ModifierType.MOD1_MASK
        key = Gdk.keyval_to_lower(event.keyval)
        if key == Gdk.KEY_Escape and self.popup is not None:
            self.popup.popdown()
            return True
        if key == Gdk.KEY_Escape or (key == Gdk.KEY_F8 and mods == alt):
            self.destroy()
            return True
        if self.popup is not None:
            return False
        if mods == alt and key in MOVES:
            self._move(*MOVES[key])
            return True
        selected = self.grid.get_selected_children()
        focus = self.get_focus()
        if selected and key == Gdk.KEY_F2 and mods == 0:
            self._rename(selected[0])
            return True
        if selected and ((key == Gdk.KEY_Menu and mods == 0)
                         or (key == Gdk.KEY_F10 and mods == Gdk.ModifierType.SHIFT_MASK)):
            self._actions(selected[0])
            return True
        if selected and key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and mods == Gdk.ModifierType.SHIFT_MASK:
            self._preview(selected[0])
            return True
        if key == Gdk.KEY_Down and focus is self.search and selected:
            selected[0].grab_focus()
            return True
        if key == Gdk.KEY_Delete and mods == 0 and isinstance(focus, Gtk.FlowBoxChild):
            self._trash_tile(focus)
            return True
        return False

    def _copy_selected(self, *_):
        for tile in self.grid.get_selected_children():
            self._copy(self.grid, tile)

    def _copy(self, _, tile):
        try:
            with tile.path.open("rb") as image:
                subprocess.run(["wl-copy", "--type", "image/png"], stdin=image, check=True)
        except (OSError, subprocess.CalledProcessError):
            self.status.set_text("Could not copy this screenshot.")
        else:
            self.destroy()

    def _trash(self, *_):
        for tile in self.grid.get_selected_children():
            self._trash_tile(tile)

    def _trash_tile(self, tile):
        try:
            Gio.File.new_for_path(str(tile.path)).trash(None)
        except GLib.Error:
            self.status.set_text("Could not move this screenshot to Trash.")
            return
        tiles = self._visible()
        index = tiles.index(tile)
        tiles.pop(index)
        tile.destroy()
        if tiles:
            replacement = tiles[min(index, len(tiles) - 1)]
            self.grid.select_child(replacement)
            replacement.grab_focus()
            self.status.set_text("Moved to Trash.")
        else:
            self.search.grab_focus()
            self._filter()


def activate(app):
    window = app.get_active_window()
    if window is None:
        History(app, screenshot_directory())
    else:
        window.destroy()


if __name__ == "__main__":
    signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not signature:
        raise SystemExit("Screenshot history requires a Hyprland session.")
    app_id = "local.screensave.History.s" + hashlib.sha256(signature.encode()).hexdigest()
    app = Gtk.Application(application_id=app_id)
    app.connect("activate", activate)
    raise SystemExit(app.run())
