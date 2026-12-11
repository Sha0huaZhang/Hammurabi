# App/Desktop —— Windows / Linux 桌面壳（Tauri）

一个窗口，指向 `hamc --serve --edit` 起的 localhost。

```
./hammurabi-desktop 文档.ham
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
cargo build --release          # → target/release/hammurabi-desktop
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

## 目前和 macOS 原生 App 的差距

- 编辑栏是 `<textarea>`，没有 macOS 那边 `NSRulerView` 的原生手感
- **编辑区与预览区还没做双向同步滚动**（页面里只有行号槽跟随编辑区）
- 预览在 `<iframe>` 里，滚动同步要跨文档做

这些缺口属于共享 UI（现在长在 `cli/python/hammc/serve.py` 里），
补一次三个平台一起受益。
