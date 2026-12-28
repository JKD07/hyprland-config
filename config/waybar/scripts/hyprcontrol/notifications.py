"""Inline history and controls for SwayNC; SwayNC still owns delivery and popups."""

from gi.repository import Gio, GLib, Gtk, Pango

from completion_state import acknowledge, matches_completion


_NAME = _INTERFACE = "org.erikreider.swaync.cc"
_PATH = "/org/erikreider/swaync/cc"
_HISTORY = GLib.VariantType.new("((ba(usssxxa(ss))))")


def _style(widget, part):
    widget.get_style_context().add_class("notification-" + part)
    return widget


def _label(text, part, lines=1, width=32):
    return _style(Gtk.Label(label=text, xalign=0, wrap=lines != 1, lines=lines,
                            single_line_mode=lines == 1,
                            wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=width,
                            ellipsize=Pango.EllipsizeMode.END), part)


class Notifications(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        _style(self, "page")
        self._cancel = None
        self._proxy = None
        self._reading = self._dirty = self._ready = False
        self._dnd = False
        self._rows = {}

        toolbar = _style(Gtk.Box(spacing=8), "toolbar")
        dnd = Gtk.Box(spacing=8)
        dnd.add(_label("Do Not Disturb", "setting"))
        self._toggle = Gtk.Switch(sensitive=False, valign=Gtk.Align.CENTER)
        self._toggle.get_accessible().set_name("Do Not Disturb")
        self._toggle.get_style_context().add_class("compact-radio")
        self._toggle_handler = self._toggle.connect("notify::active", self._toggle_dnd)
        dnd.add(self._toggle)
        toolbar.pack_start(dnd, False, False, 0)
        self._clear = Gtk.Button(label="Clear all", sensitive=False, valign=Gtk.Align.CENTER)
        self._clear.connect("clicked", lambda _: self._command("CloseAllNotifications"))
        toolbar.pack_end(self._clear, False, False, 0)
        self.pack_start(toolbar, False, False, 0)

        self._list = _style(Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE), "list")
        self._list.set_sort_func(lambda first, second, *_: first.order - second.order)
        self._list.connect("row-activated", lambda _, row: self._invoke(row, "default"))
        self._empty = _label("No notifications.", "status")
        self._empty.show()
        self._list.set_placeholder(self._empty)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                    max_content_height=255, propagate_natural_height=True)
        self._scroll = scroll
        scroll.add(self._list)
        self.pack_start(scroll, False, False, 0)

        self._error = _label("", "status", 2)
        self._error.set_no_show_all(True)
        self.pack_start(self._error, False, False, 0)
        self.connect("destroy", lambda _: self.set_active(False))

    def set_active(self, active):
        if active == (self._cancel is not None):
            return
        if active:
            cancel = self._cancel = Gio.Cancellable()
            self._empty.set_text("Loading notifications…")
            self._error.hide()
            Gio.DBusProxy.new_for_bus(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
                None, _NAME, _PATH, _INTERFACE, cancel, self._connected, cancel,
            )
        else:
            self._cancel.cancel()
            self._cancel = None
            if self._proxy is not None:
                for handler in self._handlers:
                    self._proxy.disconnect(handler)
                self._proxy = None
            self._reading = self._dirty = self._ready = False
            self._toggle.set_sensitive(False)
            self._clear.set_sensitive(False)
            self._list.set_sensitive(False)

    def _connected(self, _source, result, cancel):
        if cancel is not self._cancel:
            return
        try:
            self._proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            self._unavailable()
            return
        self._handlers = (
            self._proxy.connect("notify::g-name-owner", lambda *_: self._owner_changed()),
            self._proxy.connect("g-signal", self._signal),
        )
        self._owner_changed()

    def _owner_changed(self):
        self._ready = False
        self._toggle.set_sensitive(False)
        self._clear.set_sensitive(False)
        self._list.set_sensitive(False)
        self._error.hide()
        self._refresh()

    def _signal(self, _proxy, _sender, name, _parameters):
        if name == "SubscribeV2":
            self._refresh()

    def _refresh(self):
        owner = self._proxy.get_name_owner()
        if not owner:
            self._unavailable()
            return
        if self._reading:
            self._dirty = True
            return
        self._reading = True
        self._dirty = False
        self._proxy.call("GetHistory", None, Gio.DBusCallFlags.NO_AUTO_START, 5_000,
                         self._cancel, self._history, (self._cancel, owner))

    def _history(self, proxy, result, request):
        cancel, owner = request
        if cancel is not self._cancel:
            return
        self._reading = False
        if proxy.get_name_owner() == owner:
            try:
                reply = proxy.call_finish(result)
            except GLib.Error as error:
                if error.matches(Gio.dbus_error_quark(), Gio.DBusError.UNKNOWN_METHOD):
                    self._unavailable("This SwayNC build does not provide inline history.")
                else:
                    self._unavailable()
            else:
                if reply.is_of_type(_HISTORY):
                    ((self._dnd, rows),) = reply.unpack()
                    self._snapshot_owner = owner
                    self._ready = True
                    self._sync_toggle()
                    self._render(rows, "No notifications.")
                    acknowledge(rows)
                else:
                    self._unavailable()
        if self._dirty:
            self._refresh()

    def _unavailable(self, message="Notification history is unavailable."):
        self._ready = False
        self._dnd = False
        self._sync_toggle()
        self._error.hide()
        self._render((), message)

    def _sync_toggle(self):
        with self._toggle.handler_block(self._toggle_handler):
            self._toggle.set_active(self._dnd)
        self._toggle.set_sensitive(self._ready)

    def _toggle_dnd(self, button, _property):
        if self._ready:
            self._command("SetDnd", GLib.Variant("(b)", (button.get_active(),)))

    def _command(self, method, parameters=None):
        if not self._ready or self._cancel is None:
            return
        owner = self._proxy.get_name_owner()
        if owner != self._snapshot_owner:
            return
        self._error.hide()
        self._proxy.get_connection().call(
            owner, _PATH, _INTERFACE, method, parameters, None, Gio.DBusCallFlags.NONE,
            5_000, self._cancel, self._command_done, (self._cancel, owner, method),
        )

    def _command_done(self, connection, result, request):
        cancel, owner, method = request
        if cancel is not self._cancel or self._proxy.get_name_owner() != owner:
            return
        try:
            connection.call_finish(result)
        except GLib.Error:
            self._sync_toggle()
            self._error.set_text("Couldn’t update notifications.")
            self._error.show()
            self._refresh()
        else:
            if method == "InvokeHistoryAction":
                self.get_toplevel().destroy()
            else:
                self._refresh()

    def _render(self, rows, empty):
        remaining = self._rows.copy()
        window = self.get_toplevel()
        focus = window.get_focus() if isinstance(window, Gtk.Window) else None
        focus_order = None
        focus_action = None
        adjustment = self._scroll.get_vadjustment()
        offset = adjustment.get_value()
        anchor = self._list.get_row_at_y(int(offset)) if offset > 0 else None
        anchor_y = anchor.get_allocation().y if anchor is not None else 0
        reordered = False
        for order, entry in enumerate(rows):
            notification_id = entry[0]
            row = remaining.pop(notification_id, None)
            if row is None or row.entry != entry:
                reordered = True
                if row is not None:
                    if focus is row or (focus and focus.is_ancestor(row)):
                        focus_order = order
                        focus_action = next((key for key, control in row.actions.items()
                                             if control is focus), None)
                    row.destroy()
                row = self._make_row(entry, order)
                self._rows[notification_id] = row
                self._list.add(row)
                row.show_all()
            elif row.order != order:
                reordered = True
                row.order = order
                row.changed()
        for notification_id, row in remaining.items():
            if focus is row or (focus and focus.is_ancestor(row)):
                focus_order = row.order
            row.destroy()
            del self._rows[notification_id]
        self._empty.set_text(empty)
        self._clear.set_sensitive(self._ready and bool(rows))
        self._list.set_sensitive(self._ready)
        if focus_order is not None:
            index = min(focus_order, len(rows) - 1)
            if index >= 0:
                target = self._rows[rows[index][0]]
                target.actions.get(focus_action, target.dismiss).grab_focus()
            elif self._ready:
                self._toggle.grab_focus()
        elif anchor is not None and (reordered or remaining):
            anchor_id = anchor.entry[0]
            def reanchor(widget, _allocation):
                widget.disconnect(handler)
                row = self._rows.get(anchor_id)
                if row is not None:
                    adjustment.set_value(offset + row.get_allocation().y - anchor_y)
            handler = self._scroll.connect_after("size-allocate", reanchor)

    def _invoke(self, row, action):
        notification_id, _, _, _, _, revision, _ = row.entry
        self._command("InvokeHistoryAction", GLib.Variant("(uxs)", (notification_id, revision, action)))

    def _make_row(self, entry, order):
        notification_id, app, summary, body, timestamp, revision, actions = entry
        title = summary.removeprefix("🔔 ").strip()
        completed = matches_completion(app, summary, body)
        default = next((label for key, label in actions if key == "default"), None)
        if completed:
            summary = title.removeprefix("NOTIF:").strip()
            body = ""
        if default is not None and (
            (completed and not default.strip())
            or any(key != "default" and label == default for key, label in actions)
        ):
            actions = [(key, label) for key, label in actions if key != "default"]
        row = _style(Gtk.ListBoxRow(selectable=False, activatable=default is not None), "row")
        row.entry, row.order = entry, order
        row.actions = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row.add(box)
        header = Gtk.Box(spacing=6)
        box.pack_start(header, False, False, 0)
        header.pack_start(_label(app or "Notification", "app", width=16), True, True, 0)
        if completed:
            header.pack_start(_label("✓ Done", "done"), False, False, 0)
        when = GLib.DateTime.new_from_unix_local(timestamp)
        if when is not None:
            now = GLib.DateTime.new_now_local()
            time = _label(when.format("%H:%M" if now.get_day_of_year() == when.get_day_of_year()
                                      and now.get_year() == when.get_year() else "%b %d"), "time")
            time.set_tooltip_text(when.format("%x %H:%M"))
            header.pack_start(time, False, False, 0)
        dismiss = _style(Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU),
                         "dismiss")
        row.dismiss = dismiss
        dismiss.set_tooltip_text("Dismiss notification")
        dismiss.get_accessible().set_name("Dismiss notification")
        dismiss.connect("clicked", lambda _: self._command(
            "DismissHistory", GLib.Variant("(ux)", (notification_id, revision))))
        header.pack_end(dismiss, False, False, 0)
        if summary:
            box.pack_start(_label(summary, "summary", 2), False, False, 0)
        if body:
            if len(body) > 160 or body.count("\n") > 2:
                preview = _label(body, "body", 2)
                preview.set_no_show_all(True)
                preview.show()
                box.pack_start(preview, False, False, 0)
                details = Gtk.Expander(label="Message details")
                details.add(_label(body, "body", -1))
                box.pack_start(details, False, False, 0)
                details.connect("notify::expanded",
                                lambda *_: preview.set_visible(not details.get_expanded()))
            else:
                box.pack_start(_label(body, "body", -1), False, False, 0)

        if actions:
            buttons = _style(Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                                         column_spacing=4, row_spacing=2,
                                         max_children_per_line=2), "actions")
            for key, title in actions:
                caption = title or ("Open" if key == "default" else key)
                button = Gtk.Button(tooltip_text=caption)
                button.add(_label(caption, "action-label", width=12))
                button.get_accessible().set_name(caption)
                button.connect("clicked", lambda _, action=key: self._invoke(row, action))
                buttons.add(button)
                row.actions[key] = button
            box.pack_start(buttons, False, False, 0)
        return row

