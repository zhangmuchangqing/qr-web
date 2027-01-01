(function () {
  var el = UI.el;
  var state = { page: 1, size: 20, kind: 'all', q: '', status: '', total: 0, statuses: [] };
  var types = [];

  function qs() {
    return '?kind=' + encodeURIComponent(state.kind) + '&q=' + encodeURIComponent(state.q) +
      '&status=' + encodeURIComponent(state.status) + '&page=' + state.page + '&size=' + state.size;
  }

  function renderList(d) {
    state.total = d.total || 0;
    if (d.statuses && d.statuses.length && !state.statuses.length) {
      state.statuses = d.statuses;
      el('status').innerHTML = '<option value="">全部状态</option>' +
        d.statuses.map(function (s) { return '<option value="' + UI.esc(s.name) + '">' + UI.esc(s.name) + '</option>'; }).join('');
    }
    var items = d.items || [];
    if (!items.length) {
      el('list').innerHTML = UI.empty('还没有二维码', '创建第一个二维码，或者用批量生码一次导入多个。',
        '<button class="btn btn-primary" id="empty-create">新建二维码</button>');
      var ec = el('empty-create');
      if (ec) ec.addEventListener('click', openCreate);
    } else {
      el('list').innerHTML =
        '<div class="table-wrap"><table class="table"><thead><tr>' +
        '<th>标题</th><th>类型</th><th class="num">扫码</th><th>状态</th><th>创建时间</th><th class="actions">操作</th>' +
        '</tr></thead><tbody>' + items.map(function (r) {
          return '<tr data-id="' + r.id + '">' +
            '<td>' + UI.esc(r.title) + '<div class="muted mono">' + UI.esc(r.short_code) + '</div></td>' +
            '<td>' + (r.kind === 'dynamic' ? '活码' : '静态码(' + UI.esc(r.type) + ')') + '</td>' +
            '<td class="num">' + (r.scan_count || 0) + '</td>' +
            '<td>' + UI.badge(r.status) + '</td>' +
            '<td>' + UI.esc(UI.time(r.created_at)) + '</td>' +
            '<td class="actions"><button class="btn btn-sm" data-act="detail">详情</button> ' +
            '<button class="btn btn-sm btn-danger" data-act="delete">删除</button></td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    var pages = Math.max(1, Math.ceil(state.total / state.size));
    el('pager-info').textContent = '共 ' + state.total + ' 条，第 ' + state.page + ' / ' + pages + ' 页';
    el('prev').disabled = state.page <= 1;
    el('next').disabled = state.page >= pages;
  }

  function load() {
    UI.api('/api/product/codes' + qs()).then(renderList).catch(function (e) { UI.toast(e.message, 'err'); });
  }

  /* ---------- 新建 ---------- */
  function fieldHtml(f) {
    if (f.type === 'bool') {
      return '<label class="row" style="gap:6px"><input type="checkbox" data-key="' + UI.esc(f.key) + '"> ' + UI.esc(f.label) + '</label>';
    }
    if (f.options && f.options.length) {
      return '<div class="field"><label>' + UI.esc(f.label) + '</label><select class="select" data-key="' + UI.esc(f.key) + '">' +
        f.options.map(function (o) { return '<option value="' + UI.esc(o) + '"' + (f.default === o ? ' selected' : '') + '>' + UI.esc(o) + '</option>'; }).join('') + '</select></div>';
    }
    return '<div class="field"><label>' + UI.esc(f.label) + (f.required ? ' *' : '') + '</label>' +
      '<input class="input" data-key="' + UI.esc(f.key) + '" placeholder="' + UI.esc(f.placeholder || '') + '" value="' + UI.esc(f.default || '') + '"></div>';
  }

  function renderFields(typeKey) {
    var t = types.filter(function (x) { return x.type === typeKey; })[0];
    var box = el('field-box');
    if (!box) return;
    box.innerHTML = t ? (t.fields || []).map(fieldHtml).join('') : '';
  }

  function collectFields() {
    var out = {};
    document.querySelectorAll('#field-box [data-key]').forEach(function (node) {
      var key = node.getAttribute('data-key');
      out[key] = node.type === 'checkbox' ? node.checked : node.value;
    });
    return out;
  }

  function openCreate() {
    var overlay = UI.modal({
      title: '新建二维码',
      bodyHtml:
        '<div class="field" style="margin-bottom:12px"><label>类型</label>' +
        '<select class="select" id="c-kind"><option value="static">静态码（内容固定）</option><option value="dynamic">活码（可修改内容）</option></select></div>' +
        '<div id="static-box">' +
        '<div class="field" style="margin-bottom:12px"><label>内容类型</label><select class="select" id="c-type">' +
        types.map(function (t) { return '<option value="' + UI.esc(t.type) + '">' + UI.esc(t.label || t.type) + '</option>'; }).join('') +
        '</select></div><div id="field-box" class="grid" style="gap:12px"></div></div>' +
        '<div class="field" style="margin-top:12px"><label>标题（留空自动使用内容）</label><input class="input" id="c-title"></div>',
      okText: '创建',
      onOk: function () {
        var kind = el('c-kind').value;
        var payload = { kind: kind, title: el('c-title').value };
        if (kind === 'static') {
          payload.type = el('c-type').value;
          payload.fields = collectFields();
        }
        UI.api('/api/product/codes', { method: 'POST', body: payload }).then(function (r) {
          UI.toast('创建成功');
          overlay.remove();
          load();
          if (r.id) openDetail(r.id);
        }).catch(function (e) { UI.toast(e.message, 'err'); });
        return false;
      }
    });
    renderFields(types.length ? types[0].type : '');
    overlay.querySelector('#c-type').addEventListener('change', function (e) { renderFields(e.target.value); });
    overlay.querySelector('#c-kind').addEventListener('change', function (e) {
      overlay.querySelector('#static-box').classList.toggle('hidden', e.target.value !== 'static');
    });
  }

  /* ---------- 详情抽屉 ---------- */
  function openDetail(id) {
    var d = UI.drawer('二维码详情');
    d.body.innerHTML = '<div class="muted">加载中…</div>';
    UI.api('/api/product/codes/' + id).then(function (data) {
      var c = data.code;
      var statusBtns = (data.statuses || []).map(function (s) {
        return '<button class="btn btn-sm" data-status="' + UI.esc(s.name) + '">' + UI.esc(s.name) + '</button>';
      }).join(' ');
      d.body.innerHTML =
        '<div class="row" style="align-items:flex-start;gap:20px">' +
        '<div>' + (data.qr_data_uri ? '<img src="' + data.qr_data_uri + '" width="140" height="140" alt="二维码">' : '<div class="muted">无预览</div>') + '</div>' +
        '<div style="flex:1;min-width:0">' +
        '<div style="font-weight:600">' + UI.esc(c.title) + '</div>' +
        '<div class="muted mono">' + UI.esc(c.short_code) + '</div>' +
        '<div class="row" style="margin-top:8px">' + UI.badge(c.status) +
        '<span class="muted">扫码 ' + (c.scan_count || 0) + ' 次</span></div>' +
        '<div class="mono" style="margin-top:8px;word-break:break-all">' + UI.esc(c.payload) + '</div>' +
        '</div></div>' +
        '<div class="card mt"><div class="card-title">状态</div><div class="row">' + statusBtns + '</div></div>' +
        '<div class="row mt"><a class="btn btn-sm" href="/applications?code=' + c.id + '">编辑内容</a>' +
        '<a class="btn btn-sm" href="/labels?code=' + c.id + '">打印标签</a>' +
        '<button class="btn btn-sm" data-act="rename">改标题</button></div>' +
        '<div class="card-title mt">动态记录</div>' +
        '<div class="timeline">' + ((data.events || []).map(function (ev) {
          return '<div class="timeline-item"><div class="t">' + UI.esc(ev.title || '') +
            (ev.detail ? ' · <span class="muted">' + UI.esc(ev.detail) + '</span>' : '') + '</div>' +
            '<div class="m">' + UI.esc(ev.actor_name || '系统') + ' · ' + UI.esc(UI.time(ev.created_at)) + '</div></div>';
        }).join('') || '<div class="muted">暂无记录</div>') + '</div>';

      d.body.querySelectorAll('[data-status]').forEach(function (b) {
        b.addEventListener('click', function () {
          UI.api('/api/product/codes/' + id + '/status', { method: 'POST', body: { status: b.getAttribute('data-status') } })
            .then(function () { UI.toast('状态已更新'); openDetail(id); d.close(); load(); })
            .catch(function (e) { UI.toast(e.message, 'err'); });
        });
      });
      var rename = d.body.querySelector('[data-act="rename"]');
      if (rename) rename.addEventListener('click', function () {
        UI.modal({
          title: '修改标题',
          bodyHtml: '<input class="input" id="rn-input" value="' + UI.esc(c.title) + '">',
          okText: '保存',
          onOk: function (ov) {
            UI.api('/api/product/codes/' + id, { method: 'PUT', body: { title: ov.querySelector('#rn-input').value } })
              .then(function () { UI.toast('已保存'); ov.remove(); d.close(); openDetail(id); load(); })
              .catch(function (e) { UI.toast(e.message, 'err'); });
            return false;
          }
        });
      });
    }).catch(function (e) {
      d.body.innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>';
    });
  }

  /* ---------- 事件 ---------- */
  el('btn-search').addEventListener('click', function () {
    state.q = el('q').value.trim();
    state.kind = el('kind').value;
    state.status = el('status').value;
    state.page = 1;
    load();
  });
  el('kind').addEventListener('change', function () { state.kind = el('kind').value; state.page = 1; load(); });
  el('status').addEventListener('change', function () { state.status = el('status').value; state.page = 1; load(); });
  el('btn-create').addEventListener('click', openCreate);
  el('prev').addEventListener('click', function () { if (state.page > 1) { state.page--; load(); } });
  el('next').addEventListener('click', function () { state.page++; load(); });

  el('list').addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-act]');
    if (!btn) return;
    var tr = e.target.closest('tr');
    if (!tr) return;
    var id = tr.getAttribute('data-id');
    if (btn.getAttribute('data-act') === 'detail') openDetail(id);
    if (btn.getAttribute('data-act') === 'delete') {
      UI.confirm('删除后可在回收站恢复，确定删除这个二维码吗？', '删除').then(function (ok) {
        if (!ok) return;
        UI.api('/api/product/codes/' + id, { method: 'DELETE' }).then(function () {
          UI.toast('已删除'); load();
        }).catch(function (err) { UI.toast(err.message, 'err'); });
      });
    }
  });

  UI.api('/api/qr/types').then(function (d) {
    types = d.types || [];
    load();
    var p = new URLSearchParams(location.search);
    if (p.get('new')) openCreate();
    if (p.get('code')) openDetail(p.get('code'));
  }).catch(function (e) {
    UI.toast(e.message, 'err');
    load();
  });
})();
