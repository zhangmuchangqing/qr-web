(function () {
  var el = UI.el;
  var selected = new Set();

  var params = new URLSearchParams(location.search);
  if (params.get('code')) selected.add(parseInt(params.get('code'), 10));

  UI.api('/api/product/codes?size=100').then(function (d) {
    var items = d.items || [];
    if (!items.length) {
      el('lb-list').innerHTML = '<div class="muted">还没有二维码，先到 <a class="link" href="/codes">二维码</a> 创建。</div>';
      return;
    }
    el('lb-list').innerHTML = '<div class="table-wrap"><table class="table"><thead><tr>' +
      '<th style="width:32px"></th><th>标题</th><th>类型</th></tr></thead><tbody>' +
      items.map(function (c) {
        return '<tr><td><input type="checkbox" data-id="' + c.id + '"' +
          (selected.has(c.id) ? ' checked' : '') + '></td><td>' + UI.esc(c.title) +
          '<div class="muted mono">' + UI.esc(c.short_code) + '</div></td><td>' +
          (c.kind === 'dynamic' ? '活码' : '静态码') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    el('lb-list').querySelectorAll('[data-id]').forEach(function (cb) {
      cb.addEventListener('change', function () {
        var id = parseInt(cb.getAttribute('data-id'), 10);
        if (cb.checked) selected.add(id); else selected.delete(id);
      });
    });
  }).catch(function (e) { el('lb-list').innerHTML = '<div class="muted">' + UI.esc(e.message) + '</div>'; });

  el('lb-generate').addEventListener('click', function () {
    if (!selected.size) { UI.toast('请先选择要打印的二维码', 'err'); return; }
    var layout = {
      paper_w: parseFloat(el('lb-pw').value) || 210,
      paper_h: parseFloat(el('lb-ph').value) || 297,
      margin: parseFloat(el('lb-margin').value) || 10,
      cols: parseInt(el('lb-cols').value, 10) || 3,
      gap_x: parseFloat(el('lb-gx').value) || 4,
      gap_y: parseFloat(el('lb-gy').value) || 6,
      qr_mm: parseFloat(el('lb-qr').value) || 30,
      show_title: el('lb-title').checked,
      show_code: el('lb-code').checked
    };
    var btn = el('lb-generate');
    btn.disabled = true;
    fetch('/api/product/labels/pdf', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code_ids: Array.from(selected), layout: layout })
    }).then(function (res) {
      if (!res.ok) return res.json().then(function (j) { throw new Error(j.error || '生成失败'); });
      return res.blob();
    }).then(function (blob) {
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'labels.pdf';
      a.click();
      URL.revokeObjectURL(a.href);
      UI.toast('已生成 PDF');
    }).catch(function (e) { UI.toast(e.message, 'err'); })
      .then(function () { btn.disabled = false; });
  });
})();
