"""`serve.py` —— `hamc --serve` 的本地预览服务器。

    python3 cli/python/tests/test_serve.py

真的起一个服务器（端口 0），用 urllib 打进去。这里能测到 crosscheck 结构上
测不到的东西：HTTP 状态码、Host 校验、路径逃逸、浏览器侧注入。
"""

import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import render  # noqa: E402
import serve  # noqa: E402


class Server:
    """上下文管理器：起一个只在测试期间活着的服务器。"""

    def __init__(self, source, root=None, editable=False):
        self.source = source
        self.root = root or os.path.dirname(source)
        self.editable = editable

    def __enter__(self):
        serve.Handler.source_path = os.path.abspath(self.source)
        serve.Handler.source_dir = os.path.abspath(self.root)
        serve.Handler.editable = self.editable
        serve.Handler.render_document = staticmethod(render.render)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        return False

    def get(self, path, host=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path))
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers.get("Content-Type", ""), e.read().decode("utf-8", "replace")

    def post(self, path, body, ctype="application/json", origin=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=data, method="POST")
        if ctype:
            req.add_header("Content-Type", ctype)
        if origin:
            req.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode("utf-8", "replace")


class ServeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        # root 放在临时目录里，好让"兄弟目录 rootx"也落在同一个临时目录下
        self.root = os.path.join(self.dir.name, "root")
        os.makedirs(self.root)
        self.src = os.path.join(self.root, "a.ham")
        self.write(b"%!HAM 0.2\n# \xe6\xa0\x87\xe9\xa2\x98\n\n\xe6\xad\xa3\xe6\x96\x87\xe3\x80\x82\n")

    def write(self, raw):
        with open(self.src, "wb") as fh:
            fh.write(raw)

    def test_document_is_rendered_and_instrumented(self):
        with Server(self.src) as s:
            code, ctype, body = s.get("/")
        self.assertEqual(code, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn("<h1>", body)
        self.assertIn("标题", body)
        self.assertIn("/__mtime", body)          # 轮询脚本已注入
        self.assertLess(body.index("/__mtime"), body.rindex("</body>"))

    def test_rerender_reflects_edits_without_restart(self):
        with Server(self.src) as s:
            first = s.get("/")[2]
            self.write(b"%!HAM 0.2\n# \xe6\x96\xb0\xe6\xa0\x87\xe9\xa2\x98\n")
            second = s.get("/")[2]
        self.assertIn("标题", first)
        self.assertIn("新标题", second)

    def test_preview_drops_the_measure_but_document_keeps_it(self):
        # `/__preview` 是嵌在编辑器里的那一份：宽度交给窗格，拖动分隔条就能改
        # 「一行几个字」。`/` 是单独打开的整页，保留 34em 的短行更好读。
        with Server(self.src) as s:
            preview = s.get("/__preview")[2]
            document = s.get("/")[2]
        self.assertIn(serve.PANE_WIDTH_STYLE, preview)
        self.assertIn("max-width: 34em", document)
        self.assertNotIn("ham-fit", document)

    def test_mtime_is_numeric(self):
        with Server(self.src) as s:
            code, _, body = s.get("/__mtime")
        self.assertEqual(code, 200)
        self.assertTrue(body.isdigit(), body)

    def test_mtime_reports_missing_file(self):
        with Server(os.path.join(self.root, "gone.ham")) as s:
            _, _, body = s.get("/__mtime")
            self.assertTrue(body.startswith("ERR "), body)
            code, _, page = s.get("/")
            self.assertIn("渲染失败", page)

    def test_broken_syntax_shows_error_page_not_crash(self):
        self.write(b"%!HAM 0.2\n# ^Size=1 \xe6\xa0\x87\xe9\xa2\x98\n")
        with Server(self.src) as s:
            code, ctype, body = s.get("/")
        self.assertEqual(code, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn("渲染失败", body)
        self.assertIn("^Size", body)
        self.assertIn("/__mtime", body)          # 错误页也要能自动刷新回正常页

    def test_static_file_served_with_mime(self):
        os.makedirs(os.path.join(self.root, "img"))
        with open(os.path.join(self.root, "img", "a.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n")
        with Server(self.src) as s:
            code, ctype, _ = s.get("/img/a.png")
        self.assertEqual(code, 200)
        self.assertEqual(ctype, "image/png")

    def test_path_escape_is_not_found(self):
        with Server(self.src) as s:
            for bad in ("/../a.ham", "/..%2fa.ham", "/%2e%2e/%2e%2e/etc/passwd"):
                self.assertEqual(s.get(bad)[0], 404, bad)

    def test_sibling_prefix_is_not_mistaken_for_child(self):
        # /root/abc 不该匹配到 /rootx：靠 root + os.sep 的前缀判断
        sibling = self.root + "x"
        os.makedirs(sibling)
        with open(os.path.join(sibling, "s.txt"), "w") as fh:
            fh.write("secret")
        with Server(self.src) as s:
            self.assertEqual(s.get("/../rootx/s.txt")[0], 404)

    def test_foreign_host_header_is_forbidden(self):
        # DNS rebinding：别的网页把域名解析到 127.0.0.1 后想来读文件
        with Server(self.src) as s:
            self.assertEqual(s.get("/", host="evil.example")[0], 403)
            self.assertEqual(s.get("/__mtime", host="evil.example")[0], 403)
            self.assertEqual(s.get("/", host="localhost:%d" % s.port)[0], 200)


class EditTest(unittest.TestCase):
    """`--edit`：浏览器写回文件。默认只读是安全基线，这里逐个钉住。"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = self.dir.name
        self.src = os.path.join(self.root, "a.ham")
        self.write(b"%!HAM 0.2\n# \xe6\xa0\x87\xe9\xa2\x98\n")

    def write(self, raw):
        with open(self.src, "wb") as fh:
            fh.write(raw)

    def read(self):
        with open(self.src, "rb") as fh:
            return fh.read()

    def origin(self, s):
        return "http://127.0.0.1:%d" % s.port

    def test_read_only_mode_refuses_to_write(self):
        with Server(self.src) as s:
            self.assertIn("<h1>", s.get("/")[2])           # 只读时 / 是渲染结果，不是编辑页
            code, _ = s.post("/__save", {"text": "x", "mtime": "0"},
                             origin=self.origin(s))
        self.assertEqual(code, 403)
        self.assertIn("标题", self.read().decode("utf-8"))

    def test_edit_mode_serves_editor_page(self):
        with Server(self.src, editable=True) as s:
            code, ctype, body = s.get("/")
            self.assertEqual(code, 200)
            self.assertIn("HamPreview · 编辑", body)
            self.assertIn("/__preview", body)
            self.assertIn("<h1>", s.get("/__preview")[2])

    def test_editor_page_is_a_static_file_not_inline(self):
        """编辑页必须从磁盘读：它是三平台共用的界面，不属于任何一套实现。

        内嵌在 Python 字符串里的后果不是"不好看"，是 Swift 版永远当不了宿主，
        而且改一个样式要跟转义打架。这条测试钉住这个结构。
        """
        with Server(self.src, editable=True) as s:
            _, _, body = s.get("/")
            self.assertNotIn("<style>", body)              # 样式不在页面里
            self.assertNotIn("function save", body)        # 逻辑也不在页面里
            self.assertIn("/__ui/app.css", body)
            self.assertIn("/__ui/app.js", body)

            code, ctype, css = s.get("/__ui/app.css")
            self.assertEqual(code, 200)
            self.assertTrue(ctype.startswith("text/css"), ctype)
            self.assertIn("#gutter", css)

            code, ctype, js = s.get("/__ui/app.js")
            self.assertEqual(code, 200)
            self.assertIn("javascript", ctype)
            self.assertIn("__save", js)

    def test_ui_dir_rejects_path_escape(self):
        with Server(self.src, editable=True) as s:
            self.assertEqual(s.get("/__ui/../serve.py")[0], 404)
            self.assertEqual(s.get("/__ui/%2e%2e/serve.py")[0], 404)

    def test_source_round_trip(self):
        with Server(self.src, editable=True) as s:
            _, _, body = s.get("/__src")
        got = json.loads(body)
        self.assertEqual(got["text"], "%!HAM 0.2\n# 标题\n")
        self.assertFalse(got["crlf"])

    def test_source_flags_crlf(self):
        self.write(b"%!HAM 0.2\r\n# \xe6\xa0\x87\xe9\xa2\x98\r\n")
        with Server(self.src, editable=True) as s:
            got = json.loads(s.get("/__src")[2])
        self.assertTrue(got["crlf"])

    def test_save_writes_exact_bytes(self):
        new = "%!HAM 0.2\n# 改过的\n\n  两个前导空格是内容\n"
        with Server(self.src, editable=True) as s:
            seen = json.loads(s.get("/__src")[2])["mtime"]
            code, body = s.post("/__save", {"text": new, "mtime": seen},
                                origin=self.origin(s))
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)["mtime"],
                             str(os.stat(self.src).st_mtime_ns))
        self.assertEqual(self.read(), new.encode("utf-8"))

    def test_save_rejects_stale_mtime(self):
        with Server(self.src, editable=True) as s:
            seen = json.loads(s.get("/__src")[2])["mtime"]
            self.write(b"%!HAM 0.2\n# \xe5\x88\xab\xe4\xba\xba\xe6\x94\xb9\xe7\x9a\x84\n")
            code, body = s.post("/__save", {"text": "clobber", "mtime": seen},
                                origin=self.origin(s))
            self.assertEqual(code, 409)
            self.assertTrue(json.loads(body)["conflict"])
        self.assertIn(b"\xe5\x88\xab\xe4\xba\xba", self.read())   # 别人的改动还在

    def test_mtime_survives_the_json_trip_exactly(self):
        """回归：mtime 是纳秒级整数（1.8e18），超过 JS Number 的 2^53。

        早先按数字传，浏览器拿到的是舍入后的值，回传时再也对不上，
        于是**每一次保存都 409**——页面看起来正常，就是存不进去。
        所以线上格式必须是字符串。
        """
        with Server(self.src, editable=True) as s:
            raw = s.get("/__src")[2]
        self.assertIn('"mtime": "', raw, raw)          # 引号：字符串而不是数字
        got = json.loads(raw)["mtime"]
        self.assertIsInstance(got, str)
        self.assertEqual(got, str(os.stat(self.src).st_mtime_ns))
        self.assertGreater(int(got), 2 ** 53, "这个断言本身要求时间戳大到会丢精度")

    def test_save_needs_local_origin(self):
        with Server(self.src, editable=True) as s:
            seen = json.loads(s.get("/__src")[2])["mtime"]
            for bad in (None, "http://evil.example", "null"):
                code, _ = s.post("/__save", {"text": "x", "mtime": seen}, origin=bad)
                self.assertEqual(code, 403, bad)
            self.assertEqual(
                s.post("/__save", {"text": "x", "mtime": seen},
                       origin="http://localhost:%d" % s.port)[0], 200)

    def test_save_needs_json_content_type(self):
        # 表单能跨站发，但发不出 application/json —— 这是最便宜的 CSRF 挡板
        with Server(self.src, editable=True) as s:
            seen = json.loads(s.get("/__src")[2])["mtime"]
            code, _ = s.post("/__save", b"text=x", ctype="application/x-www-form-urlencoded",
                             origin=self.origin(s))
            self.assertEqual(code, 415)
            code, _ = s.post("/__save", b"text=x", ctype=None, origin=self.origin(s))
            self.assertEqual(code, 415)

    def test_save_rejects_malformed_payload(self):
        with Server(self.src, editable=True) as s:
            for bad in (b"not json", b"{}", b'{"text": 1, "mtime": "0"}'):
                code, _ = s.post("/__save", bad, origin=self.origin(s))
                self.assertEqual(code, 400, bad)

    def test_unknown_post_path_is_not_found(self):
        with Server(self.src, editable=True) as s:
            self.assertEqual(s.post("/__nope", {}, origin=self.origin(s))[0], 404)


class InjectTest(unittest.TestCase):
    def test_script_goes_before_body_close(self):
        out = serve.inject("<html><body>x</body></html>")
        self.assertTrue(out.startswith("<html><body>x"))
        self.assertIn(serve.RELOAD_SCRIPT, out)
        self.assertLess(out.index("</body>"), out.index("</html>"))

    def test_appends_when_no_body_tag(self):
        out = serve.inject("<p>x</p>")
        self.assertTrue(out.startswith("<p>x</p>"))
        self.assertTrue(out.endswith(serve.RELOAD_SCRIPT))

    def test_pane_width_goes_after_the_renderer_css(self):
        # 顺序决定成败：两条都是 `body` 选择器、特异性相同，插到渲染器那份
        # CSS 之前等于没插（实测：预览仍卡在 34em）。
        page = "<!doctype html><style>body{max-width:34em}</style><title>t</title><body>x"
        out = serve.inject_pane_width(page)
        self.assertLess(out.index("max-width:34em"), out.index(serve.PANE_WIDTH_STYLE))
        self.assertLess(out.index(serve.PANE_WIDTH_STYLE), out.index("<body"))

    def test_pane_width_falls_back_to_head_close(self):
        out = serve.inject_pane_width("<html><head></head><body>x</body></html>")
        self.assertLess(out.index(serve.PANE_WIDTH_STYLE), out.index("</head>"))

    def test_error_page_escapes_message(self):
        page = serve.error_page("<script>alert(1)</script> & ^Size")
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&amp;", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
