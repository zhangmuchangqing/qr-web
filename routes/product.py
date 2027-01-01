"""产品层蓝图：为七个一级模块提供页面入口与业务 API。

页面：
    /codes /applications /business /analytics /team /settings /labels
    /p/<short_code>（公开扫码页，移动端优先）

API 统一前缀：/api/product/
"""
import io
import json
import logging
import datetime
import base64

from flask import Blueprint, jsonify, request, session, render_template, send_file

from routes.shared import (
    get_db, login_required, login_required_page, Config,
    generate_short_code, generate_short_uuid, log_action,
)
from routes.qrkit.types import registry, QRValidationError
from routes.qrkit.render import render_png
from routes.qrkit.api import _clean_options

product_bp = Blueprint('product', __name__)
log = logging.getLogger(__name__)

WRITE_ROLES = ('org_admin', 'super_admin', 'editor')

# 内容模块类型（活码内容编辑器）
BLOCK_KINDS = {
    'title', 'text', 'image', 'video', 'file', 'link', 'table',
    'divider', 'toc', 'contact', 'form', 'status', 'actions',
}

DEFAULT_STATUSES = [
    ('正常', '#2E7D32'),
    ('待检查', '#B4690E'),
    ('故障', '#B34A4A'),
    ('维修中', '#0B7285'),
    ('已停用', '#737373'),
]


# ---------------------------------------------------------------- 通用辅助

def _org():
    return session.get('org_id')


def _uid():
    return session.get('user_id')


def _can_write():
    return session.get('role') in WRITE_ROLES


def _err(msg, code=400):
    return jsonify({'error': msg}), code


def _seed_statuses(conn, org_id):
    c = conn.cursor()
    c.execute('SELECT COUNT(*) AS n FROM code_statuses WHERE org_id=?', (org_id,))
    if c.fetchone()['n']:
        return
    for i, (name, color) in enumerate(DEFAULT_STATUSES):
        c.execute(
            'INSERT OR IGNORE INTO code_statuses (org_id, name, color, sort_order) VALUES (?,?,?,?)',
            (org_id, name, color, i),
        )
    conn.commit()


def _statuses(conn, org_id):
    _seed_statuses(conn, org_id)
    c = conn.cursor()
    c.execute('SELECT id, name, color, sort_order FROM code_statuses WHERE org_id=? ORDER BY sort_order, id', (org_id,))
    return [dict(r) for r in c.fetchall()]


LEGACY_STATUS = {'normal': '正常', 'disabled': '已停用', 'expired': '已过期'}


def _status_name(value):
    """把旧数据里的英文状态映射成界面展示用的中文状态。"""
    v = value or 'normal'
    return LEGACY_STATUS.get(str(v), str(v))


def _add_event(c, qrcode_id, org_id, kind, title, detail=None, meta=None):
    c.execute(
        '''INSERT INTO code_events (qrcode_id, org_id, kind, title, detail, meta_json, actor_id, actor_name)
           VALUES (?,?,?,?,?,?,?,?)''',
        (qrcode_id, org_id, kind, title, detail,
         json.dumps(meta or {}, ensure_ascii=False), _uid(), session.get('username')),
    )


def _payload_of(row):
    """从 content_json 解析二维码实际编码内容。"""
    try:
        raw = json.loads(row['content_json'] or '{}')
    except Exception:
        raw = {}
    if isinstance(raw, dict):
        if raw.get('payload'):
            return str(raw['payload'])
        if raw.get('url'):
            return str(raw['url'])
        if raw.get('text'):
            return str(raw['text'])
    return str(row['uuid_short'])


def _type_of(row):
    try:
        raw = json.loads(row['content_json'] or '{}')
        if isinstance(raw, dict) and raw.get('type'):
            return str(raw['type'])
    except Exception:
        pass
    return 'url'


def _public_url(short_code):
    base = (Config.BASE_URL or '').rstrip('/')
    return f'{base}/p/{short_code}'


def _clean_blocks(raw):
    """校验并规范化内容模块列表。"""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError('blocks 必须是数组')
    if len(raw) > 100:
        raise ValueError('内容模块最多 100 个')
    out = []
    for i, b in enumerate(raw):
        if not isinstance(b, dict):
            raise ValueError('内容模块格式不正确')
        kind = str(b.get('kind') or '')
        if kind not in BLOCK_KINDS:
            raise ValueError(f'不支持的模块类型: {kind}')
        data = b.get('data') or {}
        if not isinstance(data, dict):
            raise ValueError('模块数据必须是对象')
        for v in data.values():
            if isinstance(v, str) and len(v) > 20000:
                raise ValueError('模块内容过长')
        out.append({'id': str(b.get('id') or f'b{i + 1}'), 'kind': kind, 'data': data})
    return out


def _parse_fields(schema_json):
    try:
        schema = json.loads(schema_json or '{}')
    except Exception:
        schema = {}
    fields = schema.get('fields') if isinstance(schema, dict) else None
    return fields if isinstance(fields, list) else []


# ---------------------------------------------------------------- 页面路由

@product_bp.route('/codes')
@login_required_page
def page_codes():
    return render_template('ui/codes.html', active='codes')


@product_bp.route('/applications')
@login_required_page
def page_applications():
    return render_template('ui/applications.html', active='applications')


@product_bp.route('/business')
@login_required_page
def page_business():
    return render_template('ui/business.html', active='business')


@product_bp.route('/analytics')
@login_required_page
def page_analytics():
    return render_template('ui/analytics.html', active='analytics')


@product_bp.route('/team')
@login_required_page
def page_team():
    return render_template('ui/team.html', active='team')


@product_bp.route('/settings')
@login_required_page
def page_settings():
    return render_template('ui/settings.html', active='settings')


@product_bp.route('/labels')
@login_required_page
def page_labels():
    return render_template('ui/labels.html', active='codes')


@product_bp.route('/p/<short_code>')
def scan_page(short_code):
    """公开扫码页：移动端优先，无需登录。"""
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM qrcodes WHERE uuid_short=? AND COALESCE(is_deleted,0)=0', (short_code,))
        row = c.fetchone()
        if not row:
            return render_template('ui/scan.html', short_code=short_code, found=False), 404
        # 记录扫码日志（与活码跳转口径一致）
        ua = request.headers.get('User-Agent', '')
        device = 'mobile' if any(k in ua.lower() for k in ('mobile', 'android', 'iphone')) else 'desktop'
        c.execute(
            '''INSERT INTO scan_logs (qrcode_id, dynamic_link_id, ip, device, user_agent)
               VALUES (?,?,?,?,?)''',
            (row['id'], row['dynamic_link_id'], request.remote_addr, device, ua[:300]),
        )
        c.execute('UPDATE qrcodes SET scan_count = COALESCE(scan_count,0) + 1 WHERE id=?', (row['id'],))
        conn.commit()
    return render_template('ui/scan.html', short_code=short_code, found=True)


# ---------------------------------------------------------------- 概览

@product_bp.route('/api/product/overview')
@login_required
def api_overview():
    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('''SELECT COUNT(*) AS n FROM qrcodes
                     WHERE org_id=? AND COALESCE(is_deleted,0)=0''', (org_id,))
        total_codes = c.fetchone()['n']
        c.execute('''SELECT COUNT(*) AS n FROM qrcodes
                     WHERE org_id=? AND COALESCE(is_deleted,0)=0 AND dynamic_link_id IS NOT NULL''', (org_id,))
        dynamic_codes = c.fetchone()['n']
        c.execute('''SELECT COALESCE(SUM(scan_count),0) AS n FROM qrcodes
                     WHERE org_id=? AND COALESCE(is_deleted,0)=0''', (org_id,))
        total_scans = c.fetchone()['n']
        c.execute('SELECT COUNT(*) AS n FROM forms WHERE org_id=? AND COALESCE(is_deleted,0)=0', (org_id,))
        forms = c.fetchone()['n']
        c.execute('SELECT COUNT(*) AS n FROM form_submissions s JOIN forms f ON f.id=s.form_id WHERE f.org_id=?', (org_id,))
        submissions = c.fetchone()['n']
        c.execute("SELECT COUNT(*) AS n FROM workorders WHERE org_id=? AND status IN ('open','processing')", (org_id,))
        open_workorders = c.fetchone()['n']
        c.execute('SELECT COUNT(*) AS n FROM assets WHERE org_id=?', (org_id,))
        assets = c.fetchone()['n']

        c.execute('''SELECT q.id, q.title, q.uuid_short, q.scan_count, q.current_status,
                            q.created_at, q.dynamic_link_id, q.content_json
                     FROM qrcodes q WHERE q.org_id=? AND COALESCE(q.is_deleted,0)=0
                     ORDER BY q.created_at DESC LIMIT 8''', (org_id,))
        recent = []
        for r in c.fetchall():
            recent.append({
                'id': r['id'], 'title': r['title'], 'short_code': r['uuid_short'],
                'scan_count': r['scan_count'] or 0, 'status': _status_name(r['current_status']),
                'kind': 'dynamic' if r['dynamic_link_id'] else 'static',
                'type': _type_of(r), 'created_at': r['created_at'],
            })
        c.execute('''SELECT id, title, kind, created_at, actor_name FROM code_events
                     WHERE org_id=? ORDER BY created_at DESC LIMIT 8''', (org_id,))
        activity = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, title, status, priority, created_at FROM workorders
                     WHERE org_id=? AND status IN ('open','processing')
                     ORDER BY created_at DESC LIMIT 5''', (org_id,))
        todos = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, name, status FROM assets WHERE org_id=? AND status IN ('repairing','scrapped')
                     LIMIT 5''', (org_id,))
        alerts = [dict(r) for r in c.fetchall()]

    return jsonify({
        'counts': {
            'codes': total_codes, 'dynamic': dynamic_codes, 'static': total_codes - dynamic_codes,
            'scans': total_scans, 'forms': forms, 'submissions': submissions,
            'open_workorders': open_workorders, 'assets': assets,
        },
        'recent': recent, 'activity': activity, 'todos': todos, 'alerts': alerts,
    })


# ---------------------------------------------------------------- 二维码

@product_bp.route('/api/product/codes')
@login_required
def api_codes():
    org_id = _org()
    kind = (request.args.get('kind') or 'all').lower()
    q = (request.args.get('q') or '').strip()
    status = (request.args.get('status') or '').strip()
    try:
        page = max(1, int(request.args.get('page', 1)))
        size = min(100, max(1, int(request.args.get('size', 20))))
    except ValueError:
        page, size = 1, 20

    where = ['q.org_id=?', 'COALESCE(q.is_deleted,0)=0']
    params = [org_id]
    if kind == 'dynamic':
        where.append('q.dynamic_link_id IS NOT NULL')
    elif kind == 'static':
        where.append('q.dynamic_link_id IS NULL')
    if q:
        where.append('(q.title LIKE ? OR q.uuid_short LIKE ?)')
        params += [f'%{q}%', f'%{q}%']
    if status:
        where.append('q.current_status = ?')
        params.append(status)
    where_sql = ' AND '.join(where)

    with get_db() as conn:
        c = conn.cursor()
        c.execute(f'SELECT COUNT(*) AS n FROM qrcodes q WHERE {where_sql}', params)
        total = c.fetchone()['n']
        c.execute(
            f'''SELECT q.id, q.title, q.uuid_short, q.scan_count, q.current_status,
                       q.created_at, q.updated_at, q.dynamic_link_id, q.content_json
                FROM qrcodes q WHERE {where_sql}
                ORDER BY q.created_at DESC LIMIT ? OFFSET ?''',
            params + [size, (page - 1) * size],
        )
        items = []
        for r in c.fetchall():
            items.append({
                'id': r['id'], 'title': r['title'], 'short_code': r['uuid_short'],
                'scan_count': r['scan_count'] or 0, 'status': _status_name(r['current_status']),
                'kind': 'dynamic' if r['dynamic_link_id'] else 'static',
                'type': _type_of(r),
                'created_at': r['created_at'], 'updated_at': r['updated_at'],
            })
        statuses = _statuses(conn, org_id)

    return jsonify({'items': items, 'total': total, 'page': page, 'size': size, 'statuses': statuses})


@product_bp.route('/api/product/codes', methods=['POST'])
@login_required
def api_create_code():
    if not _can_write():
        return _err('当前角色没有创建权限', 403)
    data = request.get_json(silent=True) or {}
    org_id = _org()
    kind = (data.get('kind') or 'static').lower()
    title = (data.get('title') or '').strip()

    with get_db() as conn:
        c = conn.cursor()
        if kind == 'dynamic':
            if not title:
                return _err('标题不能为空')
            short_code = generate_short_code()
            target = _public_url(short_code)
            c.execute(
                '''INSERT INTO dynamic_links (short_code, org_id, title, target_url, target_type, created_by)
                   VALUES (?,?,?,?,?,?)''',
                (short_code, org_id, title, target, 'page', _uid()),
            )
            link_id = c.lastrowid
            c.execute(
                '''INSERT INTO qrcodes (uuid_short, org_id, title, biz_type, content_json, style_config,
                                        creator_id, dynamic_link_id)
                   VALUES (?,?,?,?,?,?,?,?)''',
                (short_code, org_id, title, 'page',
                 json.dumps({'type': 'page', 'payload': target, 'url': target}, ensure_ascii=False),
                 json.dumps(_clean_options(data.get('options')), ensure_ascii=False), _uid(), link_id),
            )
            qid = c.lastrowid
            c.execute('UPDATE dynamic_links SET qrcode_id=? WHERE id=?', (qid, link_id))
            _add_event(c, qid, org_id, 'create', '创建活码', title)
            conn.commit()
            log_action('create_code', 'qrcode', qid, {'title': title, 'kind': 'dynamic'})
            return jsonify({'success': True, 'id': qid, 'short_code': short_code, 'kind': 'dynamic'})

        # 静态码：走 qrkit 内核校验与规范编码
        qtype = (data.get('type') or 'url').strip()
        fields = data.get('fields') or {}
        builder = registry.get(qtype)
        if not builder:
            return _err(f'不支持的二维码类型: {qtype}')
        try:
            cleaned = builder.validate(fields)
            payload = builder.build_payload(cleaned)
        except QRValidationError as e:
            return _err(str(e))
        if not payload.strip():
            return _err('二维码内容为空')
        if not title:
            title = payload[:60]
        uuid_short = generate_short_uuid(8)
        opts = _clean_options(data.get('options'))
        c.execute(
            '''INSERT INTO qrcodes (uuid_short, org_id, title, biz_type, content_json, style_config, creator_id)
               VALUES (?,?,?,?,?,?,?)''',
            (uuid_short, org_id, title, 'static',
             json.dumps({'kind': 'static', 'type': qtype, 'fields': cleaned, 'payload': payload},
                        ensure_ascii=False),
             json.dumps(opts, ensure_ascii=False), _uid()),
        )
        qid = c.lastrowid
        _add_event(c, qid, org_id, 'create', '创建静态码', title)
        conn.commit()
    log_action('create_code', 'qrcode', qid, {'title': title, 'type': qtype})
    return jsonify({'success': True, 'id': qid, 'short_code': uuid_short, 'kind': 'static'})


@product_bp.route('/api/product/codes/<int:qid>')
@login_required
def api_code_detail(qid):
    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM qrcodes WHERE id=? AND org_id=?', (qid, org_id))
        row = c.fetchone()
        if not row:
            return _err('二维码不存在', 404)
        payload = _payload_of(row)
        opts = _clean_options(json.loads(row['style_config'] or '{}') if row['style_config'] else {})
        try:
            png = render_png(payload, os_join_safe(opts))
            data_uri = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
        except Exception:
            data_uri = ''

        c.execute('SELECT * FROM code_content WHERE qrcode_id=?', (qid,))
        content = c.fetchone()
        draft = json.loads(content['draft_json']) if content and content['draft_json'] else []
        published = json.loads(content['blocks_json']) if content and content['blocks_json'] else []
        c.execute('''SELECT id, kind, title, detail, actor_name, created_at FROM code_events
                     WHERE qrcode_id=? ORDER BY created_at DESC, id DESC LIMIT 50''', (qid,))
        events = [dict(r) for r in c.fetchall()]
        statuses = _statuses(conn, org_id)
        c.execute('''SELECT f.id, f.form_name FROM code_forms cf JOIN forms f ON f.id=cf.form_id
                     WHERE cf.qrcode_id=? AND COALESCE(f.is_deleted,0)=0''', (qid,))
        linked_forms = [dict(r) for r in c.fetchall()]

    return jsonify({
        'code': {
            'id': row['id'], 'title': row['title'], 'short_code': row['uuid_short'],
            'kind': 'dynamic' if row['dynamic_link_id'] else 'static',
            'type': _type_of(row), 'payload': payload,
            'scan_count': row['scan_count'] or 0,
            'status': _status_name(row['current_status']),
            'created_at': row['created_at'], 'updated_at': row['updated_at'],
        },
        'qr_data_uri': data_uri,
        'draft': draft, 'published': published,
        'events': events, 'statuses': statuses, 'forms': linked_forms,
    })


def os_join_safe(opts):
    """render_png 需要完整默认选项，这里补齐必要字段。"""
    base = {
        'error_correction': 'M', 'fill_color': '#000000', 'back_color': '#FFFFFF',
        'style': 'square', 'size': 300,
    }
    base.update(opts or {})
    return base


@product_bp.route('/api/product/codes/<int:qid>', methods=['PUT'])
@login_required
def api_update_code(qid):
    if not _can_write():
        return _err('当前角色没有修改权限', 403)
    org_id = _org()
    data = request.get_json(silent=True) or {}
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM qrcodes WHERE id=? AND org_id=?', (qid, org_id))
        row = c.fetchone()
        if not row:
            return _err('二维码不存在', 404)
        title = (data.get('title') or row['title']).strip()
        c.execute('UPDATE qrcodes SET title=?, updated_at=CURRENT_TIMESTAMP WHERE id=?', (title, qid))

        # 表单关联（多对多，整体替换）
        if 'form_ids' in data:
            ids = data.get('form_ids') or []
            if not isinstance(ids, list):
                return _err('form_ids 必须是数组')
            c.execute('DELETE FROM code_forms WHERE qrcode_id=?', (qid,))
            for fid in ids:
                try:
                    fid = int(fid)
                except (TypeError, ValueError):
                    continue
                c.execute('SELECT id FROM forms WHERE id=? AND org_id=?', (fid, org_id))
                if c.fetchone():
                    c.execute('INSERT OR IGNORE INTO code_forms (qrcode_id, form_id) VALUES (?,?)', (qid, fid))

        # 活码目标地址可修改，二维码图案保持不变
        if 'target_url' in data and row['dynamic_link_id']:
            target = (data.get('target_url') or '').strip()
            if target:
                c.execute('UPDATE dynamic_links SET target_url=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',
                          (target, row['dynamic_link_id']))
                c.execute('UPDATE qrcodes SET content_json=? WHERE id=?',
                          (json.dumps({'type': 'page', 'payload': target, 'url': target}, ensure_ascii=False), qid))
                _add_event(c, qid, org_id, 'content_edit', '修改活码目标地址', target)
        _add_event(c, qid, org_id, 'manage', '更新二维码信息', title)
        conn.commit()
    return jsonify({'success': True})


@product_bp.route('/api/product/codes/<int:qid>', methods=['DELETE'])
@login_required
def api_delete_code(qid):
    if not _can_write():
        return _err('当前角色没有删除权限', 403)
    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id FROM qrcodes WHERE id=? AND org_id=?', (qid, org_id))
        if not c.fetchone():
            return _err('二维码不存在', 404)
        c.execute('UPDATE qrcodes SET is_deleted=1, deleted_at=CURRENT_TIMESTAMP, deleted_by=? WHERE id=?',
                  (_uid(), qid))
        _add_event(c, qid, org_id, 'manage', '删除二维码')
        conn.commit()
    return jsonify({'success': True})


@product_bp.route('/api/product/codes/<int:qid>/restore', methods=['POST'])
@login_required
def api_restore_code(qid):
    if not _can_write():
        return _err('当前角色没有权限', 403)
    with get_db() as conn:
        c = conn.cursor()
        c.execute('UPDATE qrcodes SET is_deleted=0, deleted_at=NULL, deleted_by=NULL WHERE id=? AND org_id=?',
                  (qid, _org()))
        conn.commit()
    return jsonify({'success': True})


# ---------------------------------------------------------------- 内容模块（活码编辑器）

@product_bp.route('/api/product/codes/<int:qid>/content')
@login_required
def api_get_content(qid):
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id FROM qrcodes WHERE id=? AND org_id=?', (qid, _org()))
        if not c.fetchone():
            return _err('二维码不存在', 404)
        c.execute('SELECT * FROM code_content WHERE qrcode_id=?', (qid,))
        row = c.fetchone()
    return jsonify({
        'draft': json.loads(row['draft_json']) if row and row['draft_json'] else [],
        'published': json.loads(row['blocks_json']) if row and row['blocks_json'] else [],
        'published_at': row['published_at'] if row else None,
    })


@product_bp.route('/api/product/codes/<int:qid>/content', methods=['PUT'])
@login_required
def api_save_content(qid):
    if not _can_write():
        return _err('当前角色没有编辑权限', 403)
    data = request.get_json(silent=True) or {}
    try:
        blocks = _clean_blocks(data.get('blocks'))
    except ValueError as e:
        return _err(str(e))
    publish = bool(data.get('publish'))
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id FROM qrcodes WHERE id=? AND org_id=?', (qid, _org()))
        if not c.fetchone():
            return _err('二维码不存在', 404)
        if publish:
            c.execute(
                '''INSERT INTO code_content (qrcode_id, draft_json, blocks_json, published_at, updated_by)
                   VALUES (?,?,?,CURRENT_TIMESTAMP,?)
                   ON CONFLICT(qrcode_id) DO UPDATE SET
                     draft_json=excluded.draft_json, blocks_json=excluded.blocks_json,
                     published_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP, updated_by=excluded.updated_by''',
                (qid, json.dumps(blocks, ensure_ascii=False), json.dumps(blocks, ensure_ascii=False), _uid()),
            )
            _add_event(c, qid, _org(), 'content_edit', '发布内容', f'{len(blocks)} 个模块')
        else:
            c.execute(
                '''INSERT INTO code_content (qrcode_id, draft_json, updated_by)
                   VALUES (?,?,?)
                   ON CONFLICT(qrcode_id) DO UPDATE SET
                     draft_json=excluded.draft_json, updated_at=CURRENT_TIMESTAMP, updated_by=excluded.updated_by''',
                (qid, json.dumps(blocks, ensure_ascii=False), _uid()),
            )
            _add_event(c, qid, _org(), 'content_edit', '保存草稿', f'{len(blocks)} 个模块')
        conn.commit()
    return jsonify({'success': True, 'published': publish, 'count': len(blocks)})


@product_bp.route('/api/product/codes/<int:qid>/status', methods=['POST'])
@login_required
def api_set_status(qid):
    if not _can_write():
        return _err('当前角色没有状态修改权限', 403)
    data = request.get_json(silent=True) or {}
    status = (data.get('status') or '').strip()
    if not status:
        return _err('状态不能为空')
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id FROM qrcodes WHERE id=? AND org_id=?', (qid, _org()))
        if not c.fetchone():
            return _err('二维码不存在', 404)
        c.execute('SELECT name FROM code_statuses WHERE org_id=? AND name=?', (_org(), status))
        if not c.fetchone():
            return _err('状态不存在，请先在状态管理中创建', 400)
        c.execute('UPDATE qrcodes SET current_status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?', (status, qid))
        _add_event(c, qid, _org(), 'status', f'状态更新为 {status}')
        conn.commit()
    return jsonify({'success': True, 'status': status})


@product_bp.route('/api/product/statuses', methods=['GET', 'POST'])
@login_required
def api_statuses():
    org_id = _org()
    if request.method == 'POST':
        if not _can_write():
            return _err('当前角色没有权限', 403)
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        color = (data.get('color') or '#737373').strip()
        if not name:
            return _err('状态名称不能为空')
        if len(name) > 20:
            return _err('状态名称过长')
        with get_db() as conn:
            c = conn.cursor()
            try:
                c.execute('INSERT INTO code_statuses (org_id, name, color) VALUES (?,?,?)', (org_id, name, color))
            except Exception:
                return _err('状态已存在')
            conn.commit()
        return jsonify({'success': True})
    with get_db() as conn:
        return jsonify({'statuses': _statuses(conn, org_id)})


@product_bp.route('/api/product/statuses/<int:sid>', methods=['DELETE'])
@login_required
def api_delete_status(sid):
    if not _can_write():
        return _err('当前角色没有权限', 403)
    with get_db() as conn:
        c = conn.cursor()
        c.execute('DELETE FROM code_statuses WHERE id=? AND org_id=?', (sid, _org()))
        conn.commit()
    return jsonify({'success': True})


@product_bp.route('/api/product/codes/<int:qid>/timeline')
@login_required
def api_timeline(qid):
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id FROM qrcodes WHERE id=? AND org_id=?', (qid, _org()))
        if not c.fetchone():
            return _err('二维码不存在', 404)
        c.execute('''SELECT id, kind, title, detail, actor_name, created_at FROM code_events
                     WHERE qrcode_id=? ORDER BY created_at DESC, id DESC LIMIT 100''', (qid,))
        items = [dict(r) for r in c.fetchall()]
    return jsonify({'items': items})


# ---------------------------------------------------------------- 表单

@product_bp.route('/api/product/forms', methods=['GET', 'POST'])
@login_required
def api_forms():
    org_id = _org()
    if request.method == 'POST':
        if not _can_write():
            return _err('当前角色没有创建权限', 403)
        data = request.get_json(silent=True) or {}
        name = (data.get('form_name') or '').strip()
        fields = data.get('fields') or []
        if not name:
            return _err('表单名称不能为空')
        if not isinstance(fields, list) or not fields:
            return _err('至少需要一个字段')
        if len(fields) > 50:
            return _err('字段最多 50 个')
        cleaned = []
        for i, f in enumerate(fields):
            if not isinstance(f, dict):
                return _err('字段格式不正确')
            label = (f.get('label') or '').strip()
            if not label:
                return _err('字段标题不能为空')
            cleaned.append({
                'key': str(f.get('key') or f'f{i + 1}'),
                'label': label,
                'type': str(f.get('type') or 'text'),
                'required': bool(f.get('required')),
                'placeholder': str(f.get('placeholder') or ''),
                'options': f.get('options') or [],
                'default': f.get('default') or '',
                'show_if': f.get('show_if') or None,
                'accept': [str(x).lower().lstrip('.') for x in (f.get('accept') or [])],
                'max_files': int(f.get('max_files') or 0) or None,
                'max_size_mb': float(f.get('max_size_mb') or 0) or None,
            })
        schema = {'fields': cleaned, 'success_text': (data.get('success_text') or '提交成功').strip()}
        with get_db() as conn:
            c = conn.cursor()
            c.execute('INSERT INTO forms (org_id, form_name, schema_json) VALUES (?,?,?)',
                      (org_id, name, json.dumps(schema, ensure_ascii=False)))
            fid = c.lastrowid
            conn.commit()
        return jsonify({'success': True, 'id': fid})

    with get_db() as conn:
        c = conn.cursor()
        c.execute('''SELECT f.id, f.form_name, f.schema_json,
                            (SELECT COUNT(*) FROM form_submissions s WHERE s.form_id=f.id) AS submissions
                     FROM forms f WHERE f.org_id=? AND COALESCE(f.is_deleted,0)=0
                     ORDER BY f.id DESC''', (org_id,))
        items = []
        for r in c.fetchall():
            try:
                schema = json.loads(r['schema_json'] or '{}')
            except Exception:
                schema = {}
            items.append({
                'id': r['id'], 'name': r['form_name'],
                'field_count': len(schema.get('fields') or []),
                'submissions': r['submissions'],
                'fields': schema.get('fields') or [],
            })
    return jsonify({'items': items})


@product_bp.route('/api/product/forms/<int:fid>/submissions')
@login_required
def api_form_submissions(fid):
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id, form_name, schema_json FROM forms WHERE id=? AND org_id=?', (fid, _org()))
        form = c.fetchone()
        if not form:
            return _err('表单不存在', 404)
        c.execute('''SELECT s.id, s.qrcode_id, s.payload_data, s.created_at, s.gps_location,
                            q.title AS code_title
                     FROM form_submissions s LEFT JOIN qrcodes q ON q.id=s.qrcode_id
                     WHERE s.form_id=? ORDER BY s.created_at DESC LIMIT 200''', (fid,))
        rows = []
        for r in c.fetchall():
            try:
                payload = json.loads(r['payload_data'] or '{}')
            except Exception:
                payload = {}
            rows.append({
                'id': r['id'], 'qrcode_id': r['qrcode_id'], 'code_title': r['code_title'] or '',
                'payload': payload, 'created_at': r['created_at'], 'gps': r['gps_location'],
                'attachments': [],
            })
        ids = [r['id'] for r in rows]
        if ids:
            ph = ','.join('?' * len(ids))
            c.execute('SELECT id, submission_id, field_key, original_name, mime, ext, size, status,'
                      ' uploaded_at FROM upload_files WHERE submission_id IN (' + ph + ') ORDER BY id', ids)
            by_sub = {}
            for a in c.fetchall():
                by_sub.setdefault(a['submission_id'], []).append({
                    'id': a['id'], 'field_key': a['field_key'], 'name': a['original_name'],
                    'mime': a['mime'], 'ext': a['ext'], 'size': a['size'],
                    'status': a['status'], 'uploaded_at': a['uploaded_at'],
                    'download_url': '/api/form-uploads/%d/download' % a['id'],
                    'preview_url': '/api/form-uploads/%d/preview' % a['id'],
                    'is_image': a['ext'] in ('jpg', 'png', 'webp'),
                })
            for r in rows:
                r['attachments'] = by_sub.get(r['id'], [])
    return jsonify({'form': {'id': form['id'], 'name': form['form_name'],
                             'fields': _parse_fields(form['schema_json'])},
                    'items': rows})


# ---------------------------------------------------------------- 数据中心

@product_bp.route('/api/product/analytics')
@login_required
def api_analytics():
    org_id = _org()
    try:
        days = int(request.args.get('days', 7))
    except ValueError:
        days = 7
    days = min(90, max(1, days))
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=days - 1)).strftime('%Y-%m-%d 00:00:00')

    with get_db() as conn:
        c = conn.cursor()
        c.execute('''SELECT DATE(s.scan_time) AS d, COUNT(*) AS n
                     FROM scan_logs s JOIN qrcodes q ON q.id=s.qrcode_id
                     WHERE q.org_id=? AND s.scan_time >= ? GROUP BY d ORDER BY d''', (org_id, cutoff))
        trend_raw = {r['d']: r['n'] for r in c.fetchall()}
        start = datetime.datetime.now() - datetime.timedelta(days=days - 1)
        trend = []
        for i in range(days):
            day = (start + datetime.timedelta(days=i)).strftime('%Y-%m-%d')
            trend.append({'date': day, 'scans': trend_raw.get(day, 0)})

        c.execute('''SELECT q.id, q.title, q.scan_count, q.current_status
                     FROM qrcodes q WHERE q.org_id=? AND COALESCE(q.is_deleted,0)=0
                     ORDER BY COALESCE(q.scan_count,0) DESC LIMIT 10''', (org_id,))
        top_codes = [dict(r) for r in c.fetchall()]

        c.execute('''SELECT COALESCE(current_status,'normal') AS s, COUNT(*) AS n
                     FROM qrcodes WHERE org_id=? AND COALESCE(is_deleted,0)=0 GROUP BY s''', (org_id,))
        status_dist = [dict(r) for r in c.fetchall()]

        c.execute('''SELECT f.form_name, COUNT(s.id) AS n
                     FROM forms f LEFT JOIN form_submissions s ON s.form_id=f.id
                     WHERE f.org_id=? AND COALESCE(f.is_deleted,0)=0 GROUP BY f.id ORDER BY n DESC LIMIT 10''', (org_id,))
        form_stats = [dict(r) for r in c.fetchall()]

        c.execute('SELECT status, COUNT(*) AS n FROM workorders WHERE org_id=? GROUP BY status', (org_id,))
        workorder_stats = [dict(r) for r in c.fetchall()]

        c.execute("SELECT result, COUNT(*) AS n FROM inspection_records WHERE org_id=? GROUP BY result", (org_id,))
        inspection_stats = [dict(r) for r in c.fetchall()]

        c.execute('SELECT COUNT(*) AS n FROM scan_logs s JOIN qrcodes q ON q.id=s.qrcode_id WHERE q.org_id=? AND s.scan_time >= ?',
                  (org_id, cutoff))
        scans_in_range = c.fetchone()['n']
        c.execute('''SELECT COUNT(*) AS n FROM form_submissions s JOIN forms f ON f.id=s.form_id
                     WHERE f.org_id=? AND s.created_at >= ?''', (org_id, cutoff))
        submissions_in_range = c.fetchone()['n']

    return jsonify({
        'days': days,
        'totals': {'scans': scans_in_range, 'submissions': submissions_in_range},
        'trend': trend,
        'top_codes': top_codes,
        'status_dist': status_dist,
        'form_stats': form_stats,
        'workorder_stats': workorder_stats,
        'inspection_stats': inspection_stats,
    })


# ---------------------------------------------------------------- 业务管理

@product_bp.route('/api/product/business')
@login_required
def api_business():
    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT COUNT(*) AS n FROM assets WHERE org_id=?', (org_id,))
        assets = c.fetchone()['n']
        c.execute('SELECT status, COUNT(*) AS n FROM assets WHERE org_id=? GROUP BY status', (org_id,))
        asset_stats = [dict(r) for r in c.fetchall()]
        c.execute('SELECT COUNT(*) AS n FROM inspection_plans WHERE org_id=? AND COALESCE(is_deleted,0)=0', (org_id,))
        plans = c.fetchone()['n']
        c.execute('SELECT COUNT(*) AS n FROM inspection_records WHERE org_id=?', (org_id,))
        inspections = c.fetchone()['n']
        c.execute("SELECT status, COUNT(*) AS n FROM workorders WHERE org_id=? GROUP BY status", (org_id,))
        workorder_stats = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, title, status, priority, created_at FROM workorders
                     WHERE org_id=? ORDER BY created_at DESC LIMIT 10''', (org_id,))
        workorders = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, name, asset_code, status, location FROM assets
                     WHERE org_id=? ORDER BY id DESC LIMIT 10''', (org_id,))
        asset_rows = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, form_name FROM forms WHERE org_id=? AND COALESCE(is_deleted,0)=0
                     ORDER BY id DESC LIMIT 10''', (org_id,))
        forms = [dict(r) for r in c.fetchall()]

    return jsonify({
        'assets': asset_rows, 'asset_stats': asset_stats, 'asset_total': assets,
        'plans': plans, 'inspections': inspections,
        'workorders': workorders, 'workorder_stats': workorder_stats,
        'forms': forms,
    })


# ---------------------------------------------------------------- 团队

@product_bp.route('/api/product/team')
@login_required
def api_team():
    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id, username, email, role_type, is_active, created_at FROM users WHERE org_id=? ORDER BY id',
                  (org_id,))
        members = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, name, parent_id, node_type, depth FROM departments
                     WHERE org_id=? AND COALESCE(is_deleted,0)=0 ORDER BY depth, id''', (org_id,))
        departments = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT id, action, target_type, target_id, created_at FROM audit_logs
                     WHERE org_id=? ORDER BY created_at DESC LIMIT 30''', (org_id,))
        audit = [dict(r) for r in c.fetchall()]
        c.execute('SELECT id, name FROM organizations WHERE id=?', (org_id,))
        org = c.fetchone()
        c.execute('SELECT COUNT(*) AS n FROM notifications WHERE org_id=?', (org_id,))
        notifications = c.fetchone()['n']

    return jsonify({
        'members': members, 'departments': departments, 'audit': audit,
        'org': {'id': org['id'], 'name': org['name']} if org else None,
        'notifications': notifications,
        'roles': [
            {'key': 'super_admin', 'name': '超级管理员'},
            {'key': 'org_admin', 'name': '组织管理员'},
            {'key': 'editor', 'name': '编辑'},
            {'key': 'viewer', 'name': '查看者'},
        ],
    })


# ---------------------------------------------------------------- 标签打印

@product_bp.route('/api/product/labels/pdf', methods=['POST'])
@login_required
def api_labels_pdf():
    from PIL import Image, ImageDraw, ImageFont

    data = request.get_json(silent=True) or {}
    ids = data.get('code_ids') or []
    layout = data.get('layout') or {}
    if not isinstance(ids, list) or not ids:
        return _err('请选择要打印的二维码')

    paper_w = float(layout.get('paper_w') or 210)   # mm
    paper_h = float(layout.get('paper_h') or 297)
    margin = float(layout.get('margin') or 10)
    gap_x = float(layout.get('gap_x') or 4)
    gap_y = float(layout.get('gap_y') or 6)
    cols = int(layout.get('cols') or 3)
    qr_mm = float(layout.get('qr_mm') or 30)
    show_title = bool(layout.get('show_title', True))
    show_code = bool(layout.get('show_code', False))
    dpi = 300
    px = dpi / 25.4

    cols = max(1, min(cols, 8))
    cell_w = (paper_w - 2 * margin - (cols - 1) * gap_x) / cols
    cell_h = qr_mm + (10 if (show_title or show_code) else 0)
    rows = max(1, int((paper_h - 2 * margin) / (cell_h + gap_y)))

    def font(size_px):
        for path in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf',
                     'C:/Windows/Fonts/simsun.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
            try:
                return ImageFont.truetype(path, size_px)
            except Exception:
                continue
        return ImageFont.load_default()

    f_title = font(max(14, int(2.6 * px)))

    org_id = _org()
    with get_db() as conn:
        c = conn.cursor()
        placeholders = ','.join('?' * len(ids))
        c.execute(f'''SELECT id, title, uuid_short, content_json FROM qrcodes
                      WHERE org_id=? AND COALESCE(is_deleted,0)=0 AND id IN ({placeholders})''',
                  [org_id] + [int(i) for i in ids if str(i).isdigit()])
        rows_data = list(c.fetchall())

    if not rows_data:
        return _err('未找到可打印的二维码')

    pages = []
    page_img = None
    draw = None
    pos = 0
    for row in rows_data:
        payload = _payload_of(row)
        png = render_png(payload, {'error_correction': 'M', 'fill_color': '#000000',
                                   'back_color': '#FFFFFF', 'style': 'square',
                                   'size': max(120, int(qr_mm * px))})
        qr_img = Image.open(io.BytesIO(png)).convert('RGB')
        if pos % (cols * rows) == 0:
            page_img = Image.new('RGB', (int(paper_w * px), int(paper_h * px)), 'white')
            draw = ImageDraw.Draw(page_img)
            pages.append(page_img)
        idx = pos % (cols * rows)
        cx = idx % cols
        cy = idx // cols
        x = int((margin + cx * (cell_w + gap_x)) * px)
        y = int((margin + cy * (cell_h + gap_y)) * px)
        page_img.paste(qr_img, (x, y))
        text_y = y + qr_img.size[1] + int(1.2 * px)
        if show_title:
            t = (row['title'] or '')[:18]
            draw.text((x, text_y), t, fill='black', font=f_title)
            text_y += int(3.4 * px)
        if show_code:
            draw.text((x, text_y), row['uuid_short'] or '', fill='black', font=f_title)
        pos += 1

    buf = io.BytesIO()
    if len(pages) == 1:
        pages[0].save(buf, 'PDF', resolution=dpi)
    else:
        pages[0].save(buf, 'PDF', resolution=dpi, save_all=True, append_images=pages[1:])
    buf.seek(0)
    return send_file(buf, mimetype='application/pdf', as_attachment=True,
                     download_name='labels.pdf')


# ---------------------------------------------------------------- 批量生码

@product_bp.route('/api/product/batch/preview', methods=['POST'])
@login_required
def api_batch_preview():
    """按模板生成预览：只校验并返回前若干条，不落库。"""
    if not _can_write():
        return _err('当前角色没有生成权限', 403)
    data = request.get_json(silent=True) or {}
    kind = (data.get('kind') or 'static').lower()
    rows = data.get('rows') or []
    if not isinstance(rows, list) or not rows:
        return _err('请先导入数据')
    if len(rows) > 5000:
        return _err('单次最多 5000 条')
    seen = set()
    out = []
    errors = []
    for i, r in enumerate(rows):
        title = (r.get('title') or '').strip() if isinstance(r, dict) else ''
        if not title:
            errors.append({'row': i + 1, 'error': '标题为空'})
            continue
        key = title.lower()
        if key in seen:
            errors.append({'row': i + 1, 'error': f'重复编号: {title}'})
            continue
        seen.add(key)
        if len(out) < 20:
            out.append({'title': title, 'row': i + 1})
    return jsonify({'kind': kind, 'total': len(rows), 'valid': len(out), 'preview': out, 'errors': errors[:30]})


@product_bp.route('/api/product/batch/create', methods=['POST'])
@login_required
def api_batch_create():
    if not _can_write():
        return _err('当前角色没有生成权限', 403)
    data = request.get_json(silent=True) or {}
    kind = (data.get('kind') or 'static').lower()
    rows = data.get('rows') or []
    if not isinstance(rows, list) or not rows:
        return _err('请先导入数据')
    if len(rows) > 500:
        return _err('单次批量生成最多 500 条')
    org_id = _org()
    created = []
    errors = []
    with get_db() as conn:
        c = conn.cursor()
        for i, r in enumerate(rows):
            title = (r.get('title') or '').strip() if isinstance(r, dict) else ''
            if not title:
                errors.append({'row': i + 1, 'error': '标题为空'})
                continue
            if kind == 'dynamic':
                short_code = generate_short_code()
                target = _public_url(short_code)
                c.execute('''INSERT INTO dynamic_links (short_code, org_id, title, target_url, target_type, created_by)
                             VALUES (?,?,?,?,?,?)''', (short_code, org_id, title, target, 'page', _uid()))
                link_id = c.lastrowid
                c.execute('''INSERT INTO qrcodes (uuid_short, org_id, title, biz_type, content_json, style_config,
                                                  creator_id, dynamic_link_id) VALUES (?,?,?,?,?,?,?,?)''',
                          (short_code, org_id, title, 'page',
                           json.dumps({'type': 'page', 'payload': target, 'url': target}, ensure_ascii=False),
                           json.dumps(_clean_options(data.get('options')), ensure_ascii=False), _uid(), link_id))
                qid = c.lastrowid
                c.execute('UPDATE dynamic_links SET qrcode_id=? WHERE id=?', (qid, link_id))
            else:
                qtype = (data.get('type') or 'text').strip()
                field_key = (data.get('field') or 'text').strip()
                builder = registry.get(qtype) or registry.get('text')
                try:
                    cleaned = builder.validate({field_key: title})
                    payload = builder.build_payload(cleaned)
                except QRValidationError as e:
                    errors.append({'row': i + 1, 'error': str(e)})
                    continue
                uuid_short = generate_short_uuid(8)
                c.execute('''INSERT INTO qrcodes (uuid_short, org_id, title, biz_type, content_json,
                                                  style_config, creator_id) VALUES (?,?,?,?,?,?,?)''',
                          (uuid_short, org_id, title, 'static',
                           json.dumps({'kind': 'static', 'type': qtype, 'fields': cleaned, 'payload': payload},
                                      ensure_ascii=False),
                           json.dumps(_clean_options(data.get('options')), ensure_ascii=False), _uid()))
                qid = c.lastrowid
            _add_event(c, qid, org_id, 'create', '批量生成', title)
            created.append({'id': qid, 'title': title})
        conn.commit()
    log_action('batch_create_codes', 'qrcode', None, {'count': len(created)})
    return jsonify({'success': True, 'created': created, 'errors': errors})


# ---------------------------------------------------------------- 公开扫码端 API

@product_bp.route('/api/product/public/<short_code>')
def api_public_code(short_code):
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT * FROM qrcodes WHERE uuid_short=? AND COALESCE(is_deleted,0)=0', (short_code,))
        row = c.fetchone()
        if not row:
            return _err('二维码不存在或已删除', 404)
        c.execute('SELECT * FROM code_content WHERE qrcode_id=?', (row['id'],))
        content = c.fetchone()
        blocks = json.loads(content['blocks_json']) if content and content['blocks_json'] else []
        if not blocks:
            blocks = [
                {'id': 'b1', 'kind': 'title', 'data': {'text': row['title'] or ''}},
                {'id': 'b2', 'kind': 'text', 'data': {'text': _payload_of(row)}},
            ]
        c.execute('''SELECT f.id, f.form_name, f.schema_json FROM code_forms cf
                     JOIN forms f ON f.id=cf.form_id
                     WHERE cf.qrcode_id=? AND COALESCE(f.is_deleted,0)=0''', (row['id'],))
        forms = [{'id': r['id'], 'name': r['form_name'], 'fields': _parse_fields(r['schema_json'])}
                 for r in c.fetchall()]
        c.execute('SELECT name, color FROM code_statuses WHERE org_id=? ORDER BY sort_order, id', (row['org_id'],))
        statuses = [dict(r) for r in c.fetchall()]
        c.execute('''SELECT kind, title, detail, created_at FROM code_events
                     WHERE qrcode_id=? ORDER BY created_at DESC, id DESC LIMIT 20''', (row['id'],))
        timeline = [dict(r) for r in c.fetchall()]

    return jsonify({
        'title': row['title'], 'status': _status_name(row['current_status']),
        'statuses': statuses, 'blocks': blocks, 'forms': forms, 'timeline': timeline,
        'updated_at': row['updated_at'],
    })


@product_bp.route('/api/product/public/<short_code>/submit', methods=['POST'])
def api_public_submit(short_code):
    from routes.uploads import verify_uploads, field_limits

    data = request.get_json(silent=True) or {}
    form_id = data.get('form_id')
    values = data.get('values') or {}
    gps = data.get('gps')
    if not isinstance(values, dict):
        return _err('提交内容格式不正确')
    now_s = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT id, org_id FROM qrcodes WHERE uuid_short=? AND COALESCE(is_deleted,0)=0', (short_code,))
        code = c.fetchone()
        if not code:
            return _err('二维码不存在或已删除', 404)
        c.execute('''SELECT f.id, f.schema_json FROM code_forms cf JOIN forms f ON f.id=cf.form_id
                     WHERE cf.qrcode_id=? AND f.id=?''', (code['id'], form_id))
        form = c.fetchone()
        if not form:
            return _err('表单未关联到当前二维码', 400)
        fields = _parse_fields(form['schema_json'])
        file_fields = {str(f.get('key')): f for f in fields
                       if str(f.get('type')) in ('image', 'file', 'camera')}

        payload = {}
        missing = []
        for f in fields:
            key = str(f.get('key'))
            if key in file_fields:
                continue
            v = values.get(key)
            if f.get('required') and v in (None, '', []):
                missing.append(f.get('label') or key)
            payload[key] = v
        if missing:
            return _err('请填写必填项: ' + '、'.join(missing), 400)

        resolved = {}
        try:
            for key, field in file_fields.items():
                docs = values.get(key)
                if docs in (None, '', []):
                    docs = []
                elif not isinstance(docs, list):
                    docs = [docs]
                if not docs:
                    if field.get('required'):
                        raise ValueError('请上传「%s」' % (field.get('label') or key))
                    resolved[key] = []
                    continue
                resolved[key] = verify_uploads(c, docs, code, form, key,
                                               field_limits(field), now_s)
            for key, rows in resolved.items():
                payload[key] = [{'upload_id': r['id'], 'name': r['original_name'],
                                 'size': r['size'], 'mime': r['mime'], 'ext': r['ext']}
                                for r in rows]
            c.execute('''INSERT INTO form_submissions (form_id, qrcode_id, payload_data, gps_location)
                         VALUES (?,?,?,?)''',
                      (form['id'], code['id'], json.dumps(payload, ensure_ascii=False), gps))
            sid = c.lastrowid
            for key, rows in resolved.items():
                for r in rows:
                    c.execute('''INSERT INTO form_submission_files (submission_id, upload_id, form_id, field_key)
                                 VALUES (?,?,?,?)''', (sid, r['id'], form['id'], key))
                    c.execute("UPDATE upload_files SET status='attached', submission_id=?, "
                              "attached_at=CURRENT_TIMESTAMP WHERE id=? AND status='temporary'",
                              (sid, r['id']))
            _add_event(c, code['id'], code['org_id'], 'form_submit', '收到表单提交',
                       '%d 个字段，%d 个附件' % (len(payload), sum(len(v) for v in resolved.values())))
            conn.commit()
        except ValueError as e:
            conn.rollback()
            return _err(str(e), 400)
        except Exception as e:
            conn.rollback()
            log.exception('表单提交失败: %s', e)
            return _err('提交失败，请稍后重试', 500)
    return jsonify({'success': True, 'id': sid})


@product_bp.route('/api/product/session')
def api_session():
    """当前会话信息（顶栏显示用，未登录返回 null 字段）。"""
    return jsonify({
        'username': session.get('username'),
        'role': session.get('role'),
        'org_id': session.get('org_id'),
    })
