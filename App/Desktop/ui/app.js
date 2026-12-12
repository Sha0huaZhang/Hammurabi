// Hammurabi 共享编辑器 UI 的行为层。
//
// 与 app.css 同理：这是**所有平台共用**的一份，不属于任何一套 .ham 实现。
// 服务器只提供数据（/__src、/__save、/__mtime、/__preview），解析与排版仍在 hamc 里。
(function () {
  'use strict';

  var src = document.getElementById('src');
  var gutter = document.getElementById('gutter');
  var status = document.getElementById('status');
  var view = document.getElementById('view');
  var left = document.getElementById('left');
  var split = document.getElementById('split');
  var shield = document.getElementById('shield');

  var mtime = '';
  var base = '';

  function say(text, dirty) {
    status.textContent = text;
    status.className = dirty ? 'dirty' : '';
  }

  // ---------------- 行号槽 ----------------

  // 软折行之后，一个源码行可能占好几个视觉行。行号不能按"每行一格"排，
  // 否则从第一个长段落起就整体错位。这里逐行量出折成了几行，再给行号设置
  // 对应高度——量宽度用的是一个和 textarea 同字体、同宽度的隐藏 div。
  var mirror = document.createElement('div');
  mirror.setAttribute('aria-hidden', 'true');
  mirror.style.cssText =
    'position:absolute;left:-9999px;top:0;visibility:hidden;' +
    'white-space:pre-wrap;overflow-wrap:break-word;box-sizing:border-box;' +
    'padding:0;border:0;margin:0;';
  document.body.appendChild(mirror);

  var gutterPending = false;

  function renderGutter() {
    var lines = src.value.split('\n');
    var cs = getComputedStyle(src);
    var lh = parseFloat(cs.lineHeight) || 20.8;
    var width =
      src.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    if (!(width > 0)) return;

    mirror.style.font = cs.font;
    mirror.style.width = width + 'px';

    var frag = document.createDocumentFragment();
    for (var i = 0; i < lines.length; i++) {
      // 空行也要占一格，否则 scrollHeight 是 0
      mirror.textContent = lines[i] || '\u200b';
      var rows = Math.max(1, Math.round(mirror.scrollHeight / lh));
      var cell = document.createElement('div');
      cell.textContent = i + 1;
      cell.style.height = rows * lh + 'px';
      frag.appendChild(cell);
    }
    gutter.textContent = '';
    gutter.appendChild(frag);
    gutter.scrollTop = src.scrollTop;
  }

  // 每次按键都重量一次布局太浪费：合并到下一帧。
  function scheduleGutter() {
    if (gutterPending) return;
    gutterPending = true;
    requestAnimationFrame(function () {
      gutterPending = false;
      renderGutter();
    });
  }

  function refresh() {
    var dirty = src.value !== base;
    renderGutter();
    if (dirty) say('未保存', true);
  }

  window.addEventListener('resize', scheduleGutter);

  // ---------------- 双向滚动同步 ----------------
  //
  // 按**比例**对齐而不是像素：源码一行可能渲染成三行，两边高度差着好几倍，
  // 按像素对齐等于没对。比例还有个好处——一侧到底时另一侧也到底。
  //
  // `quiet` 用来吃掉"我把你推过去、你又推回来"的回声；只有用户操作才算数的。
  var sync = (function () {
    var fraction = 0;
    var quiet = false;
    var pending = false;

    function clamp(v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

    function previewWindow() {
      try { return view.contentWindow; } catch (e) { return null; }
    }

    function applyToEditor(f) {
      var max = src.scrollHeight - src.clientHeight;
      src.scrollTop = f * Math.max(0, max);
    }

    function applyToPreview(f) {
      var w = previewWindow();
      if (!w || !view.contentDocument) return;
      var max = view.contentDocument.documentElement.scrollHeight - w.innerHeight;
      if (max <= 0) return;
      w.scrollTo(0, f * max);
    }

    function report(f, side) {
      if (quiet) return;
      f = clamp(f);
      if (Math.abs(f - fraction) < 0.0005) return;
      fraction = f;
      quiet = true;
      // 不同侧才推送，避免自激
      if (side === 'editor') { applyToPreview(f); } else { applyToEditor(f); }
      // 跨文档滚动是异步的，等这一帧过去再放开
      if (!pending) {
        pending = true;
        requestAnimationFrame(function () {
          pending = false;
          quiet = false;
        });
      }
    }

    return {
      fromEditor: function () {
        var max = src.scrollHeight - src.clientHeight;
        if (max <= 0) return;
        report(src.scrollTop / max, 'editor');
      },
      fromPreview: function () {
        var w = previewWindow();
        if (!w || !view.contentDocument) return;
        var max = view.contentDocument.documentElement.scrollHeight - w.innerHeight;
        if (max <= 0) return;
        report(w.scrollY / max, 'preview');
      },
      // 预览每次重载（保存、磁盘变动）都会跳回顶部，这里把它拉回原处
      restore: function () {
        try { applyToPreview(fraction); } catch (e) {}
      }
    };
  })();

  // ---------------- 缩放 ----------------
  //
  // 壳里没有浏览器的缩放：WKWebView 默认不许捏合放大，⌘+/- 也没人处理。
  // 所以自己实现一套，三平台与浏览器里行为一致。
  //
  // 两处同时缩放：编辑区（--editor-size，行号与折行都按它算）与预览
  // （--font-size，渲染器本来就暴露了这个变量，标题全是 em）。这样"整个
  // 文档一起放大"，而不是只有一边。
  var ZOOM_KEY = 'ham.zoom';
  var EDITOR_BASE = 13;    // px，与 app.css 的 --editor-size 默认值一致
  var PREVIEW_BASE = 17;   // px，与 render.py 的 --font-size 默认值一致
  var ZOOM_MIN = 0.5, ZOOM_MAX = 3;
  var zoom = 1;

  function clampZoom(z) {
    return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(z * 100) / 100));
  }

  function applyZoom(z, persist) {
    zoom = clampZoom(z);
    document.documentElement.style.setProperty('--editor-size', (EDITOR_BASE * zoom) + 'px');
    setPreviewSize(PREVIEW_BASE * zoom);
    // 字号变了，源码一行折成几行也跟着变。这里同步量，不走 scheduleGutter：
    // 缩放是低频操作，省那一帧不值得——而且 requestAnimationFrame 在窗口不可见
    // 时会被节流，行号就会停在旧字号的高度上（实测 133% 的格子留在 100% 里）。
    renderGutter();
    if (persist) {
      try { localStorage.setItem(ZOOM_KEY, String(zoom)); } catch (e) {}
    }
  }

  function setPreviewSize(px) {
    var d = null;
    try { d = view.contentDocument; } catch (e) { return; }
    if (!d || !d.documentElement) return;
    d.documentElement.style.setProperty('--font-size', px + 'px');
  }

  var zoomFlashTimer = 0;
  function announceZoom() {
    var prev = status.textContent;
    status.textContent = '缩放 ' + Math.round(zoom * 100) + '%';
    clearTimeout(zoomFlashTimer);
    zoomFlashTimer = setTimeout(function () {
      // 期间若有别的状态（未保存 / 已保存）盖上来，就不要抢回去
      if (status.textContent.indexOf('缩放 ') === 0) status.textContent = prev;
    }, 1200);
  }

  function stepZoom(dir, name) {
    applyZoom(zoom * (dir > 0 ? 1.1 : 1 / 1.1), true);
    announceZoom(name);
  }

  document.addEventListener('keydown', function (e) {
    if (!(e.metaKey || e.ctrlKey) || e.altKey) return;
    if (e.key === '=' || e.key === '+') { e.preventDefault(); stepZoom(1); }
    else if (e.key === '-' || e.key === '_') { e.preventDefault(); stepZoom(-1); }
    else if (e.key === '0') { e.preventDefault(); applyZoom(1, true); announceZoom(); }
  });

  // ⌘/Ctrl + 滚轮，以及触控板捏合（浏览器把它转成 ctrl+wheel）
  window.addEventListener('wheel', function (e) {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    applyZoom(zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1), true);
    announceZoom();
  }, { passive: false });

  // Safari / WKWebView 的捏合是 gesture* 事件，不走 wheel
  var gestureBase = 0;
  ['gesturestart', 'gesturechange', 'gestureend'].forEach(function (name) {
    document.addEventListener(name, function (e) {
      e.preventDefault();
      if (name === 'gesturestart') { gestureBase = zoom; return; }
      if (name === 'gesturechange' && e.scale) applyZoom(gestureBase * e.scale, false);
      if (name === 'gestureend') { applyZoom(zoom, true); announceZoom(); }
    }, { passive: false });
  });

  (function restoreZoom() {
    var z = NaN;
    try { z = parseFloat(localStorage.getItem(ZOOM_KEY)); } catch (e) {}
    applyZoom(isFinite(z) ? z : 1, false);
  })();

  // ---------------- 中间的分隔条 ----------------
  //
  // 编辑器与预览的宽度比由它决定；预览正文宽度跟着窗格走（serve.py 对
  // `/__preview` 取消了 34em 上限），所以拖动就是在改「一行几个字」。
  // 比例存在 localStorage，下次打开还是这个宽度。
  var SPLIT_KEY = 'ham.split';
  var MIN_PANE = 200;   // 任一侧都不小于这个像素

  function clampRatio(r) {
    var total = window.innerWidth - split.offsetWidth;
    if (!(total > 0)) return 0.5;
    var min = MIN_PANE / total;
    var max = 1 - MIN_PANE / total;
    if (max < min) return 0.5;          // 窗口太窄，五五开
    return Math.min(max, Math.max(min, r));
  }

  function setSplitRatio(r, persist) {
    r = clampRatio(r);
    left.style.width = (r * 100) + '%';
    if (persist) {
      try { localStorage.setItem(SPLIT_KEY, String(r)); } catch (e) {}
    }
    // 面板宽了/窄了，源码折行位置就变了，行号得重新量
    scheduleGutter();
  }

  var dragging = false;

  function dragTo(clientX) {
    var total = window.innerWidth - split.offsetWidth;
    setSplitRatio((clientX - left.offsetLeft) / total, true);
  }

  function endDrag() {
    if (!dragging) return;
    dragging = false;
    split.classList.remove('dragging');
    document.body.classList.remove('resizing');
    shield.hidden = true;
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', endDrag);
    window.removeEventListener('pointercancel', endDrag);
    window.removeEventListener('blur', endDrag);
  }

  function onMove(e) {
    // 兜底：拖到窗口外松手时 pointerup 可能永远收不到。只要看到"键已经
    // 松开"，就当场收尾——否则遮罩留着，右侧再也点不动、滚不动。
    if (!(e.buttons & 1)) { endDrag(); return; }
    dragTo(e.clientX);
  }

  split.addEventListener('pointerdown', function (e) {
    if (e.button !== 0) return;
    dragging = true;
    split.classList.add('dragging');
    document.body.classList.add('resizing');
    shield.hidden = false;
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', endDrag);
    window.addEventListener('pointercancel', endDrag);
    window.addEventListener('blur', endDrag);
    e.preventDefault();
    split.focus();
  });

  // 遮罩盖住整个窗口，事件从它冒泡到 window —— 上面那组 window 监听就是干
  // 这个的，所以这里不再单独挂一遍，免得同一次移动被算两次。

  split.addEventListener('dblclick', function () {
    setSplitRatio(0.5, true);
  });

  // 键盘也能调：±2% 一步，Home 复位。焦点在分隔条上才响应，不抢 textarea 的键。
  split.addEventListener('keydown', function (e) {
    var step = e.shiftKey ? 0.001 : 0.02;
    var cur = left.offsetWidth / (window.innerWidth - split.offsetWidth);
    if (e.key === 'ArrowLeft') { setSplitRatio(cur - step, true); e.preventDefault(); }
    else if (e.key === 'ArrowRight') { setSplitRatio(cur + step, true); e.preventDefault(); }
    else if (e.key === 'Home') { setSplitRatio(0.5, true); e.preventDefault(); }
  });

  (function restoreSplit() {
    var r = NaN;
    try { r = parseFloat(localStorage.getItem(SPLIT_KEY)); } catch (e) {}
    setSplitRatio(isFinite(r) ? r : 0.5, false);
  })();

  window.addEventListener('resize', function () {
    // 窗口变窄时 min 约束会变，重新夹一次
    setSplitRatio(left.offsetWidth / (window.innerWidth - split.offsetWidth), false);
  });

  // iframe 每次 load 都要重挂监听：保存后预览是整页重载的
  view.addEventListener('load', function () {
    var w = null;
    try { w = view.contentWindow; } catch (e) {}
    if (!w) return;
    w.addEventListener('scroll', sync.fromPreview, { passive: true });
    // 预览是整页重载的，缩放要重新贴上去
    setPreviewSize(PREVIEW_BASE * zoom);
    sync.restore();
  });

  var srcScrolling = false;
  src.addEventListener('scroll', function () {
    gutter.scrollTop = src.scrollTop;
    if (srcScrolling) return;
    srcScrolling = true;
    requestAnimationFrame(function () {
      srcScrolling = false;
      sync.fromEditor();
    });
  }, { passive: true });

  // ---------------- 读写 ----------------

  function load() {
    return fetch('/__src', { cache: 'no-store' }).then(function (r) {
      if (!r.ok) { say('无法读取源文件'); return; }
      return r.json().then(function (j) {
        if (j.error) { say(j.error); return; }
        src.value = j.text;
        base = j.text;
        mtime = j.mtime;
        refresh();
        say(j.crlf ? '此文件是 CRLF，保存后会变成 LF' : '已载入', !!j.crlf);
      });
    });
  }

  function save() {
    say('保存中…');
    return fetch('/__save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: src.value, mtime: mtime })
    }).then(function (r) {
      if (r.ok) {
        return r.json().then(function (j) {
          mtime = j.mtime;
          base = src.value;
          say('已保存');
        });
      }
      if (r.status === 409) {
        return r.json().then(function (j) {
          if (confirm('文件已被其他程序修改。\n\n覆盖它的改动？（取消 = 重新载入磁盘版本）')) {
            mtime = j.mtime;
            return save();
          }
          return load();
        });
      }
      say('保存失败：HTTP ' + r.status);
    }).catch(function (e) { say('保存失败：' + e); });
  }

  // ---------------- 事件 ----------------

  src.addEventListener('input', refresh);

  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && (e.key === 's' || e.key === 'S')) {
      e.preventDefault();
      save();
    }
  });

  window.addEventListener('beforeunload', function (e) {
    if (src.value !== base) { e.preventDefault(); e.returnValue = ''; }
  });

  // 磁盘上被别处改过：没在编辑就自动跟上，正在编辑就只提示
  setInterval(function () {
    fetch('/__mtime', { cache: 'no-store' }).then(function (r) { return r.text(); })
      .then(function (t) {
        if (t.slice(0, 3) === 'ERR' || !t) return;
        if (!mtime || t === mtime) return;
        if (src.value === base) { load(); } else { say('磁盘版本已变（你有未保存的改动）', true); }
      }).catch(function () {});
  }, 1000);

  load();
})();
