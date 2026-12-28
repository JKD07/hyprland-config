"""Default device routing and now-playing for the GTK quick panel."""

import json
import os
import subprocess
from threading import Thread

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango


_PACTL_ENV = {**os.environ, "LC_ALL": "C.UTF-8"}
_COMMAND_ERRORS = (OSError, subprocess.SubprocessError, ValueError)


def _pactl(*args):
    return subprocess.run(["pactl", "--format=json", *args], env=_PACTL_ENV,
                          capture_output=True, encoding="utf-8", check=True, timeout=2).stdout


def _monitor(device):
    return device.get("monitor_source") or device["name"].endswith(".monitor")


def _route(kind, name, previous):
    _pactl(f"set-default-{kind}", name)
    if previous is None or (kind == "source" and _monitor(previous)):
        return ""
    streams = "sink-input" if kind == "sink" else "source-output"
    try:
        failed = False
        for stream in json.loads(_pactl("list", streams + "s")):
            if stream[kind] != previous["index"]:
                continue
            try:
                _pactl(f"move-{streams}", str(stream["index"]), name)
            except subprocess.CalledProcessError as error:
                # A stream can disappear after enumeration.
                failed |= error.stderr.strip() != "Failure: No such entity"
    except _COMMAND_ERRORS:
        failed = True
    return "Default changed; some streams couldn't move" if failed else ""


def _now_playing():
    result = subprocess.run(
        ["playerctl", "--all-players", "metadata", "--format",
         "{{playerInstance}}\x1f{{status}}\x1f{{title}}\x1f{{artist}}\x1e"],
        capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=2,
    )
    fallback = None
    for record in result.stdout.split("\x1e"):
        fields = record.split("\x1f", 3)
        if len(fields) != 4:
            continue
        player, status, title, artist = (" ".join(field.split()) for field in fields)
        if player and status in ("Playing", "Paused"):
            track = (player, status, title or artist or player, artist if title else "")
            if status == "Playing":
                return track
            fallback = fallback or track
    return fallback


def _playback(player, command):
    subprocess.run(["playerctl", "--player", player, command], check=True,
                   stderr=subprocess.DEVNULL, timeout=2)
    return ""


def _label(text="", style=None):
    label = Gtk.Label(label=text, xalign=0)
    if style:
        label.get_style_context().add_class(style)
    return label


class _DevicePicker(Gtk.Box):
    def __init__(self, title, kind, change, label_width):
        super().__init__(spacing=8)
        self.kind = kind
        self.change = change
        self.device = None
        self.choices = None
        self.set_sensitive(False)

        label = _label(title, "muted")
        label_width.add_widget(label)
        self.pack_start(label, False, False, 0)

        self.model = Gtk.ListStore(str, str)
        self.picker = Gtk.ComboBox.new_with_model(self.model)
        self.picker.set_id_column(0)
        self.picker.get_accessible().set_name(f"Default {title.lower()} device")
        cell = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END, max_width_chars=21)
        self.picker.pack_start(cell, True)
        self.picker.add_attribute(cell, "text", 1)
        self.select_handler = self.picker.connect("changed", self._select)
        self.pack_start(self.picker, True, True, 0)

    def load(self, default, devices):
        self.device = next((device for device in devices if device["name"] == default), None)
        choices = [(device["name"], device["description"]) for device in devices
                   if device is self.device or (
                       (self.kind == "sink" or not _monitor(device)) and
                       (not device.get("ports") or any(
                           port["availability"] != "not available" for port in device["ports"]
                       ))
                   )]
        if self.device is None:
            choices.insert(0, ("", "Choose a device" if choices else "No devices available"))
        with self.picker.handler_block(self.select_handler):
            if self.choices != choices:
                self.choices = choices
                self.model.clear()
                for choice in choices:
                    self.model.append(choice)
            selected = default if self.device else ""
            if self.picker.get_active_id() != selected:
                self.picker.set_active_id(selected)
        self.picker.set_sensitive(bool(self.device or len(choices) > 1))
        self.picker.set_tooltip_text(self.device["description"] if self.device else None)

    def _select(self, picker):
        name = picker.get_active_id()
        if name and (self.device is None or name != self.device["name"]):
            self.change(_route, self.kind, name, self.device)



class Audio(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._active = self._reading = self._changing = False
        self._revision = self._timer = 0
        self._subscription = None
        self._queued = 0
        self._devices_dirty = False
        self._reading_media = False
        self.connect("destroy", lambda _: self.set_active(False))
        media = Gtk.Box(spacing=8)
        media.get_style_context().add_class("now-playing")
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self._media_title = _label(style="muted")
        self._track = _label("Nothing playing", "track")
        self._artist = _label(style="muted")
        for label in (self._media_title, self._track, self._artist):
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(20)
            labels.pack_start(label, False, False, 0)
        media.pack_start(labels, True, True, 0)
        self._play = Gtk.Button(valign=Gtk.Align.CENTER, sensitive=False)
        self._play.get_style_context().add_class("playback")
        self._icon = Gtk.Image()
        self._play.add(self._icon)
        self._play.connect("clicked", lambda _: self._change(_playback, self._player, self._command))
        media.pack_end(self._play, False, False, 0)
        self.pack_start(media, False, False, 0)

        volume = Gtk.Box(spacing=8)
        volume.get_style_context().add_class("output-volume")
        volume.pack_start(Gtk.Image.new_from_icon_name("audio-volume-high-symbolic", Gtk.IconSize.MENU),
                          False, False, 0)
        self._volume = Gtk.ProgressBar(valign=Gtk.Align.CENTER, sensitive=False)
        self._volume.get_accessible().set_name("Output volume")
        volume.pack_start(self._volume, True, True, 0)
        self._volume_value = _label("Unavailable")
        volume.pack_end(self._volume_value, False, False, 0)
        self.pack_start(volume, False, False, 0)

        label_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._pickers = [_DevicePicker(title, kind, self._change, label_width)
                         for title, kind in (("Output", "sink"), ("Input", "source"))]
        for picker in self._pickers:
            self.pack_start(picker, False, False, 0)
        self._status = _label(style="error")
        self._notice = ""
        self._status.set_no_show_all(True)
        self.pack_start(self._status, False, False, 0)

    def set_active(self, active):
        if self._active == active:
            return
        self._active = active
        self._revision += 1
        if active:
            self._notice = ""
            for picker in self._pickers:
                picker.set_sensitive(False)
            self._refresh()
            self._timer = GLib.timeout_add_seconds(2, self._refresh)
        else:
            self._play.set_sensitive(False)
            GLib.source_remove(self._timer)
            if self._queued:
                GLib.source_remove(self._queued)
                self._queued = 0
            if self._subscription:
                self._subscription.kill()
                self._subscription = None
            self._timer = 0

    def _listen(self, process):
        with process:
            for line in process.stdout:
                # Ignore client events, including those from our own pactl queries.
                if line.partition(b" on ")[2].split(b" ", 1)[0] in (
                        b"sink", b"source", b"server", b"card"):
                    GLib.idle_add(self._device_event, process)

    def _device_event(self, process):
        if process is not self._subscription:
            return
        if self._reading:
            self._devices_dirty = True
        elif not self._queued:
            self._queued = GLib.timeout_add(25, self._refresh_devices)

    def _refresh(self):
        if not self._active:
            return GLib.SOURCE_REMOVE
        if self._subscription is None or self._subscription.poll() is not None:
            try:
                self._subscription = subprocess.Popen(
                    ["pactl", "subscribe"], env=_PACTL_ENV, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL)
            except OSError:
                self._subscription = None
            else:
                Thread(target=self._listen, args=(self._subscription,), daemon=True).start()
        # Keep a fallback snapshot for startup races and service restarts.
        if not self._queued:
            self._refresh_devices()
        self._refresh_media()
        return GLib.SOURCE_CONTINUE

    def _refresh_devices(self):
        self._queued = 0
        if self._active and not (self._reading or self._changing):
            self._reading = True
            self._devices_dirty = False
            Thread(target=self._read, args=(self._revision,), daemon=True).start()

    def _refresh_media(self):
        if self._active and not (self._reading_media or self._changing):
            self._reading_media = True
            Thread(target=self._read_media, args=(self._revision,), daemon=True).start()

    def _read(self, revision):
        try:
            info = json.loads(_pactl("info"))
            devices = [json.loads(_pactl("list", kind)) for kind in ("sinks", "sources")]
        except _COMMAND_ERRORS:
            info, devices = {}, ((), ())
        GLib.idle_add(self._loaded, revision, info, devices)

    def _loaded(self, revision, info, devices):
        self._reading = False
        if not self._active or self._changing:
            return
        if self._devices_dirty or revision != self._revision:
            self._refresh_devices()
            return
        for picker, listed in zip(self._pickers, devices):
            picker.load(info.get(f"default_{picker.kind}_name"), listed)
            picker.set_sensitive(bool(info))
        notice = self._notice or ("Audio service unavailable" if not info else "")
        self._status.set_text(notice)
        self._status.set_visible(bool(notice))
        sink = self._pickers[0].device
        channels = sink.get("volume") if sink else None
        if channels:
            percent = round(sum(int(channel["value_percent"].rstrip("%"))
                                for channel in channels.values()) / len(channels))
            muted = " · Muted" if sink["mute"] else ""
            self._volume_value.set_text(f"{percent}%{muted}")
            self._volume.set_fraction(min(1, percent / 100))
            self._volume.set_sensitive(not sink["mute"])
        else:
            self._volume_value.set_text("Unavailable")
            self._volume.set_fraction(0)
            self._volume.set_sensitive(False)
        self._volume.get_accessible().set_description(self._volume_value.get_text())

    def _read_media(self, revision):
        try:
            media = _now_playing()
        except _COMMAND_ERRORS:
            media = None
        GLib.idle_add(self._media_loaded, revision, media)

    def _media_loaded(self, revision, media):
        self._reading_media = False
        if not self._active or self._changing:
            return
        if revision != self._revision:
            self._refresh_media()
            return
        self._player, status, track, artist = media or (None, "", "Nothing playing", "")
        self._media_title.set_text("Paused" if status == "Paused" else "Now playing")
        self._track.set_text(track)
        self._track.set_tooltip_text(track)
        self._artist.set_text(artist)
        self._artist.set_visible(bool(artist))
        self._command = "pause" if status == "Playing" else "play"
        icon = "pause" if status == "Playing" else "start"
        self._icon.set_from_icon_name(f"media-playback-{icon}-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
        self._play.get_accessible().set_name(self._command.title())
        self._play.set_sensitive(media is not None)

    def _change(self, action, *args):
        if not self._active or self._changing:
            return
        self._changing = True
        self._revision += 1
        self._play.set_sensitive(False)
        for picker in self._pickers:
            picker.set_sensitive(False)
        # A requested route change must finish even if the panel closes.
        Thread(target=self._apply, args=(action, args)).start()

    def _apply(self, action, args):
        try:
            notice = action(*args)
        except _COMMAND_ERRORS:
            notice = "Couldn't change audio settings"
        GLib.idle_add(self._changed, notice)

    def _changed(self, notice):
        self._changing = False
        if self._active:
            self._notice = notice
            self._refresh()
