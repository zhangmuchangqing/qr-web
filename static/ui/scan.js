(function () {
  var root = document.getElementById('scan-root');
  var code = window.__SCAN_CODE__;
  if (!root || !code || !root.querySelector('.empty')) return;

  var uploads = {};   // formId:fieldKey -> [{name,size,state,error,id,token,file}]

  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtSize(n) {
    if (!n) return '0 KB';
    if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
    return Math.max(1, Math.round(n / 1024)) + ' KB';
  }

  function dotClass(name) {
    if (/正常|ok|normal/.test(name)) return 'var(--ok)';
    if (/故障|异常|停用/.test(name)) return 'var(--err)';
    if (/待/.test(name)) return 'var(--warn)';
    if (/维修|处理/.test(name)) return 'var(--info)';
    return 'var(--text3)';
  }

  function renderBlocks(blocks) {
    return (blocks || []).map(function (b) {
      var d = b.data || {};
      if (b.kind === 'title') return '<div class="block"><h1>' + esc(d.text) + '</h1></div>';
      if (b.kind === 'text') return '<div class="block"><p>' + esc(d.text) + '</p></div>';
      if (b.kind === 'image') return '<div class="block"><img src="' + esc(d.src) + '" alt="' + esc(d.caption || '') + '">' +
        (d.caption ? '<div class="cap">' + esc(d.caption) + '</div>' : '') + '</div>';
      if (b.kind === 'video') return '<div class="block"><video src="' + esc(d.src) + '" controls playsinline></video></div>';
      if (b.kind === 'file') return '<div class="block"><a href="' + esc(d.url) + '">' + esc(d.name || '文件') + '</a></div>';
      if (b.kind === 'link') return '<div class="block"><a href="' + esc(d.url) + '" rel="noopener">' + esc(d.text || d.url) + '</a></div>';
      if (b.kind === 'divider') return '<div class="divider"></div>';
      if (b.kind === 'contact') {
        var rows = [];
        if (d.name) rows.push(esc(d.name));
        if (d.phone) rows.push('<a href="tel:' + esc(d.phone) + '">' + esc(d.phone) + '</a>');
        if (d.email) rows.push('<a href="mailto:' + esc(d.email) + '">' + esc(d.email) + '</a>');
        return '<div class="block"><p>' + rows.join(' · ') + '</p></div>';
      }
      if (b.kind === 'table') {
        var lines = String(d.rows || '').split('\n').filter(Boolean);
        if (!lines.length) return '';
        return '<div class="block"><table style="width:100%;border-collapse:collapse;font-size:14px">' +
          lines.map(function (line) {
            return '<tr>' + line.split('|').map(function (cell) {
              return '<td style="border:1px solid var(--border);padding:8px">' + esc(cell.trim()) + '</td>';
            }).join('') + '</tr>';
          }).join('') + '</table></div>';
      }
      if (b.kind === 'actions') {
        return '<div class="block"><a class="btn" href="' + esc(d.url) + '" rel="noopener">' + esc(d.text || '打开链接') + '</a></div>';
      }
      return '';
    }).join('');
  }

  /* ---------- 附件字段 ---------- */

  function uploadFieldHtml(f, formId) {
    var key = esc(f.key);
    var maxFiles = f.max_files || 5;
    var maxMb = f.max_size_mb || 10;
    var acceptList = (f.accept && f.accept.length) ? f.accept : ['jpg', 'jpeg', 'png', 'webp', 'pdf'];
    var accept = acceptList.map(function (x) { return '.' + String(x).replace('.', ''); }).join(',');
    return '<div class="upload" data-up="' + esc(formId + ':' + f.key) + '" data-form="' + formId +
      '" data-key="' + key + '" data-max="' + maxFiles + '" data-maxmb="' + maxMb +
      '" data-required="' + (f.required ? '1' : '0') + '" data-label="' + esc(f.label || f.key) +
      '" data-accept="' + esc(accept) + '">' +
      '<div class="up-items" data-items></div>' +
      '<label class="up-btn">' + (f.type === 'camera' ? '拍照或选择文件' : '选择文件') +
      '<input type="file" data-file ' + (maxFiles > 1 ? 'multiple ' : '') +
      'accept="' + accept + '"' + (f.type === 'camera' ? ' capture="environment"' : '') + '></label>' +
      '<div class="up-hint">支持 ' + acceptList.join(' / ').toUpperCase() +
      '，单个不超过 ' + maxMb + ' MB，最多 ' + maxFiles + ' 个</div>' +
      '</div>';
  }

  function clearMsg(box) {
    var card = box.closest ? box.closest('.card') : null;
    var m = card && card.querySelector('[data-msg]');
    if (m) m.textContent = '';
  }

  function renderUploads(box) {
    var id = box.getAttribute('data-up');
    var items = uploads[id] || [];
    var host = box.querySelector('[data-items]');
    if (!items.length) { host.innerHTML = ''; return; }
    host.innerHTML = items.map(function (it, i) {
      var stateText = it.state === 'uploading' ? '上传中…' : it.state === 'done' ? '已上传' :
        ('上传失败：' + (it.error || '未知错误'));
      var actions = '';
      if (it.state === 'error') actions += '<button type="button" class="up-link" data-retry="' + i + '">重试</button>';
      if (it.state !== 'uploading') actions += '<button type="button" class="up-link" data-remove="' + i + '">移除</button>';
      return '<div class="up-item">' +
        '<span class="up-name" title="' + esc(it.name) + '">' + esc(it.name) + '</span>' +
        '<span class="up-size">' + fmtSize(it.size) + '</span>' +
        '<span class="up-state ' + it.state + '">' + esc(stateText) + '</span>' + actions + '</div>';
    }).join('');

    host.querySelectorAll('[data-remove]').forEach(function (b) {
      b.addEventListener('click', function () {
        var i = parseInt(b.getAttribute('data-remove'), 10);
        uploads[id].splice(i, 1);
        clearMsg(box);
        renderUploads(box);
      });
    });
    host.querySelectorAll('[data-retry]').forEach(function (b) {
      b.addEventListener('click', function () {
        var i = parseInt(b.getAttribute('data-retry'), 10);
        var it = uploads[id][i];
        if (it && it.file) sendFile(box, it.file, it);
      });
    });
  }

  function sendFile(box, file, item) {
    item.state = 'uploading';
    item.error = '';
    renderUploads(box);
    var fd = new FormData();
    fd.append('file', file);
    fd.append('code', code);
    fd.append('form_id', box.getAttribute('data-form'));
    fd.append('field_key', box.getAttribute('data-key'));
    fetch('/api/upload/form-file', { method: 'POST', body: fd })
      .then(function (res) {
        return res.json().then(function (j) { return { ok: res.ok, j: j }; })
          .catch(function () { return { ok: false, j: {} }; });
      })
      .then(function (r) {
        if (!r.ok || !r.j || !r.j.success) {
          item.state = 'error';
          item.error = (r.j && r.j.error) || '上传失败，请重试';
          renderUploads(box);
          return;
        }
        item.state = 'done';
        clearMsg(box);
        item.id = r.j.upload.id;
        item.token = r.j.upload.token;
        item.size = r.j.upload.size;
        renderUploads(box);
      })
      .catch(function () {
        item.state = 'error';
        item.error = '网络中断，请重试';
        renderUploads(box);
      });
  }

  function queueUpload(box, file) {
    var id = box.getAttribute('data-up');
    var maxFiles = parseInt(box.getAttribute('data-max'), 10) || 5;
    var maxBytes = (parseFloat(box.getAttribute('data-maxmb')) || 10) * 1024 * 1024;
    var accept = box.getAttribute('data-accept') || '';
    var allowed = accept.split(',').map(function (x) { return x.replace('.', '').toLowerCase(); });
    var ext = (file.name.split('.').pop() || '').toLowerCase();
    var item = { name: file.name, size: file.size, state: 'uploading', error: '', id: null, token: null, file: file };

    var usable = (uploads[id] || []).filter(function (it) { return it.state !== 'error'; }).length;
    if (usable >= maxFiles) {
      item.state = 'error';
      item.error = '最多上传 ' + maxFiles + ' 个文件';
      uploads[id].push(item);
      renderUploads(box);
      return;
    }
    if (allowed.indexOf(ext) === -1) {
      item.state = 'error';
      item.error = '不支持的文件格式';
      uploads[id].push(item);
      renderUploads(box);
      return;
    }
    if (file.size > maxBytes) {
      item.state = 'error';
      item.error = '文件超过 ' + box.getAttribute('data-maxmb') + ' MB';
      uploads[id].push(item);
      renderUploads(box);
      return;
    }
    uploads[id].push(item);
    sendFile(box, file, item);
  }

  function attachUploads(scope) {
    scope.querySelectorAll('.upload').forEach(function (box) {
      var id = box.getAttribute('data-up');
      if (!uploads[id]) uploads[id] = [];
      var input = box.querySelector('[data-file]');
      input.addEventListener('change', function () {
        var files = Array.prototype.slice.call(input.files || []);
        input.value = '';
        files.forEach(function (file) { queueUpload(box, file); });
      });
      renderUploads(box);
    });
  }

  /* ---------- 字段渲染 ---------- */

  function fieldInput(f, formId) {
    var k = esc(f.key);
    var opts = f.options || [];
    if (f.type === 'image' || f.type === 'camera' || f.type === 'file') {
      return uploadFieldHtml(f, formId);
    }
    if (f.type === 'textarea' || f.type === 'signature') {
      return '<textarea class="textarea" data-k="' + k + '"' +
        (f.type === 'signature' ? ' placeholder="请在此签名"' : '') + '></textarea>';
    }
    if (f.type === 'select' || f.type === 'radio') {
      return '<select data-k="' + k + '"><option value="">请选择</option>' +
        opts.map(function (o) { return '<option value="' + esc(o) + '">' + esc(o) + '</option>'; }).join('') +
        '</select>';
    }
    if (f.type === 'checkbox') {
      return opts.map(function (o) {
        return '<label class="row" style="gap:8px"><input type="checkbox" data-k="' + k + '" value="' + esc(o) + '"> ' +
          esc(o) + '</label>';
      }).join('');
    }
    if (f.type === 'date') return '<input class="input" type="date" data-k="' + k + '">';
    if (f.type === 'time') return '<input class="input" type="time" data-k="' + k + '">';
    if (f.type === 'datetime') return '<input class="input" type="datetime-local" data-k="' + k + '">';
    if (f.type === 'number') return '<input class="input" inputmode="decimal" data-k="' + k + '">';
    if (f.type === 'phone') return '<input class="input" inputmode="tel" data-k="' + k + '">';
    if (f.type === 'email') return '<input class="input" inputmode="email" data-k="' + k + '">';
    if (f.type === 'location') return '<input class="input" data-k="' + k + '" placeholder="填写地点或坐标">';
    return '<input class="input" data-k="' + k + '">';
  }

  function renderForm(form) {
    var fields = form.fields || [];
    return '<div class="card" data-form="' + form.id + '"><h2>' + esc(form.name) + '</h2>' +
      fields.map(function (f) {
        return '<div class="field"><label>' + esc(f.label) + (f.required ? ' *' : '') + '</label>' +
          fieldInput(f, form.id) + '</div>';
      }).join('') +
      '<div class="form-msg" data-msg></div>' +
      '<button class="btn" data-submit="' + form.id + '">提交</button></div>';
  }

  function render(data) {
    var statuses = data.statuses || [];
    var cur = statuses.filter(function (s) { return s.name === data.status; })[0] || statuses[0] || null;

    var html = renderBlocks(data.blocks);
    if (cur) {
      html += '<div class="card"><h2>当前状态</h2><span class="badge"><span class="dot" style="background:' +
        dotClass(cur.name) + '"></span>' + esc(cur.name) + '</span></div>';
    }
    (data.forms || []).forEach(function (f) { html += renderForm(f); });
    if ((data.timeline || []).length) {
      html += '<div class="card"><h2>历史记录</h2><div class="tl">' +
        data.timeline.map(function (t) {
          return '<div class="tl-item"><div>' + esc(t.title || '') + '</div><div class="muted">' +
            esc(t.actor_name || '系统') + ' · ' + esc(t.created_at || '') + '</div></div>';
        }).join('') + '</div></div>';
    }
    root.innerHTML = html;
    attachUploads(root);

    root.querySelectorAll('[data-submit]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var card = btn.closest('.card');
        var msg = card.querySelector('[data-msg]');
        var formId = btn.getAttribute('data-submit');
        var values = {};

        card.querySelectorAll('[data-k]').forEach(function (node) {
          var k = node.getAttribute('data-k');
          if (node.type === 'checkbox') {
            if (!Array.isArray(values[k])) values[k] = [];
            if (node.checked) values[k].push(node.value);
          } else {
            values[k] = node.value;
          }
        });

        var block = null;
        card.querySelectorAll('.upload').forEach(function (box) {
          var id = box.getAttribute('data-up');
          var items = uploads[id] || [];
          var uploading = items.some(function (it) { return it.state === 'uploading'; });
          var failed = items.some(function (it) { return it.state === 'error'; });
          var done = items.filter(function (it) { return it.state === 'done'; });
          var key = box.getAttribute('data-key');
          if (box.getAttribute('data-required') === '1' && !done.length) {
            block = block || ('请上传「' + box.getAttribute('data-label') + '」');
          }
          if (uploading) block = block || '文件仍在上传，请稍候';
          else if (failed) block = block || '有文件上传失败，请重试或移除';
          if (done.length) {
            values[key] = done.map(function (it) { return { upload_id: it.id, token: it.token }; });
          }
        });

        if (block) {
          msg.textContent = block;
          return;
        }
        msg.textContent = '';
        btn.disabled = true;

        fetch('/api/product/public/' + code + '/submit', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ form_id: parseInt(formId, 10), values: values })
        }).then(function (res) { return res.json().then(function (j) { return { ok: res.ok, j: j }; }); })
          .then(function (r) {
            if (!r.ok) {
              msg.textContent = (r.j && r.j.error) || '提交失败';
              btn.disabled = false;
              return;
            }
            Object.keys(uploads).forEach(function (k) {
              if (k.indexOf(formId + ':') === 0) uploads[k] = [];
            });
            card.innerHTML = '<h2>已提交</h2><p class="muted">感谢填写，记录已保存。</p>';
          }).catch(function () {
            msg.textContent = '网络异常，请重试';
            btn.disabled = false;
          });
      });
    });
  }

  fetch('/api/product/public/' + code)
    .then(function (res) { return res.json().then(function (j) { return { ok: res.ok, j: j }; }); })
    .then(function (r) {
      if (!r.ok) { root.innerHTML = '<div class="err"><h1>无法加载</h1><p class="muted">' + esc(r.j.error || '') + '</p></div>'; return; }
      render(r.j);
    })
    .catch(function () { root.innerHTML = '<div class="err"><h1>网络异常</h1><p class="muted">请稍后重试。</p></div>'; });
})();
