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

// MARK: - 源码视图（只读、可选中）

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
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let tv = scroll.documentView as? NSTextView else { return }
        if tv.string != text { tv.string = text }
        // NSTextView 不会自己跟随字号变化，字体对象要重建
        if tv.font?.pointSize != fontSize {
            tv.font = .monospacedSystemFont(ofSize: fontSize, weight: .regular)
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
                    Label("缩小", systemImage: "textformat.size.smaller")
                }
                .keyboardShortcut("-")

                Button {
                    model.zoomIn()
                } label: {
                    Label("放大", systemImage: "textformat.size.larger")
                }
                .keyboardShortcut("+")

                Button {
                    model.resetZoom()
                } label: {
                    Label("实际大小", systemImage: "textformat.size")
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
