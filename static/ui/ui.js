/* 通用 UI 工具：请求、提示、弹窗、抽屉、时间格式化 */
window.UI = (function () {
  var UI = {};

  UI.el = function (id) { return document.getElementById(id); };

  UI.esc = function (s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  UI.api = function (path, opts) {
    opts = opts || {};
    var init = { method: opts.method || 'GET', headers: {} };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var msg = (data && (data.error || data.message)) || ('请求失败（' + res.status + '）');
          throw new Error(msg);
        }
        return data;
      });
    });
  };

  UI.toast = function (msg, type) {
    var host = UI.el('toast-host');
    if (!host) return;
    var t = document.createElement('div');
    t.className = 'toast ' + (type || 'ok');
    t.textContent = msg;
    host.appendChild(t);
    setTimeout(function () { t.remove(); }, 3200);
  };

  UI.time = function (v) {
    if (!v) return '';
    var s = String(v).replace('T', ' ');
    return s.length > 16 ? s.slice(0, 16) : s;
  };

  UI.statusDotClass = function (name) {
    if (!name) return 'idle';
    if (/正常|ok|normal|active/i.test(name)) return 'ok';
    if (/故障|异常|停用|error|fault/i.test(name)) return 'err';
    if (/待|pending|warn/i.test(name)) return 'warn';
    if (/维修|处理|repair|progress/i.test(name)) return 'info';
    return 'idle';
  };

  UI.badge = function (text) {
    return '<span class="badge"><span class="dot ' + UI.statusDotClass(text) + '"></span>' +
      UI.esc(text) + '</span>';
  };

  /* 弹窗：返回容器元素，调用方负责 close() */
  UI.modal = function (opts) {
    var overlay = document.createElement('div');
    overlay.className = 'overlay';
    overlay.innerHTML =
      '<div class="modal-wrap">' +
      '<div class="modal-head">' + UI.esc(opts.title || '') + '</div>' +
      '<div class="modal-body">' + (opts.bodyHtml || '') + '</div>' +
      '<div class="modal-foot">' +
      '<button class="btn" data-act="cancel">' + UI.esc(opts.cancelText || '取消') + '</button>' +
      (opts.onOk ? '<button class="btn btn-primary" data-act="ok">' + UI.esc(opts.okText || '确定') + '</button>' : '') +
      '</div></div>';
    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) overlay.remove();
    });
    overlay.querySelector('[data-act="cancel"]').addEventListener('click', function () { overlay.remove(); });
    var okBtn = overlay.querySelector('[data-act="ok"]');
    if (okBtn) {
      okBtn.addEventListener('click', function () {
        var keep = opts.onOk(overlay);
        if (keep !== false) overlay.remove();
      });
    }
    document.body.appendChild(overlay);
    return overlay;
  };

  UI.confirm = function (message, okText) {
    return new Promise(function (resolve) {
      var overlay = document.createElement('div');
      overlay.className = 'overlay';
      overlay.innerHTML =
        '<div class="modal-wrap"><div class="modal-head">确认操作</div>' +
        '<div class="modal-body">' + UI.esc(message) + '</div>' +
        '<div class="modal-foot">' +
        '<button class="btn" data-act="cancel">取消</button>' +
        '<button class="btn btn-primary" data-act="ok">' + UI.esc(okText || '确认') + '</button>' +
        '</div></div>';
      overlay.querySelector('[data-act="cancel"]').addEventListener('click', function () {
        overlay.remove(); resolve(false);
      });
      overlay.querySelector('[data-act="ok"]').addEventListener('click', function () {
        overlay.remove(); resolve(true);
      });
      document.body.appendChild(overlay);
    });
  };

  /* 右侧抽屉：返回 {overlay, body, close} */
  UI.drawer = function (title) {
    var overlay = document.createElement('div');
    overlay.className = 'overlay';
    overlay.innerHTML =
      '<div class="drawer-wrap"><div class="drawer-head"><strong>' + UI.esc(title || '') + '</strong>' +
      '<button class="icon-btn" data-act="close"><svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" fill="none" stroke-width="1.6"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
      '</div><div class="drawer-body"></div></div>';
    var close = function () { overlay.remove(); };
    overlay.querySelector('[data-act="close"]').addEventListener('click', close);
    overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
    document.body.appendChild(overlay);
    return { overlay: overlay, body: overlay.querySelector('.drawer-body'), close: close };
  };

  UI.empty = function (title, desc, actionHtml) {
    return '<div class="empty"><h3>' + UI.esc(title) + '</h3><p>' + UI.esc(desc) + '</p>' +
      (actionHtml || '') + '</div>';
  };

  /* 为表格单元格写入表头标签，供移动端列表视图使用 */
  UI.decorateTables = function (root) {
    (root || document).querySelectorAll('table.table').forEach(function (t) {
      var heads = [];
      t.querySelectorAll('thead th').forEach(function (th) { heads.push((th.textContent || '').trim()); });
      if (!heads.length) return;
      t.querySelectorAll('tbody tr').forEach(function (tr) {
        tr.querySelectorAll('td').forEach(function (td, i) {
          if (!td.hasAttribute('data-label')) td.setAttribute('data-label', heads[i] || '');
        });
      });
    });
  };

  function watchTables() {
    UI.decorateTables();
    var mo = new MutationObserver(function () { UI.decorateTables(); });
    mo.observe(document.body, { childList: true, subtree: true });
  }

  /* 顶栏：主题切换与会话信息 */
  UI.initShell = function () {
    var toggle = UI.el('theme-toggle');
    if (toggle) {
      toggle.addEventListener('click', function () {
        var cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', cur);
        try { localStorage.setItem('ui-theme', cur); } catch (e) {}
      });
    }
    var side = UI.el('sidebar-toggle');
    if (side) {
      side.addEventListener('click', function () {
        var app = UI.el('app');
        if (window.innerWidth <= 900) app.classList.toggle('nav-open');
        else app.classList.toggle('is-collapsed');
      });
    }
    UI.api('/api/product/session').then(function (d) {
      if (d && d.username) UI.el('user-chip').textContent = d.username;
    }).catch(function () {});
  };

  document.addEventListener('DOMContentLoaded', function () {
    UI.initShell();
    watchTables();
  });
  return UI;
})();
