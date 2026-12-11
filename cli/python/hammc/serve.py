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
import sys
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


# 作为 iframe 嵌进编辑器时，正文不再固定 34em：宽度跟着编辑器的预览窗格走，
# 于是「一行几个字」由中间那条分隔条决定。单独在浏览器里打开 `/` 时仍是 34em
# ——那边没有窗格可拖，短行更好读。
PANE_WIDTH_STYLE = """<style id="ham-fit">
body { max-width: none; }
</style>"""


def inject_pane_width(page: str) -> str:
    """插到正文之前、也就是渲染器那份 CSS 之后。

    渲染出的文档没有显式 `</head>`（只有 doctype + meta + style + title + body），
    所以不能按 `</head>` 定位；按 `</head>` 找不到时退到 `<body>`。顺序很重要：
    两条规则同为 `body` 选择器、特异性相同，后出现的才生效——插到前面等于没插，
    实测过：预览仍然卡在 34em。
    """
    low = page.lower()
    for marker in ("</head>", "<body"):
        i = low.rfind(marker)
        if i >= 0:
            return page[:i] + PANE_WIDTH_STYLE + page[i:]
    return page + PANE_WIDTH_STYLE


def error_page(message: str) -> str:
    return ERROR_PAGE.replace("__MESSAGE__", _html.escape(message))


# 编辑器 UI 不在这里。它是一组**静态文件**（index.html / app.css / app.js），
# 放在 App/Desktop/ui/ 下，由 `_ui_asset` 从磁盘读出来发出去。
#
# 为什么不内嵌：那段 HTML/JS 是**所有平台共用**的界面（浏览器、Tauri 壳、
# 将来别的宿主），一旦写死在 Python 字符串里，改一个样式就要跟转义打架，
# 而且 Swift 版永远没法当它的宿主——GUI 会被绑在某一种实现上。

def default_ui_dir() -> str:
    """找 UI 目录。找不到返回空串，由调用方给出可读的错误。

    顺序：HAM_UI_DIR → 冻结包自带的 ui/ → hammc/ui → 仓库里的 App/Desktop/ui。
    最后一项是"直接从源码目录跑"的场景：cli/python/hammc/ 往上三层就是仓库根。
    """
    env = os.environ.get("HAM_UI_DIR")
    if env and os.path.isdir(env):
        return env
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = os.path.join(base, "ui")
        if os.path.isdir(cand):
            return cand
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "ui"),
                 os.path.join(here, "..", "..", "..", "App", "Desktop", "ui")):
        if os.path.isdir(cand):
            return os.path.abspath(cand)
    return ""


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "hamc"
    source_path = ""
    source_dir = "."
    editable = False            # 只有 --edit 才允许 POST /__save
    ui_dir = ""                 # 空 = 用 default_ui_dir() 现算（测试直接建 Handler 也能用）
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
        if path.startswith("/__ui/"):
            return self._ui_asset(path[len("/__ui/"):])
        if path in ("/", "/index.html"):
            if self.editable:
                return self._ui_asset("index.html")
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
        # `/__preview` 是嵌在编辑器里的那一份：正文宽度交给窗格决定。
        # `/` 是单独在浏览器里打开的整页，保留 34em 的短行。
        path = urllib.parse.urlsplit(self.path).path
        if path == "/__preview":
            html = inject_pane_width(html)
        return self._send_text(inject(html), "text/html")

    def _ui_asset(self, rel: str) -> None:
        """发 App/Desktop/ui 里的文件。UI 是我们自己的目录，但仍然防路径逃逸——
        `urllib.parse.unquote` 之后 `..` 是真实存在的字符，不能省这一步。"""
        root = self.ui_dir or default_ui_dir()
        if not root:
            return self._send_text(
                "找不到编辑器 UI 目录。\n"
                "从仓库直接跑时它应该在 App/Desktop/ui/；打包版请确认 ui/ 被打了进去；\n"
                "也可以用 HAM_UI_DIR 显式指定。\n",
                "text/plain", 500)
        target = os.path.abspath(os.path.join(root, urllib.parse.unquote(rel).lstrip("/")))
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
