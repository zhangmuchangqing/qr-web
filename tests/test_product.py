"""产品层（/api/product/*）集成测试。

使用临时数据库副本，不污染 data/smartcode.db。
需要 Flask 与示例数据库 data/smartcode.db（含 org_id=1 的用户）。
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    HAS_FLASK = True
except Exception:  # pragma: no cover
    HAS_FLASK = False

SAMPLE_DB = os.path.join(ROOT, 'data', 'smartcode.db')


@unittest.skipUnless(HAS_FLASK, '需要 Flask 环境')
@unittest.skipUnless(os.path.exists(SAMPLE_DB), '缺少示例数据库')
class TestProductAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()
        cls._db = os.path.join(cls._tmp, 'test.db')
        shutil.copyfile(SAMPLE_DB, cls._db)
        os.environ['SMARTCODE_DATABASE'] = cls._db

        from app import app as flask_app
        cls.app = flask_app
        cls.client = flask_app.test_client()
        with cls.client.session_transaction() as s:
            s['user_id'] = 1
            s['org_id'] = 1
            s['username'] = 'tester'
            s['role'] = 'org_admin'
            s['_csrf_token'] = 'testtoken'
        cls.headers = {'X-CSRFToken': 'testtoken'}

    def test_pages(self):
        for path in ('/dashboard', '/codes', '/applications', '/business',
                     '/analytics', '/team', '/settings', '/labels'):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_read_apis(self):
        for path in ('/api/product/overview', '/api/product/codes', '/api/product/forms',
                     '/api/product/statuses', '/api/product/analytics', '/api/product/business',
                     '/api/product/team'):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_static_code_lifecycle(self):
        resp = self.client.post('/api/product/codes', headers=self.headers, json={
            'kind': 'static', 'type': 'url', 'fields': {'url': 'https://example.com'}, 'title': '测试静态码',
        })
        data = resp.get_json()
        self.assertTrue(data.get('success'))
        code_id = data['id']

        detail = self.client.get('/api/product/codes/%d' % code_id).get_json()
        self.assertEqual(detail['code']['payload'], 'https://example.com')

        self.assertEqual(self.client.delete('/api/product/codes/%d' % code_id, headers=self.headers).status_code, 200)

    def test_invalid_fields_rejected(self):
        resp = self.client.post('/api/product/codes', headers=self.headers, json={
            'kind': 'static', 'type': 'email', 'fields': {'email': 'not-an-email'},
        })
        self.assertEqual(resp.status_code, 400)

    def test_unknown_block_kind_rejected(self):
        resp = self.client.post('/api/product/codes', headers=self.headers,
                                json={'kind': 'dynamic', 'title': '测试活码'})
        code_id = resp.get_json()['id']
        bad = self.client.put('/api/product/codes/%d/content' % code_id, headers=self.headers,
                              json={'blocks': [{'kind': 'nope'}]})
        self.assertEqual(bad.status_code, 400)
        ok = self.client.put('/api/product/codes/%d/content' % code_id, headers=self.headers,
                             json={'blocks': [{'kind': 'title', 'data': {'text': '标题'}}], 'publish': True})
        self.assertEqual(ok.status_code, 200)

    def test_public_page_data(self):
        resp = self.client.post('/api/product/codes', headers=self.headers,
                                json={'kind': 'dynamic', 'title': '公开页测试'})
        short = resp.get_json()['short_code']
        data = self.client.get('/api/product/public/%s' % short)
        self.assertEqual(data.status_code, 200)
        self.assertIn('blocks', data.get_json())


if __name__ == '__main__':
    unittest.main(verbosity=2)
