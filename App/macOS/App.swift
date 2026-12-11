// HamPreview —— `.ham` 的 macOS 本地预览应用（SwiftUI + WKWebView）
//
// 复用 HamCore 的解析与 HTML 渲染，不在应用里重写任何排版逻辑。
// 编译见 App/macOS/build.sh。

import SwiftUI
import WebKit

// MARK: - 状态

@MainActor
final class PreviewModel: ObservableObject {
    @Published var fileURL: URL?
    @Published var html: String = ""
    @Published var error: String?
    @Published var source: String = ""
    /// 编辑与预览之间的滚动同步。不是 ObservableObject：滚动每帧都会发生，
    /// 走 SwiftUI 的发布会让整棵视图树重算、WebView 重新加载，那是灾难。
    let scroll = ScrollHub()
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
        panel.allowedContentTypes = [.init(filenameExtension: "ham")!]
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

    // MARK: 编辑与保存
    //
    // 输入时只更新内存里的 `source`，不碰文件也不重渲染：每敲一个字就重新
    // 加载 WebView 会闪，而且 0.3 秒内连打十个字就是十次无谓的磁盘写入。
    // 停手 0.3 秒后才落盘 + 渲染。Cmd+S 直接落盘，不等这 0.3 秒。

    private var writeWork: DispatchWorkItem?

    func noteEdit(_ text: String) {
        guard fileURL != nil, text != source else { return }
        source = text
        writeWork?.cancel()
        let work = DispatchWorkItem { [weak self] in
            Task { @MainActor in self?.writeNow() }
        }
        writeWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3, execute: work)
    }

    /// 立即落盘（Cmd+S、窗口消失时）。
    func flushWrite() {
        writeWork?.cancel()
        writeWork = nil
        writeNow()
    }

    private func writeNow() {
        guard let url = fileURL else { return }
        do {
            try source.write(to: url, atomically: true, encoding: .utf8)
            // 自己写的这一笔要记进 lastModified，否则文件监视器会把它当成
            // 外部改动再来一次全量渲染。
            lastModified = (try? FileManager.default.attributesOfItem(
                atPath: url.path)[.modificationDate]) as? Date
            render()
        } catch {
            self.error = "保存失败：\(error.localizedDescription)"
        }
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

// MARK: - 滚动同步

/// 编辑栏与预览栏的滚动位置按**比例**对齐，不按像素：
/// 两边的内容高度差着好几倍（源码一行可能渲染成三行），按像素对齐等于没对。
/// 比例还有个好处——任一侧到底时另一侧也到底，不会出现"右边到底了左边还剩半屏"。
///
/// 这是个纯回调的普通类，故意不做成 ObservableObject：滚动是每帧的事，
/// 每帧都发布一次就得重算 SwiftUI 的 body、重新给 WKWebView 塞 HTML。
final class ScrollHub {
    enum Side { case editor, preview }

    private var handlers: [Side: (CGFloat) -> Void] = [:]
    private(set) var fraction: CGFloat = 0
    private var owner: Side?
    /// 正在把位置分发给对面时置位，用来吃掉对面因程序化滚动反弹回来的通知。
    private var dispatching = false

    func register(_ side: Side, _ apply: @escaping (CGFloat) -> Void) {
        handlers[side] = apply
    }

    func unregister(_ side: Side) {
        handlers[side] = nil
    }

    func report(_ f: CGFloat, from side: Side) {
        guard !dispatching else { return }
        let clamped = min(1, max(0, f))
        // 同侧重复报告同一个位置（滚动到边界时很常见）不必再分发
        if owner == side, abs(fraction - clamped) < 0.0005 { return }
        owner = side
        fraction = clamped
        dispatching = true
        for (other, apply) in handlers where other != side { apply(clamped) }
        dispatching = false
    }
}

// MARK: - WKWebView 包装

struct WebPreview: NSViewRepresentable {
    let html: String
    let hub: ScrollHub

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.userContentController.add(context.coordinator, name: Self.scrollMessage)
        config.userContentController.addUserScript(WKUserScript(
            source: Self.scrollWatcherJS,
            injectionTime: .atDocumentEnd,
            forMainFrameOnly: true
        ))
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.setValue(false, forKey: "drawsBackground")
        context.coordinator.webView = view
        context.coordinator.hub = hub
        hub.register(.preview) { [weak coordinator = context.coordinator] f in
            coordinator?.applyScroll(f)
        }
        return view
    }

    func updateNSView(_ view: WKWebView, context: Context) {
        // HTML 没变就别重载。少了这一句，任何无关的 SwiftUI 更新（滚动、改窗口
        // 大小）都会把页面推回顶部——症状是"一动鼠标预览就跳"。
        guard context.coordinator.loadedHTML != html else { return }
        context.coordinator.loadedHTML = html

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

    static func dismantleNSView(_ view: WKWebView, coordinator: Coordinator) {
        view.configuration.userContentController
            .removeScriptMessageHandler(forName: scrollMessage)
        coordinator.hub?.unregister(.preview)
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    static let scrollMessage = "scrollSync"

    /// 页面自己报滚动位置。用 passive 监听，不拖慢滚动本身。
    static let scrollWatcherJS = """
    (function () {
      var last = -1, pending = false;
      function report() {
        pending = false;
        var d = document.documentElement;
        var max = d.scrollHeight - window.innerHeight;
        var f = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
        if (Math.abs(f - last) < 0.0005) return;
        last = f;
        window.webkit.messageHandlers.scrollSync.postMessage(f);
      }
      window.addEventListener('scroll', function () {
        if (pending) return;
        pending = true;
        window.requestAnimationFrame(report);
      }, { passive: true });
    })();
    """

    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
        var counter = 0
        var loadedHTML: String?
        weak var webView: WKWebView?
        weak var hub: ScrollHub?
        /// 重新加载后要回到的位置。不记住它，改一个字预览就跳回顶部。
        private var lastFraction: CGFloat = 0
        private var applying = false

        func userContentController(_ controller: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard message.name == WebPreview.scrollMessage, !applying else { return }
            guard let n = message.body as? NSNumber else { return }
            let f = CGFloat(n.doubleValue)
            lastFraction = f
            hub?.report(f, from: .preview)
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            applying = true
            scrollJS(lastFraction) { [weak self] in
                DispatchQueue.main.async { self?.applying = false }
            }
        }

        func applyScroll(_ f: CGFloat) {
            guard f != lastFraction else { return }
            lastFraction = f
            applying = true
            scrollJS(f) { [weak self] in
                DispatchQueue.main.async { self?.applying = false }
            }
        }

        private func scrollJS(_ f: CGFloat, done: @escaping () -> Void) {
            let y = String(format: "%.6f", Double(f))
            let js = """
            (function(){
              var max = document.documentElement.scrollHeight - window.innerHeight;
              window.scrollTo(0, \(y) * Math.max(0, max));
            })()
            """
            webView?.evaluateJavaScript(js) { _, _ in done() }
        }
    }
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

// MARK: - 源码视图（可编辑、带行号、与预览同步滚动）

struct SourceView: NSViewRepresentable {
    let text: String
    let fontSize: CGFloat
    let hub: ScrollHub
    let onEdit: (String) -> Void

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        guard let tv = scroll.documentView as? NSTextView else { return scroll }
        tv.isEditable = true
        tv.isRichText = false
        tv.allowsUndo = true
        tv.font = .monospacedSystemFont(ofSize: fontSize, weight: .regular)
        tv.textContainerInset = NSSize(width: 8, height: 8)
        tv.autoresizingMask = [.width]
        // 源码编辑器必须关掉这些"贴心"替换：智能引号会把 " 换成 “ ，
        // 而 .ham 里引号有语义（题词、代码）。写坏文件比不方便严重得多。
        tv.isAutomaticQuoteSubstitutionEnabled = false
        tv.isAutomaticDashSubstitutionEnabled = false
        tv.isAutomaticTextReplacementEnabled = false
        tv.isAutomaticSpellingCorrectionEnabled = false
        tv.isContinuousSpellCheckingEnabled = false
        tv.isGrammarCheckingEnabled = false
        tv.delegate = context.coordinator

        let ruler = LineNumberRuler(textView: tv, fontSize: fontSize)
        scroll.verticalRulerView = ruler
        scroll.hasVerticalRuler = true
        scroll.rulersVisible = true
        context.coordinator.ruler = ruler
        context.coordinator.scroll = scroll
        context.coordinator.hub = hub
        context.coordinator.onEdit = onEdit

        // 滚动时行号必须跟着走；ruler 不会自动收到剪裁视图的边界变化
        scroll.contentView.postsBoundsChangedNotifications = true
        context.coordinator.observer = NotificationCenter.default.addObserver(
            forName: NSView.boundsDidChangeNotification,
            object: scroll.contentView,
            queue: .main
        ) { [weak coord = context.coordinator] _ in
            coord?.ruler?.needsDisplay = true
            coord?.reportScroll()
        }

        hub.register(.editor) { [weak coord = context.coordinator] f in
            coord?.applyScroll(f)
        }
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let tv = scroll.documentView as? NSTextView else { return }
        context.coordinator.onEdit = onEdit
        // 只在真的不同时才赋值：打字时模型会跟着每次按键更新 text，
        // 这里一赋值就会把光标顶回开头。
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

    static func dismantleNSView(_ scroll: NSScrollView, coordinator: Coordinator) {
        if let o = coordinator.observer { NotificationCenter.default.removeObserver(o) }
        coordinator.hub?.unregister(.editor)
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator: NSObject, NSTextViewDelegate {
        var ruler: LineNumberRuler?
        var observer: NSObjectProtocol?
        var onEdit: ((String) -> Void)?
        weak var scroll: NSScrollView?
        weak var hub: ScrollHub?
        /// 程序化滚动期间置位，防止"对面推我 → 我再推回去"的循环。
        private var applying = false

        func textDidChange(_ notification: Notification) {
            guard let tv = notification.object as? NSTextView else { return }
            ruler?.updateThickness()
            onEdit?(tv.string)
        }

        func reportScroll() {
            guard !applying, let scroll else { return }
            hub?.report(Self.fraction(of: scroll), from: .editor)
        }

        func applyScroll(_ f: CGFloat) {
            guard let scroll else { return }
            applying = true
            Self.scroll(scroll, to: f)
            ruler?.needsDisplay = true
            // scroll(to:) 会同步发边界变化通知，等这一圈跑完再放开
            DispatchQueue.main.async { [weak self] in self?.applying = false }
        }

        static func fraction(of scroll: NSScrollView) -> CGFloat {
            guard let doc = scroll.documentView else { return 0 }
            let maxY = doc.frame.height - scroll.contentView.bounds.height
            guard maxY > 1 else { return 0 }
            return min(1, max(0, scroll.contentView.bounds.origin.y / maxY))
        }

        static func scroll(_ scroll: NSScrollView, to f: CGFloat) {
            guard let doc = scroll.documentView else { return }
            let maxY = max(0, doc.frame.height - scroll.contentView.bounds.height)
            scroll.contentView.scroll(to: NSPoint(x: 0, y: maxY * min(1, max(0, f))))
            scroll.reflectScrolledClipView(scroll.contentView)
        }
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
                    SourceView(text: model.source,
                               fontSize: model.sourceFontSize,
                               hub: model.scroll,
                               onEdit: model.noteEdit)
                        .frame(minWidth: 240)
                    WebPreview(html: model.previewHTML, hub: model.scroll)
                        .frame(minWidth: 320)
                }
            } else {
                WebPreview(html: model.previewHTML, hub: model.scroll)
            }
        }
        .frame(minWidth: 640, minHeight: 460)
        .background(WindowConfigurator())
        // 顶栏压成纯白。默认是半透明材质，浅色模式下看着像脏白，
        // 深色模式下又会透出下面滚动的行号——两头都不对。
        .toolbarBackground(Color.white, for: .windowToolbar)
        .toolbarBackground(.visible, for: .windowToolbar)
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
            Button("选择文件…") { model.chooseFile() }
                .controlSize(.large)
                .padding(.top, 4)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

// MARK: - 窗口微调

/// 去掉 `.fullSizeContentView`：那是 macOS 让滚动内容钻到标题栏底下的开关。
/// 本应用的左侧是一条**灰色行号槽**，钻上去就成了"顶栏里飘着行号"，
/// 而顶栏本该是纯白的。宁可少一点"现代感"，也要边界干净。
struct WindowConfigurator: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        // window 要等视图进到窗口之后才有，异步一拍再改
        DispatchQueue.main.async {
            guard let w = view.window else { return }
            w.styleMask.remove(.fullSizeContentView)
            w.titlebarAppearsTransparent = false
            w.backgroundColor = .white
        }
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {}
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
            CommandGroup(replacing: .saveItem) {
                Button("保存") { model.flushWrite() }
                    .keyboardShortcut("s")
                    .disabled(model.fileURL == nil)
            }
        }
        .handlesExternalEvents(matching: ["*"])
    }
}
