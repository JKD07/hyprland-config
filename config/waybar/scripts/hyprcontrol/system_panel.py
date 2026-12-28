"""Live system resource readings for the GTK quick panel."""

from os import cpu_count
from threading import Thread
from time import monotonic

from gi.repository import GLib, Gtk, Pango

import system_metrics as metrics
from ui import disclosure_revealer


# A filesystem probe can outlive its panel, so share the worker slot across panels.
_storage_worker = None


def _size(count):
    return GLib.format_size_full(count, GLib.FormatSizeFlags.IEC_UNITS)


def _storage_fraction(volume):
    return volume.used / volume.total


class _Card(Gtk.Box):
    def __init__(self, title, breakdown=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.get_style_context().add_class("system-card")
        summary = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        summary.get_style_context().add_class("system-summary")
        header = Gtk.Box(spacing=8)
        heading = Gtk.Label(label=title, xalign=0, valign=Gtk.Align.BASELINE)
        heading.get_style_context().add_class("section-title")
        header.pack_start(heading, False, False, 0)
        self._reading = Gtk.Label(label="—", xalign=1, valign=Gtk.Align.BASELINE)
        self._reading.get_style_context().add_class("system-reading")
        header.pack_end(self._reading, False, False, 0)
        summary.pack_start(header, False, False, 0)

        self._meter = Gtk.ProgressBar(sensitive=False)
        self._meter.get_style_context().add_class("system-meter")
        self._meter.get_accessible().set_name(f"{title} usage")
        summary.pack_start(self._meter, False, False, 0)
        self._detail = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                 max_width_chars=38, no_show_all=True)
        self._detail.get_style_context().add_class("muted")
        summary.pack_start(self._detail, False, False, 0)

        if breakdown is None:
            self.add(summary)
        else:
            arrow = Gtk.Label()
            header.pack_start(arrow, False, False, 0)
            self.button = Gtk.ToggleButton()
            self.button.add(summary)
            self.add(self.button)
            self.add(disclosure_revealer(title, self.button, arrow, breakdown))

    def show_reading(self, text, fraction=None, *, critical=False):
        if text != self._reading.get_text():
            self._reading.set_text(text)
            self._meter.get_accessible().set_description(text)
        self._meter.set_sensitive(fraction is not None)
        self._meter.set_fraction(fraction or 0)
        style = self._meter.get_style_context()
        if critical:
            style.add_class("critical")
        else:
            style.remove_class("critical")

    def show_detail(self, text):
        self._detail.set_text(text)
        self._detail.set_visible(bool(text))


class _MemoryUsers(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=11, margin_end=11)
        self.get_style_context().add_class("memory-users")
        header = Gtk.Box()
        self._title = Gtk.Label(xalign=0)
        self._title.get_style_context().add_class("muted")
        self._units = Gtk.Label(xalign=1)
        self._units.get_style_context().add_class("muted")
        header.pack_start(self._title, True, True, 0)
        header.pack_end(self._units, False, False, 0)
        self.add(header)
        self._rows = []
        self._count_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._revision = 0
        self._reading = False
        self._due = 0

    def _add_row(self):
        row = Gtk.Box(spacing=8)
        name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=10)
        name.get_style_context().add_class("primary")
        count = Gtk.Label()
        self._count_width.add_widget(count)
        count.get_style_context().add_class("muted")
        meter = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        amount = Gtk.Label(xalign=1, width_chars=10)
        row.pack_start(name, True, True, 0)
        for widget in (count, meter, amount):
            row.pack_start(widget, False, False, 0)
        self.add(row)
        row.show_all()
        row.set_no_show_all(True)
        self._rows.append((row, name, count, meter, amount))

    def reset(self):
        self._revision += 1
        self._due = 0

    def refresh(self):
        if not self._due:
            self._title.set_text("Measuring…")
            self._units.set_text("")
            for row, *_ in self._rows:
                row.hide()
        now = monotonic()
        if self._reading or now < self._due:
            return
        self._reading = True
        self._due = now + 15
        Thread(target=self._read, args=(self._revision,), daemon=True).start()

    def _read(self, revision):
        GLib.idle_add(self._loaded, revision, metrics.memory_users(5))

    def _loaded(self, revision, users):
        self._reading = False
        if revision != self._revision:
            return GLib.SOURCE_REMOVE
        self._title.set_text("Top programs" if users else "Process data unavailable")
        self._units.set_text("Est. RAM" if users else "")
        while len(self._rows) < len(users):
            self._add_row()
        for i, (row, name, count, meter, amount) in enumerate(self._rows):
            if i >= len(users):
                row.hide()
                continue
            user = users[i]
            name.set_text(user.name)
            if user.count > 1:
                count.set_text(f"×{user.count}")
                count.get_accessible().set_name(f"{user.count} processes")
            else:
                count.set_text("")
                count.get_accessible().set_name("")
            meter.set_fraction(user.used / users[0].used)
            meter.get_accessible().set_name(f"{user.name} relative to largest program")
            amount.set_text(_size(user.used))
            row.show()
        return GLib.SOURCE_REMOVE


class System(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        self._timer = 0
        self._revision = 0
        self._previous_cpu = None
        self._cpu = _Card("CPU")
        self._users = _MemoryUsers()
        self._memory = _Card("Memory", self._users)
        self._memory.button.connect("toggled", self._toggle_users)
        self._storage = _Card("Storage")
        for card in (self._cpu, self._memory, self._storage):
            self.pack_start(card, False, False, 0)
        self.connect("destroy", lambda _: self.set_active(False))

    def set_active(self, active):
        if active == bool(self._timer):
            return
        self._revision += 1
        if not active:
            GLib.source_remove(self._timer)
            self._timer = 0
            self._previous_cpu = None
            self._users.reset()
            return

        if self._revision == 1:
            model = metrics.cpu_model()
            threads = cpu_count()
            thread_label = f"{threads} logical thread{'s' if threads != 1 else ''}" if threads else ""
            self._cpu.show_detail(" · ".join(filter(None, (model, thread_label))))

        self._storage_due = 0
        self._storage.show_reading("Checking…")
        self._storage.show_detail("")
        self._timer = GLib.timeout_add(1000, self._refresh)
        self._refresh()

    def _refresh(self):
        ticks = metrics.cpu_ticks()
        if ticks is None:
            self._cpu.show_reading("Unavailable")
        else:
            fraction = metrics.cpu_fraction(self._previous_cpu, ticks)
            self._cpu.show_reading("Measuring…" if fraction is None else f"{fraction:.0%}", fraction)
        self._previous_cpu = ticks

        memory = metrics.memory()
        if memory is None:
            self._memory.show_reading("Unavailable")
            self._memory.show_detail("")
        else:
            used, total = memory
            fraction = used / total
            self._memory.show_reading(f"{_size(used)} / {_size(total)}", fraction,
                                      critical=fraction >= 0.95)
            self._memory.show_detail(f"{_size(total - used)} available")

        if self._memory.button.get_active():
            self._users.refresh()
        self._refresh_storage()
        return GLib.SOURCE_CONTINUE

    def _toggle_users(self, button):
        self._users.reset()
        if self._timer and button.get_active():
            self._users.refresh()

    def _refresh_storage(self):
        global _storage_worker
        now = monotonic()
        if now < self._storage_due or (_storage_worker is not None and _storage_worker.is_alive()):
            return
        self._storage_due = now + 15
        _storage_worker = Thread(target=self._read_storage, args=(self._revision,), daemon=True)
        _storage_worker.start()

    def _read_storage(self, revision):
        GLib.idle_add(self._storage_loaded, revision, metrics.storage())

    def _storage_loaded(self, revision, volumes):
        if revision != self._revision:
            return GLib.SOURCE_REMOVE
        if not volumes:
            self._storage.show_reading("Unavailable")
            self._storage.show_detail("")
            return GLib.SOURCE_REMOVE

        # Individual filesystems can fill independently; the meter tracks the fullest.
        fullest = max(volumes, key=_storage_fraction)
        fraction = _storage_fraction(fullest)
        self._storage.show_reading(f"{fullest.label} · {fraction:.0%}", fraction,
                                   critical=fraction >= 0.9)
        detail = []
        for volume in (fullest, *(volume for volume in volumes if volume is not fullest)):
            prefix = "" if volume is fullest else f"{volume.label} · "
            detail.append(f"{prefix}{_size(volume.available)} free of {_size(volume.total)}")
        self._storage.show_detail("\n".join(detail))
        return GLib.SOURCE_REMOVE
