// hamc 命令行入口（复用 HamCore）

import Foundation

let args = CommandLine.arguments
let version = "0.2.0"

func err(_ msg: String, code: Int32 = 1) -> Never {
    FileHandle.standardError.write(Data("error: \(msg)\n".utf8))
    exit(code)
}

// --lang 必须在任何输出之前生效（包括 --help）
if let li = args.firstIndex(of: "--lang") {
    guard li + 1 < args.count, let lang = Lang.from(args[li + 1]) else {
        FileHandle.standardError.write(Data("error: --lang 需要 zh 或 en / --lang takes zh or en\n".utf8))
        exit(2)
    }
    Lang.explicit = lang
    Lang.current = lang
}
if let eq = args.first(where: { $0.hasPrefix("--lang=") }),
   let lang = Lang.from(String(eq.dropFirst("--lang=".count))) {
    Lang.explicit = lang
    Lang.current = lang
}

if args.contains("--test") {
    exit(runTests())
}
if args.contains("--version") || args.contains("-V") {
    print("hamc \(version)  (Hammurabi reference renderer, Swift)")
    exit(0)
}
if args.contains("--help") || args.contains("-h") || args.count < 2 {
    print(T("""
    用法: hamc <文件.ham> [选项]
          hamc check <文件.ham|.hl>...   只检查，不渲染
          hamc <文件.hl>                 作为 Python 脚本执行

      -o, --output <路径>   写入指定文件（写完不自动打开，会提示打开的命令）
          --open            渲染后在浏览器打开；与 -o 同用时打开写出的那个文件
          --stdout          强制输出 HTML 到 stdout（管道时自动如此）
          --plain           关闭语法高亮
          --serve           起本地预览服务器，边改边看（默认 127.0.0.1:8712）
          --edit            配合 --serve：网页左侧可直接改字并 Cmd/Ctrl-S 存回
          --port <端口>     配合 --serve；0 表示随便挑一个空闲端口
          --lang <zh|en>    消息语言；默认依次取 HAM_LANG、LC_*、系统语言
      -V, --version         显示版本（小写 -v 预留给 --verbose）
          --test            运行内置自检
      -h, --help            显示本帮助

      --serve / --edit / --port 只有 Python 版提供；Swift 版不含本地预览服务器。

    退出码: 0 成功 / 1 内容错误 / 2 用法错误 / 3 版本不支持
    """, """
    usage: hamc <file.ham> [options]
           hamc check <file.ham|.hl>...  check only, no rendering
           hamc <file.hl>                run as a Python script

      -o, --output <path>   write to this file (does not open it; prints how to view)
          --open            open in a browser after rendering; with -o, opens that file
          --stdout          force HTML to stdout (automatic when piped)
          --plain           disable syntax highlighting
          --serve           serve a local preview that reloads as you edit (127.0.0.1:8712)
          --edit            with --serve: edit the source in the page, save with Cmd/Ctrl-S
          --port <port>     with --serve; 0 picks any free port
          --lang <zh|en>    message language; defaults to HAM_LANG, then LC_*, then system
      -V, --version         print version (lowercase -v is reserved for --verbose)
          --test            run built-in self-test
      -h, --help            show this help

      --serve / --edit / --port is Python-build only; the Swift build has no local server.

    exit codes: 0 ok / 1 content error / 2 usage error / 3 unsupported version
    """))
    exit(args.count < 2 ? 2 : 0)
}

#if os(macOS)
let opener = "open"
#else
let opener = "xdg-open"
#endif

let plain = args.contains("--plain")
let forceStdout = args.contains("--stdout")
// 输出到终端时打开浏览器；被管道或重定向时输出 HTML。
let toTerminal = isatty(STDOUT_FILENO) != 0
let openAfter = args.contains("--open") || (toTerminal && !forceStdout && !args.contains("-o") && !args.contains("--output") && !args.contains(where: { $0.hasPrefix("--output=") }))

var outputPath: String? = nil
var skipNext = false
for (k, a) in args.enumerated() {
    if skipNext { skipNext = false; continue }
    if a == "-o" || a == "--output" {
        guard k + 1 < args.count else { err(T("--output 缺少参数", "--output needs a path"), code: 2) }
        outputPath = args[k + 1]
        skipNext = true
    } else if a.hasPrefix("--output=") {
        outputPath = String(a.dropFirst("--output=".count))
    }
}

// 收集全部位置参数。以前只取第一个，导致 `hamc a.html b.ham` 静默丢弃 b.ham，
// 再把 a.html 当输入——报错指向错误的文件，真正的原因看不见。
// 子命令：`hamc check FILE...`（只检查，不渲染）
if args.count > 1, args[1] == "check" {
    var files: [String] = []
    var k = 2
    while k < args.count {
        let a = args[k]
        if a.hasPrefix("-") {
            if a == "--lang" { k += 2; continue }   // 已被前面处理
            k += 1; continue
        }
        files.append(a)
        k += 1
    }
    if files.isEmpty {
        err(T("check 需要一个或多个文件（-h 查看用法）",
              "check needs one or more files (try -h)"), code: 2)
    }
    var problems = 0
    var sawUnsupported = false
    for f in files {
        guard let data = FileManager.default.contents(atPath: f) else {
            err(T("无法读取 \(f)", "cannot read \(f)"))
        }
        let found = Check.lint(Array(data), path: f)
        for p in found {
            let where_ = p.line > 0 ? "\(f):\(p.line)" : f
            if p.severity == "warning" {
                // 警告不影响退出码：图可能是构建时才生成的
                FileHandle.standardError.write(Data("\(where_): warning: \(p.message)\n".utf8))
                continue
            }
            problems += 1
            if p.exitCode == 3 { sawUnsupported = true }
            FileHandle.standardError.write(Data("\(where_): error: \(p.message)\n".utf8))
        }
    }
    if problems == 0 {
        if !files.isEmpty {
            FileHandle.standardError.write(Data(T("检查通过：\(files.count) 个文件\n",
                                                  "ok: \(files.count) file(s)\n").utf8))
        }
        exit(0)
    }
    exit(sawUnsupported ? 3 : 1)
}

// 未知选项必须报错：以前静默跳过，`hamc --plane x.ham` 会当成"没给 --plain"照渲染，
// 打字错误的代价是"看起来成功了，但没生效"。
let knownFlags: Set<String> = ["--open", "--stdout", "--plain", "-h", "--help", "-V", "--version", "--test",
                               "--serve", "--edit"]
var positionals: [String] = []
var i = 1
var wantValue = false
while i < args.count {
    let a = args[i]
    if wantValue { wantValue = false; i += 1; continue }
    if a == "-o" || a == "--output" || a == "--lang" || a == "--port" { wantValue = true; i += 1; continue }
    if a.hasPrefix("--output=") || a.hasPrefix("--port=") { i += 1; continue }
    if a.hasPrefix("-") {
        // 大小写混淆是这里最常见的误用。-v 预留给 --verbose（curl/python 的约定）
        if a == "-v" {
            err(T("-v 预留给 --verbose；显示版本请用 -V 或 --version",
                  "-v is reserved for --verbose; use -V or --version for the version"), code: 2)
        }
        guard knownFlags.contains(a) else {
            err(T("未知选项 \(a)（-h 查看用法）", "unknown option \(a) (try -h)"), code: 2)
        }
        i += 1
        continue
    }
    positionals.append(a)
    i += 1
}
if positionals.count > 1 {
    // 若恰好一个参数带 Hammurabi 扩展名，几乎可以断定它是输入，其余是误放的输出。
    let exts = [".ham", ".hammu", ".hl"]
    let sourceLike = positionals.filter { p in exts.contains { p.hasSuffix($0) } }
    var hint = ""
    var enHint = ""
    if sourceLike.count == 1, let src = sourceLike.first,
       let extra = positionals.first(where: { $0 != src }) {
        hint = "\n       看你的写法，应该是：\n         hamc \(src) -o \(extra)"
        enHint = "\n       you probably meant:\n         hamc \(src) -o \(extra)"
    }
    err(T("多余的参数：\(positionals[1])\n       一次只处理一个输入文件，输出位置请用 -o。\(hint)",
          "unexpected argument: \(positionals[1])\n       only one input file is accepted; use -o for the output.\(enHint)"), code: 2)
}
guard let path = positionals.first else { err(T("缺少文件参数（-h 查看用法）", "missing file argument (try -h)"), code: 2) }
// 本地预览服务器是 Python 版独有的（http.server 一个模块的事；Swift 侧没有等价物）。
// 这里必须明确说出来，否则用户会以为是打错了选项。
if args.contains("--serve") || args.contains("--edit")
    || args.contains(where: { $0 == "--port" || $0.hasPrefix("--port=") }) {
    err(T("--serve / --edit / --port 只有 Python 版提供（pip 装的那个）；Swift 版不含本地预览服务器。\n"
          + "       想边改边看：pip 版 hamc 文档.ham --serve [--edit]",
          "--serve / --edit / --port is Python-build only; the Swift build has no local preview server.\n"
          + "       for live preview: pip-installed hamc FILE.ham --serve [--edit]"), code: 2)
}
guard let data = FileManager.default.contents(atPath: path) else {
    err(T("无法读取 \(path)", "cannot read \(path)"))
}
// 把 HTML 当输入是最常见的误用：给出指向性提示，而不是只说"不是 .ham"
let head = String(bytes: data.prefix(256), encoding: .utf8)?.lowercased() ?? ""
let looksLikeHTML = head.contains("<!doctype") || head.contains("<html") || head.contains("<meta charset")

// %!HL：Hammurabi Launcher，交给 Python 执行（§8）
let sniffed = try? Sniffer.sniff(Array(data))
if let h = sniffed, h.isLauncher {
    for (flag, given) in [("-o", outputPath != nil), ("--open", openAfter),
                          ("--stdout", forceStdout), ("--plain", plain)] where given {
        err(T("\(flag) 只用于渲染 .ham；.hl 是脚本，直接 hamc \(path) 执行",
              "\(flag) only applies to rendering .ham; .hl is a script — run it with: hamc \(path)"),
            code: 2)
    }
    do {
        exit(try Launcher.run(path: path, raw: Array(data)))
    } catch let e as HamError {
        FileHandle.standardError.write(Data("error: \(e.message)\n".utf8))
        exit(Int32(e.exitCode))
    } catch {
        err("\(error)")
    }
}

do {
    let sourceDir = (path as NSString).deletingLastPathComponent
    let base = (path as NSString).deletingPathExtension
    let tmpURL = FileManager.default.temporaryDirectory
        .appendingPathComponent((base as NSString).lastPathComponent + ".html")

    // 相对图片/链接按 .ham 所在目录解析，再换算到输出位置
    // 输出位置：显式 -o 优先；否则 --open 走临时目录
    let writeTo: String? = outputPath ?? (openAfter ? tmpURL.path : nil)

    // 相对图片/链接按 .ham 所在目录解析，再换算到输出位置
    let paths: Render.PathContext
    if let out = outputPath {
        paths = .init(sourceDir: sourceDir,
                      outputDir: (out as NSString).deletingLastPathComponent.isEmpty
                          ? FileManager.default.currentDirectoryPath
                          : URL(fileURLWithPath: out).deletingLastPathComponent().path,
                      absoluteLocal: false)
    } else if openAfter {
        paths = .init(sourceDir: sourceDir,
                      outputDir: tmpURL.deletingLastPathComponent().path,
                      absoluteLocal: true)
    } else {
        paths = .none
    }

    let html = try Render.document(Array(data), plain: plain, paths: paths)

    if let target = writeTo {
        try html.write(toFile: target, atomically: true, encoding: .utf8)
        // 静默成功是上次的教训：用完 -o 之后人不知道该去哪看。
        FileHandle.standardError.write(Data(T("已写入 \(target)\n", "wrote \(target)\n").utf8))
        if openAfter {
            _ = try? Process.run(URL(fileURLWithPath: opener), arguments: [target])
        } else {
            let tip = T("用浏览器打开：\(opener) \(target)\n", "open it in a browser: \(opener) \(target)\n")
            FileHandle.standardError.write(Data(tip.utf8))
        }
    } else {
        print(html)
    }
} catch let e as HamError {
    FileHandle.standardError.write(Data("error: \(e.message)\n".utf8))
    if looksLikeHTML {
        let tip = T("       这文件看起来是渲染后的 HTML，不是 .ham 源文件。\n"
            + "       正确顺序是「输入在前、-o 在后」：\n"
            + "         hamc <输入.ham> -o <输出.html>\n",
            "       this looks like rendered HTML, not a .ham source file.\n"
            + "       the order is: input first, -o last:\n"
            + "         hamc <input.ham> -o <output.html>\n")
        FileHandle.standardError.write(Data(tip.utf8))
    }
    exit(Int32(e.exitCode))
} catch {
    err("\(error)")
}
