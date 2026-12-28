import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from todo_store import INBOX, Session, Store, merge_tasks


class TaskSyncTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.desktop = Store(Path(directory.name) / 'desktop.json')
        self.phone = Store(Path(directory.name) / 'phone.json')
        self.key = self.desktop.add('Book tickets')
        self.phone.merge(self.desktop.tasks)

    def test_spaces_sync_offline_and_survive_restart(self):
        work = self.desktop.create_space('  Work  ')
        work_task = self.desktop.add('Book tickets', work)
        home = self.phone.create_space('Home')
        self.phone.complete(self.key, True)
        self.desktop.rename_space(INBOX, 'Personal')
        self.phone.merge(self.desktop.tasks)
        self.desktop.merge(self.phone.tasks)

        reopened = Store(self.desktop.path)
        self.assertEqual(reopened.spaces(), {INBOX: 'Personal', work: 'Work', home: 'Home'})
        self.assertEqual(reopened.tasks[work_task]['space'][0], work)
        self.assertNotIn('space', reopened.tasks[self.key])
        self.assertTrue(reopened.tasks[self.key]['done'][0])

    def test_space_renames_converge_without_changing_task_membership(self):
        work = self.desktop.create_space('Work')
        task = self.desktop.add('Send report', work)
        self.phone.merge(self.desktop.tasks)
        self.desktop.rename_space(work, 'Office')
        self.phone.rename_space(work, 'Projects')
        self.phone.complete(task, True)
        left, right = self.desktop.tasks, self.phone.tasks
        self.desktop.merge(right)
        self.phone.merge(left)
        self.assertEqual(self.desktop.spaces(), self.phone.spaces())
        self.assertIn(self.desktop.spaces()[work], ('Office', 'Projects'))
        self.assertEqual(self.desktop.tasks[task]['space'][0], work)
        self.assertTrue(self.desktop.tasks[task]['done'][0])
        self.phone.rename_space(work, 'Reports')
        self.desktop.merge(self.phone.tasks)
        self.assertEqual(self.desktop.spaces()[work], 'Reports')

    def test_blank_space_names_do_not_change_existing_spaces(self):
        self.assertIsNone(self.desktop.create_space(' \t '))
        self.desktop.rename_space(INBOX, ' \t ')
        self.assertEqual(Store(self.desktop.path).spaces(), {INBOX: 'Inbox'})

    def test_blank_draft_and_local_restart(self):
        self.desktop.add(' \t ')
        self.desktop.edit(self.key, ' ')
        reopened = Store(self.desktop.path)
        self.assertEqual({key: task['title'][0] for key, task in reopened.tasks.items()},
                         {self.key: 'Book tickets'})

    def test_independent_offline_changes_and_reopen(self):
        self.desktop.edit(self.key, 'Book train tickets')
        self.phone.complete(self.key, True)
        self.desktop.merge(self.phone.tasks)
        self.phone.merge(self.desktop.tasks)
        self.assertEqual(self.phone.tasks[self.key]['title'][0], 'Book train tickets')
        self.assertTrue(self.desktop.tasks[self.key]['done'][0])
        self.desktop.complete(self.key, False)
        self.phone.merge(self.desktop.tasks)
        self.assertFalse(Store(self.phone.path).tasks[self.key]['done'][0])

    def test_title_conflict_converges_in_both_arrival_orders(self):
        self.desktop.edit(self.key, 'A train')
        self.phone.edit(self.key, 'A plane')
        left, right = self.desktop.tasks, self.phone.tasks
        self.desktop.merge(right)
        self.phone.merge(left)
        self.assertEqual(self.desktop.tasks, self.phone.tasks)
        self.phone.edit(self.key, 'A bus')
        self.desktop.merge(self.phone.tasks)
        self.assertEqual(self.desktop.tasks[self.key]['title'][0], 'A bus')

    def test_permanent_delete_wins_across_offline_edit_and_restart(self):
        self.desktop.delete(self.key)
        self.phone.edit(self.key, 'Book any tickets')
        self.phone.complete(self.key, True)
        stale = self.phone.tasks
        self.phone.merge(self.desktop.tasks)
        self.desktop.merge(stale)
        self.assertEqual(Store(self.phone.path).tasks, {self.key: {'deleted': True}})
        self.assertEqual(self.desktop.tasks, self.phone.tasks)

    def test_wrong_account_cannot_bind_existing_list(self):
        self.assertTrue(self.desktop.bind('first account'))
        reopened = Store(self.desktop.path)
        self.assertFalse(reopened.bind('different account'))
        self.assertTrue(reopened.bind('first account'))

    @patch('todo_store.request')
    def test_etag_conflict_keeps_both_devices_changes(self, request):
        old = self.phone.tasks
        self.desktop.edit(self.key, 'Book train tickets')
        self.phone.complete(self.key, True)
        session = Session('https://example.firebaseio.com', 'key', 'email', 'password')
        session.token = 'token'
        session.account = 'https://example.firebaseio.com/users/uid'
        url = session.account + '/tasks.json?auth=token'
        request.side_effect = [(old, 'old'), HTTPError(url, 412, '', {}, None),
                               (self.phone.tasks, 'new'), (None, None)]
        with self.assertRaises(HTTPError):
            session.exchange(self.desktop.tasks)
        merged = session.exchange(self.desktop.tasks)
        request.assert_called_with(url, 'PUT', merge_tasks(self.desktop.tasks, self.phone.tasks),
                                   {'If-Match': 'new'})
        self.assertEqual(merged[self.key]['title'][0], 'Book train tickets')
        self.assertTrue(merged[self.key]['done'][0])


if __name__ == '__main__':
    unittest.main()
