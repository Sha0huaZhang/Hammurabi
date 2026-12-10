# Hammurabi

> A typesetting-grade plain-text document format for programmers: write
> PDF-quality layouts as text, stay precisely controllable by AI agents,
> extend and simplify Markdown.

一个面向程序员的**排版级**纯文本格式。扩展名 `.ham`，魔数 `%!HAM`。

## 文档

- [文件格式规范（草案）](docs/SPEC.md)

## 示例

- [语法速查](examples/syntax.ham) —— 一页看全；附 Markdown 对照稿 [syntax.md](examples/syntax.md)
- [语法速览](examples/features.ham) —— 标题、加粗、对齐、围栏、转义
- [行内强调](examples/emphasis.ham) —— 斜体、粗体、粗斜、删除线、下划线
- [代码](examples/code.ham) —— 行内代码与代码块
- [六种语义块](examples/semantics.ham) —— `::: Note` / `Warning` / `Tip` / `Rule` / `Aside` / `Epigraph`
- [引用与列表](examples/blocks.ham) —— `>` 引用、`-` 列表、`1.` 有序列表
- [链接 · 表格 · 任务](examples/media.ham) —— `[a](b)`、`|` 表格、`- [x]`
- [五典坡 · 探窑](examples/wudianpo.ham) —— 戏曲脚本排版（唱词 `>`、角色表、场景说明）
- [Hamlet · Act III Sc. I](examples/hamlet.ham) —— 话剧二人对白（公有领域原文）
- [Summerwave README · 英文](examples/Summerwave-README.en.ham) / [中文](examples/Summerwave-README.zh.ham) —— 真实项目文档改写，含表格、代码块与长列表
- [`.hammu` 别名](examples/hello.hammu) —— 与 `.ham` 完全等价的后缀
- [编号与脚注](examples/numbering.ham) —— `::: Figure` + `^Caption` 图注自动编号，`@Footnote[…]` 脚注汇集
- [双语对话](examples/dialogue.ham) —— 原创示例，演示双语排版
- [金色花 · 中文](examples/golden-flower.zh.ham) —— 泰戈尔 作，郑振铎 译
- [The Champa Flower · English](examples/golden-flower.en.ham) —— Rabindranath Tagore, *The Crescent Moon* (1913)

## 编辑器支持

[`tools/vscode/`](tools/vscode/) 是本仓库自带的 VS Code 扩展：语法高亮、语法检查
（错误进 Problems 面板并标在对应行）、侧栏实时预览。安装是把它链接进扩展目录：

```sh
# 开发用：链接进扩展目录（改代码立即生效，Reload Window 即可）
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.1.0

# 分发用：打成 .vsix，别人无需 clone 仓库
cd tools/vscode && npx @vscode/vsce package --no-dependencies
code --install-extension hammurabi-0.1.0.vsix
```

然后在 VS Code 里 Reload Window。详见 [tools/vscode/README.md](tools/vscode/README.md)。

## 预览

`tools/preview.py` 是一个最小的 HTML 预览器（非规范，仅供本地查看排版）：

```sh
python3 tools/preview.py examples/features.ham > /tmp/features.html
open /tmp/features.html        # macOS；Linux 用 xdg-open
```

它只依赖标准库，读取 `.ham` → 解析为 AST → 输出带内联 CSS 的静态 HTML。

另有 Swift 版本（同一份规范的第二个实现，用于交叉验证）：

安装（编译成可执行文件 `hamc`）：

```sh
./tools/install-swift.sh          # → ~/.local/bin/hamc
./tools/install-swift.sh --help   # 见脚本内 PREFIX 用法
```

使用：

```sh
hamc 文档.ham                 # 终端里 → 渲染并在浏览器打开
hamc 文档.ham -o out.html     # 写入文件
hamc 文档.ham | pbcopy        # 被管道/重定向 → HTML 输出到 stdout
hamc 文档.ham --stdout        # 强制输出 HTML
hamc 文档.ham --plain         # 关闭语法高亮
hamc --test                  # 内置自检
hamc check 文档.ham          # 只检查语法，输出 file:line: error: …

# 双实现比对：同一份 .ham 在 Swift 与 Python 下正文必须逐字节一致
python3 tools/crosscheck.py
```

一次只处理一个输入文件；输出位置用 `-o` 指定（顺序是**输入在前**）：

```sh
hamc examples/syntax.ham -o drafts/syntax.html   # 写文件，并提示打开方式
hamc examples/syntax.ham --open                  # 渲染后直接开浏览器
```

`-o` **只写文件、不打开**（写完会打印路径与 `open` 命令）；想看渲染结果用
`--open`，或干脆不给 `-o`——终端里默认就是打开浏览器。

消息跟随系统语言（中文 / 英文），也可显式指定：

```sh
hamc --lang en 文档.ham     # 或 HAM_LANG=en hamc 文档.ham
```

默认行为按 stdout 是否终端自动切换：**终端里打开浏览器，管道里输出 HTML**。
这样既不往终端糊一堆标签，也保留 `hamc a.ham > a.html` 的脚本用法。

两个实现产生的 HTML **正文**逐字节一致（Swift 版额外带语法高亮与配色 CSS）：

```sh
python3 tools/preview.py examples/features.ham   # Python 版
hamc   --plain examples/features.ham              # Swift 版（关闭语法高亮）
```

`--plain` 关闭语法高亮，用于交叉验证解析结果。

### Hammurabi Launcher（`.hl`）

`.hl` 正文就是 **Python**，不发明语法；两行文件头之后是普通 Python 源：

```zg
#!/usr/bin/env hamc
%!HL 1.0

for pkg in ["bat", "fzf"]:
    install(pkg)
require_tool("bat")
```

```sh
hamc examples/launcher.hl       # 执行
./examples/launcher.hl         # 或靠 shebang
```

函数来自 `ham` 库（随 `hamc` 安装到 `<prefix>/lib/ham.py`），
提供 `run`（不经 shell）/ `sh`（显式 POSIX）/ `which` / `exists` /
`fail` / `require_tool` / `require_path` / `read` / `write` / `say` / `install`。
也可以直接 `import ham` 写普通 `.py`。

### macOS 预览应用

```sh
./tools/app/build.sh          # → ~/Applications/HamPreview.app
open -a HamPreview examples/hamlet.ham
```

SwiftUI + WKWebView，复用同一份 `HamCore` 渲染逻辑（不重写排版）。
支持打开/拖入 `.ham`、源码并排、改文件自动重渲染。

Swift 版按代码块信息串着色。内置 19 种语言与 9 个别名：

| 类别 | 信息串 |
| --- | --- |
| 通用 | `python` `swift` `javascript`(`js`) `typescript`(`ts`) `java` `kotlin` `ruby` `php` `lua` |
| 系统 | `c`(`cpp` `c++` `objective-c` `objc`) `rust` `go` `haskell` `elixir` |
| 脚本 | `perl`(`pl` `pm`，含 POD 注释) `sh` `bash` `zsh` `shell` `console` |
| 数据 | `json` `yaml`(`yml`) `toml` `sql` |

配色取自 [WaveUI](https://github.com/SummerwaveOrg/WaveUI) 的 `Palette.swift`：
天蓝（关键字）、草绿（字符串）、琥珀（数字）、暖灰（注释）。
