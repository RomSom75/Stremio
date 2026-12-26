import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sync_mdblist_trakt import (add_watches, confirm_account, make_plan,
                                refresh_trakt, synchronize, unconfirmed)
from sync_trakt_mdblist import SyncError


OLD = datetime(2026, 9, 20, tzinfo=timezone.utc)
DATE = datetime(2026, 9, 24, tzinfo=timezone.utc)
NEW = datetime(2026, 9, 25, tzinfo=timezone.utc)


class FakeAPI:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def call(self, path, params=None, body=None, **kwargs):
        self.calls.append((path, params, body, kwargs))
        return next(self.replies)


class ReverseTests(unittest.TestCase):
    def test_only_missing_or_newer_source_watches_are_added(self):
        src = {i: {'last_watched_at': date} for i, date in
               [(1, DATE), (2, DATE), (3, DATE), (4, DATE), (5, None), (6, NEW)]}
        pending, missing, more_recent = make_plan(src, {2: OLD, 3: DATE, 4: NEW}, DATE)
        self.assertEqual([x['ids']['tmdb'] for x in pending], [1, 2])
        self.assertEqual((missing, more_recent), (2, 1))

    def test_rounding_does_not_duplicate_a_watch(self):
        self.assertEqual(make_plan({1: {'last_watched_at': DATE.replace(microsecond=100)}},
                                   {1: DATE}, NEW)[0], [])

    def test_episode_id_not_show_id_and_no_deletion(self):
        api = FakeAPI([({'added': {'episodes': 1}, 'not_found': {}}, {})])
        item = {'ids': {'tmdb': 123}, 'watched_at': DATE.isoformat()}
        add_watches(api, 'episode', [item])
        self.assertEqual(api.calls, [('/sync/history', None, {'episodes': [item]}, {'retry_safe': False})])
        self.assertEqual(unconfirmed([item], {123: DATE}), 0)
        self.assertEqual(unconfirmed([item], {}), 1)

    def test_account_mismatch_prevents_write(self):
        api = FakeAPI([({'user': {'username': 'someone-else'}}, {})])
        with self.assertRaises(SyncError):
            confirm_account(api, 'expected')

    @patch('sync_mdblist_trakt.save_secret')
    @patch('sync_mdblist_trakt.API')
    @patch.dict(os.environ, {'GH_TOKEN': 'fake'})
    def test_refresh_is_saved_before_and_after_exchange(self, client, save):
        client.return_value.call.return_value = ({'access_token': 'access', 'refresh_token': 'next'}, {})
        refresh_trakt('example/repo', 'client', 'old')
        self.assertEqual([call.args for call in save.call_args_list],
                         [('example/repo', 'TRAKT_SECRETS_WRITE_PROBE', 'ok'),
                          ('example/repo', 'TRAKT_REFRESH_TOKEN', 'next')])
        client.return_value.call.assert_called_once_with('/oauth/token',
            body={'client_id': 'client', 'refresh_token': 'old', 'grant_type': 'refresh_token'},
            retry_safe=False)

    @patch('sync_mdblist_trakt.save_secret', side_effect=SyncError('no permission'))
    @patch('sync_mdblist_trakt.API')
    @patch.dict(os.environ, {'GH_TOKEN': 'fake'})
    def test_failed_permissions_do_not_spend_token(self, client, save):
        with self.assertRaises(SyncError):
            refresh_trakt('example/repo', 'client', 'old')
        client.assert_not_called()

    @patch('sync_mdblist_trakt.save_secret')
    @patch('sync_mdblist_trakt.API')
    @patch.dict(os.environ, {'GH_TOKEN': 'fake'})
    def test_expired_queued_token_does_not_overwrite_new_token(self, client, save):
        client.return_value.call.side_effect = SyncError('invalid grant')
        with self.assertRaises(SyncError):
            refresh_trakt('example/repo', 'client', 'obsolete')
        save.assert_called_once_with('example/repo', 'TRAKT_SECRETS_WRITE_PROBE', 'ok')

    @patch('sync_mdblist_trakt.latest_history', return_value=({}, 0))
    @patch('sync_mdblist_trakt.watched_snapshot', return_value={1: {'last_watched_at': DATE}})
    @patch('sync_mdblist_trakt.confirm_account')
    @patch('sync_mdblist_trakt.add_watches')
    def test_dry_run_never_writes_history(self, add, account, snap, hist):
        self.assertEqual(len(synchronize(None, None, 'expected')['episode']), 1)
        add.assert_not_called()

    @patch('sync_mdblist_trakt.latest_history', side_effect=[({}, 0), SyncError('bad page')])
    @patch('sync_mdblist_trakt.watched_snapshot', return_value={1: {'last_watched_at': DATE}})
    @patch('sync_mdblist_trakt.confirm_account')
    @patch('sync_mdblist_trakt.add_watches')
    def test_incomplete_read_never_writes_history(self, add, account, snap, hist):
        with self.assertRaises(SyncError):
            synchronize(None, None, 'expected', apply=True)
        add.assert_not_called()


if __name__ == '__main__':
    unittest.main()
