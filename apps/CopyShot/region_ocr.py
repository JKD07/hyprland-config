#!/usr/bin/env python3
import sys
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, PIPE, CalledProcessError, TimeoutExpired, run


def status(message, code=0):
    try:
        notification = run(["notify-send", "-a", "Region OCR", "-t", "1800", message],
                           stdout=DEVNULL, stderr=DEVNULL, timeout=3)
        if notification.returncode == 0:
            return code
    except (OSError, TimeoutExpired):
        pass
    print(f"Region OCR: {message}", file=sys.stderr)
    return code


def copy_text(text):
    return run(["wl-copy", "--type", "text/plain;charset=utf-8"], input=text.encode("utf-8"),
               stdout=DEVNULL, stderr=DEVNULL).returncode == 0


def _recognize(image):
    tesseract = which("tesseract") or Path.home() / ".local/share/hyprcontrol-ocr/bin/tesseract"
    prepared = run(["magick", "png:-", "-colorspace", "gray", "-resize", "1400x1000<", "png:-"],
                   input=image, stdout=PIPE, stderr=DEVNULL, check=True)
    result = run([tesseract, "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
                 input=prepared.stdout, stdout=PIPE, stderr=DEVNULL, check=True)
    words = []
    for row in result.stdout.decode("utf-8").splitlines():
        fields = row.split("\t", 11)
        if fields[0] == "1":
            width, height = map(int, fields[8:10])
        elif fields[0] == "5" and fields[11].strip():
            x, y, w, h = map(int, fields[6:10])
            # Normalized boxes also fit the original image before OCR upscaling.
            words.append((x / width, y / height, w / width, h / height,
                          fields[2:5], fields[11]))
    return words


def _text(words, selected=None):
    parts = []
    previous = None
    for index, (_, _, _, _, line, word) in enumerate(words):
        if selected and index not in selected:
            continue
        if previous is not None:
            parts.append(" " if previous == line else "\n")
        parts.append(word)
        previous = line
    return "".join(parts)


def review(image, words):
    try:
        import gi

        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, GtkLayerShell
    except (ImportError, ValueError):
        return status("Text review is unavailable.", 1)

    if not Gtk.init_check()[0] or not GtkLayerShell.is_supported():
        return status("Text review is unavailable.", 1)

    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    Gtk.Settings.get_default().set_property("gtk-font-name", "Adwaita Sans 10")
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    try:
        loader.write(image)
        loader.close()
    except GLib.Error:
        return status("Could not display the screenshot.", 1)
    original = loader.get_pixbuf()
    screen = Gdk.Display.get_default().get_monitor(0).get_geometry()
    scale = min(2, (screen.width - 80) / original.get_width(),
                (screen.height - 260) / original.get_height())
    width = max(1, round(original.get_width() * scale))
    height = max(1, round(original.get_height() * scale))
    preview = original.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
    window = Gtk.Window(title="Select screenshot text", decorated=False)
    GtkLayerShell.init_for_window(window)
    GtkLayerShell.set_namespace(window, "region-ocr")
    GtkLayerShell.set_layer(window, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.EXCLUSIVE)
    window.connect("destroy", Gtk.main_quit)

    mod = Gdk.ModifierType
    shortcut_mods = (mod.SHIFT_MASK | mod.CONTROL_MASK | mod.MOD1_MASK | mod.MOD3_MASK | mod.MOD4_MASK
                     | mod.MOD5_MASK | mod.SUPER_MASK | mod.HYPER_MASK | mod.META_MASK)

    def key_pressed(window, event):
        key = Gdk.keyval_to_lower(event.keyval)
        mods = event.state & shortcut_mods
        if (key == Gdk.KEY_Escape
                or (key == Gdk.KEY_o and mods == mod.MOD1_MASK)
                or (key == Gdk.KEY_Print and mods in (0, mod.SHIFT_MASK))):
            window.destroy()
            return True
        return False

    window.connect("key-press-event", key_pressed)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
    window.add(body)
    body.pack_start(Gtk.Label(label="Click words to toggle · Drag across a phrase · Edit below", xalign=0),
                    False, False, 0)
    canvas = Gtk.DrawingArea(width_request=width, height_request=height, halign=Gtk.Align.CENTER)
    canvas.get_accessible().set_name("Screenshot — select words or use the text editor below")
    body.pack_start(canvas, False, False, 0)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, shadow_type=Gtk.ShadowType.IN,
                                min_content_height=100, min_content_width=440)
    body.pack_start(scroll, True, True, 0)
    editor = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8,
                         top_margin=8, bottom_margin=8)
    scroll.add(editor)
    buffer = editor.get_buffer()
    selected = set()
    boxes = [(x * width, y * height, w * width, h * height) for x, y, w, h, _, _ in words]

    def draw(_, cr):
        Gdk.cairo_set_source_pixbuf(cr, preview, 0, 0)
        cr.paint()
        cr.set_source_rgba(0.18, 0.58, 1, 0.42)
        for index in selected:
            cr.rectangle(*boxes[index])
        cr.fill()

    def hit(x, y):
        return next((i for i, (left, top, w, h) in enumerate(boxes)
                     if left - 2 <= x <= left + w + 2 and top - 2 <= y <= top + h + 2), None)

    def select(gesture, dx, dy):
        _, x, y = gesture.get_start_point()
        first, last = hit(x, y), hit(x + dx, y + dy)
        if first is None or last is None:
            return
        if first == last:
            selected.symmetric_difference_update((first,))
        else:
            selected.update(range(min(first, last), max(first, last) + 1))
        canvas.queue_draw()
        buffer.set_text(_text(words, selected))
        buffer.place_cursor(buffer.get_start_iter())
        hint.set_text(f"Selected: {len(selected)}" if selected else "All text · Esc to close")
        copy.set_label("Copy words" if selected else "Copy all")

    canvas.connect("draw", draw)
    drag = Gtk.GestureDrag.new(canvas)
    drag.connect("drag-end", select)
    buffer.set_text(_text(words))
    buffer.place_cursor(buffer.get_start_iter())
    footer = Gtk.Box(spacing=8)
    body.pack_start(footer, False, False, 0)
    hint = Gtk.Label(label="All text · Esc to close", xalign=0)
    footer.pack_start(hint, True, True, 0)
    copy = Gtk.Button(label="Copy all")
    buffer.connect("notify::has-selection", lambda buf, _: copy.set_label(
        "Copy selection" if buf.get_has_selection() else "Copy words" if selected else "Copy all"))
    footer.pack_start(copy, False, False, 0)

    def copy_review(_):
        bounds = buffer.get_selection_bounds() or buffer.get_bounds()
        try:
            if copy_text(buffer.get_text(*bounds, True)):
                window.destroy()
                return
        except OSError:
            pass
        hint.set_text("Could not copy the text.")

    copy.connect("clicked", copy_review)
    window.show_all()
    editor.grab_focus()
    Gtk.main()
    return 0


def _offer(path=None):
    options = ["-a", "Hyprshot", "-i", str(path)] if path else ["-a", "Region OCR"]
    title = "Screenshot saved and copied" if path else "Text copied"
    picked = run(["notify-send", *options, "-A", "default=Select text", "-A", "select=Select text",
                  title], stdin=DEVNULL, stdout=PIPE, stderr=DEVNULL)
    if picked.returncode:
        status(title)
        return False
    return picked.stdout.strip() in (b"default", b"select")


def main(path=None):
    try:
        if path:
            # Hyprshot already saved and copied the image. OCR only on demand.
            if not _offer(path):
                return 0
            image = path.read_bytes()
        else:
            selection = run(["slurp"], stdin=DEVNULL, capture_output=True)
            if selection.returncode and selection.stderr.strip() != b"selection cancelled":
                return status("Could not select a region.", 1)
            geometry = selection.stdout.strip()
            if selection.returncode or not geometry:
                return status("Selection cancelled.")
            image = run(["grim", "-g", geometry, "-"], stdout=PIPE, stderr=DEVNULL, check=True).stdout
        words = _recognize(image)
        if not words:
            return status("No text found.")
        if not path:
            if not copy_text(_text(words)):
                return status("Could not copy the text.", 1)
            if not _offer():
                return 0
        return review(image, words)
    except FileNotFoundError:
        return status("Screenshot or OCR tool not found.", 1)
    except CalledProcessError as error:
        message = {"grim": "Could not capture the region.", "magick": "Could not prepare the screenshot."}
        return status(message.get(error.cmd[0], "Text recognition failed."), 1)
    except (OSError, ValueError, IndexError):
        return status("Could not read screenshot text.", 1)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
