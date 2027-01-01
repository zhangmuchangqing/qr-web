(function () {
  var el = UI.el;

  function stat(label, value, hint) {
    return '<div class="stat"><div class="label">' + UI.esc(label) + '</div>' +
      '<div class="value">' + UI.esc(value) + '</div>' +
      (hint ? '<div class="hint">' + UI.esc(hint) + '</div>' : '') + '</div>';
  }

  function render(d) {
    var c = d.counts || {};
    el('ov-stats').innerHTML =
      stat('二维码总数', c.codes || 0, '活码 ' + (c.dynamic || 0) + ' / 静态码 ' + (c.static || 0)) +
      stat('累计扫码', c.scans || 0) +
      stat('表单提交', c.submissions || 0, '表单 ' + (c.forms || 0) + ' 个') +
      stat('待处理工单', c.open_workorders || 0, '资产 ' + (c.assets || 0) + ' 件');

    var recent = d.recent || [];
    el('ov-recent').innerHTML = recent.length
      ? '<div class="table-wrap"><table class="table"><thead><tr><th>标题</th><th>类型</th><th class="num">扫码</th><th>状态</th></tr></thead><tbody>' +
        recent.map(function (r) {
          return '<tr><td><a class="link" href="/codes?code=' + r.id + '">' + UI.esc(r.title) + '</a></td>' +
            '<td>' + (r.kind === 'dynamic' ? '活码' : '静态码') + '</td>' +
            '<td class="num">' + (r.scan_count || 0) + '</td>' +
            '<td>' + UI.badge(r.status) + '</td></tr>';
        }).join('') + '</tbody></table></div>'
      : '<div class="muted">还没有创建二维码，先去 <a class="link" href="/codes">二维码</a> 创建一个。</div>';

    var act = d.activity || [];
    el('ov-activity').innerHTML = act.length
      ? '<div class="timeline">' + act.map(function (a) {
          return '<div class="timeline-item"><div class="t">' + UI.esc(a.title || '') + '</div>' +
            '<div class="m">' + UI.esc(a.actor_name || '系统') + ' · ' + UI.esc(UI.time(a.created_at)) + '</div></div>';
        }).join('') + '</div>'
      : '<div class="muted">暂无动态记录。</div>';

    var todos = d.todos || [];
    el('ov-todos').innerHTML = todos.length
      ? '<div class="table-wrap"><table class="table"><thead><tr><th>工单</th><th>状态</th><th>创建时间</th></tr></thead><tbody>' +
        todos.map(function (t) {
          return '<tr><td>' + UI.esc(t.title) + '</td><td>' + UI.badge(t.status) + '</td><td>' + UI.esc(UI.time(t.created_at)) + '</td></tr>';
        }).join('') + '</tbody></table></div>'
      : '<div class="muted">没有待处理工单。</div>';

    var alerts = d.alerts || [];
    el('ov-alerts').innerHTML = alerts.length
      ? '<div class="table-wrap"><table class="table"><thead><tr><th>资产</th><th>状态</th></tr></thead><tbody>' +
        alerts.map(function (a) {
          return '<tr><td>' + UI.esc(a.name) + '</td><td>' + UI.badge(a.status) + '</td></tr>';
        }).join('') + '</tbody></table></div>'
      : '<div class="muted">没有异常资产。</div>';
  }

  UI.api('/api/product/overview').then(render).catch(function (e) {
    UI.toast(e.message, 'err');
  });
})();
