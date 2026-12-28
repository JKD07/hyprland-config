"""Durable task storage and Firebase RTDB synchronization."""

import json
import os
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

FIELDS = ('title', 'done', 'created')
SPACE_PREFIX = 'space-'
INBOX = SPACE_PREFIX + 'inbox'


def record_fields(key, record):
    if key.startswith(SPACE_PREFIX):
        return ('name',)
    return (*FIELDS, 'space') if 'space' in record else FIELDS


def merge_tasks(left, right):
    merged = dict(left)
    for key, incoming in right.items():
        current = merged.get(key)
        if incoming.get('deleted') or (current and current.get('deleted')):
            merged[key] = {'deleted': True}
        elif current is None:
            merged[key] = incoming
        else:
            merged[key] = current | {
                field: max((current.get(field, incoming[field]), incoming[field]),
                           key=lambda v: (v[1], v[2]))
                for field in record_fields(key, incoming)
            }
    return merged


class Store:
    def __init__(self, path):
        self.path = path
        try:
            with path.open(encoding='utf-8') as file:
                self._state = json.load(file)
        except FileNotFoundError:
            self._state = {'actor': str(uuid.uuid4()), 'clock': 0, 'tasks': {}}

    @property
    def tasks(self):
        return self._state['tasks']

    def spaces(self):
        return {INBOX: 'Inbox'} | {
            key: record['name'][0] for key, record in self.tasks.items()
            if key.startswith(SPACE_PREFIX)
        }

    def create_space(self, name):
        name = name.strip()
        if not name:
            return None
        key = SPACE_PREFIX + str(uuid.uuid4())
        self._put(key, {'name': name})
        return key

    def rename_space(self, key, name):
        name = name.strip()
        if name and self.spaces()[key] != name:
            self._put(key, {'name': name})

    def _save(self, **changes):
        state = self._state | changes
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as file:
                json.dump(state, file, ensure_ascii=False, separators=(',', ':'))
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        self._state = state

    def _put(self, key, values):
        clock = self._state['clock'] + 1
        task = self.tasks.get(key, {}) | {
            field: [value, clock, self._state['actor']] for field, value in values.items()
        }
        self._save(tasks=self.tasks | {key: task}, clock=clock)

    def add(self, title, space=INBOX):
        title = title.strip()
        if not title:
            return None
        key = str(uuid.uuid4())
        values = {'title': title, 'done': False, 'created': time.time_ns() // 1_000_000}
        if space != INBOX:
            values['space'] = space
        self._put(key, values)
        return key

    def edit(self, key, title):
        title = title.strip()
        task = self.tasks.get(key)
        if title and task and not task.get('deleted') and task['title'][0] != title:
            self._put(key, {'title': title})

    def complete(self, key, done):
        task = self.tasks.get(key)
        if task and not task.get('deleted') and task['done'][0] != done:
            self._put(key, {'done': done})

    def delete(self, key):
        task = self.tasks.get(key)
        if task and not task.get('deleted'):
            self._save(tasks=self.tasks | {key: {'deleted': True}})

    def merge(self, remote):
        merged = merge_tasks(self.tasks, remote)
        if merged != self.tasks:
            clock = max((record[field][1] for key, record in remote.items() if not record.get('deleted')
                         for field in record_fields(key, record)), default=0)
            self._save(tasks=merged, clock=max(self._state['clock'], clock))

    def bind(self, account):
        previous = self._state.get('account')
        if previous is not None and previous != account:
            return False
        if previous is None:
            self._save(account=account)
        return True


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTPS = build_opener(NoRedirect())


def request(url, method='GET', value=None, headers=None):
    headers = headers or {}
    if value is not None:
        headers = headers | {'Content-Type': 'application/json'}
    data = None if value is None else json.dumps(value, separators=(',', ':')).encode()
    with HTTPS.open(Request(url, data=data, headers=headers, method=method), timeout=8) as response:
        return json.load(response), response.headers.get('ETag')


class Session:
    def __init__(self, database, key, email, password):
        self.database = database.rstrip('/')
        parsed = urlsplit(self.database)
        if (parsed.scheme != 'https' or parsed.netloc != parsed.hostname or parsed.path
                or parsed.query or parsed.fragment or not parsed.hostname
                or not parsed.hostname.endswith(('.firebaseio.com', '.firebasedatabase.app'))):
            raise ValueError('Enter the HTTPS Firebase database URL.')
        self.key = key
        self.email = email
        self.password = password
        self.token = None
        self.account = None

    def identify(self):
        if self.token is None:
            try:
                auth, _ = request(
                    'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key='
                    + quote(self.key, safe=''), 'POST',
                    {'email': self.email, 'password': self.password, 'returnSecureToken': True},
                )
            except HTTPError as error:
                if error.code in (400, 401, 403):
                    raise ValueError('Firebase sign-in failed. Check sync settings.') from None
                raise
            self.token = auth['idToken']
            self.uid = auth['localId']
        self.account = self.database + '/users/' + quote(self.uid, safe='')
        return self.account

    def exchange(self, tasks):
        url = self.account + '/tasks.json?auth=' + quote(self.token, safe='')
        try:
            remote, tag = request(url, headers={'X-Firebase-ETag': 'true'})
            remote = remote or {}
            merged = merge_tasks(tasks, remote)
            if merged != remote:
                if not tag:
                    raise ValueError('Sync server did not return an ETag.')
                request(url, 'PUT', merged, {'If-Match': tag})
            return merged
        except HTTPError as error:
            if error.code == 401:
                self.token = None
            raise


class Sync:
    def __init__(self, store, on_status):
        self.store = store
        self.on_status = on_status
        self.session = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.synced = None
        self.next = 0
        self.status = ''

    def _status(self, status):
        if status != self.status:
            self.status = status
            self.on_status(status)

    def configure(self, database_url, api_key, email, password):
        self.session = None
        self.synced = None
        self.next = 0
        if not database_url or not api_key:
            self._status('Sync off · saved on this device')
            return
        try:
            self.session = Session(database_url.strip(), api_key.strip(), email.strip(), password)
        except ValueError as error:
            self._status(str(error))
        else:
            self._status('Connecting · saved on this device')

    def tick(self):
        now = time.monotonic()
        if self.future is not None:
            if not self.future.done():
                return
            future, session, phase = self.future, self.job_session, self.phase
            self.future = None
            if session is not self.session:
                return
            try:
                result = future.result()
                if phase == 'identify':
                    if not self.store.bind(result):
                        self.session = None
                        self._status('This list belongs to a different sync account.')
                        return
                else:
                    self.store.merge(result)
                    self.synced = result
                    self._status('' if self.store.tasks == result else 'Changes waiting to sync')
                    self.next = now + (15 if self.store.tasks == result else 0)
            except ValueError as error:
                self._status(str(error))
                self.next = now + 15
            except HTTPError as error:
                self._status('Changes waiting to sync' if error.code == 412 else
                             f'Sync unavailable (HTTP {error.code}) · saved on this device')
                self.next = now + (0.25 if error.code == 412 else 8)
            except (OSError, KeyError, TypeError):
                self._status('Sync unavailable · saved on this device')
                self.next = now + 8
        if self.session is None:
            return
        if self.synced is not None and self.store.tasks != self.synced and not self.status:
            self._status('Changes waiting to sync')
            self.next = now
        if now < self.next:
            return
        self.job_session = self.session
        if self.session.token is None:
            self.phase = 'identify'
            self.future = self.pool.submit(self.session.identify)
        else:
            self.phase = 'exchange'
            self.future = self.pool.submit(self.session.exchange, self.store.tasks)
