"""Show logind inhibitors that can prevent idle handling or sleep."""

from gi.repository import Gio, GLib, Gtk, Pango


_LOGIN = "org.freedesktop.login1"
_REPLY = GLib.VariantType.new("(a(ssssuu))")


def _describe(inhibitors):
    lines = []
    for what, who, why, mode, _uid, pid in inhibitors:
        scopes = sorted({"idle", "sleep"}.intersection(what.split(":")))
        if not scopes or mode not in ("block", "block-weak"):
            continue
        name = " ".join(who.split()) or f"Process {pid}"
        reason = " ".join(why.split())
        scope = " and ".join(scopes)
        suffix = " (weak lock)" if mode == "block-weak" else ""
        lines.append(f"{name} — {scope}{suffix}" + (f": {reason}" if reason else ""))
    return "\n".join(lines)


class SleepBlockers(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, no_show_all=True)
        self._cancel = None
        self._timer = 0
        self._title = Gtk.Label(label="Sleep blockers", xalign=0, no_show_all=True)
        self._title.get_style_context().add_class("section-title")
        self.pack_start(self._title, False, False, 0)
        self._details = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                  max_width_chars=32)
        self._details.get_style_context().add_class("muted")
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                    min_content_height=20, max_content_height=120,
                                    propagate_natural_height=True)
        scroll.add(self._details)
        self.pack_start(scroll, False, False, 0)
        scroll.show_all()
        self.connect("destroy", lambda _: self.set_active(False))

    def set_active(self, active: bool):
        if active == (self._cancel is not None):
            return
        if active:
            cancel = self._cancel = Gio.Cancellable()
            Gio.bus_get(Gio.BusType.SYSTEM, cancel, self._connected, cancel)
        else:
            cancel = self._cancel
            self._cancel = None
            cancel.cancel()
            if self._timer:
                GLib.source_remove(self._timer)
                self._timer = 0
            self.hide()

    def _connected(self, _source, result, cancel):
        if cancel is not self._cancel:
            return
        try:
            bus = Gio.bus_get_finish(result)
        except GLib.Error:
            self._show_status("Couldn’t check sleep blockers.")
            return
        self._refresh(bus, cancel)

    def _refresh(self, bus, cancel):
        self._timer = 0
        bus.call(_LOGIN, "/org/freedesktop/login1", _LOGIN + ".Manager", "ListInhibitors",
                 None, _REPLY, Gio.DBusCallFlags.NO_AUTO_START, 2000, cancel, self._received, cancel)
        return GLib.SOURCE_REMOVE

    def _received(self, bus, result, cancel):
        if cancel is not self._cancel:
            return
        try:
            inhibitors, = bus.call_finish(result).unpack()
        except GLib.Error:
            self._show_status("Couldn’t check sleep blockers.")
        else:
            text = _describe(inhibitors)
            self._show_status(text or "Nothing is disrupting sleep.", blocked=bool(text))
        self._timer = GLib.timeout_add_seconds(2, self._refresh, bus, cancel)

    def _show_status(self, text, *, blocked=False):
        if text != self._details.get_text():
            self._details.set_text(text)
        self._title.set_visible(blocked)
        self.show()
