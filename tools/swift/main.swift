// hamc 命令行入口（复用 HamCore）

import Foundation

let args = CommandLine.arguments
let version = "0.1.0"

func err(_ msg: String, code: Int32 = 1) -> Never {
    FileHandle.standardError.write(Data("error: \(msg)\n".utf8))
    exit(code)
}

if args.contains("--test") {
    exit(runTests())
}
if args.contains("--version") || args.contains("-V") {
    print("hamc \(version)  (Hammurabi reference renderer, Swift)")
    exit(0)
}
if args.contains("--help") || args.contains("-h") || args.count < 2 {
    print("""
    用法: hamc <文件.ham> [选项]

      -o, --output <路径>   写入指定文件（写完不自动打开，会给出去哪看的提示）
          --open            渲染后在浏览器打开；与 -o 同用时打开写出的那个文件
          --stdout          强制输出 HTML 到 stdout（管道时自动如此）
          --plain           关闭语法高亮
      -V, --version         显示版本
          --test            运行内置自检
      -h, --help            显示本帮助

    退出码: 0 成功 / 1 内容错误 / 2 用法错误 / 3 版本不支持
    """)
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
        guard k + 1 < args.count else { err("--output 缺少参数", code: 2) }
        outputPath = args[k + 1]
        skipNext = true
    } else if a.hasPrefix("--output=") {
        outputPath = String(a.dropFirst("--output=".count))
    }
}

// 收集全部位置参数。以前只取第一个，导致 `hamc a.html b.ham` 静默丢弃 b.ham，
// 再把 a.html 当输入——报错指向错误的文件，真正的原因看不见。
var positionals: [String] = []
var i = 1
var wantValue = false
while i < args.count {
    let a = args[i]
    if wantValue { wantValue = false; i += 1; continue }
    if a == "-o" || a == "--output" { wantValue = true; i += 1; continue }
    if a.hasPrefix("-") { i += 1; continue }
    positionals.append(a)
    i += 1
}
if positionals.count > 1 {
    // 若恰好一个参数带 Hammurabi 扩展名，几乎可以断定它是输入，其余是误放的输出。
    let exts = [".ham", ".hammu", ".hl"]
    let sourceLike = positionals.filter { p in exts.contains { p.hasSuffix($0) } }
    var hint = ""
    if sourceLike.count == 1, let src = sourceLike.first,
       let extra = positionals.first(where: { $0 != src }) {
        hint = "\n       看你的写法，应该是：\n         hamc \(src) -o \(extra)"
    }
    err("多余的参数：\(positionals[1])\n       一次只处理一个输入文件，输出位置请用 -o。\(hint)", code: 2)
}
guard let path = positionals.first else { err("缺少文件参数（-h 查看用法）", code: 2) }
guard let data = FileManager.default.contents(atPath: path) else {
    err("无法读取 \(path)")
}
// 把 HTML 当输入是最常见的误用：给出指向性提示，而不是只说"不是 .ham"
let head = String(bytes: data.prefix(256), encoding: .utf8)?.lowercased() ?? ""
let looksLikeHTML = head.contains("<!doctype") || head.contains("<html") || head.contains("<meta charset")

// %!HL：Hammurabi Launcher，交给 Python 执行（§8）
if Launcher.detect(Array(data)) {
    do {
        exit(try Launcher.run(path: path))
    } catch let e as HamError {
        FileHandle.standardError.write(Data("error: \(e.message)\n".utf8))
        exit(1)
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
        FileHandle.standardError.write(Data("已写入 \(target)\n".utf8))
        if openAfter {
            _ = try? Process.run(URL(fileURLWithPath: opener), arguments: [target])
        } else {
            let tip = "用浏览器打开：\(opener) \(target)\n"
            FileHandle.standardError.write(Data(tip.utf8))
        }
    } else {
        print(html)
    }
} catch let e as HamError {
    FileHandle.standardError.write(Data("error: \(e.message)\n".utf8))
    if looksLikeHTML {
        let tip = "       这文件看起来是渲染后的 HTML，不是 .ham 源文件。\n"
            + "       正确顺序是「输入在前、-o 在后」：\n"
            + "         hamc <输入.ham> -o <输出.html>\n"
        FileHandle.standardError.write(Data(tip.utf8))
    }
    exit(e.message.contains("不支持的格式版本") ? 3 : 1)
} catch {
    err("\(error)")
}
