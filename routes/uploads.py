"""表单附件上传系统：临时上传 → 凭证 → 提交关联 → 鉴权下载 / 预览 → 过期清理。

设计要点：
- 文件存放在 UPLOAD_FOLDER/attachments 下的非公开子目录，磁盘名由服务端随机生成；
- 原始文件名只作为元数据保存，不参与磁盘路径；
- 上传先落盘再写库，写库失败回滚并删除磁盘文件；
- 表单一提交，附件由 temporary 变为 attached，并与提交记录、表单、字段绑定；
- 下载 / 预览一律走本模块的鉴权接口，校验登录、组织、归属与权限。
"""
import datetime
import hashlib
import os
import secrets
import sqlite3

from flask import Blueprint, jsonify, request, session, send_file

from routes.shared import get_db, login_required, logger, UPLOAD_FOLDER

uploads_bp = Blueprint('uploads', __name__)

MAX_FILE_BYTES = 10 * 1024 * 1024          # 单文件上限 10MB
DEFAULT_MAX_FILES = 5                      # 单字段文件数量上限
TEMP_TTL_HOURS = 24                        # 临时文件有效期
WRITE_ROLES = ('org_admin', 'super_admin', 'editor')

# 仅允许图片与 PDF；扩展名 → (规范扩展名, MIME)
ALLOWED_TYPES = {
    'jpg': ('jpg', 'image/jpeg'),
    'jpeg': ('jpg', 'image/jpeg'),
    'png': ('png', 'image/png'),
    'webp': ('webp', 'image/webp'),
    'pdf': ('pdf', 'application/pdf'),
}
IMAGE_TYPES = ('jpg', 'png', 'webp')
DENIED_EXT = {
    'exe', 'dll', 'bat', 'cmd', 'ps1', 'sh', 'bash', 'html', 'htm', 'js', 'mjs',
    'svg', 'xml', 'php', 'jsp', 'asp', 'aspx', 'py', 'rb', 'pl', 'jar', 'msi',
    'com', 'scr', 'vbs', 'jar', 'apk', 'swf', 'hta',
}
FILE_FIELD_TYPES = ('image', 'file', 'camera')

BLOCKED_CODES_STATUS = {'disabled', '已停用', 'expired', '已过期'}


# ---------------------------------------------------------------- 基础工具

def _now():
    return datetime.datetime.now()


def _fmt(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def attachments_root():
    """附件私有目录（不在公开 static 下，也不在 /api/files/<fname> 的可达范围）。"""
    return os.path.join(UPLOAD_FOLDER, 'attachments')


def _safe_original_name(name):
    name = (name or '').replace('\\', '/').split('/')[-1]
    name = ''.join(ch for ch in name if ch.isprintable())
    return (name or 'file')[:120]


def _sniff(data):
    """按文件签名识别真实类型，不信任 Content-Type 与扩展名。"""
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data[:5] == b'%PDF-':
        return 'pdf'
    return None


def _num(value, default):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


def field_limits(field):
    """字段可配置的上传约束。"""
    max_mb = min(_num(field.get('max_size_mb'), 10), 50)
    max_files = int(min(_num(field.get('max_files'), DEFAULT_MAX_FILES), 20))
    accept = field.get('accept') or []
    allowed = {}
    for ext in accept:
        key = str(ext).lower().lstrip('.')
        if key in ALLOWED_TYPES:
            canon = ALLOWED_TYPES[key][0]
            allowed[canon] = ALLOWED_TYPES[key][1]
    if not allowed:
        allowed = {v[0]: v[1] for v in ALLOWED_TYPES.values()}
    return {'max_bytes': int(max_mb * 1024 * 1024), 'max_files': max_files, 'allowed': allowed}


def _parse_fields(schema_json):
    import json
    try:
        schema = json.loads(schema_json or '{}')
    except Exception:
        schema = {}
    fields = schema.get('fields') if isinstance(schema, dict) else None
    return fields if isinstance(fields, list) else []


def _code_blocked(row):
    if not row:
        return True
    if row['is_deleted'] if 'is_deleted' in row.keys() else 0:
        return True
    status = (row['current_status'] if 'current_status' in row.keys() else '') or ''
    return str(status).lower() in BLOCKED_CODES_STATUS


def _err(msg, code=400, **extra):
    payload = {'error': msg}
    payload.update(extra)
    return jsonify(payload), code


# ---------------------------------------------------------------- 上传

@uploads_bp.route('/api/upload/form-file', methods=['POST'])
def upload_form_file():
    """公开扫码页上传单个文件（multipart/form-data）。"""
    file = request.files.get('file')
    code = (request.form.get('code') or '').strip()
    form_id = request.form.get('form_id')
    field_key = (request.form.get('field_key') or '').strip()

    if not file or not file.filename:
        return _err('没有选择文件')
    if not code or not form_id or not field_key:
        return _err('缺少业务参数')

    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM qrcodes WHERE uuid_short=?', (code,))
        qrow = c.fetchone()
        if not qrow:
            return _err('二维码不存在', 404)
        if _code_blocked(qrow):
            return _err('二维码已停用或已过期', 403)
        try:
            form_id_int = int(form_id)
        except (TypeError, ValueError):
            return _err('表单参数不正确')
        c.execute('''SELECT f.id, f.schema_json FROM code_forms cf JOIN forms f ON f.id = cf.form_id
                     WHERE cf.qrcode_id=? AND f.id=? AND COALESCE(f.is_deleted,0)=0''',
                  (qrow['id'], form_id_int))
        form = c.fetchone()
        if not form:
            return _err('表单未关联到当前二维码', 400)
        fields = _parse_fields(form['schema_json'])
        field = next((f for f in fields if str(f.get('key')) == field_key), None)
        if not field:
            return _err('表单中没有这个字段', 400)
        if str(field.get('type')) not in FILE_FIELD_TYPES:
            return _err('该字段不允许上传文件', 400)

        limits = field_limits(field)
        original = _safe_original_name(file.filename)
        ext_raw = os.path.splitext(original)[1].lower().lstrip('.')
        if ext_raw in DENIED_EXT or ext_raw not in ALLOWED_TYPES:
            return _err('不支持的文件格式')
        canon_ext, mime = ALLOWED_TYPES[ext_raw]
        if canon_ext not in limits['allowed']:
            return _err('该字段不接受这种文件格式')

        # 数量限制：同码 / 同表单 / 同字段下未过期的临时或已关联文件
        now_s = _fmt(_now())
        c.execute('''SELECT COUNT(*) AS n FROM upload_files
                     WHERE qrcode_id=? AND form_id=? AND field_key=?
                       AND status IN ('temporary','attached')
                       AND (expires_at IS NULL OR expires_at > ?)''',
                  (qrow['id'], form_id_int, field_key, now_s))
        if c.fetchone()['n'] >= limits['max_files']:
            return _err('文件数量已达上限（最多 %d 个）' % limits['max_files'])

        stream = file.stream
        data = stream.read(limits['max_bytes'] + 1)
        if not data:
            return _err('文件内容为空')
        if len(data) > limits['max_bytes']:
            return _err('文件超过大小限制（最大 %d MB）' % max(1, limits['max_bytes'] // (1024 * 1024)))

        real = _sniff(data)
        if not real:
            return _err('文件内容与格式不符或类型不受支持')
        if real != canon_ext:
            return _err('文件扩展名与实际内容不一致')
        if real not in limits['allowed']:
            return _err('该字段不接受这种文件格式')

        stored = '%s.%s' % (secrets.token_hex(16), canon_ext)
        rel = os.path.join('attachments', str(qrow['org_id']), str(qrow['id']), stored)
        abs_path = os.path.join(UPLOAD_FOLDER, rel)
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        try:
            with open(abs_path, 'wb') as fh:
                fh.write(data)
        except OSError as e:
            logger.error('附件落盘失败: %s', e)
            return _err('文件保存失败，请稍后重试', 500)

        token = secrets.token_urlsafe(24)
        digest = hashlib.sha256(data).hexdigest()
        expires = _now() + datetime.timedelta(hours=TEMP_TTL_HOURS)
        try:
            c.execute('''INSERT INTO upload_files
                (token, org_id, qrcode_id, form_id, field_key, original_name, stored_name, rel_path,
                 ext, mime, size, sha256, status, uploaded_at, expires_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,?)''',
                      (token, qrow['org_id'], qrow['id'], form_id_int, field_key, original,
                       stored, rel, canon_ext, mime, len(data), digest, 'temporary', _fmt(expires)))
            upload_id = c.lastrowid
            conn.commit()
        except sqlite3.Error as e:
            conn.rollback()
            try:
                os.remove(abs_path)
            except OSError:
                pass
            logger.error('附件写入数据库失败: %s', e)
            return _err('文件登记失败，请稍后重试', 500)

    return jsonify({'success': True, 'upload': {
        'id': upload_id, 'token': token, 'name': original, 'size': len(data),
        'mime': mime, 'ext': canon_ext, 'expires_at': _fmt(expires),
        'max_size_mb': max(1, limits['max_bytes'] // (1024 * 1024)),
    }})


# ---------------------------------------------------------------- 关联校验（供表单提交调用）

def verify_uploads(c, docs, qrcode_row, form_row, field_key, limits, now_s):
    """校验一组上传凭证；返回已确认的记录列表，任一项不通过抛 ValueError。"""
    resolved = []
    seen = set()
    for doc in docs:
        if isinstance(doc, str):
            uid, token = None, doc
        elif isinstance(doc, dict):
            uid = doc.get('upload_id') or doc.get('id')
            token = doc.get('token')
        else:
            raise ValueError('附件参数格式不正确')
        if not token:
            raise ValueError('缺少上传凭证')
        if uid:
            c.execute('SELECT * FROM upload_files WHERE id=?', (int(uid),))
        else:
            c.execute('SELECT * FROM upload_files WHERE token=?', (token,))
        row = c.fetchone()
        if not row:
            raise ValueError('附件不存在或凭证无效')
        if row['token'] != token:
            raise ValueError('上传凭证无效')
        if row['id'] in seen:
            raise ValueError('同一附件不能被重复关联')
        seen.add(row['id'])
        if row['status'] == 'deleted':
            raise ValueError('附件已删除')
        if row['status'] == 'expired':
            raise ValueError('附件已过期，请重新上传')
        if row['status'] != 'temporary':
            raise ValueError('附件已被使用')
        if row['expires_at'] and row['expires_at'] <= now_s:
            raise ValueError('附件已过期，请重新上传')
        if row['org_id'] != qrcode_row['org_id']:
            raise ValueError('附件归属不匹配')
        if row['qrcode_id'] != qrcode_row['id']:
            raise ValueError('附件不属于当前二维码')
        if row['form_id'] != form_row['id']:
            raise ValueError('附件不属于当前表单')
        if row['field_key'] != field_key:
            raise ValueError('附件不属于当前字段')
        if row['ext'] not in limits['allowed']:
            raise ValueError('附件类型不符合字段要求')
        c.execute('SELECT 1 FROM form_submission_files WHERE upload_id=?', (row['id'],))
        if c.fetchone():
            raise ValueError('附件已被其他提交记录使用')
        resolved.append(row)
    if len(resolved) > limits['max_files']:
        raise ValueError('文件数量超过上限（最多 %d 个）' % limits['max_files'])
    return resolved


# ---------------------------------------------------------------- 后台查看 / 下载 / 预览 / 删除

def _load_for_admin(upload_id):
    """返回 (行, 错误响应)；含登录、组织校验。调用方需已加 login_required。"""
    org_id = session.get('org_id')
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM upload_files WHERE id=?', (upload_id,))
        row = c.fetchone()
    if not row or row['org_id'] != org_id:
        return None, _err('附件不存在', 404)
    if row['status'] == 'deleted':
        return None, _err('附件已删除', 410)
    return row, None


@uploads_bp.route('/api/form-uploads/<int:upload_id>')
@login_required
def api_upload_meta(upload_id):
    row, err = _load_for_admin(upload_id)
    if err:
        return err
    return jsonify({'id': row['id'], 'name': row['original_name'], 'size': row['size'],
                    'mime': row['mime'], 'ext': row['ext'], 'status': row['status'],
                    'uploaded_at': row['uploaded_at'], 'expires_at': row['expires_at'],
                    'submission_id': row['submission_id'], 'qrcode_id': row['qrcode_id'],
                    'field_key': row['field_key']})


def _send_upload(row, inline):
    abs_path = os.path.join(UPLOAD_FOLDER, row['rel_path'])
    root = os.path.abspath(attachments_root())
    if os.path.commonpath([root, os.path.abspath(abs_path)]) != root:
        return _err('附件路径异常', 400)
    if not os.path.exists(abs_path):
        return _err('附件文件已丢失', 410)
    resp = send_file(abs_path, mimetype=row['mime'], as_attachment=not inline,
                     download_name=row['original_name'] or row['stored_name'], conditional=True)
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Content-Security-Policy'] = "default-src 'none'; sandbox"
    resp.headers['Cache-Control'] = 'private, no-store'
    return resp


@uploads_bp.route('/api/form-uploads/<int:upload_id>/download')
@login_required
def api_upload_download(upload_id):
    row, err = _load_for_admin(upload_id)
    if err:
        return err
    return _send_upload(row, inline=False)


@uploads_bp.route('/api/form-uploads/<int:upload_id>/preview')
@login_required
def api_upload_preview(upload_id):
    row, err = _load_for_admin(upload_id)
    if err:
        return err
    if row['ext'] not in IMAGE_TYPES:
        return _err('该类型不支持预览，请下载查看', 415)
    return _send_upload(row, inline=True)


@uploads_bp.route('/api/form-uploads/<int:upload_id>', methods=['DELETE'])
@login_required
def api_upload_delete(upload_id):
    if session.get('role') not in WRITE_ROLES:
        return _err('当前角色没有删除权限', 403)
    row, err = _load_for_admin(upload_id)
    if err:
        return err
    if row['status'] == 'temporary' and row['submission_id'] is None:
        pass
    abs_path = os.path.join(UPLOAD_FOLDER, row['rel_path'])
    with get_db() as conn:
        c = conn.cursor()
        c.execute("UPDATE upload_files SET status='deleted', deleted_at=CURRENT_TIMESTAMP WHERE id=?", (upload_id,))
        conn.commit()
    try:
        if os.path.exists(abs_path):
            os.remove(abs_path)
    except OSError as e:
        logger.error('附件删除失败 id=%s: %s', upload_id, e)
        return _err('附件记录已标记删除，但磁盘文件移除失败', 500)
    return jsonify({'success': True})


# ---------------------------------------------------------------- 过期清理

def cleanup_expired_uploads(now=None):
    """把过期临时文件标记 expired 并删除磁盘文件。可重复执行，不影响已关联文件。"""
    now_s = _fmt(now or _now())
    removed, errors = 0, 0
    with get_db() as conn:
        c = conn.cursor()
        c.execute('''SELECT id, rel_path FROM upload_files
                     WHERE status='temporary' AND expires_at IS NOT NULL AND expires_at <= ?''', (now_s,))
        rows = c.fetchall()
        for r in rows:
            abs_path = os.path.join(UPLOAD_FOLDER, r['rel_path'])
            try:
                if os.path.exists(abs_path):
                    os.remove(abs_path)
            except OSError as e:
                errors += 1
                logger.error('清理附件失败 id=%s: %s', r['id'], e)
                continue
            c.execute("UPDATE upload_files SET status='expired' WHERE id=? AND status='temporary'", (r['id'],))
            removed += 1
        conn.commit()
    return {'expired': removed, 'errors': errors}


@uploads_bp.route('/api/form-uploads/cleanup', methods=['POST'])
@login_required
def api_cleanup_uploads():
    if session.get('role') not in WRITE_ROLES:
        return _err('当前角色没有权限', 403)
    return jsonify({'success': True, 'result': cleanup_expired_uploads()})


if __name__ == '__main__':
    print(cleanup_expired_uploads())
