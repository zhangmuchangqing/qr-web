(function () {
  var el = UI.el;

  UI.api('/api/product/session').then(function (s) {
    el('st-profile').innerHTML =
      '<div class="field"><label>用户名</label><div>' + UI.esc(s.username || '未登录') + '</div></div>' +
      '<div class="field" style="margin-top:8px"><label>角色</label><div>' + UI.esc(s.role || '-') + '</div></div>' +
      '<div class="field" style="margin-top:8px"><label>组织 ID</label><div class="mono">' + UI.esc(s.org_id || '-') + '</div></div>';
  }).catch(function () {});

  document.querySelectorAll('[data-theme-set]').forEach(function (b) {
    b.addEventListener('click', function () {
      var t = b.getAttribute('data-theme-set');
      document.documentElement.setAttribute('data-theme', t);
      try { localStorage.setItem('ui-theme', t); } catch (e) {}
    });
  });

  el('st-lang').addEventListener('change', function () {
    UI.api('/api/user/language', { method: 'PUT', body: { lang: el('st-lang').value } })
      .then(function () { UI.toast('语言已切换'); })
      .catch(function (e) { UI.toast(e.message, 'err'); });
  });
})();
