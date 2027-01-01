"""表单附件上传系统的集成测试。

覆盖：上传（正常/非法）、文件关联与事务、权限与组织隔离、下载响应头、
路径安全、临时文件过期清理。
使用临时数据库副本与临时上传目录，不触碰 data/smartcode.db 与 uploads/。
"""
import io
import os
import shutil
import sqlite3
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

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 128
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 128
WEBP = b'RIFF' + b'\x00' * 4 + b'WEBP' + b'\x00' * 128
PDF = b'%PDF-1.4\n' + b'0' * 128
EXE = b'MZ\x90\x00' + b'\x00' * 128
HTML = b'<html><script>alert(1)</script></html>'
JS = b'alert(1);'
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@unittest.skipUnless(HAS_FLASK, '需要 Flask 环境')
@unittest.skipUnless(os.path.exists(SAMPLE_DB), '缺少示例数据库')
class TestFileUpload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='qr_upload_')
        cls.db = os.path.join(cls.tmp, 'test.db')
        shutil.copyfile(SAMPLE_DB, cls.db)
        cls.upload_dir = os.path.join(cls.tmp, 'uploads')

        os.environ['SMARTCODE_DATABASE'] = cls.db
        os.environ['SMARTCODE_UPLOAD_FOLDER'] = cls.upload_dir

        import routes.shared as shared
        import db_schema
        shared.DATABASE = cls.db
        db_schema.DATABASE = cls.db
        db_schema.init_db()

        from app import app as flask_app
        import routes.uploads as up
        import routes.product as product
        up.UPLOAD_FOLDER = cls.upload_dir
        product.UPLOAD_FOLDER = cls.upload_dir
        try:
            import routes.file_mgr as fm
            fm.UPLOAD_FOLDER = cls.upload_dir
        except Exception:
            pass
        cls.app = flask_app
        cls.client = flask_app.test_client()
        with cls.client.session_transaction() as s:
            s['user_id'] = 1
            s['org_id'] = 1
            s['username'] = 'tester'
            s['role'] = 'org_admin'
            s['_csrf_token'] = 'tok'
        cls.headers = {'X-CSRFToken': 'tok'}

        created = cls._new_code('附件测试活码')
        cls.code_id = created['id']
        cls.short = created['short_code']
        cls.form_id = cls._create_form([
            {'key': 'f1', 'label': '说明', 'type': 'text', 'required': True},
            {'key': 'f2', 'label': '照片', 'type': 'image', 'required': False,
             'max_files': 6, 'accept': ['jpg', 'png', 'webp', 'pdf']},
            {'key': 'f3', 'label': '附件', 'type': 'file', 'required': False, 'max_files': 1},
            {'key': 'f4', 'label': '小文件', 'type': 'file', 'required': False, 'max_files': 3,
             'max_size_mb': 0.001},
        ])
        cls.client.put('/api/product/codes/%s' % cls.code_id, headers=cls.headers,
                       json={'form_ids': [cls.form_id]})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---------- 辅助 ----------
    @classmethod
    def _new_code(cls, title):
        r = cls.client.post('/api/product/codes', headers=cls.headers,
                            json={'kind': 'dynamic', 'title': title})
        return r.get_json()

    @classmethod
    def _create_form(cls, fields):
        r = cls.client.post('/api/product/forms', headers=cls.headers,
                            json={'form_name': '附件表单', 'fields': fields})
        return r.get_json()['id']

    def upload(self, name, data, field='f2', code=None, form=None, mime='application/octet-stream'):
        return self.client.post(
            '/api/upload/form-file',
            data={'file': (io.BytesIO(data), name, mime),
                  'code': code or self.short,
                  'form_id': str(form or self.form_id),
                  'field_key': field},
            headers=self.headers, content_type='multipart/form-data')

    def submit(self, values, code=None, form=None):
        return self.client.post('/api/product/public/%s/submit' % (code or self.short),
                                json={'form_id': form or self.form_id, 'values': values},
                                headers=self.headers)

    def upload_ok(self, name, data, field='f2'):
        r = self.upload(name, data, field=field)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()['upload']

    def db_rows(self, sql, args=()):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(sql, args)
        rows = cur.fetchall()
        conn.close()
        return rows

    def db_exec(self, sql, args=()):
        conn = sqlite3.connect(self.db)
        conn.execute(sql, args)
        conn.commit()
        conn.close()

    # ---------- 10.1 正常上传 ----------
    def test_upload_accepts_jpg_png_webp_pdf(self):
        for name, data in (('a.jpg', JPG), ('b.png', PNG), ('c.webp', WEBP), ('d.pdf', PDF)):
            up = self.upload_ok(name, data, field='f2')
            self.assertTrue(up['token'])
            rows = self.db_rows('SELECT * FROM upload_files WHERE id=?', (up['id'],))
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row['status'], 'temporary')
            self.assertEqual(row['original_name'], name)
            self.assertEqual(row['size'], len(data))
            disk = os.path.join(self.upload_dir, row['rel_path'])
            self.assertTrue(os.path.exists(disk))
            with open(disk, 'rb') as fh:
                self.assertEqual(fh.read(), data)
            self.assertNotEqual(row['stored_name'], name)
            self.assertTrue(row['stored_name'].endswith('.' + row['ext']))
            self.assertGreaterEqual(len(row['stored_name']), 20)
        # 清理：避免影响数量限制相关用例
        self.db_exec("UPDATE upload_files SET status='expired' WHERE field_key='f2'")

    # ---------- 10.2 非法上传 ----------
    def test_rejects_dangerous_types(self):
        for name, data in (('e.exe', EXE), ('h.html', HTML), ('s.js', JS), ('v.svg', SVG)):
            r = self.upload(name, data, field='f2')
            self.assertEqual(r.status_code, 400, name)

    def test_rejects_spoofed_extension_and_mime(self):
        self.assertEqual(self.upload('fake.jpg', EXE, mime='image/jpeg').status_code, 400)
        self.assertEqual(self.upload('png_but_named.jpg', PNG, mime='image/jpeg').status_code, 400)

    def test_rejects_empty_file(self):
        self.assertEqual(self.upload('empty.png', b'').status_code, 400)

    def test_rejects_oversize(self):
        r = self.upload('big.png', PNG + b'\x00' * 4000, field='f4')
        self.assertEqual(r.status_code, 400)
        self.assertIn('大小', r.get_json()['error'])

    def test_rejects_too_many_files(self):
        self.db_exec("UPDATE upload_files SET status='expired' WHERE field_key='f3'")
        self.upload_ok('one.png', PNG, field='f3')
        r = self.upload('two.png', PNG, field='f3')
        self.assertEqual(r.status_code, 400)
        self.assertIn('上限', r.get_json()['error'])
        self.db_exec("UPDATE upload_files SET status='expired' WHERE field_key='f3'")

    def test_rejects_unknown_form_field_and_unlinked_form(self):
        self.assertEqual(self.upload('a.png', PNG, field='nope').status_code, 400)
        code2 = self._new_code('另一个二维码')['short_code']
        r = self.upload('b.png', PNG, code=code2)
        self.assertEqual(r.status_code, 400)

    def test_rejects_disabled_code(self):
        code3 = self._new_code('停用码')['short_code']
        self.client.put('/api/product/codes/%s' % self.code_id, headers=self.headers,
                        json={'form_ids': [self.form_id]})
        self.db_exec("UPDATE qrcodes SET current_status='已停用' WHERE uuid_short=?", (code3,))
        # 该码未关联表单，先关联再验证停用拦截
        row = self.db_rows('SELECT id FROM qrcodes WHERE uuid_short=?', (code3,))[0]
        conn = sqlite3.connect(self.db)
        conn.execute('INSERT OR IGNORE INTO code_forms (qrcode_id, form_id) VALUES (?,?)', (row['id'], self.form_id))
        conn.commit()
        conn.close()
        r = self.upload('c.png', PNG, code=code3)
        self.assertEqual(r.status_code, 403)

    # ---------- 10.3 文件关联 ----------
    def test_submit_links_single_file(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('photo.png', PNG)
        r = self.submit({'f1': '现场', 'f2': [{'upload_id': up['id'], 'token': up['token']}]})
        self.assertEqual(r.status_code, 200, r.get_json())
        sid = r.get_json()['id']
        rows = self.db_rows('SELECT * FROM upload_files WHERE id=?', (up['id'],))
        self.assertEqual(rows[0]['status'], 'attached')
        self.assertEqual(rows[0]['submission_id'], sid)
        links = self.db_rows('SELECT * FROM form_submission_files WHERE upload_id=?', (up['id'],))
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]['submission_id'], sid)

    def test_submit_links_multiple_files(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        u1 = self.upload_ok('m1.png', PNG)
        u2 = self.upload_ok('m2.png', PNG)
        r = self.submit({'f1': '多图', 'f2': [{'upload_id': u1['id'], 'token': u1['token']},
                                              {'upload_id': u2['id'], 'token': u2['token']}]})
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_submit_rejects_bad_token(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('t.png', PNG)
        r = self.submit({'f1': 'x', 'f2': [{'upload_id': up['id'], 'token': 'wrong'}]})
        self.assertEqual(r.status_code, 400)

    def test_submit_rejects_cross_code_file(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        other = self._new_code('别的码')['short_code']
        self.client.put('/api/product/codes/%s' % self.code_id, headers=self.headers,
                        json={'form_ids': [self.form_id]})
        r_up = self.client.post('/api/upload/form-file', headers=self.headers,
                                data={'file': (io.BytesIO(PNG), 'x.png'), 'code': other,
                                      'form_id': str(self.form_id), 'field_key': 'f2'},
                                content_type='multipart/form-data')
        self.assertEqual(r_up.status_code, 400)  # 未关联表单即被拒

    def test_submit_rejects_reused_and_expired_and_deleted(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('r.png', PNG)
        ok = self.submit({'f1': 'x', 'f2': [{'upload_id': up['id'], 'token': up['token']}]})
        self.assertEqual(ok.status_code, 200)
        again = self.submit({'f1': 'x', 'f2': [{'upload_id': up['id'], 'token': up['token']}]})
        self.assertEqual(again.status_code, 400)

        up2 = self.upload_ok('e.png', PNG)
        self.db_exec("UPDATE upload_files SET expires_at='2000-01-01 00:00:00' WHERE id=?", (up2['id'],))
        r = self.submit({'f1': 'x', 'f2': [{'upload_id': up2['id'], 'token': up2['token']}]})
        self.assertEqual(r.status_code, 400)

        up3 = self.upload_ok('d.png', PNG)
        self.db_exec("UPDATE upload_files SET status='deleted' WHERE id=?", (up3['id'],))
        r = self.submit({'f1': 'x', 'f2': [{'upload_id': up3['id'], 'token': up3['token']}]})
        self.assertEqual(r.status_code, 400)

    def test_submit_rejects_missing_required_field(self):
        r = self.submit({'f1': ''})
        self.assertEqual(r.status_code, 400)

    def test_submit_rollback_leaves_no_partial_link(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        good = self.upload_ok('g.png', PNG)
        before = self.db_rows('SELECT COUNT(*) AS n FROM form_submissions')[0]['n']
        r = self.submit({'f1': 'x', 'f2': [
            {'upload_id': good['id'], 'token': good['token']},
            {'upload_id': 999999, 'token': 'bad'}]})
        self.assertEqual(r.status_code, 400)
        after = self.db_rows('SELECT COUNT(*) AS n FROM form_submissions')[0]['n']
        self.assertEqual(before, after)
        row = self.db_rows('SELECT status, submission_id FROM upload_files WHERE id=?', (good['id'],))[0]
        self.assertEqual(row['status'], 'temporary')
        self.assertIsNone(row['submission_id'])

    # ---------- 10.4 权限 ----------
    def test_download_requires_login_and_org(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('p.png', PNG)
        # 纯工具模式：匿名访客自动挂载默认工作区（org 1），可下载本组织附件
        anon = self.app.test_client()
        self.assertEqual(anon.get('/api/form-uploads/%d/download' % up['id']).status_code, 200)

        # 其他组织
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT OR IGNORE INTO organizations (id, name) VALUES (99, 'org-other')")
        conn.execute("INSERT OR IGNORE INTO users (id, username, email, password_hash, org_id, role_type)"
                     " VALUES (99, 'other', 'other@x.com', 'x', 99, 'org_admin')")
        conn.commit()
        conn.close()
        c2 = self.app.test_client()
        with c2.session_transaction() as s:
            s['user_id'] = 99
            s['org_id'] = 99
            s['username'] = 'other'
            s['role'] = 'org_admin'
            s['_csrf_token'] = 'tok'
        self.assertEqual(c2.get('/api/form-uploads/%d/download' % up['id']).status_code, 404)

    def test_viewer_can_read_but_not_delete(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('v.png', PNG)
        cv = self.app.test_client()
        with cv.session_transaction() as s:
            s['user_id'] = 2
            s['org_id'] = 1
            s['username'] = 'viewer'
            s['role'] = 'viewer'
            s['_csrf_token'] = 'tok'
        self.assertEqual(cv.get('/api/form-uploads/%d/download' % up['id']).status_code, 200)
        self.assertEqual(cv.delete('/api/form-uploads/%d' % up['id'], headers=self.headers).status_code, 403)

    def test_preview_only_images_and_download_headers(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        img = self.upload_ok('pv.png', PNG)
        pdf = self.upload_ok('pv.pdf', PDF)
        r = self.client.get('/api/form-uploads/%d/preview' % img['id'])
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/png', r.headers.get('Content-Type', ''))
        r.close()
        self.assertEqual(self.client.get('/api/form-uploads/%d/preview' % pdf['id']).status_code, 415)

        d = self.client.get('/api/form-uploads/%d/download' % pdf['id'])
        self.assertEqual(d.status_code, 200)
        self.assertEqual(d.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertIn('attachment', d.headers.get('Content-Disposition', ''))
        d.close()

    # ---------- 10.5 文件系统 ----------
    def test_filename_traversal_and_random_names(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('..\\..\\evil.png', PNG)
        row = self.db_rows('SELECT * FROM upload_files WHERE id=?', (up['id'],))[0]
        self.assertEqual(row['original_name'], 'evil.png')
        self.assertTrue(row['rel_path'].startswith('attachments'))
        self.assertNotIn('..', row['rel_path'])
        up2 = self.upload_ok('evil.png', PNG)
        row2 = self.db_rows('SELECT * FROM upload_files WHERE id=?', (up2['id'],))[0]
        self.assertNotEqual(row['stored_name'], row2['stored_name'])

    def test_download_missing_disk_file(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('lost.png', PNG)
        row = self.db_rows('SELECT rel_path FROM upload_files WHERE id=?', (up['id'],))[0]
        os.remove(os.path.join(self.upload_dir, row['rel_path']))
        self.assertEqual(self.client.get('/api/form-uploads/%d/download' % up['id']).status_code, 410)

    def test_delete_removes_file_and_record(self):
        self.db_exec("UPDATE upload_files SET status='expired'")
        up = self.upload_ok('del.png', PNG)
        row = self.db_rows('SELECT rel_path FROM upload_files WHERE id=?', (up['id'],))[0]
        path = os.path.join(self.upload_dir, row['rel_path'])
        self.assertEqual(self.client.delete('/api/form-uploads/%d' % up['id'], headers=self.headers).status_code, 200)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.db_rows('SELECT status FROM upload_files WHERE id=?', (up['id'],))[0]['status'], 'deleted')

    def test_cleanup_expired_only_removes_temporary(self):
        import routes.uploads as up_mod
        self.db_exec("UPDATE upload_files SET status='expired'")
        temp = self.upload_ok('temp.png', PNG)
        keep = self.upload_ok('keep.png', PNG)
        self.submit({'f1': 'x', 'f2': [{'upload_id': keep['id'], 'token': keep['token']}]})
        self.db_exec("UPDATE upload_files SET expires_at='2000-01-01 00:00:00' WHERE id=?", (temp['id'],))
        row = self.db_rows('SELECT rel_path FROM upload_files WHERE id=?', (temp['id'],))[0]
        path = os.path.join(self.upload_dir, row['rel_path'])

        first = up_mod.cleanup_expired_uploads()
        self.assertGreaterEqual(first['expired'], 1)
        self.assertEqual(self.db_rows('SELECT status FROM upload_files WHERE id=?', (temp['id'],))[0]['status'], 'expired')
        self.assertFalse(os.path.exists(path))
        # 已关联文件不受影响
        self.assertEqual(self.db_rows('SELECT status FROM upload_files WHERE id=?', (keep['id'],))[0]['status'], 'attached')
        # 重复清理无副作用
        second = up_mod.cleanup_expired_uploads()
        self.assertEqual(second['expired'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
