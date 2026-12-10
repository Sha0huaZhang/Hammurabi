# Welcome to Zalgo Kompiler -- A Markdown dialect

## 文档

- [文件格式规范（草案）](docs/SPEC.md)

## 示例

- [语法速览](examples/features.zk) —— 标题、加粗、对齐、围栏、转义
- [行内强调](examples/emphasis.zk) —— 斜体、粗体、粗斜、删除线、下划线
- [代码](examples/code.zk) —— 行内代码与代码块
- [引用与列表](examples/blocks.zk) —— `>` 引用、`-` 列表、`1.` 有序列表
- [链接 · 表格 · 任务](examples/media.zk) —— `[a](b)`、`|` 表格、`- [x]`
- [五典坡 · 探窑](examples/wudianpo.zk) —— 戏曲脚本排版（唱词 `>`、角色表、场景说明）
- [Hamlet · Act III Sc. I](examples/hamlet.zk) —— 话剧二人对白（公有领域原文）
- [Summerwave README · 英文](examples/Summerwave-README.en.zk) / [中文](examples/Summerwave-README.zh.zk) —— 真实项目文档改写，含表格、代码块与长列表
- [`.zako` 别名](examples/hello.zako) —— 与 `.zk` 完全等价的后缀
- [双语对话](examples/dialogue.zk) —— 原创示例，演示双语排版
- [金色花 · 中文](examples/golden-flower.zh.zk) —— 泰戈尔 作，郑振铎 译
- [The Champa Flower · English](examples/golden-flower.en.zk) —— Rabindranath Tagore, *The Crescent Moon* (1913)

## 预览

`tools/preview.py` 是一个最小的 HTML 预览器（非规范，仅供本地查看排版）：

```sh
python3 tools/preview.py examples/features.zk > /tmp/features.html
open /tmp/features.html        # macOS；Linux 用 xdg-open
```

它只依赖标准库，读取 `.zk` → 解析为 AST → 输出带内联 CSS 的静态 HTML。

另有 Swift 版本（同一份规范的第二个实现，用于交叉验证）：

安装（编译成可执行文件 `zkc`）：

```sh
./tools/install-swift.sh          # → ~/.local/bin/zkc
./tools/install-swift.sh --help   # 见脚本内 PREFIX 用法
```

使用：

```sh
zkc 文档.zk                 # 终端里 → 渲染并在浏览器打开
zkc 文档.zk -o out.html     # 写入文件
zkc 文档.zk | pbcopy        # 被管道/重定向 → HTML 输出到 stdout
zkc 文档.zk --stdout        # 强制输出 HTML
zkc 文档.zk --plain         # 关闭语法高亮
zkc --test                  # 内置自检
```

默认行为按 stdout 是否终端自动切换：**终端里打开浏览器，管道里输出 HTML**。
这样既不往终端糊一堆标签，也保留 `zkc a.zk > a.html` 的脚本用法。

两个实现产生的 HTML **正文**逐字节一致（Swift 版额外带语法高亮与配色 CSS）：

```sh
python3 tools/preview.py examples/features.zk   # Python 版
zkc   --plain examples/features.zk              # Swift 版（关闭语法高亮）
```

`--plain` 关闭语法高亮，用于交叉验证解析结果。

### Zalgo Launcher（`.zg`）

`.zg` 正文就是 **Python**，不发明语法；两行文件头之后是普通 Python 源：

```zg
#!/usr/bin/env zkc
%!ZG 1.0

for pkg in ["bat", "fzf"]:
    install(pkg)
require_tool("bat")
```

```sh
zkc examples/launcher.zg       # 执行
./examples/launcher.zg         # 或靠 shebang
```

函数来自 `zk` 库（随 `zkc` 安装到 `<prefix>/lib/zk.py`），
提供 `run`（不经 shell）/ `sh`（显式 POSIX）/ `which` / `exists` /
`fail` / `require_tool` / `require_path` / `read` / `write` / `say` / `install`。
也可以直接 `import zk` 写普通 `.py`。

### macOS 预览应用

```sh
./tools/app/build.sh          # → ~/Applications/ZkPreview.app
open -a ZkPreview examples/hamlet.zk
```

SwiftUI + WKWebView，复用同一份 `ZkCore` 渲染逻辑（不重写排版）。
支持打开/拖入 `.zk`、源码并排、改文件自动重渲染。

Swift 版按代码块信息串着色。内置 19 种语言与 9 个别名：

| 类别 | 信息串 |
| --- | --- |
| 通用 | `python` `swift` `javascript`(`js`) `typescript`(`ts`) `java` `kotlin` `ruby` `php` `lua` |
| 系统 | `c`(`cpp` `c++` `objective-c` `objc`) `rust` `go` `haskell` `elixir` |
| 脚本 | `perl`(`pl` `pm`，含 POD 注释) `sh` `bash` `zsh` `shell` `console` |
| 数据 | `json` `yaml`(`yml`) `toml` `sql` |

配色取自 [WaveUI](https://github.com/SummerwaveOrg/WaveUI) 的 `Palette.swift`：
天蓝（关键字）、草绿（字符串）、琥珀（数字）、暖灰（注释）。
