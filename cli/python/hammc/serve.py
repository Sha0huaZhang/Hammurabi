"""`hamc --serve`：本地预览服务器。

    hamc 文档.ham --serve            默认 http://127.0.0.1:8712/
    hamc 文档.ham --serve --port 0   随机空闲端口（测试用）

每次都调用同一个 renderer 重新渲染，所以**没有第三套解析器**——浏览器只是视图层。
页面自己轮询 `/__mtime`，源文件一改就重载，并恢复滚动位置。

其余路径从**源文件所在目录**读取（图片、样式），因此渲染结果里的相对路径天然
有效，不需要像"写临时 HTML 再打开"那样改写成 `file://` 绝对路径。

只监听 127.0.0.1，并校验 `Host` 头，避免 DNS rebinding 让别的网页读走目录内容。
"""

from __future__ import annotations

import html as _html
import http.server
import json
import mimetypes
import os
import threading
import urllib.parse
import webbrowser

DEFAULT_PORT = 8712
MAX_BODY = 8 * 1024 * 1024      # 一次保存的上限，防止有人把内存塞满

# 轮询 + 滚动位置恢复。失败（源文件语法错误）时不重载，让错误页停在那。
RELOAD_SCRIPT = """<script>
(function () {
  var KEY = 'hammurabi-scroll-y';
  var last = null, y = 0;
  window.addEventListener('scroll', function () { y = window.scrollY; }, {passive: true});
  setInterval(function () {
    fetch('/__mtime', {cache: 'no-store'}).then(function (r) { return r.text(); })
      .then(function (t) {
        if (t.slice(0, 3) === 'ERR') { return; }
        if (last === null) { last = t; return; }
        if (t !== last) {
          last = t;
          try { sessionStorage.setItem(KEY, String(y)); } catch (e) {}
          location.reload();
        }
      }).catch(function () {});
  }, 500);
  try {
    var want = sessionStorage.getItem(KEY);
    if (want !== null) { sessionStorage.removeItem(KEY); window.scrollTo(0, +want); }
  } catch (e) {}
})();
</script>"""

ERROR_PAGE = """<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<title>渲染失败</title>
<style>
body { max-width: 46em; margin: 3em auto; padding: 0 1.4em; line-height: 1.7;
       font-family: ui-monospace, "SF Mono", Menlo, monospace; }
h1 { font-size: 1.1em; color: #b3261e; }
pre { white-space: pre-wrap; word-break: break-word; background: #f5f5f5;
      border-left: 3px solid #b3261e; padding: .8em 1em; }
p { color: #666; font-size: .9em; }
</style></head><body>
<h1>渲染失败</h1>
<pre>__MESSAGE__</pre>
<p>改好源文件后本页会自动刷新。</p>
</body></html>"""


def inject(page: str) -> str:
    """把轮询脚本插到 </body> 之前；没有 </body> 就追加。"""
    i = page.lower().rfind("</body>")
    if i < 0:
        return page + RELOAD_SCRIPT
    return page[:i] + RELOAD_SCRIPT + page[i:]


def error_page(message: str) -> str:
    return ERROR_PAGE.replace("__MESSAGE__", _html.escape(message))


# `--edit` 的页面：左边改字，右边 iframe 显示渲染结果。
# 存的是**字节**：textarea 里的内容原样写回，不做换行/空白规范化（§6.3）。
EDITOR_PAGE = """<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<title>Hammurabi · 编辑</title>
<style>
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body { display: flex; font: 13px/1.6 ui-monospace, "SF Mono", Menlo, monospace; }
  #left { width: 50%; display: flex; flex-direction: column;
          border-right: 1px solid #d8d8d8; min-width: 0; }
  #bar { display: flex; align-items: center; gap: 1em; padding: 6px 10px;
         background: #f7f7f7; border-bottom: 1px solid #d8d8d8; font-size: 12px; }
  #status { color: #444; }
  #status.dirty { color: #b26a00; }
  #hint { margin-left: auto; color: #999; }
  #edit { flex: 1; display: flex; overflow: hidden; }
  #gutter { padding: 8px 6px 8px 8px; text-align: right; color: #8a8a8a;
            background: #f2f2f2; border-right: 1px solid #e4e4e4;
            white-space: pre; overflow: hidden; user-select: none; }
  #src { flex: 1; padding: 8px; border: 0; outline: none; resize: none;
         font: inherit; overflow: auto; white-space: pre; tab-size: 4; }
  #view { flex: 1; border: 0; min-width: 0; background: #fff; }
</style></head><body>
<div id="left">
  <div id="bar"><span id="status">载入中…</span><span id="hint">&#8984;S 保存</span></div>
  <div id="edit"><div id="gutter">1</div><textarea id="src" wrap="off"
      spellcheck="false" autocomplete="off"></textarea></div>
</div>
<iframe id="view" src="/__preview"></iframe>
<script>
(function () {
  var src = document.getElementById('src');
  var gutter = document.getElementById('gutter');
  var status = document.getElementById('status');
  var mtime = '', base = '';

  function say(text, dirty) {
    status.textContent = text;
    status.className = dirty ? 'dirty' : '';
  }
  function renderGutter() {
    var n = src.value.split('\\n').length, out = '';
    for (var i = 1; i <= n; i++) out += i + '\\n';
    gutter.textContent = out;
  }
  function refresh() {
    var dirty = src.value !== base;
    renderGutter();
    if (dirty) say('未保存', true);
  }

  function load() {
    return fetch('/__src', {cache: 'no-store'}).then(function (r) {
      if (!r.ok) { say('无法读取源文件'); return; }
      return r.json().then(function (j) {
        if (j.error) { say(j.error); return; }
        src.value = j.text; base = j.text; mtime = j.mtime;
        refresh();
        say(j.crlf ? '此文件是 CRLF，保存后会变成 LF' : '已载入', !!j.crlf);
      });
    });
  }

  function save() {
    say('保存中…');
    return fetch('/__save', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: src.value, mtime: mtime})
    }).then(function (r) {
      if (r.ok) {
        return r.json().then(function (j) {
          mtime = j.mtime; base = src.value; say('已保存');
        });
      }
      if (r.status === 409) {
        return r.json().then(function (j) {
          if (confirm('文件已被其他程序修改。\\n\\n覆盖它的改动？（取消 = 重新载入磁盘版本）')) {
            mtime = j.mtime;
            return save();
          }
          return load();
        });
      }
      say('保存失败：HTTP ' + r.status);
    }).catch(function (e) { say('保存失败：' + e); });
  }

  src.addEventListener('input', refresh);
  src.addEventListener('scroll', function () { gutter.scrollTop = src.scrollTop; });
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
    fetch('/__mtime', {cache: 'no-store'}).then(function (r) { return r.text(); })
      .then(function (t) {
        if (t.slice(0, 3) === 'ERR' || !t) { return; }
        if (!mtime || t === mtime) { return; }
        if (src.value === base) { load(); }
        else { say('磁盘版本已变（你有未保存的改动）', true); }
      }).catch(function () {});
  }, 1000);

  load();
})();
</script>
</body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "hamc"
    source_path = ""
    source_dir = "."
    editable = False            # 只有 --edit 才允许 POST /__save
    render_document = None      # 由 run() 注入，避免这里 import render 造成循环

    def log_message(self, fmt, *args):     # 默认日志太吵，且会污染 stdout
        pass

    # ---- 基础设施 ----

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
        return host in ("", "127.0.0.1", "localhost", "::1")

    def _send(self, body: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, ctype: str, code: int = 200) -> None:
        self._send(text.encode("utf-8"), ctype + "; charset=utf-8", code)

    # ---- 路由 ----

    def do_GET(self):
        if not self._host_ok():
            return self._send_text("forbidden host\n", "text/plain", 403)
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            if self.editable:
                return self._send_text(EDITOR_PAGE, "text/html")
            return self._document()
        if path == "/__preview":
            return self._document()
        if path == "/__src":
            return self._source()
        if path == "/__mtime":
            return self._mtime()
        return self._static(path)

    def do_POST(self):
        if not self._host_ok():
            return self._send_text("forbidden host\n", "text/plain", 403)
        path = urllib.parse.urlsplit(self.path).path
        if path != "/__save":
            return self._send_text("not found\n", "text/plain", 404)
        if not self.editable:
            return self._send_text("read-only: restart with --edit\n", "text/plain", 403)
        if not self._origin_ok():
            return self._send_text("forbidden origin\n", "text/plain", 403)
        # 只收 JSON：普通表单发不出 application/json，挡住最简单的 CSRF
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._send_text("expected application/json\n", "text/plain", 415)
        return self._save()

    def _origin_ok(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return False
        host = origin.split("://", 1)[-1].split("/")[0].lower()
        name = host.split(":")[0]
        return name in ("127.0.0.1", "localhost", "[::1]", "::1")

    def _mtime(self) -> None:
        try:
            st = os.stat(self.source_path)
            return self._send_text(str(st.st_mtime_ns), "text/plain")
        except OSError as e:
            return self._send_text("ERR " + str(e), "text/plain")

    def _source(self) -> None:
        try:
            with open(self.source_path, "rb") as fh:
                raw = fh.read()
            st = os.stat(self.source_path)
        except OSError as e:
            return self._send_text(json.dumps({"error": str(e)}), "application/json", 500)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            # 不是 UTF-8 就不提供编辑：写回去会把别的字节改坏
            return self._send_text(json.dumps({"error": "not UTF-8: %s" % e}),
                                   "application/json", 500)
        # mtime 用字符串：纳秒级时间戳 1.8e18 超过 JS Number 的 2^53，穿 JSON 会被舍入
        body = {"text": text, "mtime": str(st.st_mtime_ns), "crlf": "\r\n" in text}
        return self._send_text(json.dumps(body), "application/json")

    def _save(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send_text("bad length\n", "text/plain", 400)
        if length <= 0:
            return self._send_text("empty body\n", "text/plain", 400)
        if length > MAX_BODY:
            return self._send_text("body too large\n", "text/plain", 413)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            text = payload["text"]
            seen = str(payload["mtime"])
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            return self._send_text("bad json\n", "text/plain", 400)
        if not isinstance(text, str):
            return self._send_text("text must be a string\n", "text/plain", 400)
        try:
            st = os.stat(self.source_path)
        except OSError as e:
            return self._send_text(json.dumps({"error": str(e)}), "application/json", 500)
        # 乐观锁：文件在页面加载之后被别处改过，就不覆盖
        if str(st.st_mtime_ns) != seen:
            return self._send_text(json.dumps({"mtime": str(st.st_mtime_ns), "conflict": True}),
                                   "application/json", 409)
        try:
            with open(self.source_path, "wb") as fh:
                fh.write(text.encode("utf-8"))
            st = os.stat(self.source_path)
        except OSError as e:
            return self._send_text(json.dumps({"error": str(e)}), "application/json", 500)
        return self._send_text(json.dumps({"mtime": str(st.st_mtime_ns)}), "application/json")

    def _document(self) -> None:
        try:
            with open(self.source_path, "rb") as fh:
                raw = fh.read()
            html = self.render_document(raw)
        except Exception as e:               # HamError / HeaderError / OSError
            msg = getattr(e, "message", None) or str(e)
            return self._send_text(inject(error_page(msg)), "text/html")
        return self._send_text(inject(html), "text/html")

    def _static(self, path: str) -> None:
        rel = urllib.parse.unquote(path).lstrip("/")
        if not rel:
            return self._send_text("not found\n", "text/plain", 404)
        root = os.path.abspath(self.source_dir)
        target = os.path.abspath(os.path.join(root, rel))
        # 前缀 + 分隔符，避免 /root/abc 匹配到 /root/abcdef
        if target != root and not target.startswith(root + os.sep):
            return self._send_text("not found\n", "text/plain", 404)
        if not os.path.isfile(target):
            return self._send_text("not found\n", "text/plain", 404)
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        try:
            with open(target, "rb") as fh:
                body = fh.read()
        except OSError as e:
            return self._send_text("cannot read: %s\n" % e, "text/plain", 500)
        return self._send(body, ctype)


def run(source: str, render_document, port: int = DEFAULT_PORT,
        open_browser: bool = False, note=None, fail=None, editable: bool = False) -> int:
    """启动服务器，阻塞到 Ctrl-C。返回进程退出码。

    `note(msg)` 汇报一行状态、`fail(msg)` 汇报错误（hamc 传进来以便走 i18n）。
    `editable` 打开写回端点（`--edit`）——默认只读。
    端口被占等启动失败返回 2。
    """
    say = note or (lambda msg: None)
    Handler.source_path = os.path.abspath(source)
    Handler.source_dir = os.path.dirname(Handler.source_path) or "."
    Handler.editable = editable
    # staticmethod：否则存成类属性后 self.render_document(raw) 会多传一个 self
    Handler.render_document = staticmethod(render_document)
    try:
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        (fail or say)(str(e))
        return 2
    httpd.daemon_threads = True
    url = "http://127.0.0.1:%d/" % httpd.server_address[1]
    say(url)
    if open_browser:
        threading.Timer(0.25, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
