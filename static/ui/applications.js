(function () {
  var el = UI.el;
  var state = { tab: 'editor', codeId: null, blocks: [], publishedAt: null, formFields: [] };

  var FIELD_TYPES = [
    ['text', '单行文本'], ['textarea', '多行文本'], ['number', '数字'], ['radio', '单选'],
    ['checkbox', '多选'], ['select', '下拉选择'], ['date', '日期'], ['time', '时间'],
    ['datetime', '日期时间'], ['image', '图片上传'], ['file', '文件上传'], ['camera', '拍照'],
    ['phone', '手机号码'], ['email', '邮箱'], ['location', '地理位置'], ['signature', '手写签名']
  ];

  var KIND_LABEL = {
    title: '标题', text: '段落', image: '图片', video: '视频', file: '文件', link: '外部链接',
    table: '表格', divider: '分隔线', toc: '目录', contact: '联系方式', form: '表单',
    status: '状态', actions: '操作面板'
  };

  var KIND_DATA = {
    title: { text: '' }, text: { text: '' }, image: { src: '', caption: '' }, video: { src: '' },
    file: { name: '', url: '' }, link: { text: '', url: '' }, table: { rows: '' },
    divider: {}, toc: {}, contact: { name: '', phone: '', email: '' }, form: {}, status: {},
    actions: { text: '', url: '' }
  };

  function codeQuery() { return (state.codeId ? '?code=' + state.codeId : ''); }

  /* ---------- 内容编辑器 ---------- */
  function renderEditor() {
    var p = el('panel');
    var palette = Object.keys(KIND_LABEL).map(function (k) {
      return '<button class="btn btn-sm" data-add="' + k + '">' + KIND_LABEL[k] + '</button>';
    }).join(' ');
    p.innerHTML =
      '<div class="card"><div class="between"><div class="card-title">内容模块</div>' +
      '<div class="row"><button class="btn btn-sm" id="save-draft">保存草稿</button>' +
      '<button class="btn btn-sm btn-primary" id="publish">发布</button></div></div>' +
      (state.publishedAt ? '<div class="muted" style="margin-bottom:8px">上次发布：' + UI.esc(UI.time(state.publishedAt)) + '</div>' : '') +
      '<div class="row" style="margin-bottom:16px">' + palette + '</div>' +
      '<div id="blocks"></div></div>';
    renderBlocks();

    p.querySelectorAll('[data-add]').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.getAttribute('data-add');
        state.blocks.push({ id: 'b' + Date.now(), kind: k, data: JSON.parse(JSON.stringify(KIND_DATA[k] || {})) });
        renderBlocks();
      });
    });
    el('save-draft').addEventListener('click', function () { saveContent(false); });
    el('publish').addEventListener('click', function () { saveContent(true); });
  }

  function blockFields(b) {
    var keys = Object.keys(b.data);
    if (!keys.length) return '<div class="muted">该模块无需配置</div>';
    var html = keys.map(function (k) {
      var isLong = (b.kind === 'text' || b.kind === 'table' || k === 'caption');
      return '<div class="field"><label>' + k + '</label>' +
        (isLong
          ? '<textarea class="textarea" data-bi="' + b.__i + '" data-bk="' + k + '">' + UI.esc(b.data[k] || '') + '</textarea>'
          : '<input class="input" data-bi="' + b.__i + '" data-bk="' + k + '" value="' + UI.esc(b.data[k] || '') + '">') +
        '</div>';
    }).join('');
    if (b.kind === 'image') {
      html += '<div class="field"><label>本地上传（上传后自动填充图片地址）</label>' +
        '<input type="file" accept="image/*" data-upimg="' + b.__i + '"></div>';
    }
    return html;
  }

  function renderBlocks() {
    var host = el('blocks');
    if (!host) return;
    if (!state.blocks.length) {
      host.innerHTML = UI.empty('内容为空', '从上方添加内容模块，例如标题、段落、图片或表单。', '');
      return;
    }
    state.blocks.forEach(function (b, i) { b.__i = i; });
    host.innerHTML = state.blocks.map(function (b, i) {
      return '<div class="card" style="padding:16px;margin-bottom:12px">' +
        '<div class="between"><strong>' + (KIND_LABEL[b.kind] || b.kind) + '</strong>' +
        '<span class="row">' +
        '<button class="btn btn-sm" data-move="up" data-i="' + i + '">上移</button>' +
        '<button class="btn btn-sm" data-move="down" data-i="' + i + '">下移</button>' +
        '<button class="btn btn-sm btn-danger" data-remove="' + i + '">删除</button>' +
        '</span></div>' +
        '<div class="grid" style="gap:10px;margin-top:10px">' + blockFields(b) + '</div>' +
        '</div>';
    }).join('');

    host.querySelectorAll('[data-bk]').forEach(function (input) {
      input.addEventListener('input', function () {
        var i = parseInt(input.getAttribute('data-bi'), 10);
        state.blocks[i].data[input.getAttribute('data-bk')] = input.value;
      });
    });

    host.querySelectorAll('[data-upimg]').forEach(function (input) {
      input.addEventListener('change', function () {
        var i = parseInt(input.getAttribute('data-upimg'), 10);
        var file = input.files && input.files[0];
        if (!file) return;
        var label = input.closest('.field').querySelector('label');
        label.textContent = '上传中…';
        var fd = new FormData();
        fd.append('file', file);
        fetch('/api/upload', { method: 'POST', body: fd })
          .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
          .then(function (res) {
            if (!res.ok || !res.j.success) throw new Error(res.j.error || '上传失败');
            state.blocks[i].data.src = res.j.url;
            UI.toast('图片已上传');
            renderBlocks();
          })
          .catch(function (e) {
            label.textContent = '本地上传（上传后自动填充图片地址）';
            UI.toast(e.message || '上传失败', 'err');
          });
      });
    });
    host.querySelectorAll('[data-remove]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.blocks.splice(parseInt(btn.getAttribute('data-remove'), 10), 1);
        renderBlocks();
      });
    });
    host.querySelectorAll('[data-move]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var i = parseInt(btn.getAttribute('data-i'), 10);
        var j = btn.getAttribute('data-move') === 'up' ? i - 1 : i + 1;
        if (j < 0 || j >= state.blocks.length) return;
        var tmp = state.blocks[i];
        state.blocks[i] = state.blocks[j];
        state.blocks[j] = tmp;
        renderBlocks();
      });
    });
  }

  function saveContent(publish) {
    if (!state.codeId) { UI.toast('请先选择二维码', 'err'); return; }
    var blocks = state.blocks.map(function (b) { return { id: b.id, kind: b.kind, data: b.data }; });
    UI.api('/api/product/codes/' + state.codeId + '/content', {
      method: 'PUT', body: { blocks: blocks, publish: !!publish }
    }).then(function (r) {
      UI.toast(publish ? '已发布，扫码页立即生效' : '草稿已保存');
      if (publish) state.publishedAt = new Date().toISOString();
    }).catch(function (e) { UI.toast(e.message, 'err'); });
  }

  /* 附件单元格：显示原始名称、大小与下载 / 预览入口 */
  function fileCell(list) {
    return list.map(function (it) {
      if (!it || !it.upload_id) return UI.esc(typeof it === 'string' ? it : JSON.stringify(it));
      var links = '<a class="link" href="/api/form-uploads/' + it.upload_id + '/download">下载</a>';
      if (it.ext === 'jpg' || it.ext === 'png' || it.ext === 'webp') {
        links += ' <a class="link" href="/api/form-uploads/' + it.upload_id + '/preview" target="_blank" rel="noopener">预览</a>';
      }
      var kb = Math.max(1, Math.round((it.size || 0) / 1024));
      return '<div>' + UI.esc(it.name || '') + ' <span class="muted">' + kb + ' KB</span> ' + links + '</div>';
    }).join('');
  }

  /* ---------- 表单 ---------- */
  function renderForms() {
    var p = el('panel');
    p.innerHTML = '<div class="card"><div class="between"><div class="card-title">表单</div>' +
      '<button class="btn btn-sm btn-primary" id="new-form">新建表单</button></div>' +
      '<div id="form-list"><div class="muted">加载中…</div></div></div>';
    el('new-form').addEventListener('click', renderFormBuilder);
    UI.api('/api/product/forms').then(function (d) {
      var items = d.items || [];
      if (!items.length) {
        el('form-list').innerHTML = UI.empty('还没有表单', '创建表单后，可以把它关联到二维码，扫码者提交的数据会沉淀在数据中心。',
          '<button class="btn btn-primary" id="f-empty">新建表单</button>');
        el('f-empty').addEventListener('click', renderFormBuilder);
        return;
      }
      el('form-list').innerHTML = '<div class="table-wrap"><table class="table"><thead><tr>' +
        '<th>表单名称</th><th class="num">字段</th><th class="num">提交</th><th class="actions">操作</th></tr></thead><tbody>' +
        items.map(function (f) {
          return '<tr><td>' + UI.esc(f.name) + '</td><td class="num">' + f.field_count +
            '</td><td class="num">' + f.submissions + '</td>' +
            '<td class="actions"><button class="btn btn-sm" data-sub="' + f.id + '">提交记录</button></td></tr>';
        }).join('') + '</tbody></table></div>';

      el('form-list').querySelectorAll('[data-sub]').forEach(function (b) {
        b.addEventListener('click', function () {
          var fid = b.getAttribute('data-sub');
          var dr = UI.drawer('表单提交记录');
          dr.body.innerHTML = '<div class="muted">加载中…</div>';
          UI.api('/api/product/forms/' + fid + '/submissions').then(function (res) {
            var fields = res.form.fields || [];
            var items = res.items || [];
            if (!items.length) { dr.body.innerHTML = '<div class="muted">暂无提交记录。</div>'; return; }
            dr.body.innerHTML = '<div class="table-wrap"><table class="table"><thead><tr><th>时间</th><th>二维码</th>' +
              fields.map(function (f) { return '<th>' + UI.esc(f.label) + '</th>'; }).join('') + '</tr></thead><tbody>' +
              items.map(function (s) {
                return '<tr><td>' + UI.esc(UI.time(s.created_at)) + '</td><td>' + UI.esc(s.code_title || '') + '</td>' +
                  fields.map(function (f) {
                    var v = s.payload ? s.payload[f.key] : '';
                    if (Array.isArray(v)) return '<td>' + fileCell(v) + '</td>';
                    return '<td>' + UI.esc(v === undefined || v === null ? '' : v) + '</td>';
                  }).join('') + '</tr>';
              }).join('') + '</tbody></table></div>';
          }).catch(function (e) { dr.body.innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>'; });
        });
      });
    }).catch(function (e) { el('form-list').innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>'; });
  }

  function fieldRowHtml(i) {
    return '<div class="row" data-row="' + i + '" style="gap:8px;margin-bottom:8px">' +
      '<input class="input" data-k="label" placeholder="字段标题" style="max-width:180px" value="' + UI.esc(state.formFields[i].label || '') + '">' +
      '<select class="select" data-k="type" style="max-width:120px">' +
      FIELD_TYPES.map(function (t) { return '<option value="' + t[0] + '"' + (state.formFields[i].type === t[0] ? ' selected' : '') + '>' + t[1] + '</option>'; }).join('') +
      '</select>' +
      '<label class="row" style="gap:4px"><input type="checkbox" data-k="required"' + (state.formFields[i].required ? ' checked' : '') + '> 必填</label>' +
      '<input class="input" data-k="options" placeholder="选项，逗号分隔（选择类字段）" style="max-width:200px" value="' + UI.esc((state.formFields[i].options || []).join(',')) + '">' +
      '<button class="btn btn-sm btn-danger" data-del="' + i + '">删除</button></div>';
  }

  function renderFormBuilder() {
    state.formFields = [{ label: '', type: 'text', required: false, options: '' }];
    var ov = UI.modal({
      title: '新建表单',
      bodyHtml:
        '<div class="field" style="margin-bottom:12px"><label>表单名称</label><input class="input" id="fm-name"></div>' +
        '<div id="fm-fields"></div>' +
        '<button class="btn btn-sm" id="fm-add">添加字段</button>',
      okText: '创建',
      onOk: function (ov2) {
        var name = ov2.querySelector('#fm-name').value.trim();
        var rows = [];
        ov2.querySelectorAll('#fm-fields [data-row]').forEach(function (r) {
          var label = r.querySelector('[data-k="label"]').value.trim();
          if (!label) return;
          var rawOpts = (r.querySelector('[data-k="options"]').value || '').trim();
          rows.push({
            label: label, type: r.querySelector('[data-k="type"]').value,
            required: r.querySelector('[data-k="required"]').checked, key: 'f' + (rows.length + 1),
            options: rawOpts ? rawOpts.split(',').map(function (x) { return x.trim(); }).filter(Boolean) : []
          });
        });
        if (!name) { UI.toast('表单名称不能为空', 'err'); return false; }
        if (!rows.length) { UI.toast('至少添加一个字段', 'err'); return false; }
        UI.api('/api/product/forms', { method: 'POST', body: { form_name: name, fields: rows } }).then(function () {
          UI.toast('表单已创建');
          ov2.remove();
          renderForms();
        }).catch(function (e) { UI.toast(e.message, 'err'); });
        return false;
      }
    });
    function paint() {
      ov.querySelector('#fm-fields').innerHTML = state.formFields.map(function (f, i) { return fieldRowHtml(i); }).join('');
      ov.querySelectorAll('[data-k]').forEach(function (node) {
        node.addEventListener('input', function () {
          var row = node.closest('[data-row]');
          state.formFields[parseInt(row.getAttribute('data-row'), 10)][node.getAttribute('data-k')] =
            node.type === 'checkbox' ? node.checked : node.value;
        });
      });
      ov.querySelectorAll('[data-del]').forEach(function (b) {
        b.addEventListener('click', function () {
          state.formFields.splice(parseInt(b.getAttribute('data-del'), 10), 1);
          paint();
        });
      });
    }
    paint();
    ov.querySelector('#fm-add').addEventListener('click', function () {
      state.formFields.push({ label: '', type: 'text', required: false, options: '' });
      paint();
    });
  }

  /* ---------- 状态 ---------- */
  function renderStatuses() {
    var p = el('panel');
    p.innerHTML = '<div class="card"><div class="between"><div class="card-title">状态管理</div>' +
      '<button class="btn btn-sm btn-primary" id="new-status">新增状态</button></div>' +
      '<div id="status-list" class="muted">加载中…</div></div>';
    UI.api('/api/product/statuses').then(function (d) {
      var items = d.statuses || [];
      el('status-list').innerHTML = '<div class="table-wrap"><table class="table"><thead><tr><th>名称</th><th>颜色</th><th class="actions">操作</th></tr></thead><tbody>' +
        items.map(function (s) {
          return '<tr><td>' + UI.badge(s.name) + '</td><td class="mono">' + UI.esc(s.color) + '</td>' +
            '<td class="actions"><button class="btn btn-sm btn-danger" data-del-status="' + s.id + '">删除</button></td></tr>';
        }).join('') + '</tbody></table></div>';
      el('status-list').querySelectorAll('[data-del-status]').forEach(function (b) {
        b.addEventListener('click', function () {
          UI.confirm('删除状态不会修改已使用该状态的二维码，确定删除？').then(function (ok) {
            if (!ok) return;
            UI.api('/api/product/statuses/' + b.getAttribute('data-del-status'), { method: 'DELETE' })
              .then(function () { UI.toast('已删除'); renderStatuses(); })
              .catch(function (e) { UI.toast(e.message, 'err'); });
          });
        });
      });
    });
    el('new-status').addEventListener('click', function () {
      var ov = UI.modal({
        title: '新增状态',
        bodyHtml: '<div class="field" style="margin-bottom:12px"><label>状态名称</label><input class="input" id="st-name" placeholder="例如：待复核"></div>' +
          '<div class="field"><label>含义</label><select class="select" id="st-tone">' +
          '<option value="#2E7D32">正常 / 成功</option><option value="#B4690E">待处理 / 警告</option>' +
          '<option value="#B34A4A">故障 / 异常</option><option value="#0B7285">处理中</option>' +
          '<option value="#737373">已停用</option></select></div>',
        okText: '创建',
        onOk: function (ov2) {
          UI.api('/api/product/statuses', {
            method: 'POST',
            body: { name: ov2.querySelector('#st-name').value.trim(), color: ov2.querySelector('#st-tone').value }
          }).then(function () { UI.toast('已创建'); ov2.remove(); renderStatuses(); })
            .catch(function (e) { UI.toast(e.message, 'err'); });
          return false;
        }
      });
      return ov;
    });
  }

  /* ---------- 动态数据 ---------- */
  function renderTimeline() {
    var p = el('panel');
    if (!state.codeId) {
      p.innerHTML = UI.empty('先选择二维码', '在右上角选择一个二维码，查看它的动态记录。', '');
      return;
    }
    p.innerHTML = '<div class="card"><div class="card-title">动态数据</div><div id="tl" class="muted">加载中…</div></div>';
    UI.api('/api/product/codes/' + state.codeId + '/timeline').then(function (d) {
      var items = d.items || [];
      el('tl').innerHTML = items.length
        ? '<div class="timeline">' + items.map(function (ev) {
            return '<div class="timeline-item"><div class="t">' + UI.esc(ev.title || '') +
              (ev.detail ? ' · <span class="muted">' + UI.esc(ev.detail) + '</span>' : '') + '</div>' +
              '<div class="m">' + UI.esc(ev.actor_name || '系统') + ' · ' + UI.esc(UI.time(ev.created_at)) + '</div></div>';
          }).join('') + '</div>'
        : '<div class="muted">暂无动态记录。</div>';
    }).catch(function (e) { el('tl').innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>'; });
  }

  /* ---------- 切换 ---------- */
  function setTab(tab) {
    state.tab = tab;
    document.querySelectorAll('[data-tab]').forEach(function (b) {
      b.classList.toggle('btn-primary', b.getAttribute('data-tab') === tab);
    });
    if (tab === 'editor') loadEditor();
    if (tab === 'forms') renderForms();
    if (tab === 'statuses') renderStatuses();
    if (tab === 'timeline') renderTimeline();
  }

  function loadEditor() {
    if (!state.codeId) {
      el('panel').innerHTML = UI.empty('先选择二维码', '在右上角选择一个活码，再编辑它的展示内容。',
        '<a class="btn btn-primary" href="/codes">去创建二维码</a>');
      return;
    }
    UI.api('/api/product/codes/' + state.codeId + '/content').then(function (d) {
      state.blocks = (d.draft && d.draft.length ? d.draft : (d.published || [])).slice();
      state.publishedAt = d.published_at;
      renderEditor();
    }).catch(function (e) { el('panel').innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>'; });
  }

  document.querySelectorAll('[data-tab]').forEach(function (b) {
    b.addEventListener('click', function () { setTab(b.getAttribute('data-tab')); });
  });

  var params = new URLSearchParams(location.search);
  if (params.get('tab')) state.tab = params.get('tab');
  if (params.get('code')) state.codeId = parseInt(params.get('code'), 10);

  UI.api('/api/product/codes?size=100').then(function (d) {
    var items = d.items || [];
    var sel = el('code-select');
    if (!items.length) {
      sel.innerHTML = '<option value="">暂无二维码</option>';
    } else {
      sel.innerHTML = items.map(function (c) {
        return '<option value="' + c.id + '">' + UI.esc(c.title) + (c.kind === 'dynamic' ? '（活码）' : '') + '</option>';
      }).join('');
      if (state.codeId) sel.value = String(state.codeId);
      else state.codeId = parseInt(sel.value, 10);
    }
    sel.addEventListener('change', function () {
      state.codeId = parseInt(sel.value, 10);
      setTab(state.tab);
    });
    setTab(state.tab);
  }).catch(function (e) {
    el('panel').innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>';
  });
})();
