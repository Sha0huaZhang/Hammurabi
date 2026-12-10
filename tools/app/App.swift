// HamPreview —— `.ham` 的 macOS 本地预览应用（SwiftUI + WKWebView）
//
// 复用 HamCore 的解析与 HTML 渲染，不在应用里重写任何排版逻辑。
// 编译见 tools/app/build.sh。

import SwiftUI
import WebKit

// MARK: - 状态

@MainActor
final class PreviewModel: ObservableObject {
    @Published var fileURL: URL?
    @Published var html: String = ""
    @Published var error: String?
    @Published var source: String = ""
    @Published var showSource = true     // 默认左右并排：左源文件、右渲染
    @Published var liveReload = true
    @Published var lastRender: Date?
    /// 缩放倍数。同时驱动两栏：源文件字号，以及 CSS 的 `--font-size`
    /// —— 后者正是规范里"整页等比放大"的开关（§6.12），不另造一套。
    @Published var zoom: Double = {
        let v = UserDefaults.standard.double(forKey: "zoom")
        return v == 0 ? 1.0 : v
    }()

    private var timer: Timer?
    private var lastModified: Date?

    init() {
        // `open -a HamPreview x.ham` 走 onOpenURL；直接执行可执行文件时走 argv
        if let path = CommandLine.arguments.dropFirst().first(where: { !$0.hasPrefix("-") }) {
            let url = URL(fileURLWithPath: path)
            if FileManager.default.fileExists(atPath: url.path) { open(url) }
        }
    }

    var title: String { fileURL?.lastPathComponent ?? "HamPreview" }

    func open(_ url: URL) {
        fileURL = url
        lastModified = nil
        render()
        startWatching()
    }

    func chooseFile() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [
            .init(filenameExtension: "ham")!,
            .init(filenameExtension: "hammu")!,
        ]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        if panel.runModal() == .OK, let url = panel.url {
            open(url)
        }
    }

    var sourceFontSize: CGFloat { CGFloat(12 * zoom) }

    /// 把缩放注入渲染结果：只加一条 `:root{--font-size:…}`，不动正文。
    /// 注入点在 `<body>` 之前，所以 crosscheck 比的"正文之后"不受影响。
    var previewHTML: String {
        let px = String(format: "%.1f", 17 * zoom)
        let override = "<style>:root{--font-size:\(px)px}</style>"
        if let r = html.range(of: "<body>") {
            return html.replacingCharacters(in: r, with: override + "<body>")
        }
        return override + html
    }

    func zoomIn() { setZoom(zoom + 0.1) }
    func zoomOut() { setZoom(zoom - 0.1) }
    func resetZoom() { setZoom(1.0) }

    private func setZoom(_ v: Double) {
        zoom = min(3.0, max(0.6, (v * 10).rounded() / 10))
        UserDefaults.standard.set(zoom, forKey: "zoom")
    }

    func render() {
        guard let url = fileURL else { return }
        do {
            let data = try Data(contentsOf: url)
            let dir = url.deletingLastPathComponent().path
            // absoluteLocal：图片/链接换算成 file:// 绝对路径，便于用临时 HTML 预览
            let paths = Render.PathContext(sourceDir: dir, outputDir: nil, absoluteLocal: true)
            html = try Render.document(Array(data), plain: false, paths: paths)
            error = nil
            lastRender = Date()
            source = String(decoding: data, as: UTF8.self)
        } catch let e as HamError {
            error = e.message
        } catch {
            self.error = "\(error)"
        }
    }

    func startWatching() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 0.4, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.checkForChange() }
        }
    }

    private func checkForChange() {
        guard liveReload, let url = fileURL else { return }
        let m = (try? FileManager.default.attributesOfItem(atPath: url.path)[.modificationDate]) as? Date
        guard let m else { return }
        if lastModified != m {
            lastModified = m
            render()
        }
    }

    func handleDrop(_ providers: [NSItemProvider]) -> Bool {
        guard let p = providers.first else { return false }
        _ = p.loadObject(ofClass: URL.self) { url, _ in
            guard let url else { return }
            Task { @MainActor in self.open(url) }
        }
        return true
    }
}

// MARK: - WKWebView 包装

struct WebPreview: NSViewRepresentable {
    let html: String

    func makeNSView(context: Context) -> WKWebView {
        let view = WKWebView()
        view.setValue(false, forKey: "drawsBackground")
        return view
    }

    func updateNSView(_ view: WKWebView, context: Context) {
        // 写到临时文件再用 loadFileURL，否则 WKWebView 会拦截本地图片
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("hampreview-\(context.coordinator.counter).html")
        context.coordinator.counter += 1
        do {
            try html.write(to: tmp, atomically: true, encoding: .utf8)
            view.loadFileURL(tmp, allowingReadAccessTo: URL(fileURLWithPath: "/"))
        } catch {
            view.loadHTMLString(html, baseURL: nil)
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator { var counter = 0 }
}

// MARK: - 行号槽

/// 行号画在 `NSRulerView` 里，不往文本中插入字符：
/// 行号因此不属于文档内容，选中、复制、搜索都不会被它污染。
final class LineNumberRuler: NSRulerView {
    weak var textView: NSTextView?
    private(set) var fontSize: CGFloat

    // 浅灰底、深灰字（按需求固定）。深浅两种外观下都用同一组颜色：
    // 深色模式下这条会显得亮，但它是"纸上的页边"那种亮，不算刺眼。
    private static let background = NSColor(calibratedWhite: 0.92, alpha: 1)
    private static let separator = NSColor(calibratedWhite: 0.78, alpha: 1)
    private static let numberColor = NSColor(calibratedWhite: 0.42, alpha: 1)

    init(textView: NSTextView, fontSize: CGFloat) {
        self.textView = textView
        self.fontSize = fontSize
        super.init(scrollView: textView.enclosingScrollView, orientation: .verticalRuler)
        clientView = textView
        updateThickness()
    }

    required init(coder: NSCoder) { fatalError("只从代码构造") }

    private var numberFont: NSFont {
        .monospacedDigitSystemFont(ofSize: max(9, fontSize - 1), weight: .regular)
    }

    /// 每行起始字符下标。折行产生的续片不算新行，所以以换行符为界。
    static func lineStarts(_ text: NSString) -> [Int] {
        var out = [0]
        var i = 0
        while i < text.length {
            if text.character(at: i) == 0x0A { out.append(i + 1) }
            i += 1
        }
        return out
    }

    static func lineIndex(of charIndex: Int, in starts: [Int]) -> Int {
        var lo = 0, hi = starts.count - 1
        while lo < hi {
            let mid = (lo + hi + 1) / 2
            if starts[mid] <= charIndex { lo = mid } else { hi = mid - 1 }
        }
        return lo
    }

    func updateThickness() {
        let lines = textView.map { Self.lineStarts($0.string as NSString).count } ?? 1
        let digits = CGFloat(String(max(1, lines)).count)
        let width = ("0" as NSString).size(withAttributes: [.font: numberFont]).width
        let want = digits * width + 14
        if abs(ruleThickness - want) > 0.5 { ruleThickness = max(24, want) }
        needsDisplay = true
    }

    func applyFontSize(_ size: CGFloat) {
        guard size != fontSize else { return }
        fontSize = size
        updateThickness()
    }

    override func drawHashMarksAndLabels(in rect: NSRect) {
        Self.background.setFill()
        bounds.fill()
        Self.separator.setFill()
        NSRect(x: bounds.maxX - 1, y: bounds.minY, width: 1, height: bounds.height).fill()

        guard let tv = textView,
              let lm = tv.layoutManager,
              let tc = tv.textContainer else { return }

        let text = tv.string as NSString
        let starts = Self.lineStarts(text)
        let origin = convert(NSPoint.zero, from: tv)          // 文本视图在行号槽坐标系里的原点
        let inset = tv.textContainerInset
        let attrs: [NSAttributedString.Key: Any] = [
            .font: numberFont,
            .foregroundColor: Self.numberColor,
        ]

        let glyphRange = lm.glyphRange(forBoundingRect: tv.visibleRect, in: tc)
        lm.enumerateLineFragments(forGlyphRange: glyphRange) { fragRect, _, _, lineGlyphs, _ in
            let charIndex = lm.characterIndexForGlyph(at: lineGlyphs.location)
            let idx = Self.lineIndex(of: charIndex, in: starts)
            guard starts[idx] == charIndex else { return }   // 折行的续片不重复编号
            let label = "\(idx + 1)" as NSString
            let size = label.size(withAttributes: attrs)
            let y = origin.y + fragRect.minY + inset.height
            label.draw(at: NSPoint(x: self.bounds.maxX - size.width - 7, y: y),
                       withAttributes: attrs)
        }
    }
}

// MARK: - 源码视图（只读、可选中、带行号）

struct SourceView: NSViewRepresentable {
    let text: String
    let fontSize: CGFloat

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        guard let tv = scroll.documentView as? NSTextView else { return scroll }
        tv.isEditable = false
        tv.isRichText = false
        tv.font = .monospacedSystemFont(ofSize: fontSize, weight: .regular)
        tv.textContainerInset = NSSize(width: 8, height: 8)
        tv.autoresizingMask = [.width]

        let ruler = LineNumberRuler(textView: tv, fontSize: fontSize)
        scroll.verticalRulerView = ruler
        scroll.hasVerticalRuler = true
        scroll.rulersVisible = true
        context.coordinator.ruler = ruler

        // 滚动时行号必须跟着走；ruler 不会自动收到剪裁视图的边界变化
        scroll.contentView.postsBoundsChangedNotifications = true
        context.coordinator.observer = NotificationCenter.default.addObserver(
            forName: NSView.boundsDidChangeNotification,
            object: scroll.contentView,
            queue: .main
        ) { [weak ruler] _ in
            ruler?.needsDisplay = true
        }
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let tv = scroll.documentView as? NSTextView else { return }
        if tv.string != text {
            tv.string = text
            context.coordinator.ruler?.updateThickness()
        }
        // NSTextView 不会自己跟随字号变化，字体对象要重建
        if tv.font?.pointSize != fontSize {
            tv.font = .monospacedSystemFont(ofSize: fontSize, weight: .regular)
            context.coordinator.ruler?.applyFontSize(fontSize)
        }
        context.coordinator.ruler?.needsDisplay = true
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    static func dismantleNSView(_ scroll: NSScrollView, coordinator: Coordinator) {
        if let o = coordinator.observer { NotificationCenter.default.removeObserver(o) }
    }

    final class Coordinator {
        var ruler: LineNumberRuler?
        var observer: NSObjectProtocol?
    }
}

// MARK: - 主界面

struct ContentView: View {
    @ObservedObject var model: PreviewModel
    @State private var dropTargeted = false

    var body: some View {
        VStack(spacing: 0) {
            if let error = model.error {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                    Text(error)
                        .font(.callout)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Button("重新渲染") { model.render() }
                        .controlSize(.small)
                }
                .padding(10)
                .background(.orange.opacity(0.12))
                Divider()
            }

            if model.fileURL == nil {
                emptyState
            } else if model.showSource {
                HSplitView {
                    SourceView(text: model.source, fontSize: model.sourceFontSize)
                        .frame(minWidth: 240)
                    WebPreview(html: model.previewHTML)
                        .frame(minWidth: 320)
                }
            } else {
                WebPreview(html: model.previewHTML)
            }
        }
        .frame(minWidth: 640, minHeight: 460)
        .navigationTitle(model.title)
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                Button {
                    model.chooseFile()
                } label: {
                    Label("打开", systemImage: "folder")
                }
                .keyboardShortcut("o")

                Button {
                    model.render()
                } label: {
                    Label("重新渲染", systemImage: "arrow.clockwise")
                }
                .keyboardShortcut("r")
                .disabled(model.fileURL == nil)

                Toggle(isOn: $model.showSource) {
                    Label("源码", systemImage: "sidebar.left")
                }
                .keyboardShortcut("1")

                Toggle(isOn: $model.liveReload) {
                    Label("实时", systemImage: "bolt")
                }
                .keyboardShortcut("l")

                Button {
                    model.zoomOut()
                } label: {
                    Label("缩小", systemImage: "minus.magnifyingglass")
                }
                .keyboardShortcut("-")

                Button {
                    model.zoomIn()
                } label: {
                    Label("放大", systemImage: "plus.magnifyingglass")
                }
                .keyboardShortcut("+")

                Button {
                    model.resetZoom()
                } label: {
                    Label("实际大小", systemImage: "1.magnifyingglass")
                }
                .keyboardShortcut("0")
            }
        }
        .onDrop(of: [.fileURL], isTargeted: $dropTargeted) { providers in
            model.handleDrop(providers)
        }
        .overlay {
            if dropTargeted {
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(Color.accentColor, lineWidth: 3)
                    .padding(6)
            }
        }
    }

    private var emptyState: some View {
        VStack(spacing: 14) {
            Image(systemName: "doc.richtext")
                .font(.system(size: 48, weight: .light))
                .foregroundStyle(.secondary)
            Text("打开或拖入一个 .ham 文件")
                .font(.title3)
            Text("也支持 .hammu")
                .font(.callout)
                .foregroundStyle(.secondary)
            Button("选择文件…") { model.chooseFile() }
                .controlSize(.large)
                .padding(.top, 4)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

// MARK: - 入口

@main
struct HamPreviewApp: App {
    @StateObject private var model = PreviewModel()

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
                .onOpenURL { model.open($0) }
        }
        .commands {
            CommandGroup(replacing: .newItem) {}
        }
        .handlesExternalEvents(matching: ["*"])
    }
}
