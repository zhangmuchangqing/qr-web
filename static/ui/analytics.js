(function () {
  var el = UI.el;
  var current = null;

  function table(headers, rows) {
    if (!rows.length) return '<div class="muted">暂无数据</div>';
    return '<div class="table-wrap"><table class="table"><thead><tr>' +
      headers.map(function (h) { return '<th>' + UI.esc(h) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }

  function chart(trend) {
    if (!trend.length) return '<div class="muted">暂无扫码数据</div>';
    var max = Math.max.apply(null, trend.map(function (t) { return t.scans; }).concat([1]));
    var bars = trend.map(function (t) {
      var h = Math.round((t.scans / max) * 120);
      return '<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:4px" title="' +
        UI.esc(t.date) + '：' + t.scans + ' 次">' +
        '<span class="muted">' + (t.scans || '') + '</span>' +
        '<div style="width:100%;max-width:28px;height:' + (h || 2) + 'px;background:var(--text);opacity:0.75;border-radius:2px"></div>' +
        '<span class="muted">' + UI.esc(t.date.slice(5)) + '</span></div>';
    }).join('');
    return '<div style="display:flex;gap:6px;align-items:flex-end;height:180px">' + bars + '</div>';
  }

  function render(d) {
    current = d;
    el('an-totals').innerHTML =
      '<div class="stat"><div class="label">扫码次数（区间内）</div><div class="value">' + (d.totals.scans || 0) + '</div></div>' +
      '<div class="stat"><div class="label">表单提交（区间内）</div><div class="value">' + (d.totals.submissions || 0) + '</div></div>';

    el('an-trend').innerHTML = chart(d.trend || []);

    el('an-top').innerHTML = table(['标题', '扫码'], (d.top_codes || []).map(function (c) {
      return '<tr><td>' + UI.esc(c.title) + '</td><td class="num">' + (c.scan_count || 0) + '</td></tr>';
    }));

    el('an-status').innerHTML = table(['状态', '数量'], (d.status_dist || []).map(function (s) {
      return '<tr><td>' + UI.badge(s.s) + '</td><td class="num">' + s.n + '</td></tr>';
    }));

    el('an-forms').innerHTML = table(['表单', '提交数'], (d.form_stats || []).map(function (f) {
      return '<tr><td>' + UI.esc(f.form_name) + '</td><td class="num">' + (f.n || 0) + '</td></tr>';
    }));

    var ops = [];
    (d.workorder_stats || []).forEach(function (w) {
      ops.push('<tr><td>工单 · ' + UI.esc(w.status) + '</td><td class="num">' + w.n + '</td></tr>');
    });
    (d.inspection_stats || []).forEach(function (i) {
      ops.push('<tr><td>巡检 · ' + UI.esc(i.result) + '</td><td class="num">' + i.n + '</td></tr>');
    });
    el('an-ops').innerHTML = table(['项目', '数量'], ops);
  }

  function load() {
    var days = el('range').value;
    UI.api('/api/product/analytics?days=' + days).then(render).catch(function (e) { UI.toast(e.message, 'err'); });
  }

  el('range').addEventListener('change', load);
  el('export-csv').addEventListener('click', function () {
    if (!current) return;
    var lines = [['date', 'scans']].concat((current.trend || []).map(function (t) { return [t.date, t.scans]; }));
    var csv = lines.map(function (r) { return r.join(','); }).join('\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'scan-trend.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  });

  load();
})();
