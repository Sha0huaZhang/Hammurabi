# 变更日志

本项目的版本号分两层：**`hamc` 的版本**（本文件记录的东西）与**格式版本**
（文件头里的 `%!HAM 0.2` / `%!HL 0.2`）。两者独立演进——工具可以更新很多次
而格式不动，格式升到 1.0 时工具版本不必跟着跳（§4、§5.10）。

## 0.2.0 — 2026-12-11

**格式版本退回 `%!HAM 0.2`。** 这不是 0.1.1 的延续，是一次破坏性变更：取消折行接续。
已有的 `.ham` 文件需要改文件头，并且段落必须是完整的一行（§5.13）。

### 破坏：取消折行接续

行尾 `\` 不再表示"这一行还没完"。理由只有一个：**折行制造大量 diff。**

一段话按 80 列硬折行后，改中间一个词就要重排后续所有断点，`git diff` 从"改了一行"变成
"整段重写"，`git blame` 也全部指向那次重排。现在一个段落 = 一行源码，改一个词只动一行。

| 以前（1.0） | 现在（0.2） |
| --- | --- |
| `foo\` + 换行 + `bar` → `foobar`（英文补空格 → `foo bar`） | `foo\` + 硬换行 + `bar`（`\` 是字面字符） |
| 行尾连续 n 个反斜杠，奇偶决定接续 | 输出 `⌈n/2⌉` 个字面反斜杠，然后硬换行 |
| 接续目标为空行 → 报错 | 不存在这种情况 |
| 被接续行的行首空白剥离 | 行首空格始终是内容 |
| 接续时按 CJK 判定补不补空格 | 没有接续，也就不需要这条规则 |

**为什么退回 0.2 而不是 2.0：** 按 §4.2，删除核心语法属于 `major` 级变化。但 1.0 是在
还没有任何外部文件时宣告的，而 §4.1 里写着「`major == 0` 实验期，不承诺任何兼容性」。
退回 0.2 比在 1.x 里留下一个一天就作废的世代更诚实。

**1.x 的文件现在会被显式拒绝**（退出码 3），因为同一个 `\` 在 1.0 与 0.2 下含义不同，
静默按 0.2 解析会让文档悄悄变意思。

### 删：CJK 区间表与它的 Perl 生成器

`_is_cjk()` 全项目唯一的消费者就是折行的补空格规则。折行没了，整条链一起消失：

- `cli/python/hammc/testdata/cjk-ranges.txt`（数据文件）
- `tools/oracle/`（Perl 生成器 + `prove` 测试）
- 两处 `--add-data`（`build-exe.sh` / `build-exe.ps1`）
- `apppaths.data_dir()`

**PyInstaller 的冻结路径假设从三处降到两处，产物里不再有任何数据文件。**
附带的是 `crosscheck` 的一条前提也变了：当初引入第三方 Perl 真理源，是因为两份实现共用
一张手抄表会一起错；现在没有那张表了，这类风险自然消失。

### 示例全部重写

4 个用接续排版的长文档改为「一段一行」：`Summerwave-README.en.ham`（并入 89 处）、
`.zh.ham`（60）、`golden-flower.en.ham`（12）、`dialogue.ham`（4 处段末空接续）。
全部 31 个示例文件头改为 `%!HAM 0.2`，`hamc check` 通过。

### 新：行级属性可以连写

`^Center^Size=1 署名` —— 一行可以带多个属性，属性之间不留空格。

之前一行只能有一条属性，于是"居中的小字"这种最常见的署名需求无法表达：
`^Center 泰戈尔` 与 `^Size=1 泰戈尔` 只能二选一。不用空格分隔，是因为空格在本格式里
就是内容（§6.3）；连写让"属性区"与"内容区"的边界唯一——第一个空格之前全是属性。

冲突规则随之落地：同名重复、对齐类互斥、`^Caption` 必须单独成行，三者都报错；
`Size` 与 `Indent` 现在可以共存，缩进的 em 以本行字号为基准。

### 修：`-o` 到别的目录时图片与链接全断

规范 §6.12 规则 2 写着"基准目录是 `.ham` 所在目录，输出到别处 **MUST** 重写路径"，
还预言了这一点。Swift 版实现了，Python 版没有——而 crosscheck 只比 `--stdout` 的正文，
两边都原样输出，看起来一致，于是漏了很久。

Python 补上 `render.PathContext`。顺带修了 Swift 侧一个更阴的 bug：
`resolve` 用 `URL.standardizedFileURL` 做路径运算，而它在路径**存在**时会解析符号链接
（`/tmp` → `/private/tmp`）、不存在时原样保留，导致同一目录下"存在的图片"与
"还没生成的链接目标"算出两套基准。改为纯字面规范化。

crosscheck 增加"输出路径"比对：真跑 `-o`，比落盘 HTML 的正文。

### 修：`check` 对缺图一声不响

引用不存在的图片时 `check` 一律通过——这是最隐蔽的失败：检查通过、渲染正常、
浏览器里一片空白。两套实现都改为打一条 warning（退出码不变，因为图可能是构建时
才生成的）：

    t.ham:3: warning: 图片不存在：nope.png

### 新：HamPreview 桌面壳与共享 UI（三个平台都有安装包）

一个 Tauri 窗口指向 `hamc --serve --edit` 起的 localhost，**壳里没有排版代码**。
界面（`App/Desktop/ui/` 的 HTML/CSS/JS）三平台共用，`serve.py` 只留数据端点。
编辑区与预览区双向按比例同步滚动。包里自带 `hamc`（PyInstaller 版），
用户不需要另装 Python——**Swift 版没有 `--serve`，所以包里放的是 Python 版**。

本版发 `HamPreview-macOS-arm64.dmg`、`HamPreview-Linux-amd64.deb`、
`HamPreview-Linux-amd64.AppImage`、`HamPreview-Windows-amd64-setup.exe`。
macOS 版是 ad-hoc 签名、未公证，首次打开要右键 →「打开」；只出 arm64。
Homebrew 侧有 `brew install --cask hampreview`。

发布前 CI 会真的把 deb 装进系统、把 AppImage 拆包，让壳自己报出找到的 `hamc`
路径并断言它在包内；Windows 静默安装后再卸载。所以"打包成功"不是发布依据。
`.rpm` 与 Intel 版 macOS 包仍缺。

### 新：Homebrew tap

```sh
brew tap Sha0huaZhang/homebrew-hammurabi
brew install hammurabi
```

装的是 Swift 版 `hamc`，连同 `.hl` 要用的 `lib/ham.py`。formula 由
`tools/brew-formula.sh` 生成，不手写。

### 工具

- `hamc` 0.2.0；VS Code 扩展 0.2.0。
- Swift 版同步删除接续逻辑与 CJK 表，`supportedMajor` 改为 0。
- 双实现仍是字节级一致：30 个示例 + 46 项 CLI 行为 + 2 项输出路径全部对齐。

只动目录，不改行为。格式仍是 **1.0**，`.ham` 文件不用改。

### 重组：交付物按「是什么」分家

之前真正随包发布的实现住在 `docs/reference/` 底下——`python/hamc.py` 用
`sys.path` 指过去。这不只是难看：GitHub 把 `docs/` 整个当文档从语言统计里剔除，
逼得 `.gitattributes` 里写 `linguist-documentation=false` 去骗它。

```
App/                macOS 预览 App（GUI），按平台再分一层
  macOS/            App.swift + build.sh
  Linux/            占位（.gitkeep 写了预期做法）
  Windows/          同上
cli/                命令行产品
  python/           参考实现 + CLI 入口 + 单测
    hamc.py ham.py
    hammc/          9 个实现模块（原 docs/reference/）
    tests/          所有 Python 测试
  swift/            另一种实现（同一个 hamc 命令）
  crosscheck.py     跨实现逐字节比对（唯一不属于单一语言的工具）
tools/              只剩构建与发布脚本 + VS Code 扩展
docs/               只剩 SPEC.md 与真正的文档
```

为什么 `App/` 按平台分而 `cli/` 按语言分：**GUI 的技术栈每个平台都不同**
（SwiftUI / GTK / WinUI），是三份不同的代码；**CLI 是同一份代码在各平台跑**，
按语言分才对应「同一契约的不同实现」。若 `cli/` 也按平台切，会得到 6 个目录，
其中 4 个空、剩下两个内容相同——那是把一份代码伪装成多份。

### 修：两处只有搬迁才会暴露的运行时路径

- `HamCore.swift` 的 CJK 表校验用 `#filePath` 定位数据文件，搬到 `cli/swift/`
  后相对层级变了。**它读不到时会 `return true` 静默跳过**，所以 crosscheck
  抓不到——属于「测试自己失效」那一类。
- `HamCore.swift` 找 `ham.py` 的仓库布局候选是 `<repo>/python`，已改为
  `<repo>/cli/python`；不改则 `.hl` 在源码树里跑不起来（安装布局不受影响）。

### 顺带

- 删掉 `.gitattributes` 里那条 `docs/reference/*.py linguist-documentation=false`
  ——实现搬走后不需要再骗语言统计。
- `Hammurabi-Source.tar.gz` 内部布局同步为 `cli/python/{hamc.py,ham.py,hammc/,tests/}`，
  `bin/hamc` 转而调 `../cli/python/hamc.py`。

## 0.1.1 — 2026-12-10

修中文 Windows 上的一批问题，并加上 CI。格式仍是 **1.0**，`.ham` 文件不用改。

### 修：中文 Windows 上输出变成 `???` 或直接崩

Windows 的输出编码分两条路，之前只想到一半：

| 场景 | Python 用的编码 | 结果 |
| --- | --- | --- |
| 写控制台 | `WriteConsoleW`（UTF-16） | 一直是对的，与代码页无关 |
| 重定向 / 管道 | **系统 ANSI 编码** | 中文 Windows 是 cp936，英文 Windows 是 cp1252 —— **后者连中文都编不出** |

`chcp 只改控制台代码页，管不到重定向`，所以英文 Windows 上
`hamc --help --lang zh 2> file` 会崩或写出一串 `?`。现在重定向时统一写 UTF-8。

另外帮助文本里的 `⌘`（U+2318）不在 GBK 里，`hamc --help --lang zh`
在 cp936 下会直接 `UnicodeEncodeError`。改成 `Cmd/Ctrl-S`。

### 修：Python 3.9 上 `hamc --version` 直接崩

`docs/reference/i18n.py` 漏了 `from __future__ import annotations`，于是
`str | None` 在 3.9 上是**运行时**求值：

```
TypeError: unsupported operand type(s) for |: 'type' and 'NoneType'
```

而 README 与包内说明都写着「需要 python3，3.9 以上」——macOS 自带的
`/usr/bin/python3` 正好是 3.9.6。其余 9 个模块都有这行，只有它漏了。

预编译产物不受影响（PyInstaller 冻进去的是 3.12）；受影响的只有
`Hammurabi-Source.tar.gz`。新增一条静态测试，扫描「用了 `|` 注解却没有
future 声明」的模块，防止再漏。

### 修：Windows 上消息永远是英文

`_system_language()` 只处理了 macOS，Windows 上直接返回 `None`，于是永远落到
英文——与 README 说的「消息跟随系统语言」不符。现在读
`GetUserDefaultUILanguage` 的 LCID（低 10 位 `0x04` 为中文）。

### 新：Windows 可执行文件

- 打包的 Python 版新增 `bin/hamc.cmd`（优先用 `py` 启动器，退回 `python`）
- `tools/build-exe.ps1` 用 PyInstaller 打 `hamc.exe`（默认 onedir——编辑器在
  每次输入停顿都会调一次 `hamc check`，onefile 的解包开销会让诊断延迟翻倍）
- 冻结后三处路径假设统一收进 `docs/reference/apppaths.py`；`--test` 改跑内置
  冒烟检查（exe 里没有解释器可以 fork）

### 新：GitHub Actions

三个平台各一个任务：Windows 出 exe 并跑 Windows 专属检查、macOS 跑双实现
交叉验证并断言 `minos 12.0`、Ubuntu 跑全部 Python 单测。

Windows 检查抽成 `tools/check-windows.ps1`，看的是**原始字节**——中文对不对是
编码问题，一旦被 PowerShell 解码过就已经失真。上面那个 `???` 问题就是 CI 抓到的，
本机无论怎么模拟都测不出来。

### 测试

`test_hamc.py` 17 → 19 条，新增：所有用户可见字符串必须 GBK 可编码（静态扫描），
以及以 `PYTHONIOENCODING=gbk` 实跑 `--help` 与报错路径。

## 0.1.0 — 2026-12-10

首个公开发布。格式定在 **1.0**。

### 格式

- 魔数 `%!HAM <major>.<minor>`，扩展名 `.ham` / `.hammu`；UTF-8，容忍 CRLF 与
  开头一个 BOM；魔数之前只允许可选的 shebang 行（§2、§3.2）
- 块：`Note` / `Warning` / `Tip` / `Rule` / `Aside` / `Epigraph` / `Figure`
  （`:::` 围栏，可嵌套，`Figure` 需图注）（§6.10）
- 标题 1–6 级，**默认居左**，可带一条行级属性；`^Size` 在标题上被拒（§6.7）
- 行级属性 `^Indent=N` / `^Size=N` / `^Center` / `^Right` / `^Left` / `^Caption`（§6.6）
- 行内：`*` `**` `***` `~~`、行内代码、`@` 指令、链接 `[文本](去处)`、
  图片 `![alt](路径){width=N%}`、**上方注解** `[汉字]{かんじ}`（§6.5、§6.14）
- 表格、引用、任务列表、脚注（§6.11）
- **空行 1:1 保留**、**空格即内容**、**行尾空白无语义**——排版由作者控制，
  工具不做自动重排（§6.3）
- 正文只允许 U+0020 与 U+3000 两种空白，其余（TAB、NBSP、各种窄空格、
  U+2028/2029、正文中的 U+FEFF）一律报错并给出码位（§6.3 第 5 条）
- 单一文件头 + 单一魔数承载版本；**不**用 `.ham2` 这类新扩展名表示新版本（§5.10）

### Hammurabi Launcher（`.hl`）

- 魔数 `%!HL 1.0`，与 `%!HAM` 共用同一套头部规则
- 正文是**普通 Python 3**，不发明语法；执行时隐式 `from ham import *`，
  并保持行号以便 traceback 指向真实行（§8.4）
- `ham` 库：`run`（不经 shell）/ `sh`（显式要求 POSIX shell）/ `which` /
  `exists` / `read` / `write` / `say` / `fail` / `require_tool` /
  `require_path` / `install`
- 渲染路径**明确拒绝** `.hl`；`check` 只验 Python 语法、**不执行**（§8.2、§8.5）

### `hamc`

一次只处理一个输入文件，按魔数分派。

| 能力 | 说明 |
| --- | --- |
| 渲染 | HTML 输出到 stdout / `-o` / 浏览器 |
| `check` | 只检查，不渲染不执行；可一次给多个文件 |
| 执行 `.hl` | 作为 Python 解释器 |
| `--serve` | 本地预览服务器，改文件自动刷新（**仅 Python 版**） |
| `--edit` | 配合 `--serve`：网页里直接改字、`⌘S` 写回（**仅 Python 版**） |
| `--test` | 内置自检 |

- `-V` 是版本，`-v` 预留给 `--verbose`（会报错指路）
- Python 包同时提供 `bin/hamc`（POSIX）与 `bin/hamc.cmd`（Windows）
- `tools/build-exe.ps1` 在 Windows 上产出 `hamc.exe`（PyInstaller；默认为
  onedir，因为编辑器在每次输入停顿都会调一次 `hamc check`，onefile 的
  解包开销会让诊断延迟翻倍）。冻结后 `--test` 改跑内置冒烟检查
- `.hl` 拒绝 `-o` / `--open` / `--stdout` / `--plain` / `--serve` / `--edit`，退出码 2
- 退出码：`0` 成功 / `1` 内容错误 / `2` 用法错误 / `3` 版本不支持

### 两套实现

- **Swift**（macOS ≥ 12.0，arm64 与 amd64 分装）——`tools/swift/`
- **Python**（全平台，仅标准库）——`docs/reference/` + `python/`
- `tools/crosscheck.py` 逐字节比对两份实现的正文输出，外加 44 项 CLI 行为
  （退出码 + stdout + stderr，中英各一遍）

### 编辑器与预览

- VS Code 扩展：语法高亮、`hamc check` 诊断进 Problems 面板、侧栏实时预览；
  `.hl` 关联到 Python 语法
- `HamPreview.app`（macOS 可选）：源码并排、行号、`⌘ +/- / 0` 缩放、改文件自动重渲染

### 已知限制

- 正文拒绝 U+00A0（NBSP），而**法语排版需要它**（`»`、`?`、`:` 前的不断行空格）。
  规则尚未放开，法语示例用普通空格代替
- `--serve` / `--edit` 只有 Python 版提供；Swift 版会明确报错
- Python 版没有语法高亮（`--plain` 在它上面是空操作）
- 库层 `hamparse.parse_blocks()` 接收的是已解码正文，看不到文件头，因此
  **不**判断物种；调用方必须先 `sniff()` 再分流
- **只在 macOS 上实测过**。Python 版只用标准库、也逐项看过没有 POSIX 专属
  逻辑，但没有在 Linux / Windows 上跑过测试——这两条是推断，不是结论

### 测试

| 套件 | 条数 |
| --- | --- |
| `test_sniff.py` | 35 |
| `test_hamparse.py` | 198 |
| `test_check.py` | 18 |
| `test_launcher.py` | 15 |
| `test_serve.py` | 23 |
| `test_ham.py` | 14（1 条随平台跳过） |
| `test_hamc.py` | 15 |
| Swift 内置自检 | 130 |

示例 29 个 `.ham` + 1 个 `.hl`，覆盖中/英/日/法四语与新闻、公文、诗词、散文等体裁。
