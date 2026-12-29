"""Administrator catalogue API tests using isolated temporary SQLite files."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

import catalog
import library_agent
import loans


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='catalog-tests-', dir=r'G:\知阅-验收临时区')
        self.db_path = Path(self.temp.name) / 'test.sqlite3'
        self.patches = [patch.object(catalog, 'DB_PATH', self.db_path),
                        patch.object(loans, 'DB_PATH', self.db_path)]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.temp.cleanup)
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY='test-only', LOANS_DB_PATH=self.db_path)
        self.app.register_blueprint(catalog.bp)
        self.app.register_blueprint(loans.bp)
        self.client = self.app.test_client()

    def admin(self):
        with self.client.session_transaction() as session:
            session['admin'] = True

    def test_setup_login_and_guard(self):
        self.assertEqual(self.client.get('/api/admin/status').get_json(), {'configured': False, 'admin': False})
        self.assertEqual(self.client.get('/api/admin/catalog').status_code, 403)
        self.assertEqual(self.client.post('/api/admin/setup', json={'password': 'short'}).status_code, 400)
        self.assertEqual(self.client.post('/api/admin/setup', json={'password': 'secure-demo-password'}).get_json(), {'ok': True})
        self.assertEqual(self.client.get('/api/admin/status').get_json(), {'configured': True, 'admin': True})
        self.assertEqual(self.client.post('/api/admin/logout', json={}).get_json(), {'ok': True})
        self.assertEqual(self.client.post('/api/admin/login', json={'password': 'wrong-pass'}).status_code, 401)
        self.assertEqual(self.client.post('/api/admin/login', json={'password': 'secure-demo-password'}).get_json(), {'ok': True})

    def test_add_and_status_in_shared_loan_snapshot(self):
        self.admin()
        response = self.client.post('/api/admin/books', json={
            'title': '管理员新增测试书', 'author': '测试作者', 'tags': ['测试', '课程'],
            'total_copies': 3, 'status': 'normal', 'note': ''})
        self.assertEqual(response.get_json(), {'ok': True})
        owner = self.app.test_client()
        with owner.session_transaction() as session:
            session['user'] = 'reader'
        proposal = loans.propose('reader', 'borrow', '管理员新增测试书')
        self.assertEqual(owner.post('/api/loans/confirm', json={'token': proposal['token']}).status_code, 200)
        self.assertEqual(self.client.post('/api/admin/status', json={
            'title': '管理员新增测试书', 'status': 'repair', 'note': '检修'}).get_json(), {'ok': True})
        book = next(b for b in loans.snapshot('reader')['books'] if b['title'] == '管理员新增测试书')
        self.assertEqual((book['status'], book['status_label'], book['borrowed'], book['available_copies']),
                         ('repair', '维修中', 1, 0))
        self.assertEqual(book['nonborrowable_reason'], '检修')
        with self.assertRaises(ValueError):
            loans.propose('another', 'borrow', '管理员新增测试书')
        self.assertEqual(len(self.client.get('/api/admin/catalog').get_json()['events']), 2)

    def test_bad_admin_requests(self):
        self.admin()
        for body in ({}, {'title': 'X', 'author': 'Y', 'tags': [], 'total_copies': True},
                     {'title': 'X', 'author': 'Y', 'tags': [], 'total_copies': 1, 'status': 'other'}):
            self.assertEqual(self.client.post('/api/admin/books', json=body).status_code, 400)


if __name__ == '__main__':
    unittest.main()
