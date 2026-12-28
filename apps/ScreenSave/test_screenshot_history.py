import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from screenshot_history import GLib, _copy_to_memes, _rename_capture, screenshots


class ScreenshotHistoryTest(unittest.TestCase):
    def test_discovers_only_direct_hyprshot_files_newest_first(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            older = folder / "2026-01-02-030405_hyprshot.png"
            newer = folder / "2026-01-02-030406_hyprshot.png"
            for path in (older, newer, folder / "family.png", folder / "notes_hyprshot.png"):
                path.touch()
            (folder / "2026-01-02-030407_hyprshot.png").symlink_to(newer)
            subfolder = folder / "2026-01-02-030408_hyprshot.png"
            subfolder.mkdir()
            (subfolder / newer.name).touch()
            self.assertEqual(screenshots(folder), [newer, older])
            self.assertEqual(screenshots(folder / "missing"), [])

    def test_rename_keeps_capture_in_history_without_overwriting(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = folder / "2026-01-02-030405_hyprshot.png"
            original.write_bytes(b"capture")
            with self.assertRaises(ValueError):
                _rename_capture(original, "../escape")
            renamed = _rename_capture(original, "  Café · Notes  ")
            self.assertEqual(renamed.name, "2026-01-02-030405_hyprshot--Café · Notes.png")
            self.assertEqual(screenshots(folder), [renamed])
            self.assertEqual(renamed.read_bytes(), b"capture")
            original.write_bytes(b"another capture")
            with self.assertRaises(GLib.Error):
                _rename_capture(original, "Café · Notes")
            self.assertEqual(original.read_bytes(), b"another capture")
            self.assertEqual(renamed.read_bytes(), b"capture")
            original.unlink()
            self.assertEqual(_rename_capture(renamed, ""), original)
            self.assertEqual(screenshots(folder), [original])

    def test_copy_to_memes_uses_title_and_never_replaces_destination(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
            source = Path(tmp) / "2026-01-02-030405_hyprshot--Café · Notes.png"
            source.write_bytes(b"first capture")
            _copy_to_memes(source)
            meme = Path(tmp) / "Documents" / "memes" / "Café · Notes.png"
            self.assertEqual(source.read_bytes(), meme.read_bytes())
            other = Path(tmp) / "2026-01-02-030406_hyprshot--Café · Notes.png"
            other.write_bytes(b"second capture")
            with self.assertRaises(GLib.Error):
                _copy_to_memes(other)
            self.assertEqual(other.read_bytes(), b"second capture")
            self.assertEqual(meme.read_bytes(), b"first capture")

    def test_copy_to_memes_keeps_filename_for_untitled_capture(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
            source = Path(tmp) / "2026-01-02-030405_hyprshot.png"
            source.write_bytes(b"capture")
            _copy_to_memes(source)
            meme = Path(tmp) / "Documents" / "memes" / source.name
            self.assertEqual(meme.read_bytes(), source.read_bytes())
