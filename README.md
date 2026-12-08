# Welcome to Zalgo Kompiler -- A Markdown dialect

## 文档

- [文件格式规范（草案）](docs/SPEC.md)

## 示例

- [语法速览](examples/features.zk) —— 标题、加粗、对齐、围栏、转义
- [行内强调](examples/emphasis.zk) —— 斜体、粗体、粗斜、删除线、下划线
- [代码](examples/code.zk) —— 行内代码与代码块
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
zkc 文档.zk                      # HTML 到 stdout
zkc 文档.zk -o out.html          # 写入文件
zkc 文档.zk --open               # 渲染后直接在浏览器打开
zkc 文档.zk --plain              # 关闭语法高亮
zkc --test                       # 内置自检
```

两个实现产生的 HTML **正文**逐字节一致（Swift 版额外带语法高亮与配色 CSS）：

```sh
swift tools/swift/ZkRender.swift --plain examples/features.zk   # 与 Python 版对齐
```

`--plain` 关闭语法高亮，用于交叉验证解析结果。

Swift 版按代码块信息串着色。内置 19 种语言与 9 个别名：

| 类别 | 信息串 |
| --- | --- |
| 通用 | `python` `swift` `javascript`(`js`) `typescript`(`ts`) `java` `kotlin` `ruby` `php` `lua` |
| 系统 | `c`(`cpp` `c++` `objective-c` `objc`) `rust` `go` `haskell` `elixir` |
| 脚本 | `perl`(`pl` `pm`，含 POD 注释) `sh` `bash` `zsh` `shell` `console` |
| 数据 | `json` `yaml`(`yml`) `toml` `sql` |

配色取自 [WaveUI](https://github.com/SummerwaveOrg/WaveUI) 的 `Palette.swift`：
天蓝（关键字）、草绿（字符串）、琥珀（数字）、暖灰（注释）。
