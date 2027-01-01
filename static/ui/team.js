(function () {
  var el = UI.el;

  function table(headers, rows, empty) {
    if (!rows.length) return '<div class="muted">' + UI.esc(empty) + '</div>';
    return '<div class="table-wrap"><table class="table"><thead><tr>' +
      headers.map(function (h) { return '<th>' + UI.esc(h) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }

  UI.api('/api/product/team').then(function (d) {
    el('tm-members').innerHTML = table(['成员', '邮箱', '角色', '状态'], (d.members || []).map(function (m) {
      return '<tr><td>' + UI.esc(m.username) + '</td><td>' + UI.esc(m.email) + '</td><td>' +
        UI.esc(m.role_type) + '</td><td>' + (m.is_active ? '启用' : '停用') + '</td></tr>';
    }), '暂无成员');

    el('tm-roles').innerHTML = table(['角色', '标识'], (d.roles || []).map(function (r) {
      return '<tr><td>' + UI.esc(r.name) + '</td><td class="mono">' + UI.esc(r.key) + '</td></tr>';
    }), '暂无角色');

    var depts = d.departments || [];
    el('tm-depts').innerHTML = table(['部门', '类型', '层级'], depts.map(function (x) {
      return '<tr><td style="padding-left:' + (12 + (x.depth || 0) * 14) + 'px">' + UI.esc(x.name) +
        '</td><td>' + UI.esc(x.node_type || '') + '</td><td class="num">' + (x.depth || 0) + '</td></tr>';
    }), '暂无部门');

    el('tm-audit').innerHTML = table(['操作', '对象', '时间'], (d.audit || []).map(function (a) {
      return '<tr><td>' + UI.esc(a.action) + '</td><td>' + UI.esc(a.target_type || '') +
        '</td><td>' + UI.esc(UI.time(a.created_at)) + '</td></tr>';
    }), '暂无日志');
  }).catch(function (e) { UI.toast(e.message, 'err'); });

  UI.api('/api/product/session').then(function (s) {
    if (s.username) {
      el('user-chip').textContent = s.username;
    }
  }).catch(function () {});
})();
