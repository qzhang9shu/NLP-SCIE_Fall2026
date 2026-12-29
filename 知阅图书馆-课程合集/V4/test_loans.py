"""Offline tests; every database lives in a temporary directory on G:."""
import copy
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from flask import Flask

import loans


class LoanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loan-tests-', dir=Path(__file__).parent)
        self.db_path = Path(self.temp.name) / 'test.sqlite3'
        self.db_patch = patch.object(loans, 'DB_PATH', self.db_path)
        self.db_patch.start()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.db_patch.stop)
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY='test-only', LOANS_DB_PATH=self.db_path)
        self.app.register_blueprint(loans.bp)
        self.a = self.client('alice')
        self.b = self.client('bob')
        self.catalogue = copy.deepcopy(loans.library_agent.books_data)
        self.title = next(b['title'] for b in self.catalogue if b['available_copies'] > 0)

    def client(self, owner):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session['user'] = owner
        return client

    def propose(self, action='borrow', owner='alice', title=None):
        return loans.propose(owner, action, title or self.title)

    def confirm(self, proposal, client=None):
        return (client or self.a).post('/api/loans/confirm', json={'token': proposal['token']})

    def borrow(self):
        response = self.confirm(self.propose())
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def assert_bad(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.get_json()), {'error'})
        self.assertTrue(response.get_json()['error'])

    def test_snapshot_and_proposal_are_inventory_read_only(self):
        before = loans.snapshot('alice')
        self.assertEqual(before, dict(books=self.catalogue, loans=[], events=[]))
        proposal = self.propose()
        self.assertEqual(set(proposal), {'token', 'title', 'action', 'message'})
        self.assertEqual(loans.snapshot('alice'), before)
        self.assertEqual(self.a.get('/api/loans').get_json(), before)
        before['books'][0]['tags'].append('not-persistent')
        self.assertEqual(loans.library_agent.books_data, self.catalogue)

    def test_borrow_renew_return_and_event_contract(self):
        today = date(2026, 12, 23)
        with patch.object(loans, '_today', return_value=today):
            result = self.borrow()
        self.assertEqual(set(result), {'books', 'loans', 'events', 'message', 'action', 'title'})
        self.assertEqual(result['action'], 'borrow')
        self.assertEqual(result['title'], self.title)
        self.assertEqual(result['loans'][0]['due'], (today + timedelta(days=30)).isoformat())
        self.assertIs(result['loans'][0]['renewed'], False)
        original = next(b for b in self.catalogue if b['title'] == self.title)
        changed = next(b for b in result['books'] if b['title'] == self.title)
        expected = dict(original, available_copies=original['available_copies'] - 1,
                        borrowed=original['borrowed'] + 1)
        self.assertEqual(changed, expected)
        result = self.confirm(self.propose('renew')).get_json()
        self.assertIs(result['loans'][0]['renewed'], True)
        self.assertEqual(result['loans'][0]['due'], (today + timedelta(days=45)).isoformat())
        with self.assertRaises(ValueError):
            self.propose('renew')
        result = self.confirm(self.propose('return')).get_json()
        self.assertEqual(result['loans'], [])
        self.assertEqual(result['books'], self.catalogue)
        self.assertEqual([e['action'] for e in result['events']], ['return', 'renew', 'borrow'])
        self.assertEqual(loans.library_agent.books_data, self.catalogue)

    def test_owner_isolation_and_token_binding(self):
        proposal = self.propose()
        self.assert_bad(self.confirm(proposal, self.b))
        self.assertEqual(self.confirm(proposal).status_code, 200)
        self.assert_bad(self.confirm(proposal))
        self.assertEqual(loans.snapshot('bob'), dict(books=self.catalogue, loans=[], events=[]))
        self.assertEqual(self.confirm(self.propose(owner='bob'), self.b).status_code, 200)
        self.assertEqual(len(loans.snapshot('alice')['loans']), 1)

    def test_expiration(self):
        with patch.object(loans.time, 'time', return_value=1000):
            proposal = self.propose()
        with patch.object(loans.time, 'time', return_value=1000 + loans.TOKEN_TTL):
            self.assert_bad(self.confirm(proposal))
        self.assertEqual(loans.snapshot('alice')['loans'], [])

    def test_business_validation(self):
        for owner, action, title in [(None, 'borrow', self.title), ('', 'borrow', self.title),
                                      ('alice', [], self.title), ('alice', 'delete', self.title),
                                      ('alice', 'borrow', None), ('alice', 'borrow', '不存在'),
                                      ('alice', 'return', self.title), ('alice', 'renew', self.title)]:
            with self.subTest(owner=owner, action=action, title=title), self.assertRaises(ValueError):
                loans.propose(owner, action, title)
        self.borrow()
        with self.assertRaises(ValueError):
            self.propose()

    def test_availability_and_cap_rechecked_at_confirmation(self):
        books = [dict(title=f'测试书{i}', author='作者', tags=[], total_copies=1,
                      borrowed=0, available_copies=1) for i in range(12)]
        books[-1].update(borrowed=1, available_copies=0)
        with patch.object(loans.library_agent, 'books_data', books):
            with self.assertRaises(ValueError):
                self.propose(title=books[-1]['title'])
            proposals = [self.propose(title=b['title']) for b in books[:-1]]
            for proposal in proposals[:10]:
                self.assertEqual(self.confirm(proposal).status_code, 200)
            self.assert_bad(self.confirm(proposals[10]))
            with self.assertRaises(ValueError):
                self.propose(title=books[10]['title'])
            self.assertEqual(len(loans.snapshot('alice')['loans']), 10)
        with patch.object(loans.library_agent, 'books_data', copy.deepcopy(self.catalogue)):
            proposal = self.propose(owner='bob')
            next(b for b in loans.library_agent.books_data if b['title'] == self.title)['available_copies'] = 0
            self.assert_bad(self.confirm(proposal, self.b))

    def test_reset_is_explicit_owner_scoped_and_invalidates_tokens(self):
        self.borrow()
        pending = self.propose('return')
        bob = self.propose(owner='bob')
        for body in ({}, {'confirm': 1}, {'confirm': 'true'}, {'confirm': False}):
            self.assert_bad(self.a.post('/api/loans/reset', json=body))
        response = self.a.post('/api/loans/reset', json={'confirm': True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.get_json()), {'books', 'loans', 'events', 'message'})
        self.assertEqual(loans.snapshot('alice'), dict(books=self.catalogue, loans=[], events=[]))
        self.assert_bad(self.confirm(pending))
        self.assertEqual(self.confirm(bob, self.b).status_code, 200)

    def test_bad_request_json_and_missing_session(self):
        for route in ('confirm', 'reset'):
            url = '/api/loans/' + route
            for data in ('{', 'null', '[]', '1', '"x"'):
                self.assert_bad(self.a.post(url, data=data, content_type='application/json'))
            self.assert_bad(self.a.post(url, data='not-json'))
        for token in (None, [], {}, '', 'missing'):
            self.assert_bad(self.a.post('/api/loans/confirm', json={'token': token}))
        self.assert_bad(self.app.test_client().get('/api/loans'))

    def test_stale_renew_and_return_do_not_touch_new_loan(self):
        self.borrow()
        pending = [self.propose('return'), self.propose('renew')]
        self.assertEqual(self.confirm(self.propose('return')).status_code, 200)
        self.borrow()
        before = loans.snapshot('alice')
        for proposal in pending:
            self.assert_bad(self.confirm(proposal))
        self.assertEqual(loans.snapshot('alice'), before)

    def test_double_confirmation_is_atomic_and_persistent(self):
        proposal = self.propose()

        def attempt(_):
            try:
                loans._confirm('alice', proposal['token'])
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(sorted(results), [False, True])
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM loans').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0], 1)
        self.assertEqual(len(self.client('alice').get('/api/loans').get_json()['loans']), 1)


if __name__ == '__main__':
    unittest.main()
