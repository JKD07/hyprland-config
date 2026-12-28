"""Native Linux interface for the personal todo list."""

import errno
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, QSocketNotifier, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QStyle, QStyleOptionButton, QStylePainter, QVBoxLayout, QWidget,
)

from todo_store import INBOX, SPACE_PREFIX, Store, Sync

APP_ID = 'todo'
STATUS_OFF = 'Sync is off · Tasks stay on this device'
ICONS = (Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
         / 'icons/hicolor/symbolic/actions')
STYLE = '''
QWidget {
    background: #191919; color: #F7F7F7;
    font-family: "Adwaita Sans"; font-size: 13px;
    selection-background-color: #5B5B5B; selection-color: #FFFFFF;
}
QLabel, QDialogButtonBox, QCheckBox { background: transparent; }
QLabel#heading { font-size: 20px; font-weight: 600; }
QLabel#section { font-size: 15px; font-weight: 600; }
QLabel#muted { color: #B8B8B8; font-size: 11px; }
QLabel#empty { color: #B8B8B8; padding: 15px; }
QWidget#panel { background: #282828; border-radius: 16px; }

QPushButton, QLineEdit, QCheckBox { border: 2px solid transparent; outline: none; }
QPushButton, QLineEdit { padding: 0 11px; min-height: 30px; border-radius: 15px; }
QPushButton { background: #282828; font-weight: 500; }
QPushButton#primary, QPushButton:default { background: #5B5B5B; color: #FFFFFF; }
QPushButton#completed { text-align: left; }
QPushButton#space:disabled { color: #B8B8B8; }
QPushButton#space::menu-indicator {
    image: url("@icons/workstation-chevron-down-symbolic.svg"); width: 16px; height: 16px;
    subcontrol-origin: border; subcontrol-position: right center; right: 9px;
}
QPushButton#settings, QPushButton#more {
    padding: 0; color: #CDCDCD; font-family: "Workstation Symbols";
    font-size: 19px; font-weight: normal; text-align: center;
}
QPushButton#more::menu-indicator { width: 0; height: 0; background: transparent; }
QLineEdit { background: #3B3B3B; border-radius: 13px; padding: 0 10px; }

QWidget#task { background: #282828; border-radius: 5px; }
QWidget#task[first="true"] { border-top-left-radius: 14px; border-top-right-radius: 14px; }
QWidget#task[last="true"] { border-bottom-left-radius: 14px; border-bottom-right-radius: 14px; }
QWidget#task QLabel { font-weight: 400; }
QPushButton#completed { min-height: 36px; margin-top: 7px; background: #123D32; color: #A0F4D1; }
QPushButton#completed[expanded="true"] { border-bottom-left-radius: 5px; border-bottom-right-radius: 5px; }
QWidget#task[done="true"] { background: #123D32; }
QWidget#task[done="true"] QLabel { color: #A0F4D1; }
QWidget#task[done="true"] QPushButton { background: #186B51; color: #FFFFFF; }

QCheckBox { padding: 2px; spacing: 10px; border-radius: 10px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px; background: transparent; }
QCheckBox::indicator:checked { background: #DBDBDB; }
QWidget#task QCheckBox { spacing: 0; border-radius: 14px; }
QWidget#task QCheckBox::indicator { border-radius: 9px; }
QWidget#task QCheckBox::indicator:checked { background: #A0F4D1; }
QPushButton:hover, QPushButton#primary:hover, QPushButton#completed:hover,
QWidget#task[done="true"] QPushButton:hover { background: #3B3B3B; color: #DBDBDB; }
QPushButton:pressed, QPushButton#primary:pressed, QPushButton#completed:pressed,
QWidget#task[done="true"] QPushButton:pressed { background: #484848; color: #FFFFFF; }
QPushButton:focus, QLineEdit:focus, QCheckBox:focus { border-color: #DBDBDB; background-clip: padding; }

QMenu { background: #282828; padding: 5px; border-radius: 18px; }
QMenu::item { padding: 9px 14px; border-radius: 13px; }
QMenu::item:checked { background: #5B5B5B; color: #FFFFFF; }
QMenu::item:selected { background: #3B3B3B; color: #DBDBDB; }
QMenu::indicator { width: 8px; height: 8px; border-radius: 4px; background: transparent; }
QMenu::indicator:checked { background: #FFFFFF; }
QMenu::separator { height: 1px; background: #484848; margin: 4px 12px; }
QToolTip { background: #3B3B3B; color: #F7F7F7; padding: 6px 10px; border: none; font-size: 12px; }
QScrollArea { border: none; }
QScrollBar:vertical { width: 8px; }
QScrollBar::handle:vertical { background: #5B5B5B; min-height: 32px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
'''.replace('@icons', str(ICONS))


def data_path():
    home = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return home / 'todo' / 'tasks.json'


def profile_id(path):
    return hashlib.sha256(os.fsencode(path.resolve())).hexdigest()[:32]


def listen_or_focus(path):
    # Keep the socket name stable across desktop releases.
    address = f'\0personal-todo-{os.getuid()}-{profile_id(path)}'
    channel = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    while True:
        try:
            channel.bind(address)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                channel.close()
                raise
            try:
                channel.settimeout(1)
                channel.sendto(b'focus', address)
            except ConnectionRefusedError:
                continue
            finally:
                channel.settimeout(None)
            channel.close()
            return None
        channel.setblocking(False)
        return channel


def keyring_request(tool, profile, operation, credentials=None):
    args = [tool, operation]
    if operation == 'store':
        args.append('--label=Todo Firebase sign-in')
    args.extend(('application', 'personal-todo', 'profile', profile))
    result = subprocess.run(
        args, input=None if credentials is None else json.dumps(credentials) + '\n',
        text=True, capture_output=True, timeout=15,
    )
    if result.returncode:
        if operation in ('lookup', 'clear') and result.returncode == 1 and not result.stderr.strip():
            return None
        raise OSError('The system keyring could not complete the request.')
    if operation == 'lookup':
        endpoint, key, email, password = json.loads(result.stdout)
        return endpoint, key, email, password


def label(text, style='', *, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def button(text, action, style=''):
    widget = QPushButton(text)
    widget.setObjectName(style)
    widget.clicked.connect(action)
    return widget


def _symbol_icon(name):
    return QIcon(str(ICONS / f'workstation-{name}-symbolic.svg'))


class SpaceButton(QPushButton):
    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        name = option.text.replace('&&', '&')
        option.text = ''
        with QStylePainter(self) as painter:
            painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
            label = self.rect().adjusted(13, 0, -34, 0)
            text = self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, label.width())
            painter.drawItemText(label, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                                 option.palette, self.isEnabled(), text, option.palette.ColorRole.ButtonText)


class CheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        indicator = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        checked = self.isChecked()
        color = '#191919' if checked else '#FFFFFF' if self.underMouse() else '#CDCDCD'
        font = QFont('Workstation Symbols')
        font.setPixelSize(indicator.height())
        with QPainter(self) as painter:
            painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(indicator, Qt.AlignmentFlag.AlignCenter, '\ue701' if checked else '\ue702')


class TodoApp(QWidget):
    def __init__(self, store, channel, path):
        super().__init__()
        self.store = store
        self.channel = channel
        self.profile = profile_id(path)
        self.keyring = shutil.which('secret-tool')
        self.keyring_worker = ThreadPoolExecutor(max_workers=1) if self.keyring else None
        self.keyring_jobs = []
        self.remember = False
        self.configured = False
        self.sync_enabled = False
        self.expanded = False
        self.space_id = INBOX
        self.visible = None
        self.editor = None
        self.settings = None
        self.endpoint = os.environ.get('TODO_DATABASE_URL', '')
        self.api_key = os.environ.get('TODO_API_KEY', '')
        self.email = os.environ.get('TODO_EMAIL', '')
        self.setWindowTitle('Todo')
        self.setMinimumSize(360, 370)
        self.resize(376, 484)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        main = QVBoxLayout(self)
        main.setContentsMargins(14, 14, 14, 14)
        main.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(0)
        top.addSpacing(36)
        heading = label('Todo', 'heading')
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(heading, 1)
        settings = button('\ue706', self.open_settings, 'settings')
        settings.setFixedSize(36, 36)
        settings.setAccessibleName('Sync settings')
        settings.setToolTip('Sync settings')
        top.addWidget(settings)
        main.addLayout(top)

        self.capture = QVBoxLayout()
        self.capture.setSpacing(10)
        main.addLayout(self.capture)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.capture.addLayout(actions)
        self.space_button = SpaceButton(objectName='space')
        self.space_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.space_menu = QMenu(self.space_button)
        self.space_menu.setToolTipsVisible(True)
        self.space_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.space_menu.aboutToShow.connect(self.populate_spaces)
        self.space_button.setMenu(self.space_menu)
        actions.addWidget(self.space_button, 1)
        self.add = button('New task', self.open_editor, 'primary')
        self.add.setIcon(_symbol_icon('add'))
        actions.addWidget(self.add)
        self.scroll = QScrollArea(widgetResizable=True)
        rows = QWidget()
        self.rows = QVBoxLayout(rows)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(3)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(rows)
        main.addWidget(self.scroll, 1)
        self.status = label(STATUS_OFF, 'muted', wrap=True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main.addWidget(self.status)
        self.sync = Sync(store, self.on_status)
        self.render()

        self.notifier = QSocketNotifier(channel.fileno(), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.focus_request)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        password = os.environ.get('TODO_PASSWORD', '')
        if all((self.endpoint, self.api_key, self.email, password)):
            self._connect_sync((self.endpoint, self.api_key, self.email, password))
        elif self.keyring:
            self.keyring_submit('lookup')

    def closeEvent(self, event):
        self.timer.stop()
        if self.keyring_worker is not None:
            self.keyring_worker.shutdown(wait=False)
        self.sync.pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)

    def focus_request(self):
        try:
            if self.channel.recv(32) != b'focus':
                return
        except BlockingIOError:
            return
        if self.settings is None and self.isVisible() and not self.isMinimized():
            self.hide()
            return
        target = self.settings if self.settings is not None else self
        was_hidden = not self.isVisible()
        if was_hidden or self.isMinimized():
            self.showNormal()
        target.raise_()
        target.activateWindow()
        if self.settings is None:
            (self.editor or self).setFocus()
        if not was_hidden and os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
            # Hyprland owns focus on Wayland; use the app ID, not the title.
            QProcess.startDetached('hyprctl', ['dispatch', 'hl.dsp.focus({ window = "class:^todo$" })'])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.editor is None:
                self.open_editor()
            else:
                self.save_editor()
        elif event.key() == Qt.Key.Key_Escape and self.editor is not None:
            self.close_editor()
        else:
            super().keyPressEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.editor and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.save_editor()
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.close_editor()
                return True
        return super().eventFilter(watched, event)

    def populate_spaces(self):
        self.space_menu.setFixedWidth(self.space_button.width())
        self.space_menu.clear()
        spaces = self.store.spaces()
        for key in sorted(spaces, key=lambda key: (key != INBOX, spaces[key].casefold(), key)):
            name = spaces[key]
            # Leave room for the check mark and the menu item's side padding.
            caption = self.space_menu.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideRight, self.space_menu.width() - 46)
            action = self.space_menu.addAction(caption.replace('&', '&&'))
            action.setToolTip(name)
            action.setCheckable(True)
            action.setChecked(key == self.space_id)
            action.triggered.connect(lambda checked=False, space=key: self.select_space(space))
        self.space_menu.addSeparator()
        self.space_menu.addAction('New space…', lambda: self.name_space(create=True))
        self.space_menu.addAction('Rename current space…', lambda: self.name_space())

    def select_space(self, space):
        if self.space_id != space:
            self.space_id = space
            self.expanded = False
            self.render()
            self.scroll.verticalScrollBar().setValue(0)
        self.setFocus()

    def name_space(self, *, create=False):
        current = '' if create else self.store.spaces()[self.space_id]
        name, accepted = QInputDialog.getText(self, 'New space' if create else 'Rename space',
                                              'Space name', text=current)
        if not accepted or not name.strip():
            return
        if create:
            def create_and_select():
                self.select_space(self.store.create_space(name))
            self.change(create_and_select)
        elif name.strip() != current:
            self.change(self.store.rename_space, self.space_id, name)

    def open_editor(self, task_id=None, text=''):
        if self.editor is not None:
            self.editor.setFocus()
            return
        self.edit_id = task_id or None
        self.add.hide()
        self.space_button.setEnabled(False)
        self.edit_panel = QWidget(objectName='panel')
        panel = QVBoxLayout(self.edit_panel)
        panel.setContentsMargins(12, 12, 12, 12)
        panel.setSpacing(8)
        title = label('Edit task' if self.edit_id else 'New task', 'section')
        panel.addWidget(title)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.editor = QLineEdit(text)
        title.setBuddy(self.editor)
        self.editor.installEventFilter(self)
        row.addWidget(self.editor)
        row.addWidget(button('Save', self.save_editor, 'primary'))
        panel.addLayout(row)
        panel.addWidget(label('Enter saves · Esc discards', 'muted'))
        self.capture.addWidget(self.edit_panel)
        self.editor.setFocus()

    def save_editor(self):
        if self.editor is None:
            return
        title = self.editor.text().strip()
        if title:
            if self.edit_id is None:
                if not self.change(self.store.add, title, self.space_id):
                    return
                self.scroll.verticalScrollBar().setValue(0)
            else:
                task = self.store.tasks.get(self.edit_id)
                if not task or task.get('deleted'):
                    QMessageBox.information(self, 'Task deleted', 'This task was deleted on another device.')
                elif title != task['title'][0] and not self.change(self.store.edit, self.edit_id, title):
                    return
        self.close_editor()

    def close_editor(self):
        self.editor = None
        self.edit_panel.hide()
        self.capture.removeWidget(self.edit_panel)
        self.edit_panel.deleteLater()
        self.add.show()
        self.space_button.setEnabled(True)
        self.setFocus()

    def change(self, action, *args):
        try:
            action(*args)
        except OSError as error:
            QMessageBox.warning(self, 'Could not save changes', str(error))
            self.visible = None
            self.render()
            return False
        if self.sync_enabled and not self.status.text():
            self.on_status('Changes waiting to sync')
        self.render()
        return True

    def render(self):
        tasks = self.store.tasks
        previous = self.visible
        if previous is not None and previous[0] == self.space_id and previous[1] == self.expanded and previous[2] is tasks:
            return
        self.visible = self.space_id, self.expanded, tasks
        space = tasks.get(self.space_id)
        name = space['name'][0] if space is not None else 'Inbox'
        self.space_button.setText(name.replace('&', '&&'))
        self.space_button.setAccessibleName(f'Spaces: {name}')
        self.space_button.setToolTip(f'Switch or manage spaces · {name}')
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        ordered = sorted(
            ((key, task) for key, task in tasks.items()
             if not key.startswith(SPACE_PREFIX) and not task.get('deleted')
             and (task['space'][0] if 'space' in task else INBOX) == self.space_id),
            key=lambda item: (item[1]['created'][0], item[0]), reverse=True)
        active, completed = [], []
        for task_id, task in ordered:
            (completed if task['done'][0] else active).append((task_id, task['title'][0]))
        if not active:
            empty = label("You're all caught up.", 'empty')
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rows.addWidget(empty)
        self.task_rows(active, False)
        if completed:
            toggle = button(f'Completed · {len(completed)}', self.toggle_completed, 'completed')
            toggle.setIcon(_symbol_icon('chevron-down' if self.expanded else 'chevron-right'))
            toggle.setProperty('expanded', self.expanded)
            self.rows.addWidget(toggle)
            if self.expanded:
                self.task_rows(completed, True)

    def toggle_completed(self):
        self.expanded = not self.expanded
        self.render()

    def task_rows(self, tasks, done):
        for index, (task_id, title) in enumerate(tasks):
            widget = self.task_row(task_id, title, done)
            widget.setProperty('first', not done and index == 0)
            widget.setProperty('last', index == len(tasks) - 1)
            self.rows.addWidget(widget)

    def task_row(self, task_id, title, done):
        widget = QWidget(objectName='task')
        widget.setProperty('done', done)
        widget.setMinimumHeight(40)
        row = QHBoxLayout(widget)
        row.setContentsMargins(7, 2, 4, 2)
        row.setSpacing(6)
        check = CheckBox()
        check.setAccessibleName(title)
        check.setChecked(done)
        check.toggled.connect(lambda checked: self.change(self.store.complete, task_id, checked))
        row.addWidget(check)
        text = label(title, wrap=True)
        text.setContentsMargins(0, 6, 0, 6)
        if done:
            font = text.font()
            font.setStrikeOut(True)
            text.setFont(font)
        row.addWidget(text, 1)
        more = QPushButton('\ue70b', objectName='more')
        more.setFixedSize(36, 36)
        more.setAccessibleName(f'Options for {title}')
        menu = QMenu(more)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.addAction('Edit', lambda: self.open_editor(task_id, title))
        menu.addSeparator()
        menu.addAction('Delete permanently', lambda: self.change(self.store.delete, task_id))
        more.setMenu(menu)
        row.addWidget(more)
        return widget

    def keyring_submit(self, operation, credentials=None):
        future = self.keyring_worker.submit(keyring_request, self.keyring, self.profile, operation, credentials)
        self.keyring_jobs.append((operation, future))

    def poll_keyring(self):
        while self.keyring_jobs and self.keyring_jobs[0][1].done():
            operation, future = self.keyring_jobs.pop(0)
            try:
                credentials = future.result()
            except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
                if operation != 'lookup':
                    QMessageBox.warning(self.settings or self, 'Sync settings',
                                        'Could not update the saved sign-in in your system keyring.')
                continue
            if operation == 'lookup' and credentials and not self.configured:
                self.remember = True
                self._connect_sync(credentials)

    def _connect_sync(self, credentials):
        self.configured = self.sync_enabled = True
        self.endpoint, self.api_key, self.email, _password = credentials
        self.sync.configure(*credentials)
        self.on_status(self.sync.status)

    def open_settings(self):
        if self.settings is not None:
            self.settings.activateWindow()
            return
        dialog = self.settings = QDialog(self)
        dialog.setWindowTitle('Sync settings')
        dialog.setMinimumWidth(420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(label('Sync settings', 'section'))
        layout.addWidget(label('Use the same Firebase project and account on both devices.', wrap=True))
        panel = QWidget(objectName='panel')
        layout.addWidget(panel)
        form = QFormLayout(panel)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(10)
        fields = []
        for name, value in (('Database URL', self.endpoint), ('Web API key', self.api_key),
                            ('Email', self.email), ('Password', '')):
            field = QLineEdit(value)
            if name == 'Password':
                field.setEchoMode(QLineEdit.EchoMode.Password)
            form.addRow(name, field)
            fields.append(field)
        remember = CheckBox('Remember sign-in in the system keyring')
        remember.setChecked(self.remember or not self.sync_enabled)
        if self.keyring:
            form.addRow(remember)
        else:
            form.addRow(label('Enter your password each time you launch Todo.', 'muted', wrap=True))
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        connect = controls.addButton('Connect', QDialogButtonBox.ButtonRole.AcceptRole)
        connect.setDefault(True)
        controls.addButton('Turn off sync', QDialogButtonBox.ButtonRole.ResetRole).clicked.connect(
            lambda: self.disable_sync(dialog))
        controls.rejected.connect(dialog.reject)
        layout.addWidget(controls)

        def configure():
            credentials = (*(field.text().strip() for field in fields[:3]), fields[3].text())
            if not all(credentials):
                QMessageBox.warning(dialog, 'Sync settings', 'Fill in all four fields to turn on sync.')
                return
            self._connect_sync(credentials)
            previously_remembered = self.remember
            self.remember = remember.isChecked()
            if self.keyring and self.remember:
                self.keyring_submit('store', credentials)
            elif self.keyring and previously_remembered:
                self.keyring_submit('clear')
            dialog.accept()

        controls.accepted.connect(configure)
        next(field for field in fields if not field.text()).setFocus()
        dialog.exec()
        self.settings = None
        (self.editor or self).setFocus()
        dialog.deleteLater()

    def disable_sync(self, dialog):
        if self.keyring and self.remember:
            self.keyring_submit('clear')
        self.configured = True
        self.sync_enabled = self.remember = False
        self.sync.configure('', '', '', '')
        self.on_status('')
        dialog.accept()

    def on_status(self, status):
        text = status if self.sync_enabled else STATUS_OFF
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def tick(self):
        self.poll_keyring()
        self.sync.tick()
        self.render()


def main():
    path = data_path()
    channel = listen_or_focus(path)
    if channel is None:
        return
    with channel:
        # Prefer native Wayland by default; respect an explicit Qt override.
        if os.environ.get('WAYLAND_DISPLAY'):
            os.environ.setdefault('QT_QPA_PLATFORM', 'wayland;xcb')
        app = QApplication(sys.argv)
        app.setDesktopFileName(APP_ID)
        app.setApplicationName('Todo')
        app.setStyleSheet(STYLE)
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            store = Store(path)
        except (OSError, ValueError) as error:
            QMessageBox.critical(None, 'Could not open your tasks', str(error))
            return
        window = TodoApp(store, channel, path)
        window.show()
        window.setFocus()
        app.exec()


if __name__ == '__main__':
    main()
