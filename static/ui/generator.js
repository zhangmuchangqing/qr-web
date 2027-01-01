(function () {
  var el = UI.el;
  var types = window.QR_TYPES || [];
  var state = { type: types.length ? types[0].type : 'url', timer: null, logo: null, last: null };

  function currentType() {
    return types.filter(function (t) { return t.type === state.type; })[0] || { fields: [] };
  }

  function renderTypes() {
    el('type-grid').innerHTML = types.map(function (t) {
      return '<button class="btn btn-sm' + (t.type === state.type ? ' btn-primary' : '') +
        '" data-type="' + UI.esc(t.type) + '">' + UI.esc(t.label || t.type) + '</button>';
    }).join('');
    el('type-grid').querySelectorAll('[data-type]').forEach(function (b) {
      b.addEventListener('click', function () {
        state.type = b.getAttribute('data-type');
        renderTypes();
        renderFields();
        schedule();
      });
    });
  }

  function fieldHtml(f) {
    if (f.type === 'bool') {
      return '<label class="row" style="gap:6px"><input type="checkbox" data-key="' + UI.esc(f.key) + '"> ' + UI.esc(f.label) + '</label>';
    }
    if (f.options && f.options.length) {
      return '<div class="field"><label>' + UI.esc(f.label) + '</label><select class="select" data-key="' + UI.esc(f.key) + '">' +
        f.options.map(function (o) {
          return '<option value="' + UI.esc(o) + '"' + (f.default === o ? ' selected' : '') + '>' + UI.esc(o) + '</option>';
        }).join('') + '</select></div>';
    }
    return '<div class="field"><label>' + UI.esc(f.label) + (f.required ? ' *' : '') + '</label>' +
      '<input class="input" data-key="' + UI.esc(f.key) + '" placeholder="' + UI.esc(f.placeholder || '') + '" value="' + UI.esc(f.default || '') + '"></div>';
  }

  function renderFields() {
    el('form-fields').innerHTML = (currentType().fields || []).map(fieldHtml).join('');
    el('form-fields').querySelectorAll('[data-key]').forEach(function (node) {
      node.addEventListener('input', schedule);
      node.addEventListener('change', schedule);
    });
  }

  function collectFields() {
    var out = {};
    document.querySelectorAll('#form-fields [data-key]').forEach(function (n) {
      out[n.getAttribute('data-key')] = n.type === 'checkbox' ? n.checked : n.value;
    });
    return out;
  }

  function options(fmt) {
    var o = {
      fill_color: el('fill').value,
      back_color: el('back').value,
      error_correction: el('ec').value,
      style: el('style').value,
      size: parseInt(el('size').value, 10),
      border: parseInt(el('border').value, 10),
      transparent_bg: el('transparent').checked
    };
    if (state.logo) o.logo = state.logo;
    return o;
  }

  function schedule() {
    clearTimeout(state.timer);
    state.timer = setTimeout(generate, 350);
  }

  function hint(text) {
    var box = el('qr-box');
    box.innerHTML = '<span class="muted">' + UI.esc(text) + '</span>';
  }

  function generate() {
    var body = { type: state.type, fields: collectFields(), options: options(), format: 'png' };
    fetch('/api/qr/generate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (d) { return { ok: r.ok, d: d }; });
    }).then(function (res) {
      if (!res.ok) { state.last = null; hint(res.d.message || '生成失败'); el('payload').textContent = '—'; return; }
      state.last = res.d;
      el('qr-box').innerHTML = '<img src="' + res.d.data_uri + '" alt="二维码预览" style="max-width:100%;height:auto">';
      el('payload').textContent = res.d.payload || '';
    }).catch(function () { hint('网络异常，请重试'); });
  }

  function downloadPng() {
    if (!state.last) { UI.toast('请先生成二维码', 'err'); return; }
    var a = document.createElement('a');
    a.href = state.last.data_uri;
    a.download = 'qrcode.png';
    a.click();
  }

  function downloadOther(fmt) {
    var body = { type: state.type, fields: collectFields(), options: options(), format: fmt };
    fetch('/api/qr/generate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (d) { return { ok: r.ok, d: d }; });
    }).then(function (res) {
      if (!res.ok) { UI.toast(res.d.message || '生成失败', 'err'); return; }
      var blob;
      if (fmt === 'svg') {
        blob = new Blob([res.d.svg], { type: 'image/svg+xml' });
      } else {
        var bin = atob(res.d.pdf_base64);
        var arr = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        blob = new Blob([arr], { type: 'application/pdf' });
      }
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'qrcode.' + fmt;
      a.click();
      URL.revokeObjectURL(a.href);
    }).catch(function () { UI.toast('网络异常', 'err'); });
  }

  function parseBatch(text) {
    var map = {};
    types.forEach(function (t) { map[t.type] = t; });
    var items = [];
    text.split('\n').forEach(function (line) {
      line = line.trim();
      if (!line) return;
      var parts = line.split(',');
      var key = (parts.shift() || '').trim().toLowerCase();
      if (key === 'type') return;
      var t = map[key];
      if (!t) return;
      var fields = (t.fields || []).map(function (f) { return f.key; });
      var values = parts;
      if (values.length > fields.length) {
        values = values.slice(0, fields.length - 1).concat([parts.slice(fields.length - 1).join(',')]);
      }
      var out = {};
      fields.forEach(function (k, i) { if (values[i] !== undefined) out[k] = values[i].trim(); });
      items.push({ type: key, fields: out });
    });
    return items;
  }

  /* 模式切换 */
  document.querySelectorAll('[data-mode]').forEach(function (b) {
    b.addEventListener('click', function () {
      var mode = b.getAttribute('data-mode');
      document.querySelectorAll('[data-mode]').forEach(function (x) { x.classList.toggle('btn-primary', x === b); });
      el('gen-single').classList.toggle('hidden', mode !== 'single');
      el('gen-batch').classList.toggle('hidden', mode !== 'batch');
    });
  });

  /* 事件绑定 */
  ['fill', 'back', 'ec', 'style', 'size', 'border', 'transparent'].forEach(function (id) {
    el(id).addEventListener('input', schedule);
    el(id).addEventListener('change', schedule);
  });
  el('logo').addEventListener('change', function (e) {
    var file = e.target.files && e.target.files[0];
    if (!file) { state.logo = null; schedule(); return; }
    var reader = new FileReader();
    reader.onload = function () { state.logo = reader.result; schedule(); };
    reader.readAsDataURL(file);
  });
  el('dl-png').addEventListener('click', downloadPng);
  el('dl-svg').addEventListener('click', function () { downloadOther('svg'); });
  el('dl-pdf').addEventListener('click', function () { downloadOther('pdf'); });

  el('batch-run').addEventListener('click', function () {
    var items = parseBatch(el('batch-input').value);
    if (!items.length) { UI.toast('没有可生成的条目，检查类型拼写', 'err'); return; }
    var fmt = el('batch-format').value;
    var btn = el('batch-run');
    btn.disabled = true;
    el('batch-result').textContent = '正在生成 ' + items.length + ' 条…';
    fetch('/api/qr/batch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items: items, format: fmt })
    }).then(function (r) {
      if (!r.ok) return r.json().then(function (d) { throw new Error(d.message || '生成失败'); });
      return r.blob();
    }).then(function (blob) {
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'zhiqr-batch.zip';
      a.click();
      URL.revokeObjectURL(a.href);
      el('batch-result').textContent = '已生成 ZIP（' + items.length + ' 条），已开始下载。';
      UI.toast('批量生成完成');
    }).catch(function (e) {
      el('batch-result').textContent = '生成失败：' + (e.message || '');
      UI.toast(e.message || '生成失败', 'err');
    }).then(function () { btn.disabled = false; });
  });

  renderTypes();
  renderFields();
})();
