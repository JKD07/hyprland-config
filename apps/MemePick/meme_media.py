from pathlib import Path
import subprocess

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib


_DIRECTORY = Path.home() / "Documents" / "memes"
_IMAGES = {".gif", ".webp", ".png", ".jpg", ".jpeg"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".mkv"}
_SUPPORTED = _IMAGES | VIDEO_EXTENSIONS


def files():
    if not _DIRECTORY.is_dir():
        return []
    return sorted((path for path in _DIRECTORY.iterdir()
                   if path.suffix.lower() in _SUPPORTED and path.is_file()),
                  key=lambda path: path.name.casefold())


def thumbnail(path, width, height):
    try:
        if path.suffix.lower() in _IMAGES:
            return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
        # Decode a single video frame without opening a playback or audio device.
        with path.open("rb") as video:
            frame = subprocess.run(
                ["gst-launch-1.0", "-q", "filesrc", "location=/dev/stdin", "!", "decodebin", "!",
                 "videoconvert", "!", "videoscale", "!", f"video/x-raw,width={width},pixel-aspect-ratio=1/1",
                 "!", "pngenc", "snapshot=true", "!", "fdsink", "fd=1"],
                stdin=video, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=5)
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(frame.stdout))
        return GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream, width, height, True, None)
    except (OSError, GLib.Error, subprocess.SubprocessError):
        return None


def copy_meme(path):
    # Chats accept file attachments even when they ignore raw GIF or WebP data.
    if not path.is_file():
        return False
    try:
        subprocess.run(["wl-copy", "--type", "text/uri-list"],
                       input=(path.as_uri() + "\r\n").encode(), check=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
