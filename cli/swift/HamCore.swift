//
// HamCore —— `.ham` 的解析与渲染核心（非规范，参考实现）
//
// 供两个前端复用：命令行 `hamc`（main.swift）与 macOS 预览应用（HamPreview）。
// 实现的规范条款：§3（文件头与 shebang）、§6.1–§6.13（正文语法）。
// 与 cli/python/hammc/*.py 保持同一语义。
//

import Foundation

// MARK: - 语言（i18n）

/// 只支持两种：中文、英文。选择顺序见 `Lang.resolve()`。
enum Lang {
    case zh, en

    /// 显式设定（`--lang zh|en`）。一旦设定，忽略环境与系统。
    static var explicit: Lang?

    static var current: Lang = resolve()

    static func resolve() -> Lang {
        if let explicit { return explicit }
        let env = ProcessInfo.processInfo.environment
        // 1. HAM_LANG 优先
        if let v = env["HAM_LANG"], !v.isEmpty { return from(v) ?? .en }
        // 2. POSIX 的 LC_* / LANG。C / POSIX 视为"没有信号"——
        //    macOS 上 LANG=C.UTF-8 很常见，而用户系统语言可能是中文。
        for key in ["LC_ALL", "LC_MESSAGES", "LANG"] {
            if let v = env[key], !v.isEmpty, v != "C", v != "POSIX",
               !v.hasPrefix("C.") {
                return from(v) ?? .en
            }
        }
        // 3. 系统语言（macOS 读 AppleLanguages，与 LANG 无关）
        //    languageCode 是 macOS 13 才有的 API；12.x 上用 preferredLanguages。
        //    两者读的是同一份偏好列表，只是接口新旧不同（§7.0 第 4 条）。
        if #available(macOS 13.0, *) {
            if Locale.current.language.languageCode?.identifier == "zh" { return .zh }
        } else if Locale.preferredLanguages.first?.hasPrefix("zh") == true {
            return .zh
        }
        return .en
    }

    static func from(_ tag: String) -> Lang? {
        let t = tag.lowercased()
        if t.hasPrefix("zh") { return .zh }
        if t.hasPrefix("en") { return .en }
        return nil
    }
}

/// 消息按当前语言取其一。两段都写出来，避免"表在别处、键对不上"。
func T(_ zh: String, _ en: String) -> String {
    Lang.current == .zh ? zh : en
}

// MARK: - 错误

/// 解析循环在每行开头设置；HamError 构造时自动取走，因此所有 throw 站点
/// 无需改动即可带上行号（0 表示未知）。
enum SourcePos {
    nonisolated(unsafe) static var line = 0
}

struct HamError: Error, CustomStringConvertible {
    let message: String
    let line: Int
    /// 进程退出码。默认 1；版本不支持为 3。**不靠匹配文案判定**，
    /// 否则换成英文消息就失效。
    let exitCode: Int
    init(_ message: String, exitCode: Int = 1) {
        self.message = message
        self.line = SourcePos.line
        self.exitCode = exitCode
    }
    var description: String { message }
}

// MARK: - 字符分类

@inline(__always) func isAsciiAlnum(_ c: Character) -> Bool {
    guard let a = c.asciiValue else { return false }
    return (0x30...0x39).contains(a) || (0x41...0x5A).contains(a) || (0x61...0x7A).contains(a)
}

@inline(__always) func isAsciiUpper(_ c: Character) -> Bool {
    guard let a = c.asciiValue else { return false }
    return (0x41...0x5A).contains(a)
}

@inline(__always) func isAsciiPunct(_ c: Character) -> Bool {
    guard let a = c.asciiValue else { return false }
    return (0x21...0x2F).contains(a) || (0x3A...0x40).contains(a)
        || (0x5B...0x60).contains(a) || (0x7B...0x7E).contains(a)
}

func leadingCount(_ s: String, _ ch: Character) -> Int {
    var n = 0
    for c in s {
        if c == ch { n += 1 } else { break }
    }
    return n
}

// MARK: - §3 文件头

struct Header {
    let major: Int
    let minor: Int
    let bodyOffset: Int
    /// `%!HL`（Launcher）为 true，`%!HAM` 为 false。两者共用同一套头部规则，
    /// 但正文是不同物种（§5.10）：前者是 Python，后者是排版文本。
    var isLauncher: Bool = false
}

enum Sniffer {
    static let magic: [UInt8] = Array("%!HAM".utf8)
    static let launcherMagic: [UInt8] = Array("%!HL".utf8)
    static let bom: [UInt8] = [0xEF, 0xBB, 0xBF]
    static let shebang: [UInt8] = Array("#!".utf8)
    static let shebangMax = 127
    static let headerMax = 64
    /// 0 = 实验期，不承诺兼容（§4.1）。
    /// 0.2 取消了折行接续（§5.13），1.x 的文件必须被显式拒绝——
    /// 否则 `foo\` + 换行 会从"接续"悄悄变成"字面反斜杠 + 硬换行"。
    static let supportedMajor = 0

    static func hasPrefix(_ raw: [UInt8], _ prefix: [UInt8], at pos: Int) -> Bool {
        guard pos >= 0, pos + prefix.count <= raw.count else { return false }
        for k in 0..<prefix.count where raw[pos + k] != prefix[k] { return false }
        return true
    }

    /// 返回 nil 表示"非 .ham 文件"；头部不合规范时抛错（§3.5）。
    static func sniff(_ raw: [UInt8]) throws -> Header? {
        var pos = 0
        if hasPrefix(raw, bom, at: 0) { pos = bom.count }

        if hasPrefix(raw, shebang, at: pos) {
            let limit = min(pos + shebangMax, raw.count)
            var nl = -1
            var i = pos
            while i < limit {
                if raw[i] == 0x0A { nl = i; break }
                i += 1
            }
            if nl < 0 { return nil }
            pos = nl + 1
        }

        let remain = raw.count - pos
        var lineEnd = -1
        let scanLimit = min(pos + headerMax, raw.count)
        var i = pos
        while i < scanLimit {
            if raw[i] == 0x0A { lineEnd = i; break }
            i += 1
        }

        var line: [UInt8]
        var bodyOffset: Int
        if lineEnd >= 0 {
            line = Array(raw[pos..<lineEnd])
            bodyOffset = lineEnd + 1
        } else if remain <= headerMax {
            line = Array(raw[pos...])
            bodyOffset = raw.count
        } else {
            if hasPrefix(raw, magic, at: pos) {
                throw HamError(T("头部行超过 \(headerMax) 字节", "header line exceeds \(headerMax) bytes"))
            }
            return nil
        }

        let isLauncher: Bool
        let head: [UInt8]
        if hasPrefix(line, launcherMagic, at: 0) {
            isLauncher = true
            head = launcherMagic
        } else if hasPrefix(line, magic, at: 0) {
            isLauncher = false
            head = magic
        } else {
            return nil
        }

        let rest = Array(line.dropFirst(head.count))
        guard rest.first == 0x20 else {
            throw HamError(T("魔数后必须紧跟一个空格", "the magic number must be followed by one space"))
        }

        var version = Array(rest.dropFirst())
        while let last = version.last, last == 0x20 || last == 0x09 || last == 0x0D {
            version.removeLast()
        }

        let parts = version.split(separator: 0x2E, omittingEmptySubsequences: false)
        guard parts.count == 2 else {
            throw HamError(T("版本号必须形如 <major>.<minor>", "version must look like <major>.<minor>"))
        }
        let major = try parseComponent(parts[0], "major")
        let minor = try parseComponent(parts[1], "minor")
        return Header(major: major, minor: minor, bodyOffset: bodyOffset, isLauncher: isLauncher)
    }

    static func parseComponent(_ bytes: ArraySlice<UInt8>, _ what: String) throws -> Int {
        if bytes.isEmpty { throw HamError(T("版本号缺少 \(what)", "version is missing \(what)")) }
        if bytes.count > 9 { throw HamError(T("\(what) 超过 9 位", "\(what) has more than 9 digits")) }
        for b in bytes where b < 0x30 || b > 0x39 {
            throw HamError(T("\(what) 必须为十进制数字", "\(what) must be decimal digits"))
        }
        if bytes.count > 1 && bytes.first == 0x30 {
            throw HamError(T("\(what) 不得有前导零", "\(what) must not have leading zeros"))
        }
        return Int(String(decoding: bytes, as: UTF8.self))!
    }
}

// MARK: - 行处理（§6.3）

enum Lines {
    /// 正文只接受 U+0020 与 U+3000；其余"有宽度但看不见"的空格一律拒绝。
    static let bannedSpaces: [UInt32: String] = {
        var m: [UInt32: String] = [
            0x00A0: "不换行空格 U+00A0",
            0x1680: "Ogham 空格 U+1680",
            0x2028: "行分隔符 U+2028",
            0x2029: "段分隔符 U+2029",
            0x202F: "窄不换行空格 U+202F",
            0x205F: "中等数学空格 U+205F",
            0xFEFF: "零宽不换行空格 U+FEFF（只允许出现在文件开头）",
        ]
        for cp in UInt32(0x2000)...UInt32(0x200A) {
            m[cp] = String(format: "Unicode 空格 U+%04X", cp)
        }
        return m
    }()

    static func checkSpaces(_ line: String) throws {
        for scalar in line.unicodeScalars {
            let cp = scalar.value
            if cp == 0x09 {
                throw HamError(T("正文中不允许 TAB（§6.3 空白与缩进第 5 条）；代码块内除外", "TAB is not allowed in body text (§6.3 rule 5); code blocks excepted"))
            }
            if let name = bannedSpaces[cp] {
                throw HamError(T("不允许的空白字符：\(name)；正文只接受普通空格 U+0020 与全角空格 U+3000（§6.3）", "disallowed whitespace: \(name); body text accepts only U+0020 and U+3000 (§6.3)"))
            }
        }
    }

    static func split(_ text: String) throws -> [String] {
        var parts = text.components(separatedBy: "\n")
        if let last = parts.last, last.isEmpty { parts.removeLast() }
        var out: [String] = []
        for var line in parts {
            if line.hasSuffix("\r") { line.removeLast() }
            while line.hasSuffix(" ") { line.removeLast() }
            out.append(line)
        }
        return out
    }

    /// 块内每一行就是一个逻辑行。
    /// 0.2 取消了折行接续（§5.13），所以这里不再拼接任何东西；保留这个函数
    /// 是因为调用方按「物理行 → 逻辑行」的形状组织，改动收敛在一处。
    /// 转义保持原样，由行内解析统一处理。
    static func join(_ lines: [String]) -> [String] {
        lines
    }
}

// MARK: - 块级 AST

final class ListItem {
    var text: String
    var children: [ListItem] = []
    /// nil = 普通项；true/false = 任务项的勾选状态
    var task: Bool?
    init(_ text: String, task: Bool? = nil) {
        self.text = text
        self.task = task
    }
}

indirect enum Node {
    case blank(Int)
    case list(ordered: Bool, items: [ListItem])
    case quote([Node])
    case table(aligns: [String?], header: [String], rows: [[String]], line: Int)
    case codeBlock(info: String, lines: [String])
    case heading(level: Int, text: String, attr: LineAttrValue?, line: Int)
    case para([String], line: Int)
    case fence(name: String, cols: Int, body: [Node], caption: String?, line: Int)
}

final class Box {
    var nodes: [Node] = []
}

enum Patterns {
    /// `>` 后可选一个空格：返回剥掉一层后的内容；不是引用行则返回 nil。
    static func quoteLine(_ line: String) -> String? {
        guard line.hasPrefix(">") else { return nil }
        var rest = line.dropFirst()
        if rest.hasPrefix(" ") { rest = rest.dropFirst() }
        return String(rest)
    }

    /// `-`…`------` + 空格 + 内容。返回 (层级, 内容)；否则 nil。
    static func ulItem(_ line: String) -> (Int, String)? {
        let chars = Array(line)
        var n = 0
        while n < chars.count, chars[n] == "-" { n += 1 }
        guard (1...6).contains(n), n < chars.count, chars[n] == " " else { return nil }
        let content = String(chars[(n + 1)...])
        guard !content.isEmpty, content.first != " " else { return nil }
        return (n, content)
    }

    /// `1.` … `123456789.` + 空格 + 内容。返回 (序号, 内容)；否则 nil。
    static func olItem(_ line: String) -> (Int, String)? {
        let chars = Array(line)
        var n = 0
        while n < chars.count, isDigit(chars[n]) { n += 1 }
        guard (1...9).contains(n), n + 1 < chars.count,
              chars[n] == ".", chars[n + 1] == " " else { return nil }
        let content = String(chars[(n + 2)...])
        guard !content.isEmpty, content.first != " " else { return nil }
        return (Int(String(chars[0..<n]))!, content)
    }

    @inline(__always) static func isDigit(_ c: Character) -> Bool { c >= "0" && c <= "9" }

    /// 按未转义的 `|` 切分表格行。
    static func cells(_ line: String) -> [String] {
        var body = Array(line)
        if body.first == "|" { body.removeFirst() }
        var out: [String] = []
        var cur = ""
        var i = 0
        while i < body.count {
            if body[i] == "\\", i + 1 < body.count {
                cur.append(body[i]); cur.append(body[i + 1]); i += 2; continue
            }
            if body[i] == "|" {
                out.append(trimSpaces(cur)); cur = ""; i += 1; continue
            }
            cur.append(body[i]); i += 1
        }
        if trimSpaces(cur) != "" { out.append(trimSpaces(cur)) }
        return out
    }

    static func trimSpaces(_ s: String) -> String {
        var t = Substring(s)
        while t.first == " " { t = t.dropFirst() }
        while t.last == " " { t = t.dropLast() }
        return String(t)
    }

    /// `---` / `:---` / `:---:` / `---:` → nil / "left" / "center" / "right"
    static func alignOf(_ cell: String) -> String?? {
        var t = Array(trimSpaces(cell))
        guard t.count >= 3 else { return nil }
        let left = t.first == ":"
        if left { t.removeFirst() }
        let right = t.last == ":"
        if right { t.removeLast() }
        guard t.count >= 3, t.allSatisfy({ $0 == "-" }) else { return nil }
        if left && right { return .some("center") }
        if left { return .some("left") }
        if right { return .some("right") }
        return .some(nil)
    }

    static func taskPrefix(_ text: String) -> (Bool, String)? {
        let chars = Array(text)
        guard chars.count >= 3, chars[0] == "[", chars[2] == "]", chars[1] == " " || chars[1] == "x" || chars[1] == "X" else { return nil }
        guard chars.count == 3 || chars[3] == " " else { return nil }
        let rest = chars.count > 4 ? String(chars[4...]) : ""
        return (chars[1] != " ", rest)
    }
}

enum Blocks {
    /// 解析时记录每个顶层节点的起始行号，供 `hamc check` 报位置。
    nonisolated(unsafe) static var nodeLines: [Int] = []

    /// knownBlocks 默认即 1.0 注册表；显式传 nil 才关闭校验（§6.4 规则 7）。
    static func parse(_ lines: [String], knownBlocks: Set<String>? = Paras.blockNames,
                      offset: Int = 0) throws -> [Node] {
        let root = Box()
        var stack: [(cols: Int, name: String?, box: Box)] = [(-1, nil, root)]
        var pending = 0
        var codeCols = 0
        var codeInfo = ""
        var codeBuf: [String] = []
        var codeTarget: Box? = nil
        var quoteBuf: [String] = []
        var quoteStart = 0
        var listItems: [(level: Int, ordered: Bool, phys: [String])] = []
        var tableBuf: [String] = []

        func flushInto(_ dest: Box) throws {
            if !tableBuf.isEmpty {
                dest.nodes.append(try Blocks.parseTable(tableBuf))
                tableBuf = []
            }
            if !quoteBuf.isEmpty {
                dest.nodes.append(.quote(try Blocks.parse(quoteBuf, knownBlocks: knownBlocks,
                                                         offset: quoteStart - 1)))
                quoteBuf = []
            }
            if !listItems.isEmpty {
                dest.nodes.append(Blocks.buildList(listItems))
                listItems = []
            }
        }

        for (idx, ln) in lines.enumerated() {
            SourcePos.line = offset + idx + 1
            if let dest = codeTarget {
                if let (cols, rest) = codeFence(ln), cols >= codeCols, rest.isEmpty {
                    dest.nodes.append(.codeBlock(info: codeInfo, lines: codeBuf))
                    codeTarget = nil
                    codeBuf = []
                } else {
                    codeBuf.append(ln)
                }
                continue
            }

            if ln.isEmpty {
                try flushInto(stack[stack.count - 1].box)
                pending += 1
                continue
            }

            let target = stack[stack.count - 1].box
            if pending > 0 {
                target.nodes.append(.blank(pending))
                pending = 0
            }

            if let (cols, info) = codeFence(ln) {
                if !info.isEmpty, !isValidInfo(info) {
                    throw HamError(T("代码块信息串非法：\(info)（仅允许字母、数字与 + . # _ -）", "invalid code block info string: \(info) (letters, digits and + . # _ - only)"))
                }
                codeCols = cols
                codeInfo = info
                codeBuf = []
                codeTarget = target
                continue
            }

            try Lines.checkSpaces(ln)   // 只在代码块之外检查

            if ln.hasPrefix("|") {
                if !listItems.isEmpty {
                    target.nodes.append(Blocks.buildList(listItems))
                    listItems = []
                }
                if !quoteBuf.isEmpty {
                    target.nodes.append(.quote(try Blocks.parse(quoteBuf, knownBlocks: knownBlocks)))
                    quoteBuf = []
                }
                tableBuf.append(ln)
                continue
            }

            if let rest = Patterns.quoteLine(ln) {
                if !listItems.isEmpty {
                    target.nodes.append(Blocks.buildList(listItems))
                    listItems = []
                }
                if quoteBuf.isEmpty { quoteStart = SourcePos.line }
                quoteBuf.append(rest)
                continue
            }

            if let (level, content) = Patterns.ulItem(ln) {
                if !quoteBuf.isEmpty {
                    target.nodes.append(.quote(try Blocks.parse(quoteBuf, knownBlocks: knownBlocks)))
                    quoteBuf = []
                }
                if let first = listItems.first, first.ordered {
                    target.nodes.append(Blocks.buildList(listItems))
                    listItems = []
                }
                listItems.append((level: level, ordered: false, phys: [content]))
                continue
            }

            if let (_, content) = Patterns.olItem(ln) {
                if !quoteBuf.isEmpty {
                    target.nodes.append(.quote(try Blocks.parse(quoteBuf, knownBlocks: knownBlocks)))
                    quoteBuf = []
                }
                if let first = listItems.first, !first.ordered {
                    target.nodes.append(Blocks.buildList(listItems))
                    listItems = []
                }
                listItems.append((level: 1, ordered: true, phys: [content]))
                continue
            }


            try flushInto(target)

            let colons = leadingCount(ln, ":")
            if colons >= 3 {
                let rest = String(ln.dropFirst(colons))
                if rest.isEmpty {
                    if stack.count == 1 { throw HamError(T("孤立的闭栏", "unmatched closing fence")) }
                    let top = stack.removeLast()
                    guard colons == top.cols, let name = top.name else {
                        throw HamError(T("闭栏冒号数 \(colons) 与开栏 \(top.cols) 不匹配", "closing fence has \(colons) colons but the opening one has \(top.cols)"))
                    }
                    if name == "Rule", !top.box.nodes.isEmpty {
                        throw HamError(T("::: Rule 不接受内容：它是一条分隔线，内部应为空", "::: Rule takes no content: it is a rule, so the body must be empty"))
                    }
                    stack[stack.count - 1].box.nodes.append(
                        .fence(name: name, cols: colons, body: top.box.nodes, caption: nil, line: SourcePos.line))
                    continue
                }
                let name = try fenceName(rest, knownBlocks)
                stack.append((cols: colons, name: name, box: Box()))
                continue
            }

            let hashes = leadingCount(ln, "#")
            if (1...6).contains(hashes), ln.dropFirst(hashes).hasPrefix(" ") {
                let content = String(ln.dropFirst(hashes).dropFirst())
                if content.isEmpty { throw HamError(T("标题内容不能为空", "heading text cannot be empty")) }
                var attr: LineAttrValue?
                var text = content
                if Paras.isAttrStart(content) {
                    let v = try Paras.splitAttr(content, Paras.lineAttrs)
                    if v.has("Size") {
                        throw HamError(T("标题不能用 ^Size：`#` 的级别已决定字号，二者会冲突", "headings cannot use ^Size: the # level already sets the type size, so the two conflict"))
                    }
                    attr = v
                    text = v.content
                }
                target.nodes.append(.heading(level: hashes, text: text, attr: attr, line: SourcePos.line))
                continue
            }

            if let last = target.nodes.indices.last, case .para(var ls, let pl) = target.nodes[last] {
                ls.append(ln)
                target.nodes[last] = .para(ls, line: pl)
            } else {
                target.nodes.append(.para([ln], line: SourcePos.line))
            }
        }

        try flushInto(stack[stack.count - 1].box)
        if codeTarget != nil { throw HamError(T("未闭合的代码块", "unclosed code block")) }
        if pending > 0 { stack[stack.count - 1].box.nodes.append(.blank(pending)) }
        if stack.count != 1 { throw HamError(T("未闭合的围栏", "unclosed fence")) }
        try extractCaptions(&root.nodes)
        return root.nodes
    }

    /// 从 Figure 直接体内取出唯一的 `^Caption`，并摘掉该物理行。
    static func takeCaption(_ node: inout Node) throws -> String {
        guard case .fence(let name, let cols, var body, _, let fline) = node, name == "Figure" else {
            return ""
        }
        var found: [String] = []
        var kept: [Node] = []
        for child in body {
            guard case .para(var lines, let pl) = child else { kept.append(child); continue }
            var rest: [String] = []
            for ln in lines {
                guard let r = ln.range(of: "^Caption"), r.lowerBound == ln.startIndex,
                      r.upperBound == ln.endIndex || ln[r.upperBound] == " "
                else { rest.append(ln); continue }
                let text = String(ln.dropFirst("^Caption".count)).drop(while: { $0 == " " })
                if text.isEmpty { throw HamError(T("^Caption 缺少内容", "^Caption has no content")) }
                found.append(String(text))
            }
            if !rest.isEmpty { lines = rest; kept.append(.para(lines, line: pl)) }
        }
        body = kept
        if found.isEmpty { throw HamError(T("::: Figure 缺少 ^Caption：图必须有图注", "::: Figure is missing ^Caption: a figure needs a caption")) }
        if found.count > 1 {
            throw HamError(T("::: Figure 只能有一条 ^Caption（发现 \(found.count) 条）", "::: Figure takes exactly one ^Caption (found \(found.count))"))
        }
        node = .fence(name: name, cols: cols, body: body, caption: found[0], line: fline)
        return found[0]
    }

    static func extractCaptions(_ nodes: inout [Node]) throws {
        for i in nodes.indices {
            switch nodes[i] {
            case .fence(let name, _, _, _, _):
                if name == "Figure" { _ = try takeCaption(&nodes[i]) }
                if case .fence(_, _, var body, _, _) = nodes[i] {
                    try extractCaptions(&body)
                    if case .fence(let n, let c, _, let cap, let fl) = nodes[i] {
                        nodes[i] = .fence(name: n, cols: c, body: body, caption: cap, line: fl)
                    }
                }
            case .quote(var body):
                try extractCaptions(&body)
                nodes[i] = .quote(body)
            case .para(let lines, _):
                for ln in lines where ln.hasPrefix("^Caption") {
                    if ln.count == 8 || ln.dropFirst(8).hasPrefix(" ") {
                        throw HamError(T("^Caption 只能出现在 ::: Figure 的直接体内", "^Caption may appear only directly inside ::: Figure"))
                    }
                }
            default: break
            }
        }
    }

    /// 开栏行不合法时给出精确原因（§6.4 规则 6）。
    static func fenceName(_ rest: String, _ known: Set<String>?) throws -> String {
        guard rest.hasPrefix(" ") else {
            throw HamError(T("::: 之后必须恰好一个空格再接块名", "::: must be followed by exactly one space, then the block name"))
        }
        let name = String(rest.dropFirst())
        if name.isEmpty { throw HamError(T("::: 之后缺少块名", "::: is missing the block name")) }
        if name.contains(" ") || name.contains("\t") {
            throw HamError(T("块名之后不能再接内容（附加参数暂未支持）：\(name)", "nothing may follow the block name (arguments are not supported yet): \(name)"))
        }

        let chars = Array(name)
        var valid = isAsciiUpper(chars[0])
        if valid {
            for c in chars.dropFirst() where !isAsciiAlnum(c) { valid = false; break }
        }
        if !valid {
            if isAsciiUpper(chars[0]) {
                throw HamError(T("非法块名：\(name)（仅允许 ASCII 字母与数字，且首字母大写）", "invalid block name: \(name) (ASCII letters and digits only, starting uppercase)"))
            }
            let hint = suggest(name, known, "::: ")
            throw HamError(T("块名必须 PascalCase：\(name)\(hint)",
                             "block name must be PascalCase: \(name)\(hint)"))
        }

        if let known, !known.contains(name) {
            let hint = suggest(name, known, "::: ")
            throw HamError(T("未知块名 \(name)\(hint)", "unknown block name \(name)\(hint)"))
        }
        return name
    }

    /// 解析收集到的表格行（表头 + 分隔行 + 数据行）。
    static func parseTable(_ lines: [String]) throws -> Node {
        guard lines.count >= 2 else {
            throw HamError(T("表格至少需要两行：表头与分隔行", "a table needs at least two rows: header and delimiter"))
        }
        let header = Patterns.cells(lines[0])
        let seps = Patterns.cells(lines[1])
        guard seps.count == header.count else {
            throw HamError(T("表格分隔行的列数（\(seps.count)）与表头（\(header.count)）不一致", "table delimiter row has \(seps.count) columns but the header has \(header.count)"))
        }
        var aligns: [String?] = []
        for cell in seps {
            guard let a = Patterns.alignOf(cell) else {
                throw HamError(T("表格分隔行不合法：\(cell)（应为 --- / :--- / :---: / ---:）", "invalid table delimiter row: \(cell) (expected --- / :--- / :---: / ---:)"))
            }
            aligns.append(a)
        }
        var rows: [[String]] = []
        for line in lines.dropFirst(2) {
            let cells = Patterns.cells(line)
            guard cells.count == header.count else {
                throw HamError(T("表格行的列数（\(cells.count)）与表头（\(header.count)）不一致：\(line)", "table row has \(cells.count) columns but the header has \(header.count): \(line)"))
            }
            rows.append(cells)
        }
        return .table(aligns: aligns, header: header, rows: rows, line: SourcePos.line)
    }

    /// 把 (层级, 有序, 物理行) 序列构建成嵌套列表。
    static func buildList(_ items: [(level: Int, ordered: Bool, phys: [String])]) -> Node {
        var i = 0
        let roots = buildRange(items, &i, 1)
        return .list(ordered: items[0].ordered, items: roots)
    }

    /// 递归消费同层及更深层的项。Swift 数组是值类型，
    /// 靠 inout 下标而非持有子数组引用，才能正确建树。
    static func buildRange(
        _ items: [(level: Int, ordered: Bool, phys: [String])],
        _ i: inout Int,
        _ minLevel: Int
    ) -> [ListItem] {
        var out: [ListItem] = []
        while i < items.count {
            let cur = items[i]
            if cur.level < minLevel { break }
            var text = Lines.join(cur.phys).joined(separator: "\n")
            var task: Bool? = nil
            if let (checked, rest) = Patterns.taskPrefix(text) {
                task = checked
                text = rest
            }
            let node = ListItem(text, task: task)
            i += 1
            if i < items.count, items[i].level > cur.level {
                node.children = buildRange(items, &i, cur.level + 1)
            }
            out.append(node)
        }
        return out
    }

    /// 解析 ``` 围栏行，返回 (反引号数, 信息串)。非围栏行返回 nil。
    static func codeFence(_ line: String) -> (Int, String)? {
        let chars = Array(line)
        var n = 0
        while n < chars.count, chars[n] == "`" { n += 1 }
        guard n >= 3 else { return nil }
        return (n, String(chars[n...]))
    }

    static func isValidInfo(_ info: String) -> Bool {
        for c in info {
            guard let a = c.asciiValue else { return false }
            let ok = (0x30...0x39).contains(a) || (0x41...0x5A).contains(a)
                || (0x61...0x7A).contains(a) || a == 0x2B || a == 0x2E
                || a == 0x23 || a == 0x5F || a == 0x2D
            if !ok { return false }
        }
        return true
    }

    static func suggest(_ name: String, _ known: Set<String>?, _ sigil: String) -> String {
        guard let known else { return "" }
        let near = known.filter { $0.lowercased() == name.lowercased() }.sorted()
        return near.isEmpty ? "" : "（是否想写 \(sigil)\(near[0])？）"
    }
}

// MARK: - 行级属性（§6.6）

struct LineAttrValue {
    /// 属性链：[(名字, 值)]。无参数属性的值为 nil。
    /// 0.2 起允许一行连写多个属性（`^Center^Size=1 内容`，§6.6）。
    let attrs: [(name: String, value: Int?)]
    let content: String

    var names: [String] { attrs.map(\.name) }
    func has(_ name: String) -> Bool { attrs.contains { $0.name == name } }
    func value(of name: String) -> Int? { attrs.first { $0.name == name }?.value }
}

enum LineNode {
    case line(String)
    case attr(LineAttrValue)
}

enum Paras {
    /// 无参数属性：`^Name 内容`（空格分隔）
    static let alignAttrs: Set<String> = ["Center", "Right", "Left"]
    static let noArgAttrs: Set<String> = alignAttrs.union(["Caption"])
    /// 有参数属性：`^Name=值 内容`（等号分隔）
    static let argAttrs: Set<String> = ["Indent", "Size"]
    static let lineAttrs: Set<String> = noArgAttrs.union(argAttrs)
    /// 1.0 登记的块名（§6.4）。名字表达语义，不表达视觉。
    static let blockNames: Set<String> = [
        "Note", "Warning", "Tip", "Rule", "Aside", "Epigraph", "Figure",
    ]
    /// 块名 → 标签文本。标签由主题提供；参考实现默认中文。
    static let blockLabels: [String: String] = [
        "Note": "注", "Warning": "警告", "Tip": "技巧",
        "Aside": "旁注", "Epigraph": "题词",
    ]
    /// 有参数属性的取值范围：(下限, 上限)
    static let limits: [String: (Int, Int)] = ["Indent": (1, 20), "Size": (1, 5)]
    /// 正文字号对应的级；`^Size=3` 等价于不写。
    static let bodySize = 3

    static func parse(_ lines: [String], knownAttrs: Set<String>? = lineAttrs) throws -> [LineNode] {
        var out: [LineNode] = []
        for raw in Lines.join(lines) {
            if isAttrStart(raw) {
                out.append(.attr(try splitAttr(raw, knownAttrs)))
            } else {
                out.append(.line(raw))
            }
        }
        return out
    }

    /// 解析一个 `^Name` / `^Name=N`，返回 ((名字, 值), 下一个下标)。
    /// `chars[i]` **MUST** 是 `^`。链的拼接与内容分离见 splitAttr。
    static func parseOneAttr(_ chars: [Character], _ i: Int, _ knownAttrs: Set<String>?) throws -> ((String, Int?), Int) {
        var j = i + 1
        while j < chars.count, isAsciiAlnum(chars[j]) { j += 1 }
        let name = String(chars[(i + 1)..<j])

        if let knownAttrs, !knownAttrs.contains(name) {
            let near = knownAttrs.filter { $0.lowercased() == name.lowercased() }.sorted()
            let hint = near.isEmpty ? "" : "（是否想写 ^\(near[0])？）"
            throw HamError(T("未知行级属性 ^\(name)\(hint)", "unknown line attribute ^\(name)\(hint)"))
        }

        let hasEq = j < chars.count && chars[j] == "="

        if noArgAttrs.contains(name) {
            if hasEq { throw HamError(T("^\(name) 不接受值（写 ^\(name) 正文）", "^\(name) takes no value (write ^\(name) text)")) }
            return ((name, nil), j)
        }

        guard hasEq else {
            throw HamError(T("^\(name) 需要值：写 ^\(name)=<整数> 正文", "^\(name) needs a value: write ^\(name)=<integer> text"))
        }
        var k = j + 1
        while k < chars.count, chars[k].isASCII, chars[k].isNumber { k += 1 }
        let digits = String(chars[(j + 1)..<k])
        let (lo, hi) = limits[name] ?? (1, 20)
        guard !digits.isEmpty else {
            throw HamError(T("^\(name)= 之后必须是整数（\(lo)–\(hi)）", "^\(name)= must be followed by an integer (\(lo)–\(hi))"))
        }
        guard !(digits.count > 1 && digits.first == "0") else {
            throw HamError(T("^\(name)= 的值不能有前导零：\(digits)", "^\(name)= value must not have leading zeros: \(digits)"))
        }
        let value = Int(digits) ?? 0
        guard value >= lo, value <= hi else {
            throw HamError(T("^\(name)= 的值 \(value) 超出范围（\(lo)–\(hi)）", "^\(name)= value \(value) is out of range (\(lo)–\(hi))"))
        }
        return ((name, value), k)
    }

    /// 解析一条行级属性行（§6.6）。段落与标题共用。
    ///
    /// 形状：`(^名字[=整数])+ 内容`——属性之间**不留空格**，最后一个属性之后
    /// **恰好一个空格**，然后是本行内容。属性之间连写而不是用空格分隔，
    /// 是因为空格在本格式里是内容（§6.3 空白第 1 条）。
    static func splitAttr(_ raw: String, _ knownAttrs: Set<String>?) throws -> LineAttrValue {
        let chars = Array(raw)
        var attrs: [(name: String, value: Int?)] = []
        var i = 0                      // 下一个 `^` 的下标
        while true {
            let (attr, next) = try parseOneAttr(chars, i, knownAttrs)
            attrs.append(attr)
            i = next
            if i < chars.count, chars[i] == "^" { continue }
            break
        }

        // ---- 冲突校验 ----
        let names = attrs.map(\.name)
        if let dup = names.first(where: { n in names.filter { $0 == n }.count > 1 }) {
            throw HamError(T("行级属性重复：^\(dup) 在一行里出现了两次", "duplicate line attribute: ^\(dup) appears twice on one line"))
        }
        let aligns = names.filter { alignAttrs.contains($0) }
        if aligns.count > 1 {
            throw HamError(T("对齐属性互斥，一行只能有一个：^\(aligns.joined(separator: " ^"))", "alignment attributes are mutually exclusive: ^\(aligns.joined(separator: " ^"))"))
        }
        if names.contains("Caption"), names.count > 1 {
            throw HamError(T("^Caption 必须单独成行，不能与其他属性连写", "^Caption must stand alone on its line"))
        }

        guard i < chars.count else {
            throw HamError(T("行级属性 ^\(names[names.count - 1]) 缺少内容", "line attribute ^\(names[names.count - 1]) has no content"))
        }
        guard chars[i] == " " else {
            throw HamError(T("属性之后必须恰好一个空格再接内容", "an attribute must be followed by exactly one space and then the content"))
        }
        let content = String(chars[(i + 1)...])
        guard !content.isEmpty else {
            throw HamError(T("行级属性 ^\(names[names.count - 1]) 缺少内容", "line attribute ^\(names[names.count - 1]) has no content"))
        }
        return LineAttrValue(attrs: attrs, content: content)
    }

    /// `^` + ASCII 大写字母 = 属性意图（§6.6 第 3 条）。
    static func isAttrStart(_ s: String) -> Bool {
        let c = Array(s)
        return c.count > 1 && c[0] == "^" && isAsciiUpper(c[1])
    }
}

// MARK: - 行内（§6.5 指令、§6.8 加粗）

indirect enum InlineNode {
    case text(String)
    case code(String)
    case link([InlineNode], String)
    case image(alt: String, dest: String, width: Int?)
    /// 注音：`[漢字]{かんじ}`。base 不解析行内，ruby 是字面文本。
    case ruby(base: String, ruby: String)
    case bold([InlineNode])
    case italic([InlineNode])
    case strike([InlineNode])
    case directive(name: String, kind: DirectiveKind, arg: String?)
}

enum DirectiveKind {
    case bare, paren, bracket
}

enum Inline {
    /// 解析过程中看到的图片（目标 + 行号），供 `check` 做存在性检查。
    /// 和 `_CUR_LINE` / `SourcePos.line` 同一套路：解析器不返回行号，
    /// 就地记一笔最省事，`lint` 前后清空即可。
    static var seenImages: [(String, Int)] = []

    /// known 为 nil 时不校验指令名。
    static func parse(_ s: String, known: Set<String>? = nil) throws -> [InlineNode] {
        let chars = Array(s)
        var nodes: [InlineNode] = []
        var buf = ""
        var i = 0

        func flush() {
            if !buf.isEmpty {
                nodes.append(.text(buf))
                buf = ""
            }
        }

        while i < chars.count {
            if chars[i] == "\\", i + 1 < chars.count, isAsciiPunct(chars[i + 1]) {
                buf.append(chars[i + 1])
                i += 2
                continue
            }

            if chars[i] == "`" {
                var n = 0
                while i + n < chars.count, chars[i + n] == "`" { n += 1 }
                var k = i + n
                var close = -1
                while k + n <= chars.count {
                    if matches(chars, at: k, String(repeating: "`", count: n)) {
                        if k + n >= chars.count || chars[k + n] != "`" { close = k; break }
                    }
                    k += 1
                }
                if close > i + n {
                    flush()
                    var content = String(chars[(i + n)..<close])
                    if content.count > 1, content.hasPrefix(" "), content.hasSuffix(" "),
                       content.contains(where: { $0 != " " }) {
                        content = String(content.dropFirst().dropLast())
                    }
                    nodes.append(.code(content))
                    i = close + n
                    continue
                }
            }

            if matches(chars, at: i, "***") {
                if let close = find(chars, from: i + 3, "***"), close > i + 3 {
                    flush()
                    let inner = String(chars[(i + 3)..<close])
                    nodes.append(.bold([.italic(try parse(inner, known: known))]))
                    i = close + 3
                    continue
                }
            }

            if matches(chars, at: i, "**") {
                if let close = find(chars, from: i + 2, "**"), close > i + 2 {
                    flush()
                    let inner = String(chars[(i + 2)..<close])
                    nodes.append(.bold(try parse(inner, known: known)))
                    i = close + 2
                    continue
                }
            }

            if matches(chars, at: i, "~~") {
                if let close = find(chars, from: i + 2, "~~"), close > i + 2 {
                    flush()
                    let inner = String(chars[(i + 2)..<close])
                    nodes.append(.strike(try parse(inner, known: known)))
                    i = close + 2
                    continue
                }
            }

            if chars[i] == "*" {
                if let close = find(chars, from: i + 1, "*"), close > i + 1 {
                    flush()
                    let inner = String(chars[(i + 1)..<close])
                    nodes.append(.italic(try parse(inner, known: known)))
                    i = close + 1
                    continue
                }
            }

            if i + 1 < chars.count, chars[i] == "!", chars[i + 1] == "[" {
                if let close = Inline.matchClose(chars, from: i + 1, "[" , "]"),
                   close + 1 < chars.count, chars[close + 1] == "(",
                   let end = Inline.matchClose(chars, from: close + 1, "(", ")") {
                    let alt = Inline.raw(chars, i + 2, close)
                    let dest = try Inline.checkDest(Inline.raw(chars, close + 2, end))
                    flush()
                    var next = end + 1
                    var width: Int?
                    if next < chars.count, chars[next] == "{" {
                        guard let brace = chars[next...].firstIndex(of: "}") else {
                            throw HamError(T("图片属性列表缺少 }", "image attribute list is missing }"))
                        }
                        width = try Inline.parseImgAttrs(String(chars[(next + 1)..<brace]))
                        next = brace + 1
                    }
                    Inline.seenImages.append((dest, SourcePos.line))
                    nodes.append(.image(alt: alt, dest: dest, width: width))
                    i = next
                    continue
                }
            }

            if chars[i] == "[" {
                // `[base]{ruby}`：与 `[text](url)` 同构——圆括号是去处，花括号是注音
                if let close = Inline.matchClose(chars, from: i, "[", "]"),
                   close + 1 < chars.count, chars[close + 1] == "{" {
                    // 花括号已出现，就必须闭合——与图片属性列表同一条判据
                    guard let brace = chars[(close + 2)...].firstIndex(of: "}") else {
                        throw HamError(T("注音缺少 }", "ruby is missing }"))
                    }
                    let base = Inline.raw(chars, i + 1, close)
                    let ruby = Inline.raw(chars, close + 2, brace)
                    if base.isEmpty {
                        throw HamError(T("注音缺少基础文本（[ ] 内为空）",
                                         "ruby has no base text ([] is empty)"))
                    }
                    if ruby.isEmpty {
                        throw HamError(T("注音缺少读音（{ } 内为空）",
                                         "ruby has no reading ({} is empty)"))
                    }
                    flush()
                    nodes.append(.ruby(base: base, ruby: ruby))
                    i = brace + 1
                    continue
                }
                if let close = Inline.matchClose(chars, from: i, "[", "]"),
                   close + 1 < chars.count, chars[close + 1] == "(",
                   let end = Inline.matchClose(chars, from: close + 1, "(", ")") {
                    let inner = Inline.raw(chars, i + 1, close)
                    let dest = try Inline.checkDest(Inline.raw(chars, close + 2, end))
                    flush()
                    if end + 1 < chars.count, chars[end + 1] == "{" {
                        throw HamError(T("1.0 不支持链接的属性列表", "1.0 has no link attribute lists"))
                    }
                    nodes.append(.link(try parse(inner, known: known), dest))
                    i = end + 1
                    continue
                }
            }

            if chars[i] == "@", i == 0 || !isAsciiAlnum(chars[i - 1]) {
                if let (name, j) = nameAt(chars, from: i + 1) {
                    var kind = DirectiveKind.bare
                    var arg: String? = nil
                    var next = j
                    if j < chars.count, chars[j] == "(" || chars[j] == "[" {
                        let open = chars[j]
                        let closeCh: Character = open == "(" ? ")" : "]"
                        var depth = 0
                        var k = j
                        var end = -1
                        while k < chars.count {
                            if chars[k] == open { depth += 1 }
                            else if chars[k] == closeCh {
                                depth -= 1
                                if depth == 0 { end = k; break }
                            }
                            k += 1
                        }
                        guard end >= 0 else { throw HamError(T("未闭合的 @\(name)", "unclosed @\(name)")) }
                        arg = String(chars[(j + 1)..<end])
                        kind = open == "(" ? .paren : .bracket
                        next = end + 1
                    }
                    if let known, !known.contains(name) {
                        throw HamError(T("未知指令 @\(name)", "unknown directive @\(name)"))
                    }
                    flush()
                    nodes.append(.directive(name: name, kind: kind, arg: arg))
                    i = next
                    continue
                }
            }

            buf.append(chars[i])
            i += 1
        }
        flush()
        return nodes
    }

    static func matches(_ chars: [Character], at pos: Int, _ token: String) -> Bool {
        let t = Array(token)
        guard pos + t.count <= chars.count else { return false }
        for k in 0..<t.count where chars[pos + k] != t[k] { return false }
        return true
    }

    static func find(_ chars: [Character], from start: Int, _ token: String) -> Int? {
        let t = Array(token)
        guard !t.isEmpty else { return nil }
        var i = start
        while i + t.count <= chars.count {
            if matches(chars, at: i, token) { return i }
            i += 1
        }
        return nil
    }

    static func raw(_ chars: [Character], _ from: Int, _ to: Int) -> String {
        from < to ? String(chars[from..<to]) : ""
    }

    /// 返回与 start 处开括号配对的闭括号下标。
    static func matchClose(_ chars: [Character], from start: Int, _ openCh: Character, _ closeCh: Character) -> Int? {
        var depth = 0
        var i = start
        while i < chars.count {
            if chars[i] == "\\", i + 1 < chars.count { i += 2; continue }
            if chars[i] == openCh { depth += 1 }
            else if chars[i] == closeCh {
                depth -= 1
                if depth == 0 { return i }
            }
            i += 1
        }
        return nil
    }

    /// 解析图片属性列表 `width=50%`（§6.12）。1.0 只定义 width。
    static func parseImgAttrs(_ body: String) throws -> Int {
        let text = body.trimmingCharacters(in: .whitespaces)
        if text.isEmpty {
            throw HamError(T("图片属性列表为空：写 {width=50%} 或整个省略", "empty image attribute list: write {width=50%} or omit it entirely"))
        }
        guard text.contains("=") else {
            throw HamError(T("图片属性必须是 key=value 形式：{\(text)}", "image attributes must be key=value: {\(text)}"))
        }
        let key = text.split(separator: "=", maxSplits: 1)[0]
            .trimmingCharacters(in: .whitespaces)
        if key != "width" {
            throw HamError(T("1.0 只支持 width 属性，不认识 \(key)", "1.0 supports only the width attribute, not \(key)"))
        }
        guard text.hasSuffix("%") else {
            throw HamError(T("图片宽度必须以 % 结尾：只允许百分比，px/pt 在不同介质上无意义", "image width must end with %: percentages only — px/pt mean nothing across media"))
        }
        let digits = String(text.dropFirst("width=".count).dropLast())
        guard !digits.isEmpty, digits.allSatisfy({ $0.isASCII && $0.isNumber }) else {
            throw HamError(T("图片宽度必须是 1–100 的整数百分比：{\(text)}", "image width must be an integer percentage 1–100: {\(text)}"))
        }
        if digits.count > 1, digits.hasPrefix("0") {
            throw HamError(T("图片宽度不能有前导零：{\(text)}", "image width must not have leading zeros: {\(text)}"))
        }
        let value = Int(digits) ?? 0
        if value < 1 { throw HamError(T("图片宽度 \(value)% 超出范围（1–100）", "image width \(value)% is out of range (1–100)")) }
        if value > 100 {
            throw HamError(T("图片宽度 \(value)% 超出范围：图不应比版心更宽（最大 100%）", "image width \(value)% is out of range: an image cannot be wider than the column (max 100%)"))
        }
        return value
    }

    /// 拒绝危险 scheme 与不可移植的路径（§6.12）。三类失败都是静默的，
    /// 换台机器打开就只剩一张裂图，所以必须静态拦下。
    static func checkDest(_ dest: String) throws -> String {
        let probe = dest.trimmingCharacters(in: .whitespaces)
        let lower = probe.lowercased()
        for bad in ["javascript:", "data:", "vbscript:", "file:"] where lower.hasPrefix(bad) {
            throw HamError(T("不安全的链接目标：\(dest)（禁止 javascript:/data:/vbscript:/file:）", "unsafe link target: \(dest) (javascript:/data:/vbscript:/file: are forbidden)"))
        }
        if probe.hasPrefix("/") {
            throw HamError(T("链接目标不允许绝对路径：\(dest)（文档要能换机器打开，请写相对路径）", "link target must not be absolute: \(dest) (the document must open on other machines — use a relative path)"))
        }
        if probe.contains("\\") {
            let fixed = probe.replacingOccurrences(of: "\\", with: "/")
            throw HamError(T("链接目标不允许反斜杠：\(dest)（URL 只认 /，请改写为 '\(fixed)'）",
                             "link target must not contain a backslash: \(dest) (URLs use / — write '\(fixed)')"))
        }
        return dest
    }

    static func nameAt(_ chars: [Character], from start: Int) -> (String, Int)? {
        guard start < chars.count, isAsciiUpper(chars[start]) else { return nil }
        var j = start + 1
        while j < chars.count, isAsciiAlnum(chars[j]) { j += 1 }
        return (String(chars[start..<j]), j)
    }
}

// 语法高亮：语言配置 + 通用分词器。配色取自 WaveUI（Summerwave.app）。

// MARK: - 语言配置

struct LangProfile {
    let keywords: Set<String>
    var lineComments: [String] = []
    var blockComment: (open: String, close: String)? = nil
    var stringDelims: [Character] = ["\""]
    var tripleQuotes: Bool = false
    var caseInsensitive: Bool = false
    /// Perl 系 POD：行首 `=字母` 开始，到 `=cut` 行结束
    var podComments: Bool = false
}

enum Languages {
    static let cLike = """
    break case catch class const continue default do else enum export extends final finally \
    for func function goto if implements import in instanceof interface let new operator \
    package private protected public return static struct switch throw throws try type typeof \
    var void while yield await async self super this nil null true false
    """

    static func set(_ s: String) -> Set<String> {
        Set(s.split(whereSeparator: { $0 == " " || $0 == "\n" }).map(String.init))
    }

    static let table: [String: LangProfile] = {
        var t: [String: LangProfile] = [:]

        t["python"] = LangProfile(
            keywords: set("""
            and as assert async await break class continue def del elif else except False \
            finally for from global if import in is lambda None nonlocal not or pass raise \
            return True try while with yield match case self cls
            """),
            lineComments: ["#"],
            stringDelims: ["\"", "'"],
            tripleQuotes: true
        )

        t["swift"] = LangProfile(
            keywords: set("""
            associatedtype class deinit enum extension fileprivate func import init inout \
            internal let open operator private protocol public rethrows static struct subscript \
            typealias var break case catch continue default defer do else fallthrough for guard \
            if in repeat return throw switch where while as Any any catch false is nil self \
            Self super throw throws true try await async actor consuming borrowing some
            """),
            lineComments: ["//"],
            blockComment: ("/*", "*/"),
            stringDelims: ["\""],
            tripleQuotes: true
        )

        let jsKeywords = set("""
        var let const function return if else for while do switch case break continue new \
        delete typeof instanceof in of class extends super this null undefined true false \
        try catch finally throw async await yield import export from default static get set
        """)
        t["javascript"] = LangProfile(keywords: jsKeywords, lineComments: ["//"], blockComment: ("/*", "*/"), stringDelims: ["\"", "'", "`"])
        t["js"] = t["javascript"]
        t["typescript"] = LangProfile(keywords: jsKeywords.union(set("interface type enum implements public private protected readonly namespace declare abstract any unknown never string number boolean")), lineComments: ["//"], blockComment: ("/*", "*/"), stringDelims: ["\"", "'", "`"])
        t["ts"] = t["typescript"]

        let cKeywords = set("""
        auto break case char const continue default do double else enum extern float for goto \
        if inline int long register return short signed sizeof static struct switch typedef \
        union unsigned void volatile while class namespace public private protected virtual \
        template typename new delete this nullptr true false using constexpr override final
        """)
        t["c"] = LangProfile(keywords: cKeywords, lineComments: ["//"], blockComment: ("/*", "*/"), stringDelims: ["\"", "'"])
        t["cpp"] = t["c"]
        t["c++"] = t["c"]
        t["cc"] = t["c"]
        t["cxx"] = t["c"]
        t["objective-c"] = t["c"]
        t["objc"] = t["c"]
        // 头文件与 Objective-C/C++ 源码：同一个 C 家族 profile。
        // 写 `.h`（带点）也认，见下面的查找逻辑。
        for alias in ["h", "hh", "h++", "hpp", "hxx", "m", "mm"] {
            t[alias] = t["c"]
        }

        t["rust"] = LangProfile(
            keywords: set("""
            as async await break const continue crate dyn else enum extern false fn for if impl \
            in let loop match mod move mut pub ref return self Self static struct super trait \
            true type unsafe use where while Some None Ok Err
            """),
            lineComments: ["//"],
            blockComment: ("/*", "*/"),
            stringDelims: ["\""]
        )

        t["go"] = LangProfile(
            keywords: set("""
            break case chan const continue default defer else fallthrough for func go goto if \
            import interface map package range return select struct switch type var nil true false
            """),
            lineComments: ["//"],
            blockComment: ("/*", "*/"),
            stringDelims: ["\"", "`"]
        )

        t["java"] = LangProfile(keywords: cKeywords, lineComments: ["//"], blockComment: ("/*", "*/"), stringDelims: ["\"", "'"])
        t["kotlin"] = LangProfile(keywords: set("""
        fun val var if else when for while return class object interface data sealed enum \
        package import private public protected internal override open abstract companion \
        null true false try catch finally throw in is as
        """), lineComments: ["//"], blockComment: ("/*", "*/"), stringDelims: ["\""], tripleQuotes: true)

        let shellKeywords = set("""
        if then else elif fi for while until do done case esac function return local export \
        readonly declare typeset unset shift source alias set unset trap eval exec
        """)
        for name in ["sh", "bash", "zsh", "shell", "console"] {
            t[name] = LangProfile(keywords: shellKeywords, lineComments: ["#"], stringDelims: ["\"", "'"])
        }

        t["json"] = LangProfile(
            keywords: set("true false null"),
            stringDelims: ["\""]
        )

        t["yaml"] = LangProfile(
            keywords: set("true false null yes no on off"),
            lineComments: ["#"],
            stringDelims: ["\"", "'"]
        )
        t["yml"] = t["yaml"]

        // TOML 只认真布尔，没有 YAML 的 yes/no/on/off
        t["toml"] = LangProfile(
            keywords: set("true false"),
            lineComments: ["#"],
            stringDelims: ["\"", "'"],
            tripleQuotes: true
        )

        t["sql"] = LangProfile(
            keywords: set("""
            select from where insert into values update set delete create table drop alter add \
            column index view join left right inner outer on group by order having limit offset \
            and or not null is in as distinct union all case when then else end primary key \
            foreign references default unique check
            """),
            lineComments: ["--"],
            blockComment: ("/*", "*/"),
            stringDelims: ["'", "\""],
            caseInsensitive: true
        )

        t["ruby"] = LangProfile(
            keywords: set("""
            def end if elsif else unless while until for in do return class module yield begin \
            rescue ensure raise self nil true false and or not require include extend attr_accessor
            """),
            lineComments: ["#"],
            stringDelims: ["\"", "'"]
        )

        t["php"] = LangProfile(keywords: set("""
        function return if else elseif for foreach while do switch case break continue class \
        new public private protected static const echo print var null true false use namespace
        """), lineComments: ["//", "#"], blockComment: ("/*", "*/"), stringDelims: ["\"", "'"])

        t["lua"] = LangProfile(keywords: set("""
        function end if then else elseif for while do repeat until return local nil true false and or not
        """), lineComments: ["--"], blockComment: ("--[[", "]]"), stringDelims: ["\"", "'"])

        t["perl"] = LangProfile(
            keywords: set("""
            my our local state sub use no package require if elsif else unless while until             for foreach do return last next redo goto given when default continue break             and or not xor eq ne lt gt le ge cmp x             print printf say sort map grep join split push pop shift unshift splice             keys values each exists delete defined undef ref scalar wantarray bless             chomp chop lc uc lcfirst ucfirst length substr index rindex sprintf             open close read eof binmode flock stat lstat unlink mkdir rmdir rename             die warn eval exit __FILE__ __LINE__ __PACKAGE__ __SUB__             abs atan2 cos exp hex int log oct rand sin sqrt srand time sleep
            """),
            lineComments: ["#"],
            stringDelims: ["\"", "'", "`"],
            podComments: true
        )
        t["pl"] = t["perl"]
        t["pm"] = t["perl"]
        t["t"] = t["perl"]   // Test::More 那类 .t 测试文件

        t["haskell"] = LangProfile(keywords: set("""
        module import where let in case of if then else do data type newtype deriving class \
        instance forall mdo
        """), lineComments: ["--"], blockComment: ("{-", "-}"), stringDelims: ["\""])

        t["elixir"] = LangProfile(keywords: set("""
        def defp defmodule do end if else unless case cond fn for with import alias use when \
        and or not nil true false
        """), lineComments: ["#"], stringDelims: ["\""])

        return t
    }()

    static func profile(for info: String) -> LangProfile? {
        guard !info.isEmpty else { return nil }
        var key = info.lowercased()
        // 允许把信息串写成文件扩展名的样子（```.h / ```.py）：
        // 语言名不会以点开头，所以剥掉一个前导点无歧义。
        if key.hasPrefix(".") { key.removeFirst() }
        return table[key]
    }
}

// 通用分词器。配色类别：kw 关键字/类型、str 字符串、num 数字、cmt 注释。

enum TokenClass: String {
    case keyword = "kw"
    case string = "str"
    case number = "num"
    case comment = "cmt"
}

enum Highlight {
    static func escape(_ s: String) -> String {
        var out = ""
        for c in s {
            switch c {
            case "&": out += "&amp;"
            case "<": out += "&lt;"
            case ">": out += "&gt;"
            default: out.append(c)
            }
        }
        return out
    }

    @inline(__always) static func isIdentStart(_ c: Character) -> Bool {
        c == "_" || c.isLetter
    }

    @inline(__always) static func isIdentBody(_ c: Character) -> Bool {
        c == "_" || c.isLetter || c.isNumber
    }

    @inline(__always) static func isDigit(_ c: Character) -> Bool {
        c >= "0" && c <= "9"
    }

    static func isLineEnd(_ ch: [Character], _ i: Int) -> Bool {
        var k = i
        while k < ch.count, ch[k] == " " || ch[k] == "\t" { k += 1 }
        return k >= ch.count || ch[k] == "\n"
    }

    static func matches(_ ch: [Character], _ i: Int, _ needle: String) -> Bool {
        let n = Array(needle)
        guard i + n.count <= ch.count else { return false }
        for k in 0..<n.count where ch[i + k] != n[k] { return false }
        return true
    }

    /// 高亮一段代码，返回 HTML（已转义）。
    static func code(_ text: String, lang: String, plain: Bool = false) -> String {
        guard !plain, let p = Languages.profile(for: lang) else { return escape(text) }

        let ch = Array(text)
        var out = ""
        var i = 0
        var buf = ""

        func flushText() {
            if !buf.isEmpty { out += escape(buf); buf = "" }
        }
        func emit(_ cls: TokenClass, _ raw: String) {
            flushText()
            out += #"<span class="\#(cls.rawValue)">"# + escape(raw) + "</span>"
        }

        let isLineStart = { (k: Int) -> Bool in k == 0 || ch[k - 1] == "\n" }

        while i < ch.count {
            // POD（Perl）：行首 =字母 起，到仅含 =cut 的行
            if p.podComments, ch[i] == "=", isLineStart(i),
               i + 1 < ch.count, isIdentStart(ch[i + 1]) {
                var j = i
                while j < ch.count {
                    // 跳到下一行行首
                    while j < ch.count, ch[j] != "\n" { j += 1 }
                    j += 1
                    if j >= ch.count { break }
                    if matches(ch, j, "=cut"), isLineEnd(ch, j + 4) { 
                        j += 4
                        while j < ch.count, ch[j] != "\n" { j += 1 }
                        break
                    }
                }
                emit(.comment, String(ch[i..<min(j, ch.count)]))
                i = min(j, ch.count)
                continue
            }

            // 行注释
            var matched = false
            for lc in p.lineComments where matches(ch, i, lc) {
                var j = i
                while j < ch.count, ch[j] != "\n" { j += 1 }
                emit(.comment, String(ch[i..<j]))
                i = j
                matched = true
                break
            }
            if matched { continue }

            // 块注释
            if let bc = p.blockComment, matches(ch, i, bc.open) {
                var j = i + bc.open.count
                var depth = 1
                while j < ch.count {
                    if matches(ch, j, bc.close) {
                        depth -= 1
                        if depth == 0 { j += bc.close.count; break }
                        j += bc.close.count
                    } else if matches(ch, j, bc.open) {
                        depth += 1
                        j += bc.open.count
                    } else {
                        j += 1
                    }
                }
                emit(.comment, String(ch[i..<min(j, ch.count)]))
                i = min(j, ch.count)
                continue
            }

            // 三引号字符串（Python / Swift / Kotlin）
            if p.tripleQuotes, matches(ch, i, "\"\"\"") || matches(ch, i, "'''") {
                let delim = String(ch[i..<(i + 3)])
                var j = i + 3
                while j + 3 <= ch.count, !matches(ch, j, delim) { j += 1 }
                let end = min(j + 3, ch.count)
                emit(.string, String(ch[i..<end]))
                i = end
                continue
            }

            // 字符串
            if p.stringDelims.contains(ch[i]) {
                let q = ch[i]
                var j = i + 1
                while j < ch.count {
                    if ch[j] == "\\", j + 1 < ch.count { j += 2; continue }
                    if ch[j] == q { j += 1; break }
                    j += 1
                }
                emit(.string, String(ch[i..<min(j, ch.count)]))
                i = min(j, ch.count)
                continue
            }

            // 数字
            if isDigit(ch[i]) {
                var j = i
                while j < ch.count, isDigit(ch[j]) || ch[j] == "_" { j += 1 }
                if j < ch.count, ch[j] == ".", j + 1 < ch.count, isDigit(ch[j + 1]) {
                    j += 1
                    while j < ch.count, isDigit(ch[j]) || ch[j] == "_" { j += 1 }
                }
                emit(.number, String(ch[i..<j]))
                i = j
                continue
            }

            // 标识符
            if isIdentStart(ch[i]) {
                var j = i
                while j < ch.count, isIdentBody(ch[j]) { j += 1 }
                let word = String(ch[i..<j])
                let probe = p.caseInsensitive ? word.lowercased() : word
                if p.keywords.contains(probe) {
                    emit(.keyword, word)
                } else {
                    buf += word
                }
                i = j
                continue
            }

            buf.append(ch[i])
            i += 1
        }
        flushText()
        return out
    }
}


// MARK: - Hammurabi Launcher（§8）：正文是 Python

enum Launcher {
    /// 可执行文件的真实路径。
    /// 经 PATH 调用时 argv[0] 只是 "hamc"，不含目录，不能直接用来定位资源。
    static func executableURL() -> URL? {
        var size = UInt32(PATH_MAX)
        var buf = [CChar](repeating: 0, count: Int(size))
        if _NSGetExecutablePath(&buf, &size) == 0, size > 0 {
            let path = String(cString: buf)
            return URL(fileURLWithPath: path).resolvingSymlinksInPath()
        }
        // 退路：argv[0] 含 "/" 时按相对/绝对路径处理，否则在 PATH 里找
        let arg0 = CommandLine.arguments.first ?? ""
        if arg0.contains("/") {
            return URL(fileURLWithPath: arg0).resolvingSymlinksInPath()
        }
        for dir in (ProcessInfo.processInfo.environment["PATH"] ?? "").split(separator: ":") {
            let candidate = (String(dir) as NSString).appendingPathComponent(arg0)
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return URL(fileURLWithPath: candidate).resolvingSymlinksInPath()
            }
        }
        return nil
    }

    /// ham 库所在目录。.hl 的正文只是 Python，函数来自这个库
    /// （cli/python/ham.py）。单一定义，避免与内联副本漂移。
    static func libraryDir() -> String? {
        guard let exeURL = executableURL() else { return nil }
        let exe = exeURL.deletingLastPathComponent()
        var candidates: [String] = []
        if let env = ProcessInfo.processInfo.environment["HAMC_LIB"], !env.isEmpty {
            candidates.append(env)
        }
        // 安装布局：<prefix>/bin/hamc + <prefix>/lib/ham.py
        candidates.append(exe.appendingPathComponent("../lib").path)
        // 仓库布局：<repo>/.build/hamc + <repo>/cli/python/ham.py
        candidates.append(exe.appendingPathComponent("../cli/python").path)
        for dir in candidates {
            let file = (dir as NSString).appendingPathComponent("ham.py")
            if FileManager.default.fileExists(atPath: file) { return dir }
        }
        return nil
    }

    /// 执行脚本。正文是 Python，驱动代码走 `-c` 以免影响行号。
    ///
    /// 与 Python 版的差异：这边必须另起解释器（hamc 不是 Python），所以用一段
    /// 驱动把"编译 → exec"藏在子进程里。对外可观察行为（stdout / stderr /
    /// 退出码）与 `cli/python/hammc/launcher.py` 一致。
    static func run(path: String, raw: [UInt8]) throws -> Int32 {
        guard let header = try Sniffer.sniff(raw), header.isLauncher else {
            throw HamError(T("\(path) 不是 Hammurabi Launcher 脚本（缺少 %!HL 文件头）",
                             "\(path) is not a Hammurabi Launcher script (missing %!HL header)"))
        }
        guard header.major == Sniffer.supportedMajor else {
            throw HamError(T("不支持的格式版本 \(header.major).\(header.minor)（当前支持 \(Sniffer.supportedMajor).x）",
                             "unsupported format version \(header.major).\(header.minor) (this build supports \(Sniffer.supportedMajor).x)"),
                           exitCode: 3)
        }
        guard let text = String(bytes: raw[header.bodyOffset...], encoding: .utf8) else {
            throw HamError(T("正文不是合法 UTF-8", "body text is not valid UTF-8"))
        }
        let offset = raw[..<header.bodyOffset].filter { $0 == 0x0A }.count
        guard let libDir = libraryDir() else {
            throw HamError(T("找不到 ham 库（ham.py）；请重新安装，或设置 HAMC_LIB 指向它",
                             "cannot find the ham library (ham.py); reinstall, or point HAMC_LIB at it"))
        }

        // 语法错误的文案与退出码由 Python 版决定，所以模板从这里传进去，
        // 保证两边对同一个 `.hl` 吐出同一句话。
        let syntaxTemplate = T("第 %d 行：Python 语法错误：%s",
                               "line %d: Python syntax error: %s")

        let driver = """
        import os, sys, traceback
        sys.path.insert(0, sys.argv[1])
        TARGET = sys.argv[2]
        OFFSET = int(sys.argv[3])
        BODY = sys.argv[4]
        SYNTAX = sys.argv[5]
        LIB = sys.argv[1]

        # 脚本目录进 sys.path[0]：让 .hl 能 import 同目录的模块，与 python x.py 一致
        sys.path.insert(0, os.path.dirname(os.path.abspath(TARGET)))
        sys.argv = [TARGET]

        def _hook(t, v, tb):
            # 只显示 .hl 与 ham 库的栈帧，隐藏 hamc 自身的驱动代码
            frames = [f for f in traceback.extract_tb(tb)
                      if not f.filename.startswith("<")]
            print("Traceback (most recent call last):", file=sys.stderr)
            for f in frames:
                print('  File "%s", line %d, in %s'
                      % (f.filename, f.lineno, f.name), file=sys.stderr)
                if f.line:
                    print("    " + f.line.strip(), file=sys.stderr)
            print("%s: %s" % (t.__name__, v), file=sys.stderr)

        sys.excepthook = _hook

        try:
            code = compile("\\n" * OFFSET + BODY, TARGET, "exec")
        except SyntaxError as e:
            sys.stderr.write("error: " + (SYNTAX % (e.lineno or 0, e.msg)) + "\\n")
            sys.exit(1)

        ns = {"__name__": "__main__", "__file__": TARGET}
        exec("from ham import *", ns)
        exec(code, ns)
        """

        let py = pythonExecutable()
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: py)
        var args = ["-c", driver, libDir, path, String(offset), text, syntaxTemplate]
        if py == "/usr/bin/env" { args.insert("python3", at: 0) }
        proc.arguments = args
        proc.standardInput = FileHandle.standardInput
        proc.standardOutput = FileHandle.standardOutput
        proc.standardError = FileHandle.standardError
        try proc.run()
        proc.waitUntilExit()
        return proc.terminationStatus
    }

    /// 只编译不执行。返回 (文件行号, 消息)；无错返回 nil。
    ///
    /// Swift 编译不了 Python，所以必须问解释器——但这正是要点：`check` 与 `run`
    /// 用同一个编译器，因此不会出现"check 通过但执行时报语法错"（§7.05）。
    static func syntaxError(_ raw: [UInt8], _ header: Header, path: String) -> (line: Int, msg: String)? {
        guard let text = String(bytes: raw[header.bodyOffset...], encoding: .utf8) else { return nil }
        let offset = raw[..<header.bodyOffset].filter { $0 == 0x0A }.count
        let driver = """
        import sys
        offset = int(sys.argv[1])
        src = sys.stdin.buffer.read().decode("utf-8", "replace")
        try:
            compile("\\n" * offset + src, sys.argv[2], "exec")
        except SyntaxError as e:
            sys.stdout.write("%d\\t%s" % (e.lineno or 0, e.msg))
        """

        let py = pythonExecutable()
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: py)
        var args = ["-c", driver, String(offset), path]
        if py == "/usr/bin/env" { args.insert("python3", at: 0) }
        proc.arguments = args
        let inPipe = Pipe(), outPipe = Pipe()
        proc.standardInput = inPipe
        proc.standardOutput = outPipe
        proc.standardError = FileHandle.nullDevice
        do { try proc.run() } catch { return nil }
        inPipe.fileHandleForWriting.write(Data(text.utf8))
        try? inPipe.fileHandleForWriting.close()
        let out = outPipe.fileHandleForReading.readDataToEndOfFile()
        proc.waitUntilExit()
        guard let s = String(data: out, encoding: .utf8), !s.isEmpty,
              let tab = s.firstIndex(of: "\t") else { return nil }
        return (Int(s[s.startIndex..<tab]) ?? 0, String(s[s.index(after: tab)...]))
    }

    /// 优先用包管理器捆绑的解释器，其次 PATH 上的 python3。
    static func pythonExecutable() -> String {
        let candidates = [
            "/opt/macwave/python/current/bin/python3",
            NSHomeDirectory() + "/.linuxwave/python/current/bin/python3",
        ]
        for c in candidates where FileManager.default.isExecutableFile(atPath: c) {
            return c
        }
        return "/usr/bin/env"
    }
}

// MARK: - 渲染

enum Render {
    static let css = """
    :root { color-scheme: light dark; }
    html { --indent: 0; }   /* 主题可设为 2em；默认不自动缩进 */
    body {
      max-width: 34em; margin: 3em auto; padding: 0 1.4em;
      font-family: "Iowan Old Style", "Songti SC", "Noto Serif CJK SC", serif;
      line-height: 1.9; font-size: var(--font-size, 17px);
    }
    h1, h2, h3, h4, h5, h6 {
      text-align: left; font-weight: 600; margin: 0; line-height: 1.4;
    }
    h1 { font-size: 1.7em; letter-spacing: .04em; }
    h2 { font-size: 1.35em; }
    h3 { font-size: 1.15em; }
    h4, h5, h6 { font-size: 1em; }
    /* 段首缩进不自动添加：行首空格是内容（§6.3 第 1 条），
       作者敲几个空格就是几个。主题可把 --indent 设为 2em 统一缩进。 */
    .para { white-space: pre-wrap; text-indent: var(--indent); margin: 0; }

    .line { white-space: pre-wrap; }
    .blank { height: 1.9em; }
    code {
      font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
      font-size: .88em; background: rgba(127,127,127,.16);
      padding: .1em .3em; border-radius: 3px;
    }
    pre {
      margin: 0; padding: .6em .8em; overflow-x: auto;
      background: rgba(127,127,127,.12); border-radius: 4px;
      white-space: pre; tab-size: 4;
    }
    pre code { background: none; padding: 0; font-size: .85em; line-height: 1.55; }
    /* 语法高亮配色取自 WaveUI（Summerwave.app） */
    :root {
      --ham-kw:  #2C6FB5;  /* waveDependencyBlue 压暗 */
      --ham-str: #2F7A12;  /* wavePackageName 压暗 */
      --ham-num: #8A5F02;  /* waveArgument 压暗 */
      --ham-cmt: #7C7566;  /* waveWarmGrey 压暗 */
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --ham-kw:  #59A3F2;  /* waveDependencyBlue */
        --ham-str: #6FCB3E;  /* wavePackageName 提亮 */
        --ham-num: #E0A32B;  /* waveArgument 提亮 */
        --ham-cmt: #9B937F;  /* waveWarmGrey 提亮 */
      }
    }
    .kw  { color: var(--ham-kw); }
    .str { color: var(--ham-str); }
    .num { color: var(--ham-num); }
    .cmt { color: var(--ham-cmt); font-style: italic; }
    /* 字号级差：3 = 正文（不写即 3）。主题按 1.2 模数映射，行高随级微调。 */
    .size-1 { font-size: .69em; line-height: 2.1; }
    .size-2 { font-size: .83em; line-height: 2.0; }
    .size-4 { font-size: 1.2em; line-height: 1.75; }
    .size-5 { font-size: 1.44em; line-height: 1.6; }
    .align-center { text-align: center; }
    .align-right { text-align: right; }
    .align-left { text-align: left; }
    ul, ol { margin: 0; padding-left: 1.6em; }
    li.task { list-style: none; margin-left: -1.2em; }
    li.task > input { margin-right: .4em; vertical-align: baseline; }
    table { border-collapse: collapse; margin: 0; font-size: .95em; }
    th, td { border: 1px solid rgba(127,127,127,.35); padding: .3em .7em; }
    th { font-weight: 600; background: rgba(127,127,127,.1); }
    a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }
    img { max-width: 100%; }
    li { white-space: pre-wrap; }
    li > ul, li > ol { margin: .2em 0; }
    blockquote {
      margin: 0; padding: .1em 0 .1em 1.1em;
      border-left: 3px solid rgba(127,127,127,.45); opacity: .92;
    }
    .fence {
      border-left: 3px solid currentColor; opacity: .85;
      padding: .2em 0 .2em 1em; margin: 0;
    }
    .fence > .fence-name {
      font-size: .78em; letter-spacing: .12em;
      opacity: .6; margin-bottom: .3em;
    }
    /* 每种块靠「结构」区分，不靠颜色（§5.11）：边框样式/粗细、缩进、字号。 */
    .fence-warning { border-left: 6px double currentColor; opacity: 1; }
    .fence-tip { border-left-style: dashed; }
    .fence-aside {
      border-left: 0; border-right: 1px solid currentColor;
      padding: 0 1em 0 0; text-align: right; font-size: .92em;
    }
    .fence-epigraph {
      border-left: 0; padding: .3em 2em; font-size: .92em;
    }
    .fence-epigraph > .fence-name { display: none; }
    hr.fence-rule {
      border: 0; border-top: 1px solid currentColor; opacity: .45;
      margin: 1.2em 0;
    }
    """

    static let align: [String: String] = [
        "Center": "align-center", "Right": "align-right", "Left": "align-left",
    ]

    /// `^Indent=N` 用 em 表达，因此与字体无关（§6.6）。
    static func styleAttr(_ attr: LineAttrValue) -> String {
        guard let n = attr.value(of: "Indent") else { return "" }
        return #" style="text-indent:\#(n)em""#
    }

    /// 标题的 class + style。标题默认居中，`^Indent` 只给 style。
    static func styleTag(_ attr: LineAttrValue?) -> String {
        guard let attr else { return "" }
        let cls = attr.names.compactMap { align[$0] }.first.map { #" class="\#($0)""# } ?? ""
        return cls + styleAttr(attr)
    }

    /// 行内强调的无歧义写法（§6.5 注册的指令）
    /// 脚注按出现顺序编号，全文连续（§6.5）；每个文档渲染前清空。
    static var footnotes: [String] = []
    static var figureCount = 0
    /// 编号标签由主题提供（§6.4 规则 9）。
    static let figureLabel = "图"

    static let emphTags: [String: String] = [
        "Bold": "strong", "Italic": "em", "Strike": "del", "Underline": "u",
    ]

    static func escape(_ s: String) -> String {
        var out = ""
        for c in s {
            switch c {
            case "&": out += "&amp;"
            case "<": out += "&lt;"
            case ">": out += "&gt;"
            default: out.append(c)
            }
        }
        return out
    }

    /// 相对 URL 的基准目录（.ham 文件所在目录）与输出目录。
    /// 渲染时把本地相对路径换算到输出位置，否则 `-o out/x.html` 与
    /// `--open`（临时目录）都会让图片失效。
    struct PathContext {
        let sourceDir: String?
        let outputDir: String?
        /// true 时输出为 `file://` 绝对路径（用于临时预览）
        let absoluteLocal: Bool

        static let none = PathContext(sourceDir: nil, outputDir: nil, absoluteLocal: false)
    }

    static var pathContext: PathContext = .none

    /// 纯字面的路径规范化：消掉 `.`、`..` 与重复斜杠，**不碰文件系统**。
    ///
    /// 不能用 `URL.standardizedFileURL`：它在路径**存在**时会顺带解析符号链接
    /// （`/tmp` → `/private/tmp`），不存在时就保留原样。于是同一个目录下
    /// "存在的图片"与"还没生成的链接目标"会算出两套基准，相对路径直接错乱
    /// ——实测过：`[b](other/b.html)` 变成了 `../../../private/tmp/...`。
    /// 只做字面运算，行为才可预测，也才和 Python 的 `os.path.normpath` 一致。
    static func lexical(_ path: String, base: String) -> String {
        let absolute = path.hasPrefix("/") ? path : (base as NSString).appendingPathComponent(path)
        var stack: [String] = []
        for part in absolute.split(separator: "/") {
            switch part {
            case ".": continue
            case "..": if !stack.isEmpty { stack.removeLast() }
            default: stack.append(String(part))
            }
        }
        return "/" + stack.joined(separator: "/")
    }

    static func resolve(_ dest: String) -> String {
        let ctx = pathContext
        guard let base = ctx.sourceDir, !dest.isEmpty else { return dest }
        // 带 scheme、协议相对、绝对路径、纯锚点：一律原样
        if dest.hasPrefix("#") || dest.hasPrefix("//") || dest.hasPrefix("/") { return dest }
        if let colon = dest.firstIndex(of: ":"),
           colon < (dest.firstIndex(of: "/") ?? dest.endIndex) {
            return dest   // 形如 https: mailto: data:
        }
        let trimmed = dest.hasPrefix("./") ? String(dest.dropFirst(2)) : dest
        let cwd = FileManager.default.currentDirectoryPath
        let abs = lexical((base as NSString).appendingPathComponent(trimmed), base: cwd)

        if ctx.absoluteLocal {
            let encoded = abs.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? abs
            return "file://" + encoded
        }
        guard let outDir = ctx.outputDir else { return dest }
        let out = lexical(outDir, base: cwd)
        if out == lexical(base, base: cwd) { return dest }
        return relativize(from: out, to: abs)
    }

    static func relativize(from basePath: String, to targetPath: String) -> String {
        let base = URL(fileURLWithPath: basePath).pathComponents
        let target = URL(fileURLWithPath: targetPath).pathComponents
        var i = 0
        while i < base.count, i < target.count, base[i] == target[i] { i += 1 }
        var parts = Array(repeating: "..", count: base.count - i)
        parts.append(contentsOf: target[i...])
        return parts.joined(separator: "/")
    }

    static func attrEscape(_ s: String) -> String {
        var out = escape(s)
        out = out.replacingOccurrences(of: "\"", with: "&quot;")
        out = out.replacingOccurrences(of: "'", with: "&#39;")
        return out
    }

    static func inlineHTML(_ nodes: [InlineNode]) throws -> String {
        var out = ""
        for n in nodes {
            switch n {
            case .text(let t):
                out += escape(t)
            case .code(let t):
                out += "<code>" + escape(t) + "</code>"
            case .link(let children, let dest):
                out += #"<a href="\#(attrEscape(resolve(dest)))">"# + (try inlineHTML(children)) + "</a>"
            case .ruby(let base, let ruby):
                out += "<ruby>" + escape(base) + "<rt>" + escape(ruby) + "</rt></ruby>"
    case .image(let alt, let dest, let width):
                let style = width.map { #" style="width:\#($0)%""# } ?? ""
                out += #"<img src="\#(attrEscape(resolve(dest)))" alt="\#(attrEscape(alt))""#
                    + style + ">"
            case .bold(let children):
                out += "<strong>" + (try inlineHTML(children)) + "</strong>"
            case .italic(let children):
                out += "<em>" + (try inlineHTML(children)) + "</em>"
            case .strike(let children):
                out += "<del>" + (try inlineHTML(children)) + "</del>"
            case .directive(let name, let kind, let arg):
                if name == "Footnote", kind == .bracket,
                   let inner = try? Inline.parse(arg ?? "") {
                    Render.footnotes.append(try inlineHTML(inner))
                    out += #"<sup class="fn">\#(Render.footnotes.count)</sup>"#
                    break
                }
                if kind == .bracket, let tag = emphTags[name],
                   let inner = try? Inline.parse(arg ?? "") {
                    out += "<\(tag)>" + (try inlineHTML(inner)) + "</\(tag)>"
                    break
                }
                switch kind {
                case .bare: out += escape("@\(name)")
                case .paren: out += escape("@\(name)(\(arg ?? ""))")
                case .bracket: out += escape("@\(name)[\(arg ?? "")]")
                }
            }
        }
        return out
    }

    static func nodes(_ list: [Node], plain: Bool = false) throws -> String {
        var out: [String] = []
        for n in list {
            switch n {
            case .blank(let count):
                for _ in 0..<count { out.append(#"<div class="blank"></div>"#) }
            case .heading(let level, let text, let attr, _):
                let inner = try inlineHTML(try Inline.parse(text))
                out.append("<h\(level)\(styleTag(attr))>\(inner)</h\(level)>")
            case .para(let lines, _):
                var run: [String] = []
                func flush() {
                    if !run.isEmpty {
                        out.append(#"<p class="para">"# + run.joined(separator: "<br>") + "</p>")
                        run = []
                    }
                }
                for part in try Paras.parse(lines) {
                    switch part {
                    case .line(let t):
                        run.append(try inlineHTML(try Inline.parse(t)))
                    case .attr(let attr):
                        flush()
                        var names = ["line"]
                        for n in attr.names {
                            if let a = align[n] { names.append(a) }
                            if n == "Size", let sz = attr.value(of: "Size"), sz != Paras.bodySize {
                                names.append("size-\(sz)")
                            }
                        }
                        let cls = names.joined(separator: " ")
                        out.append(#"<div class="\#(cls)"\#(styleAttr(attr))>"#
                                   + (try inlineHTML(try Inline.parse(attr.content))) + "</div>")
                    }
                }
                flush()
            case .table(let aligns, let header, let rows, _):
                out.append(try Render.tableHTML(aligns: aligns, header: header, rows: rows))
            case .quote(let body):
                out.append("<blockquote>" + (try nodes(body, plain: plain)) + "</blockquote>")
            case .list(let ordered, let items):
                out.append(Render.listHTML(ordered: ordered, items: items))
            case .codeBlock(let info, let lines):
                let cls = info.isEmpty ? "" : #" class="language-\#(escape(info))""#
                let body = Highlight.code(lines.joined(separator: "\n"), lang: info, plain: plain)
                out.append("<pre><code\(cls)>" + body + "</code></pre>")
            case .fence(let name, _, let body, let caption, _):
                if name == "Rule" {
                    out.append(#"<hr class="fence-rule">"#)
                } else if name == "Figure" {
                    Render.figureCount += 1
                    var cap = ""
                    if let c = caption, let parsed = try? Inline.parse(c) {
                        cap = try inlineHTML(parsed)
                    }
                    out.append(
                        #"<figure class="figure">"# + (try nodes(body, plain: plain))
                        + "<figcaption>" + Render.figureLabel + " "
                        + String(Render.figureCount)
                        + (cap.isEmpty ? "" : "\u{3000}" + cap)
                        + "</figcaption></figure>")
                } else {
                    let label = Paras.blockLabels[name] ?? name
                    out.append(
                        #"<section class="fence fence-\#(name.lowercased())" data-block="\#(escape(name))">"#
                        + #"<div class="fence-name">"# + escape(label) + "</div>"
                        + (try nodes(body, plain: plain)) + "</section>")
                }
            }
        }
        return out.joined(separator: "\n")
    }

    static func tableHTML(aligns: [String?], header: [String], rows: [[String]]) throws -> String {
        func cell(_ tag: String, _ text: String, _ align: String?) throws -> String {
            let style = align.map { #" style="text-align:\#($0)""# } ?? ""
            return "<\(tag)\(style)>" + (try inlineHTML(Inline.parse(text))) + "</\(tag)>"
        }
        var out = "<table><thead><tr>"
        for (h, a) in zip(header, aligns) { out += try cell("th", h, a) }
        out += "</tr></thead><tbody>"
        for row in rows {
            out += "<tr>"
            for (c, a) in zip(row, aligns) { out += try cell("td", c, a) }
            out += "</tr>"
        }
        return out + "</tbody></table>"
    }

    static func listHTML(ordered: Bool, items: [ListItem]) -> String {
        let tag = ordered ? "ol" : "ul"
        var out = "<\(tag)>"
        for it in items {
            var box = ""
            if let done = it.task {
                box = "<input type=\"checkbox\" disabled" + (done ? " checked" : "") + "> "
            }
            let cls = it.task != nil ? #" class="task""# : ""
            out += "<li\(cls)>" + box + (try! inlineHTML(Inline.parse(it.text)))
            if !it.children.isEmpty {
                out += listHTML(ordered: ordered, items: it.children)
            }
            out += "</li>"
        }
        return out + "</\(tag)>"
    }

    static func document(_ raw: [UInt8], plain: Bool = false, paths: PathContext = .none) throws -> String {
        pathContext = paths
        guard let header = try Sniffer.sniff(raw) else {
            throw HamError(T("不是 .ham 文件（缺少 %!HAM 文件头）", "not a .ham file (missing %!HAM header)"))
        }
        // 反方向的误用：把 .hl 交给渲染路径。它执行、不渲染（§8.2）。
        guard !header.isLauncher else {
            throw HamError(T(
                "这是 Hammurabi Launcher 脚本（%!HL / .hl），由 hamc 作为解释器执行，不渲染成 HTML。详见规范 §8",
                "this is a Hammurabi Launcher script (%!HL / .hl): hamc runs it as a program, "
                + "it is not rendered to HTML; see §8"))
        }
        guard header.major == Sniffer.supportedMajor else {
            throw HamError(T("不支持的格式版本 \(header.major).\(header.minor)（当前支持 \(Sniffer.supportedMajor).x）",
                             "unsupported format version \(header.major).\(header.minor) (this build supports \(Sniffer.supportedMajor).x)"),
                           exitCode: 3)
        }
        let body = Array(raw[header.bodyOffset...])
        guard let text = String(bytes: body, encoding: .utf8) else {
            throw HamError(T("正文不是合法 UTF-8", "body text is not valid UTF-8"))
        }
        Render.footnotes = []
        Render.figureCount = 0
        var inner = try nodes(try Blocks.parse(try Lines.split(text)), plain: plain)
        if !Render.footnotes.isEmpty {
            let items = Render.footnotes.map { "<li>" + $0 + "</li>" }.joined()
            inner += "\n" + #"<section class="footnotes"><ol>"# + items + "</ol></section>"
        }
        return "<!doctype html><meta charset=utf-8>"
            + "<style>\(css)</style><title>Hammurabi preview</title><body>\(inner)</body>"
    }
}

// MARK: - 检查器（`hamc check`）

/// 只做合法性检查，不渲染。与渲染共用同一套解析器，因此不会出现
/// "check 通过但渲染报错"。返回按出现顺序排列的问题列表。
enum Check {
    struct Problem {
        let line: Int
        let message: String
        var exitCode: Int = 1
        var severity: String = "error"      // "warning" 只提示，不影响退出码
    }

    static func lint(_ raw: [UInt8], path: String = "") -> [Problem] {
        let header: Header?
        do { header = try Sniffer.sniff(raw) } catch let e as HamError {
            return [Problem(line: e.line, message: e.message, exitCode: e.exitCode)]
        } catch let e { return [Problem(line: 0, message: "\(e)")] }
        guard let header else {
            return [Problem(line: 0, message: T("不是 .ham 文件（缺少 %!HAM 文件头）",
                                               "not a .ham file (missing %!HAM header)"))]
        }
        guard header.major == Sniffer.supportedMajor else {
            return [Problem(line: 0, message: T(
                "不支持的格式版本 \(header.major).\(header.minor)（当前支持 \(Sniffer.supportedMajor).x）",
                "unsupported format version \(header.major).\(header.minor) (this build supports \(Sniffer.supportedMajor).x)"),
                exitCode: 3)]
        }
        // %!HL：只验证"能否启动"（头部 + Python 语法），MUST NOT 运行脚本——
        // 执行副作用是 .hl 的全部意义，检查不该触发它。
        if header.isLauncher {
            let prefix = T("Python 语法错误：", "Python syntax error: ")
            if let e = Launcher.syntaxError(raw, header, path: "<launcher>") {
                return [Problem(line: e.line, message: prefix + e.msg)]
            }
            return []
        }
        let body = Array(raw[header.bodyOffset...])
        guard let text = String(bytes: body, encoding: .utf8) else {
            return [Problem(line: 0, message: T("正文不是合法 UTF-8", "body text is not valid UTF-8"))]
        }
        // 正文行号是相对的，换算成文件行号（shebang 与文件头占掉若干行）
        let offset = raw[..<header.bodyOffset].filter { $0 == 0x0A }.count
        var out: [Problem] = []
        Inline.seenImages = []
        do {
            let nodes = try Blocks.parse(try Lines.split(text), offset: offset)
            walk(nodes, &out)
        } catch let e as HamError {
            out.append(Problem(line: e.line, message: e.message))
        } catch let e {
            out.append(Problem(line: 0, message: "\(e)"))
        }
        out.append(contentsOf: twins(text, offset: offset))
        if !path.isEmpty {
            out.append(contentsOf: missingImages(Inline.seenImages, path: path))
        }
        return out
    }

    /// 本地图片找不到 → warning（不是 error）。
    ///
    /// 只 warning：图可能是构建时才生成的，而 `check` 的职责是"这份源文件本身
    /// 对不对"。但必须说出来——图片路径写错的失败最隐蔽：check 通过、渲染正常、
    /// 浏览器里一片空白。
    static func missingImages(_ images: [(String, Int)], path: String) -> [Problem] {
        let base = (path as NSString).deletingLastPathComponent
        var out: [Problem] = []
        var seen = Set<String>()
        for (dest, line) in images {
            if dest.isEmpty || dest.hasPrefix("#") || dest.hasPrefix("//") || dest.hasPrefix("/") {
                continue
            }
            if let colon = dest.firstIndex(of: ":"),
               !dest[..<colon].contains("/") {
                continue                     // https: mailto: data: …
            }
            let key = "\(line)\u{1}\(dest)"
            if !seen.insert(key).inserted { continue }
            let full = (base as NSString).appendingPathComponent(dest)
            var isDir: ObjCBool = false
            if !FileManager.default.fileExists(atPath: full, isDirectory: &isDir) {
                out.append(Problem(line: line,
                                   message: T("图片不存在：\(dest)", "image not found: \(dest)"),
                                   severity: "warning"))
            }
        }
        return out
    }

    // 全角字符与半角语法字符长得像，中文输入法下极易混入。只报"全角字符出现在
    // 只有 ASCII 才有含义的结构位置"这一种情况，普通中文的全角标点一律不管。
    private static let leadRules: [(half: Character, full: Character, cp: String,
                                    zh: String, en: String,
                                    ok: (String) -> Bool)] = [
        ("#", "＃", "U+FF03", "标题", "heading",
         { $0.first == " " || $0.first == "\u{3000}" }),
        ("@", "＠", "U+FF20", "行内指令", "inline directive",
         { $0.first?.isUppercase == true }),
        ("^", "＾", "U+FF3E", "行级属性", "line attribute",
         { $0.first?.isUppercase == true }),
        (">", "＞", "U+FF1E", "引用块", "block quote",
         { $0.first == " " || $0.first == "\u{3000}" }),
        ("|", "｜", "U+FF5C", "表格", "table", { _ in true }),
    ]

    static func codePoint(_ c: Character) -> String {
        String(format: "U+%04X", c.unicodeScalars.first!.value)
    }

    static func twins(_ text: String, offset: Int) -> [Problem] {
        var out: [Problem] = []
        var inFence = false
        for (i, line) in text.components(separatedBy: "\n").enumerated() {
            let n = offset + i + 1
            let lead = String(line.drop(while: { $0 == " " || $0 == "\u{3000}" }))
            if lead.hasPrefix("```") { inFence.toggle(); continue }
            if inFence { continue }

            for r in leadRules {
                if lead.first == r.full {
                    let rest = String(lead.dropFirst())
                    if r.ok(rest) {
                        out.append(Problem(line: n, message: T(
                            "疑似笔误：行首这里是\(r.zh)，应写半角 \(r.half)（\(codePoint(r.half))），却用了全角 \(r.full)（\(r.cp)）",
                            "possible typo: this line starts with \(r.en) syntax; expected ASCII \(r.half) (\(codePoint(r.half))) but found full-width \(r.full) (\(r.cp))")))
                    }
                }
            }

            if line.contains("！[") {
                out.append(Problem(line: n, message: T(
                    "疑似笔误：这里是图片或注音语法，应写半角 !（\(codePoint("!"))），却用了全角 ！（U+FF01）",
                    "possible typo: this is image or ruby syntax; expected ASCII ! (\(codePoint("!"))) but found full-width ！（U+FF01）")))
            }

            // `［…］` 紧跟开括号 —— 只可能是链接或注音
            let chars = Array(line)
            var k = 0
            var hit = false
            while k < chars.count, !hit {
                if chars[k] == "［" {
                    var m = k + 1
                    while m < chars.count, chars[m] != "］", chars[m] != "\n" { m += 1 }
                    if m < chars.count, chars[m] == "］", m + 1 < chars.count,
                       ["（", "｛", "("].contains(chars[m + 1]) { hit = true }
                    k = m
                }
                k += 1
            }
            if hit {
                out.append(Problem(line: n, message: T(
                    "疑似笔误：这里是链接或注音语法，应写半角 [ ]（\(codePoint("[")) \(codePoint("]"))），却用了全角 ［ ］（U+FF3B U+FF3D）",
                    "possible typo: this is link or ruby syntax; expected ASCII [ ] (\(codePoint("[")) \(codePoint("]"))), but found full-width ［ ］ (U+FF3B U+FF3D)")))
            }

            if line.contains("｛width=") || (line.contains("{width=") && line.contains("％")) {
                out.append(Problem(line: n, message: T(
                    "疑似笔误：图片宽度的花括号要写半角 { }（U+007B U+007D），百分号也要写半角 %（U+0025）",
                    "possible typo: image width needs ASCII braces { } (U+007B U+007D) and an ASCII percent sign % (U+0025)")))
            }
        }
        return out
    }

    static func walkList(_ items: [ListItem], _ out: inout [Problem]) {
        for item in items {
            do { _ = try Inline.parse(item.text) } catch let e as HamError {
                out.append(Problem(line: e.line, message: e.message))
            } catch {}
            walkList(item.children, &out)
        }
    }

    static func walk(_ nodes: [Node], _ out: inout [Problem]) {
        for n in nodes {
            do {
                switch n {
                case .para(let lines, let ln):
                    SourcePos.line = ln
                    for part in try Paras.parse(lines) {
                        switch part {
                        case .line(let t): _ = try Inline.parse(t)
                        case .attr(let a): _ = try Inline.parse(a.content)
                        }
                    }
                case .heading(_, let text, _, let ln):
                    SourcePos.line = ln
                    _ = try Inline.parse(text)
                case .table(_, let header, let rows, let ln):
                    SourcePos.line = ln
                    for c in header { _ = try Inline.parse(c) }
                    for r in rows { for c in r { _ = try Inline.parse(c) } }
                case .fence(_, _, let body, let caption, let ln):
                    SourcePos.line = ln
                    if let c = caption { _ = try Inline.parse(c) }
                    walk(body, &out)
                case .quote(let body):
                    walk(body, &out)
                case .list(_, let items):
                    walkList(items, &out)
                case .codeBlock, .blank:
                    break
                }
            } catch let e as HamError {
                out.append(Problem(line: e.line, message: e.message))
            } catch {}
        }
    }
}

// MARK: - 自检

func runTests() -> Int32 {
    // 自检断言的是中文文案，固定语言以免随系统 locale 漂移
    Lang.explicit = .zh
    Lang.current = .zh
    var failures = 0
    func check(_ name: String, _ body: () throws -> Bool) {
        do {
            if try body() { print("ok   \(name)") }
            else { print("FAIL \(name)"); failures += 1 }
        } catch {
            print("FAIL \(name) — \(error)")
            failures += 1
        }
    }
    func html(_ src: String) throws -> String { try Render.document(Array(src.utf8)) }
    func has(_ src: String, _ needle: String) throws -> Bool { try html(src).contains(needle) }

    check("头部版本") {
        let h = try Sniffer.sniff(Array("%!HAM 0.2\n".utf8))
        return h?.major == 0 && h?.minor == 2
    }
    check("shebang") {
        let h = try Sniffer.sniff(Array("#!/usr/bin/env hamc\n%!HAM 0.2\nx".utf8))
        return h?.major == 0
    }
    check("BOM + CRLF") {
        var raw: [UInt8] = [0xEF, 0xBB, 0xBF]
        raw += Array("%!HAM 3.7\r\nbody".utf8)
        let h = try Sniffer.sniff(raw)
        return h?.major == 3 && h?.minor == 7
    }
    check("非 .ham 返回 nil") { try Sniffer.sniff(Array("# heading\n".utf8)) == nil }
    check("缺空格报错") {
        do { _ = try Sniffer.sniff(Array("%!HAM1.0\n".utf8)); return false }
        catch { return "\(error)".contains("空格") }
    }
    check("前导零报错") {
        do { _ = try Sniffer.sniff(Array("%!HAM 01.0\n".utf8)); return false }
        catch { return "\(error)".contains("前导零") }
    }
    check("%!HL 被识别为 Launcher 而非报错") {
        guard let h = (try? Sniffer.sniff(Array("%!HL 0.2\n".utf8))) ?? nil else { return false }
        return h.isLauncher && h.bodyOffset == 9
    }
    check("%!HAM 不是 Launcher") {
        guard let h = (try? Sniffer.sniff(Array("%!HAM 0.2\n".utf8))) ?? nil else { return false }
        return !h.isLauncher
    }
    check("Launcher 带 shebang 也能识别") {
        guard let h = (try? Sniffer.sniff(Array("#!/usr/bin/env hamc\n%!HL 0.2\n".utf8))) ?? nil else { return false }
        return h.isLauncher && h.bodyOffset == 29
    }
    check("Launcher 头部规则与 .ham 相同") {
        for raw in ["%!HL", "%!HL1.0\n", "%!HL 1\n", "%!HL 0.2.0\n"] {
            do { _ = try Sniffer.sniff(Array(raw.utf8)); return false } catch {}
        }
        return true
    }
    check("渲染路径拒绝 Launcher") {
        do {
            _ = try Render.document(Array("%!HL 0.2\n\nsay('x')\n".utf8))
            return false
        } catch { return "\(error)".contains("%!HL") && "\(error)".contains("§8") }
    }
    check("Launcher 语法检查：好的通过") {
        let raw = Array("%!HL 0.2\n\nx = 1\n".utf8)
        guard let h = (try? Sniffer.sniff(raw)) ?? nil else { return false }
        return Launcher.syntaxError(raw, h, path: "<t>") == nil
    }
    check("Launcher 语法检查：报文件行号") {
        let raw = Array("%!HL 0.2\n\ndef broken(:\n".utf8)
        guard let h = (try? Sniffer.sniff(raw)) ?? nil,
              let e = Launcher.syntaxError(raw, h, path: "<t>") else { return false }
        return e.line == 3 && !e.msg.isEmpty
    }
    check("全角笔误：！[ 报成图片语法") {
        let p = Check.lint(Array("%!HAM 0.2\n\n！[图](a.png)\n".utf8))
        return p.count == 1 && p[0].line == 3 && p[0].message.contains("U+FF01")
    }
    check("全角笔误：行首 ＃ 报成标题") {
        Check.lint(Array("%!HAM 0.2\n\n＃ 标题\n".utf8)).first?.message.contains("U+FF03") == true
    }
    check("全角笔误：［…］（ 报成链接") {
        Check.lint(Array("%!HAM 0.2\n\n［注］（见上）\n".utf8)).first?.message.contains("U+FF3B") == true
    }
    check("全角笔误：中文全角标点不误报") {
        for body in ["正常中文！很好。", "他说：「走吧？」", "（见上文）", "价格 50％"] {
            if !Check.lint(Array(("%!HAM 0.2\n\n" + body + "\n").utf8)).isEmpty { return false }
        }
        return true
    }
    check("全角笔误：代码块内不判") {
        Check.lint(Array("%!HAM 0.2\n\n```text\n！[x](y)\n```\n".utf8)).isEmpty
    }
    check("注音 [漢字]{かんじ}") {
        try Render.inlineHTML(Inline.parse("[漢字]{かんじ}を読む"))
            == "<ruby>漢字<rt>かんじ</rt></ruby>を読む"
    }
    check("注音：整组与逐字") {
        try Render.inlineHTML(Inline.parse("[大人]{おとな}")) == "<ruby>大人<rt>おとな</rt></ruby>"
            && (try Render.inlineHTML(Inline.parse("[東]{とう}[京]{きょう}")))
                == "<ruby>東<rt>とう</rt></ruby><ruby>京<rt>きょう</rt></ruby>"
    }
    check("注音：base 不解析行内") {
        try Render.inlineHTML(Inline.parse("[**a**]{b}")) == "<ruby>**a**<rt>b</rt></ruby>"
    }
    check("注音：空 base / 空读音 / 缺 } 都报错") {
        for bad in ["[]{b}", "[a]{}", "[a]{b"] {
            do { _ = try Inline.parse(bad); return false } catch {}
        }
        return true
    }
    check("注音：HTML 转义") {
        try Render.inlineHTML(Inline.parse("[a<b]{c&d}")) == "<ruby>a&lt;b<rt>c&amp;d</rt></ruby>"
    }
    check("不支持的 major") {
        do { _ = try html("%!HAM 2.0\nx"); return false }
        catch { return "\(error)".contains("不支持") }
    }

    check("标题渲染") { try has("%!HAM 0.2\n# 金色花\n", "<h1>金色花</h1>") }
    check("7 个 # 是文本") { try has("%!HAM 0.2\n####### x\n", "####### x") }
    check("#1 是文本") { try has("%!HAM 0.2\n#1 问题\n", "#1 问题") }

    check("加粗") { try has("%!HAM 0.2\n这是**加粗**字\n", "<strong>加粗</strong>") }
    check("2**10 保持字面") { try has("%!HAM 0.2\n2**10 是幂\n", "2**10") }
    check("转义的 ** 保持字面") { try has("%!HAM 0.2\n\\*\\*不是加粗\\*\\*\n", "**不是加粗**") }
    check("转义后不产生 strong") {
        try !html("%!HAM 0.2\n\\*\\*不是加粗\\*\\*\n").contains("<strong>")
    }

    check("斜体") { try has("%!HAM 0.2\n这是*斜体*字\n", "<em>斜体</em>") }
    check("粗斜 ***") { try has("%!HAM 0.2\n***粗斜***\n", "<strong><em>粗斜</em></strong>") }
    check("删除线") { try has("%!HAM 0.2\n~~删~~\n", "<del>删</del>") }
    check("下划线指令") { try has("%!HAM 0.2\n@Underline[下划]\n", "<u>下划</u>") }
    check("单下划线不强调") { try has("%!HAM 0.2\nmy_var_name\n", "my_var_name") }
    check("双下划线不强调") { try has("%!HAM 0.2\n__init__\n", "__init__") }
    check("三星号不成对按字面") { try has("%!HAM 0.2\n****\n", "****") }

    check("行内代码") { try has("%!HAM 0.2\n`2*3*4`\n", "<code>2*3*4</code>") }
    check("双反引号包反引号") { try has("%!HAM 0.2\n``a`b``\n", "<code>a`b</code>") }
    check("行内代码不解析加粗") { try has("%!HAM 0.2\n`**x**`\n", "<code>**x**</code>") }
    check("未闭合反引号按字面") { try has("%!HAM 0.2\nx `y\n", "x `y") }

    check("代码块") {
        try has("%!HAM 0.2\n```\nx\n```\n", "<pre><code>x</code></pre>")
    }
    check("代码块信息串") {
        try has("%!HAM 0.2\n```python\nx\n```\n", #"class="language-python""#)
    }
    check("代码块内容不解析") {
        let s = try html("%!HAM 0.2\n```\n**不粗** :::也别解析\n```\n")
        return s.contains("**不粗**") && !s.contains("<strong>")
    }
    check("代码块保留空行") {
        try has("%!HAM 0.2\n```\na\n\nb\n```\n", "a\n\nb")
    }
    check("代码块内允许 TAB") {
        try html("%!HAM 0.2\n```\n\tx\n```\n").contains("\tx")
    }
    check("未闭合代码块报错") {
        do { _ = try html("%!HAM 0.2\n```\nx"); return false }
        catch { return "\(error)".contains("未闭合的代码块") }
    }

    check("高亮：python 关键字") {
        try has("%!HAM 0.2\n```python\ndef f(): pass\n```\n", #"<span class="kw">def</span>"#)
    }
    check("高亮：字符串与数字") {
        let s = try html("%!HAM 0.2\n```python\nx = \"a\" + 42\n```\n")
        return s.contains(#"<span class="str">"a"</span>"#) && s.contains(#"<span class="num">42</span>"#)
    }
    check("高亮：注释") {
        try has("%!HAM 0.2\n```python\n# note\n```\n", #"<span class="cmt"># note</span>"#)
    }
    check("高亮：块注释不误伤执行") {
        try has("%!HAM 0.2\n```c\n/* a */ int x;\n```\n", #"<span class="cmt">/* a */</span>"#)
    }
    check("高亮：未知语言不上色") {
        try has("%!HAM 0.2\n```unknownlang\ndef x\n```\n", "def x")
    }
    check("高亮：--plain 关闭") {
        try Render.document(Array("%!HAM 0.2\n```python\ndef f(): pass\n```\n".utf8), plain: true)
            .contains(#"class="kw""#) == false
    }
    check("链接") { try has("%!HAM 0.2\n[甲](https://a.b)\n", #"<a href="https://a.b">甲</a>"#) }
    check("链接内加粗") { try has("%!HAM 0.2\n[**粗**](u)\n", #"<a href="u"><strong>粗</strong></a>"#) }
    check("图片") { try has("%!HAM 0.2\n![图](x.png)\n", #"<img src="x.png" alt="图">"#) }
    check("图片百分比宽度") {
        try has("%!HAM 0.2\n![图](x.png){width=50%}\n",
                #"<img src="x.png" alt="图" style="width:50%">"#)
    }
    check("图片宽度只收百分比") {
        for bad in ["{width=0%}", "{width=101%}", "{width=50}", "{width=160px}",
                    "{width=5.5%}", "{height=50%}", "{}", "{width=050%}", "{width=50%"] {
            do { _ = try html("%!HAM 0.2\n![a](b)" + bad + "\n"); return false } catch {}
        }
        return true
    }
    check("链接不接受属性列表") {
        do { _ = try html("%!HAM 0.2\n[x](b){width=50%}\n"); return false }
        catch { return "\(error)".contains("不支持链接的属性列表") }
    }
    check("javascript 链接被拒") {
        do { _ = try html("%!HAM 0.2\n[x](javascript:1)\n"); return false }
        catch { return "\(error)".contains("不安全的链接目标") }
    }
    check("未闭合链接按字面") { try has("%!HAM 0.2\n[a](b\n", "[a](b") }

    check("表格") {
        try has("%!HAM 0.2\n| a |\n| --- |\n| 1 |\n",
                "<table><thead><tr><th>a</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table>")
    }
    check("表格对齐") {
        try has("%!HAM 0.2\n| a |\n| :---: |\n| 1 |\n", #"<th style="text-align:center">"#)
    }
    check("表格列数不符报错") {
        do { _ = try html("%!HAM 0.2\n| a | b |\n| --- | --- |\n| 1 |\n"); return false }
        catch { return "\(error)".contains("列数") }
    }
    check("任务列表未完成") {
        try has("%!HAM 0.2\n- [ ] x\n", #"<input type="checkbox" disabled>"#)
    }
    check("任务列表已完成") {
        try has("%!HAM 0.2\n- [x] x\n", #"<input type="checkbox" disabled checked>"#)
    }

    check("引用") { try has("%!HAM 0.2\n> a\n", "<blockquote>") }
    check("引用嵌套") {
        try html("%!HAM 0.2\n> a\n>> b\n").components(separatedBy: "<blockquote>").count - 1 == 2
    }
    check("引用内列表") { try has("%!HAM 0.2\n> - a\n", "<blockquote><ul>") }
    check("无序列表") { try has("%!HAM 0.2\n- a\n- b\n", "<ul><li>a</li><li>b</li></ul>") }
    check("列表嵌套") {
        try has("%!HAM 0.2\n- a\n-- b\n- c\n",
                "<li>a<ul><li>b</li></ul></li><li>c</li>")
    }
    check("有序列表") { try has("%!HAM 0.2\n1. a\n2. b\n", "<ol><li>a</li><li>b</li></ol>") }
    check("有序/无序切换分开") {
        try html("%!HAM 0.2\n- a\n1. b\n").components(separatedBy: "<ul>").count - 1 == 1
            && html("%!HAM 0.2\n- a\n1. b\n").contains("<ol>")
    }
    check("列表项内加粗") { try has("%!HAM 0.2\n- **粗**\n", "<li><strong>粗</strong></li>") }
    check("缺空格的 - 是文本") { try has("%!HAM 0.2\n-a\n", "-a") }
    check("列表项不跨行") { try has("%!HAM 0.2\n- a\\\nb\n", "<li>a\\</li>") }

    check("高亮：perl 关键字与字符串") {
        let s = try html("%!HAM 0.2\n```perl\nmy $x = \"a\";\n```\n")
        return s.contains(#"<span class="kw">my</span>"#) && s.contains(#"<span class="str">"a"</span>"#)
    }
    check("高亮：perl POD 整段") {
        try has("%!HAM 0.2\n```perl\n=head1 X\nbody\n=cut\nmy $a;\n```\n",
                #"<span class="cmt">=head1 X"#)
    }
    check("高亮：perl POD 后有代码") {
        let s = try html("%!HAM 0.2\n```perl\n=head1 X\n=cut\nmy $a;\n```\n")
        return s.contains(#"<span class="kw">my</span>"#)
    }
    check("高亮：perl pl/pm 别名") {
        try has("%!HAM 0.2\n```pm\npackage Foo;\n```\n", #"<span class="kw">package</span>"#)
    }
    check("高亮：toml 不认 yes") {
        try html("%!HAM 0.2\n```toml\nok = true\nx = yes\n```\n")
            .contains(#"<span class="kw">yes</span>"#) == false
    }
    check("高亮：yaml 认 yes") {
        try has("%!HAM 0.2\n```yaml\nk: yes\n```\n", #"<span class="kw">yes</span>"#)
    }
    check("高亮：代码内 HTML 仍转义") {
        let s = try html("%!HAM 0.2\n```html\n<script>\n```\n")
        return s.contains("&lt;script&gt;") && !s.contains("<script>")
    }

    check("折行：反斜杠不接续") { try has("%!HAM 0.2\nfoo\\\nbar\n", "foo\\<br>bar") }
    check("折行：行首空格是内容") { try has("%!HAM 0.2\na\\\n   b\n", "a\\<br>   b") }
    check("反斜杠奇偶：两个 → 字面 + 硬换行") { try has("%!HAM 0.2\nfoo\\\\\nbar\n", "foo\\<br>bar") }

    check("空行 1:1") {
        try html("%!HAM 0.2\na\n\n\n\nb\n").components(separatedBy: #"class="blank""#).count - 1 == 3
    }
    check("围栏") { try has("%!HAM 0.2\n::: Note\nx\n:::\n", #"<section class="fence fence-note""#) }
    check("围栏嵌套") {
        try html("%!HAM 0.2\n:::: Note\n::: Warning\nx\n:::\n::::\n").contains("Warning")
    }
    check("未闭合围栏报错") {
        do { _ = try html("%!HAM 0.2\n::: Note\nx"); return false }
        catch { return "\(error)".contains("未闭合") }
    }
    check("1.0 块名全部可用") {
        for name in ["Note", "Warning", "Tip", "Aside", "Epigraph"] {
            _ = try html("%!HAM 0.2\n::: " + name + "\nx\n:::\n")
        }
        return true
    }
    check("未登记块名报错") {
        do { _ = try html("%!HAM 0.2\n::: Whatever\nx\n:::\n"); return false }
        catch { return "\(error)".contains("未知块名") }
    }
    check("Rule 输出 hr 且拒绝内容") {
        try has("%!HAM 0.2\n::: Rule\n:::\n", #"<hr class="fence-rule">"#)
            && {
                do { _ = try html("%!HAM 0.2\n::: Rule\nx\n:::\n"); return false }
                catch { return "\(error)".contains("不接受内容") }
            }()
    }
    check("Figure 图注与编号") {
        try has("%!HAM 0.2\n::: Figure\n![a](b.png)\n^Caption 图注\n:::\n",
                #"<figcaption>图 1　图注</figcaption>"#)
    }
    check("Figure 编号递增") {
        try has("%!HAM 0.2\n::: Figure\n^Caption 一\n:::\n\n::: Figure\n^Caption 二\n:::\n",
                "<figcaption>图 2　二</figcaption>")
    }
    check("Figure 缺图注报错") {
        do { _ = try html("%!HAM 0.2\n::: Figure\n![a](b)\n:::\n"); return false }
        catch { return "\(error)".contains("缺少 ^Caption") }
    }
    check("^Caption 越界报错") {
        do { _ = try html("%!HAM 0.2\n^Caption 外\n"); return false }
        catch { return "\(error)".contains("只能出现在") }
    }
    check("脚注编号与汇集") {
        try has("%!HAM 0.2\n甲@Footnote[注一]乙@Footnote[注二]。\n",
                #"甲<sup class="fn">1</sup>乙<sup class="fn">2</sup>"#)
            && has("%!HAM 0.2\n甲@Footnote[注一]\n", #"<li>注一</li>"#)
    }
    check("相对路径全部放行") {
        for d in ["images/x.png", "./a.png", "../s/a.png", "a/b/c.png",
                  "https://e.com/a.png", "#sec", "my file.png"] {
            _ = try html("%!HAM 0.2\n![a](" + d + ")\n")
        }
        return true
    }
    check("绝对路径 / file: / 反斜杠 报错") {
        for bad in ["/abs/x.png", "file:///etc/hosts", "images\\x.png"] {
            do { _ = try html("%!HAM 0.2\n![a](" + bad + ")\n"); return false } catch {}
        }
        return true
    }
    check("没有折行接续") {
        // §5.13：行尾反斜杠是字面字符，换行就是硬换行
        try has("%!HAM 0.2\nfoo\\\nbar\n", "foo\\<br>bar")
    }
    check("块标签由主题映射") {
        try has("%!HAM 0.2\n::: Warning\nx\n:::\n", #"data-block="Warning"><div class="fence-name">警告"#)
    }
    check("块名后接内容报错") {
        do { _ = try html("%!HAM 0.2\n::: Note 标题\nx\n:::\n"); return false }
        catch { return "\(error)".contains("附加参数") }
    }
    check("块名非 PascalCase 精确报错") {
        do { _ = try html("%!HAM 0.2\n::: note\nx\n:::"); return false }
        catch { return "\(error)".contains("PascalCase") }
    }

    check("行级属性居中") { try has("%!HAM 0.2\n^Center 标题\n", #"class="line align-center">标题"#) }
    check("行首空格使属性失效") { try has("%!HAM 0.2\n  ^Center x\n", #"class="para">  ^Center x"#) }
    check("未知行级属性报错") {
        do { _ = try html("%!HAM 0.2\n^Nope x\n"); return false }
        catch { return "\(error)".contains("未知行级属性") }
    }
    check("^Indent 输出 em") {
        try has("%!HAM 0.2\n^Indent=2 缩进\n", #"class="line" style="text-indent:2em">缩进"#)
    }
    check("有参数属性的取值校验") {
        for src in ["^Indent=0 x", "^Indent=21 x", "^Indent=abc", "^Indent=02 x",
                    "^Indent=2abc", "^Indent=2", "^Indent 2 x",
                    "^Size=0 x", "^Size=6 x", "^Size=abc", "^Size=03 x", "^Size=",
                    "^Center=1 x"] {
            do { _ = try html("%!HAM 0.2\n" + src + "\n"); return false } catch {}
        }
        return true
    }
    check("^Size 按级输出 class") {
        try has("%!HAM 0.2\n^Size=1 图注\n", #"class="line size-1">图注"#)
            && has("%!HAM 0.2\n^Size=5 最大\n", #"class="line size-5">最大"#)
    }
    check("^Size=3 等价于不写") {
        try has("%!HAM 0.2\n^Size=3 正文\n", #"class="line">正文"#)
    }
    check("标题禁止 ^Size") {
        do { _ = try html("%!HAM 0.2\n## ^Size=1 标题\n"); return false }
        catch { return "\(error)".contains("^Size") }
    }
    check("一行只有一个属性") {
        try has("%!HAM 0.2\n^Right ^Center x\n", #"class="line align-right">^Center x"#)
    }
    check("标题带右对齐属性") {
        try has("%!HAM 0.2\n## ^Right 附录\n", #"<h2 class="align-right">附录</h2>"#)
    }
    check("标题带缩进属性") {
        try has("%!HAM 0.2\n# ^Indent=2 标题\n", #"<h1 style="text-indent:2em">标题</h1>"#)
    }
    check("标题属性共用同一套报错") {
        for src in ["# ^Nope x", "# ^Center", "# ^Indent=0 x"] {
            do { _ = try html("%!HAM 0.2\n" + src + "\n"); return false } catch {}
        }
        return true
    }

    check("只允许 U+0020 与 U+3000") {
        _ = try html("%!HAM 0.2\n\u{3000}\u{3000}x\n")
        _ = try html("%!HAM 0.2\n  x\n")
        return true
    }
    check("不换行空格被拒绝") {
        do { _ = try html("%!HAM 0.2\na\u{00A0}b\n"); return false }
        catch { return "\(error)".contains("不允许的空白字符") && "\(error)".contains("U+00A0") }
    }
    check("EM SPACE 被拒绝") {
        do { _ = try html("%!HAM 0.2\na\u{2003}b\n"); return false }
        catch { return "\(error)".contains("U+2003") }
    }
    check("代码块内允许特殊空格") {
        try html("%!HAM 0.2\n```\na\u{00A0}b\n```\n").contains("\u{00A0}")
    }
    check("TAB 拒绝") {
        do { _ = try html("%!HAM 0.2\na\tb\n"); return false }
        catch { return "\(error)".contains("TAB") }
    }
    check("HTML 转义") { try has("%!HAM 0.2\n<script>\n", "&lt;script&gt;") }
    check("资源路径：同级不重写") {
        Render.pathContext = .init(sourceDir: "/a/b", outputDir: "/a/b", absoluteLocal: false)
        defer { Render.pathContext = .none }
        return Render.resolve("images/x.png") == "images/x.png"
    }
    check("资源路径：子目录相对重写") {
        Render.pathContext = .init(sourceDir: "/a/b", outputDir: "/a/b/out", absoluteLocal: false)
        defer { Render.pathContext = .none }
        return Render.resolve("images/x.png") == "../images/x.png"
    }
    check("资源路径：临时预览用绝对 file://") {
        Render.pathContext = .init(sourceDir: "/a/b", outputDir: "/tmp", absoluteLocal: true)
        defer { Render.pathContext = .none }
        return Render.resolve("images/x.png") == "file:///a/b/images/x.png"
    }
    check("资源路径：远程与锚点不动") {
        Render.pathContext = .init(sourceDir: "/a/b", outputDir: "/tmp/x", absoluteLocal: true)
        defer { Render.pathContext = .none }
        return Render.resolve("https://a/b.png") == "https://a/b.png"
            && Render.resolve("#frag") == "#frag"
            && Render.resolve("/abs/x.png") == "/abs/x.png"
    }

    check("默认不自动缩进") {
        let css = try html("%!HAM 0.2\nx\n")
        return css.contains("--indent: 0") && !css.contains("para hard")
    }

    print(failures == 0 ? "\n全部通过" : "\n\(failures) 项失败")
    return failures == 0 ? 0 : 1
}

