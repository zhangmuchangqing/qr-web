(function () {
  var root = document.getElementById('scan-root');
  var code = window.__SCAN_CODE__;
  if (!root || !code || !root.querySelector('.empty')) return;

  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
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

  function renderForm(form) {
    var fields = form.fields || [];
    return '<div class="card"><h2>' + esc(form.name) + '</h2>' + fields.map(function (f) {
      var name = 'f_' + form.id + '_' + f.key;
      var input;
      if (f.type === 'textarea') input = '<textarea class="textarea" data-k="' + esc(f.key) + '"></textarea>';
      else if (f.type === 'number' || f.type === 'phone' || f.type === 'email') input = '<input class="input" data-k="' + esc(f.key) + '">';
      else if (f.type === 'date') input = '<input class="input" type="date" data-k="' + esc(f.key) + '">';
      else if (f.type === 'time') input = '<input class="input" type="time" data-k="' + esc(f.key) + '">';
      else if (f.type === 'datetime') input = '<input class="input" type="datetime-local" data-k="' + esc(f.key) + '">';
      else input = '<input class="input" data-k="' + esc(f.key) + '">';
      return '<div class="field"><label>' + esc(f.label) + (f.required ? ' *' : '') + '</label>' + input + '</div>';
    }).join('') + '<button class="btn" data-submit="' + form.id + '">提交</button></div>';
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

    root.querySelectorAll('[data-submit]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var card = btn.closest('.card');
        var values = {};
        card.querySelectorAll('[data-k]').forEach(function (node) { values[node.getAttribute('data-k')] = node.value; });
        btn.disabled = true;
        fetch('/api/product/public/' + code + '/submit', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ form_id: parseInt(btn.getAttribute('data-submit'), 10), values: values })
        }).then(function (res) { return res.json().then(function (j) { return { ok: res.ok, j: j }; }); })
          .then(function (r) {
            if (!r.ok) { alert(r.j.error || '提交失败'); btn.disabled = false; return; }
            card.innerHTML = '<h2>已提交</h2><p class="muted">感谢填写，记录已保存。</p>';
          }).catch(function () { alert('网络错误，请重试'); btn.disabled = false; });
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
