(function () {
  var el = UI.el;

  function table(headers, rows, emptyText) {
    if (!rows.length) return '<div class="muted">' + UI.esc(emptyText) + '</div>';
    return '<div class="table-wrap"><table class="table"><thead><tr>' + headers.map(function (h) {
      return '<th>' + UI.esc(h) + '</th>';
    }).join('') + '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }

  function stat(label, value, hint) {
    return '<div class="stat"><div class="label">' + UI.esc(label) + '</div><div class="value">' +
      UI.esc(value) + '</div>' + (hint ? '<div class="hint">' + UI.esc(hint) + '</div>' : '') + '</div>';
  }

  UI.api('/api/product/business').then(function (d) {
    var wo = d.workorder_stats || [];
    var open = wo.filter(function (s) { return s.status === 'open' || s.status === 'processing'; })
      .reduce(function (a, b) { return a + b.n; }, 0);
    el('bs-stats').innerHTML =
      stat('资产总数', d.asset_total || 0) +
      stat('巡检计划', d.plans || 0) +
      stat('巡检记录', d.inspections || 0) +
      stat('待处理工单', open);

    el('bs-assets').innerHTML = table(['资产名称', '编码', '位置', '状态'],
      (d.assets || []).map(function (a) {
        return '<tr><td>' + UI.esc(a.name) + '</td><td class="mono">' + UI.esc(a.asset_code || '') +
          '</td><td>' + UI.esc(a.location || '') + '</td><td>' + UI.badge(a.status) + '</td></tr>';
      }), '还没有资产数据。');

    el('bs-workorders').innerHTML = table(['工单', '状态', '优先级', '创建时间'],
      (d.workorders || []).map(function (w) {
        return '<tr><td>' + UI.esc(w.title) + '</td><td>' + UI.badge(w.status) + '</td><td>' +
          UI.esc(w.priority || '') + '</td><td>' + UI.esc(UI.time(w.created_at)) + '</td></tr>';
      }), '还没有工单。');

    el('bs-forms').innerHTML = table(['表单', '操作'],
      (d.forms || []).map(function (f) {
        return '<tr><td>' + UI.esc(f.form_name) + '</td><td><a class="link" href="/applications?tab=forms">查看提交</a></td></tr>';
      }), '还没有表单。');
  }).catch(function (e) {
    UI.toast(e.message, 'err');
  });
})();
