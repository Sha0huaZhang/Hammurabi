# App/Desktop —— HamPreview：桌面壳与共享 UI（Tauri）

一个窗口，指向 `hamc --serve --edit` 起的 localhost。Windows / Linux / macOS 共用。

```
./HamPreview 文档.ham
```

## 它做什么，不做什么

做四件事：

1. 找到 `hamc`
2. 起 `hamc 文档.ham --serve --port 0 --edit`
3. 从它的 stderr 里读出端口，开个窗口指过去
4. 退出时把子进程收干净（关窗、⌘Q、SIGTERM/SIGINT/SIGHUP 都算）

**不做**：解析 `.ham`、渲染 HTML、排版。那些全在 `hamc` 里。
这条线是 `App/Linux/.gitkeep`、`App/Windows/.gitkeep` 里早就写下的：
GUI 只负责"开一个窗口 + 指向 localhost"。

## 为什么是 Tauri

- Windows 用系统自带的 WebView2，Linux 用 WebKitGTK，不打包浏览器引擎
- 一份 Rust 代码同时出 Windows 和 Linux，不用维护两套原生
- release 二进制约 5.3 MB；对照：SwiftUI 版整包 756 KB，PySide6 + QtWebEngine 约 150 MB

## 构建

```sh
cd App/Desktop/src-tauri
cargo build --release          # → target/release/HamPreview
cargo test                     # 3 条：URL 解析 / 误报过滤 / JS 转义
```

Windows 与 Linux 需要各自的系统依赖（WebView2 / `webkit2gtk-4.1`），
这是 Tauri 自己的要求，见其文档。

`bundle.active` 现在是 `false`：只出裸二进制，不生成安装包。

## hamc 从哪来

按这个顺序找：

1. `HAMC` 环境变量
2. 本程序旁边的 `hamc.exe` / `hamc` / `Hammurabi.exe` / `Hammurabi`
3. `PATH` 上的同名文件

找不到就开一个窗口把错误写在里面——双击启动时没有终端可看，
静默消失是最糟的失败方式。

## 调试

`HAMMURABI_DEBUG=1` 会把 `hamc` 的所有 stderr 原样转出来。

## 安装包由 CI 出，本地不用装 Windows/Linux

`.github/workflows/ci.yml` 里两条 job 直接把包打出来：

| job | runner | 产物 |
| --- | --- | --- |
| `构建 HamPreview（Linux AppImage）` | ubuntu-22.04 | `HamPreview-<tag>-x86_64.AppImage` |
| `构建 HamPreview（Windows NSIS）` | windows-latest | `HamPreview-<tag>-x64-setup.exe` |

打标签时自动挂到 Release；平时只产 artifact。

**冒烟也是自动的**，因为"打包成功"证明不了任何事：

- Linux：解开 AppImage → 让壳自己 `--version` 报出它找到的 hamc →
  断言那条路径**在包内**（`squashfs-root/…`）而不是宿主机
- Windows：NSIS 静默装一遍 → 检查 `HamPreview.exe` 与 `hamc\Hammurabi.exe`
  都在 → 壳 `--version` 退出码必须是 0 → 静默卸载

Windows 那边刻意不看 `--version` 的标准输出：release 版是
`windows_subsystem = "windows"`，没有控制台，`println!` 会被丢掉。

验不到的是观感——字体、窗口装饰、HiDPI。那些只能靠一次人工过目。

## `ui/` 是界面本身

```
ui/index.html   骨架
ui/app.css      样式
ui/app.js       行为：行号槽（按折行高度排）、⌘S 保存、轮询磁盘变动、
                编辑↔预览双向同步滚动、中间那条分隔条
ui/error.html   双击图标启动时的提示页 / 启动失败页；前者带「选择文件…」按钮
```

**中间的分隔条决定「一行几个字」。** 拖它改的是两侧宽度；预览正文在
`/__preview` 上不再有 `max-width: 34em`（见 `serve.py` 的 `PANE_WIDTH_STYLE`），
所以窗格多宽、一行就多宽。比例存在 `localStorage`（`ham.split`），双击复位到
50%，聚焦后 `←`/`→` 每次 2%（`Shift` 精调到 0.1%）。

只有 `/__preview`（嵌进编辑器的 iframe）取消了这个上限；不用 `--edit` 时 `/`
是一份独立文档，仍然 34em —— 那种场景没有窗格可拖，短行更好读。

拖动期间铺一层全屏遮罩（`#shield`），**不用** `#view { pointer-events: none }`：
后者一旦在窗口外松手、`pointerup` 丢失，就再也撤不掉，右侧从此滚不动也选不了
字（踩过）。遮罩是可隐藏的元素，且 `app.js` 在"按键已松开"时也会收尾。

**缩放**：`⌘ +` / `⌘ -` 每步 1.1 倍，`⌘ 0` 复位，范围 50%–300%；
`⌘ + 滚轮` 与触控板捏合同等价。编辑区走 `--editor-size`，预览走渲染器早就暴露的
`--font-size`（标题全是 em），所以两边一起放大。比例存 `localStorage`（`ham.zoom`）。

**选择文件**：双击图标启动时那页提示上有按钮，点了弹原生面板（只列 `.ham`）。
实现在 Rust 侧（`pick_document` 命令 + `tauri-plugin-dialog` 的
`blocking_pick_file`），不走插件的 IPC 命令，因此不需要 capabilities 授权面。
命令必须是 `async fn`：Tauri 的阻塞式原生弹窗在主线程上会死锁。

这份 UI **不属于任何一套 `.ham` 实现**：`hamc --serve --edit` 从磁盘读它并发出去，
壳只是把窗口指过去。所以：

- 改界面 = 改这几个文件，不用碰 Python 字符串转义
- 将来 Swift 版若要给壳当宿主，只差同样的三个端点（`/__src`、`/__save`、`/__mtime`），
  不必搬前端
- 浏览器里 `hamc 文档.ham --serve --edit` 看到的也是同一份

`hamc` 找 UI 目录的顺序：`HAM_UI_DIR` → 冻结包自带 `ui/` → `hammc/ui` →
仓库里的 `App/Desktop/ui`。打包脚本（`tools/build-exe.*`）会把
`App/Desktop/ui` 打进包内 `ui/`。

## macOS 的代价

换成壳之后，macOS 上跑 GUI 需要 `hamc`——也就是 Python 版（Swift 版没有
`--serve`）。这是"一份 UI"的直接代价：之前那个 SwiftUI 版是进程内调
`HamCore`，不需要 Python。要消掉这个依赖有两条路：把 Python 运行时打进
`.app`，或者给 Swift 版补上那三个端点。

## 已知差距

- 编辑栏是 `<textarea>`，没有原生 `NSRulerView` 那种手感
- 可视化排版仍以 `hamc` 的输出为准——壳不参与
