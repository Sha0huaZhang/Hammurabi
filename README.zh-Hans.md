# Hammurabi

> 一个面向程序员的排版级纯文本文档格式：用文本流写出 PDF 级排版，
> 便于 Agent 精确操控，在 Markdown 之上增补与简化。

[English](./README.md) · **简体中文** · [本文件另有 `.ham` 版](./README.ham)

扩展名 `.ham`，魔数 `%!HAM`。规范见 [docs/SPEC.md](docs/SPEC.md)（目前只有中文）。
同一份内容还有 Markdown 对照稿：[examples/syntax.md](examples/syntax.md)（对比两种写法的差异）。

## 示例

- [语法速查](examples/syntax.ham) —— 一页看全；附 Markdown 对照稿 [syntax.md](examples/syntax.md)
- [语法速览](examples/features.ham) —— 标题、加粗、对齐、围栏、转义
- [行内强调](examples/emphasis.ham) —— 斜体、粗体、粗斜、删除线、下划线
- [代码](examples/code.ham) —— 行内代码与代码块
- [六种语义块](examples/semantics.ham) —— `::: Note` / `Warning` / `Tip` / `Rule` / `Aside` / `Epigraph`
- [引用与列表](examples/blocks.ham) —— `>` 引用、`-` 列表、`1.` 有序列表
- [链接 · 表格 · 任务](examples/media.ham) —— `[a](b)`、`|` 表格、`- [x]`
- [编号与脚注](examples/numbering.ham) —— `::: Figure` + `^Caption` 图注自动编号，`@Footnote[…]` 脚注汇集
- [五典坡 · 探窑](examples/wudianpo.ham) —— 戏曲脚本排版（唱词 `>`、角色表、场景说明）
- [Hamlet · Act III Sc. I](examples/hamlet.ham) —— 话剧二人对白（公有领域原文）
- [双语对话](examples/dialogue.ham) —— 原创示例，演示双语排版
- [金色花 · 中文](examples/golden-flower.zh.ham) —— 泰戈尔 作，郑振铎 译
- [The Champa Flower · 英文](examples/golden-flower.en.ham) —— Rabindranath Tagore, *The Crescent Moon* (1913)
- [Summerwave README · 英文](examples/Summerwave-README.en.ham) / [中文](examples/Summerwave-README.zh.ham) —— 真实项目文档改写，含表格、代码块与长列表

## 安装 `hamc`

**预编译包**（推荐）：从 [Releases](https://github.com/Sha0huaZhang/Hammurabi/releases/latest)
下载，解包后把 `bin/hamc` 放进 `PATH`。

| 包 | 平台 | 说明 |
| --- | --- | --- |
| `Hammurabi-macOS-arm64.tar.gz` | Apple Silicon，macOS ≥ 12.0 | Swift 版，含 `lib/ham.py`（`.hl` 要用） |
| `Hammurabi-macOS-amd64.tar.gz` | Intel，macOS ≥ 12.0 | 同上 |
| `Hammurabi-Linux-amd64` | Linux x86_64 | 单文件，无扩展名，`chmod +x` 后直接用 |
| `Hammurabi.exe` | Windows x64 | 单文件，双击即可 |
| `Hammurabi-Linux-<arch>-onedir.tar.gz`<br>`Hammurabi-Windows-amd64-onedir.zip` | 同上 | **启动快约 3 倍**（113 ms vs 385 ms）；用编辑器、嫌诊断慢时才需要 |
| `Hammurabi-Source.tar.gz` | 任意有 python3 的平台 | 源码 + 启动包装，165 KB；**唯一带 `--serve` / `--edit`**，含 `bin/hamc`（POSIX）与 `bin/hamc.cmd`（Windows） |
| `Hammurabi.vsix` | VS Code 扩展 | 不是命令行工具 |

**Homebrew（macOS）**：

```sh
brew tap Sha0huaZhang/homebrew-hammurabi
brew trust sha0huazhang/hammurabi   # 新版 Homebrew 默认不加载第三方 tap
brew install hammurabi              # 包名叫 hammurabi，装出来的命令是 hamc
```

装的是 Swift 版 `hamc`，`.hl` 用的 `lib/ham.py` 一起装上。Tap 在
[Sha0huaZhang/homebrew-hammurabi](https://github.com/Sha0huaZhang/homebrew-hammurabi)，
里面的 formula 由 `tools/brew-formula.sh` 生成，**别手改**。

**从源码装**（需要 macOS 与 Swift 工具链）：

```sh
./tools/install-swift.sh          # → ~/.local/bin/hamc
./tools/install-swift.sh --help   # 见脚本内 PREFIX 用法
```

其他平台用 Python 版；它只用标准库，见下方「Python 参考实现」。

## 用法

```sh
hamc 文档.ham                 # 终端里 → 渲染并在浏览器打开
hamc 文档.ham -o out.html     # 写入文件，并提示打开方式
hamc 文档.ham --open          # 渲染后直接开浏览器
hamc 文档.ham --stdout        # 输出 HTML 到 stdout
hamc 文档.ham --plain         # 关闭语法高亮
hamc 文档.ham --serve         # 起本地服务器，边改边看
hamc 文档.ham --serve --edit  # 同上，且能在网页里改字、⌘S 存回
hamc check 文档.ham           # 只检查语法，输出 file:line: error: …
hamc --test                   # 内置自检
```

一次只处理一个输入文件；**输入在前、`-o` 在后**。

### `hamc` 做什么

四件事，一个可执行文件：

| 调用 | 做什么 |
| --- | --- |
| `hamc 文件.ham` | 渲染成 HTML |
| `hamc check 文件…` | 只检查 —— 不渲染、不执行；可一次给多个文件 |
| `hamc 文件.hl` | 当 Python 脚本执行（§8） |
| `hamc --test` | 内置自检 |

### 全部选项

| 选项 | 取值 | 作用 |
| --- | --- | --- |
| `-o 路径`<br>`--output 路径`<br>`--output=路径` | 路径 | 写入该文件；写完不自动打开，会提示查看方式 |
| `--open` | — | 渲染后在浏览器打开；与 `-o` 同用时打开写出的那个文件 |
| `--stdout` | — | 强制输出 HTML 到 stdout（管道时自动如此） |
| `--plain` | — | 关闭语法高亮 —— **只有 Swift 版有效**，Python 版是空操作 |
| `--serve` | — | 起本地预览服务器，边改边看 —— **只有 Python 版有** |
| `--edit` | — | 配合 `--serve`：网页左侧可编辑，`⌘S` 写回源文件（默认只读） |
| `--port 端口`<br>`--port=端口` | `0`–`65535` | 配合 `--serve`；默认 `8712`，`0` 表示随便挑一个空闲端口 |
| `--lang zh\|en`<br>`--lang=zh\|en` | `zh` / `en` | 消息语言 |
| `-V`<br>`--version` | — | 显示工具版本 |
| `-v` | — | **预留给 `--verbose`**；会报错并指路到 `-V` |
| `-h`<br>`--help` | — | 显示帮助 |
| `--test` | — | 运行内置自检 |

说明：

- 选项可写在文件名前后。只有 `-o` 对顺序敏感：它把**下一个参数**当取值，
  不论那个参数长什么样。
- **`-V` 是版本，`-v` 不是。** 这是 `curl` / `python` / `ssh` 的约定：
  大写给版本，小写留给详细输出。
- 只接受一个输入文件。给两个位置参数是用法错误——若其中一个看着像输出路径，
  报错会直接写出你想要的命令。
- `.hl` 不接受 `-o` / `--open` / `--stdout` / `--plain`：那些是渲染选项。
  传了就以退出码 2 拒绝，而不是静默忽略。
- `--serve` 自己负责显示，因此不接受 `-o` / `--stdout`（退出码 2）；
  `--open` 有意义的用法是"起服务器并顺便打开浏览器"。
- `--port` / `--edit` 单独出现是用法错误——它们只在 `--serve` 下有用。

### 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 成功 |
| `1` | 内容错误 —— `.ham` 不合法、`check` 未通过，或脚本自身失败 |
| `2` | 用法错误 —— 未知选项、缺少取值、参数顺序不对 |
| `3` | 不支持的格式版本 |

`.hl` 脚本自己的退出码会原样透传，所以**脚本**返回 `3` 的含义是
"脚本退出了 3"，不是"版本不支持"。

消息跟随系统语言（中文 / 英文），也可显式指定：

```sh
hamc --lang en 文档.ham       # 或 HAM_LANG=en hamc 文档.ham
```

默认行为按 stdout 是否终端自动切换：**终端里打开浏览器，管道里输出 HTML**。
这样既不往终端糊一堆标签，也保留 `hamc a.ham > a.html` 的脚本用法。

相对路径以 **`.ham` 文件所在目录**为准，不是输出文件所在目录：
`hamc 文档.ham -o out/文档.html` 会把 `images/a.png` 改写成仍指向源目录的路径。
写到临时目录做预览时改用 `file://` 绝对路径。

## 两套实现

| 实现 | 位置 | 用途 |
| --- | --- | --- |
| Swift（规范参考实现） | `cli/swift/` → `hamc` | 渲染、检查、执行 `.hl` |
| Python（第二实现） | `cli/python/hammc/` + `cli/python/hamc.py` | 完整 CLI（含 `.hl`）；只依赖标准库 |

两者产出的 HTML **正文逐字节一致**（Swift 版额外带语法高亮配色）。这条一致性由脚本守着，
它也比对 CLI 行为——退出码、stdout、stderr——44 个用例 × 中英两种语言：

```sh
python3 cli/crosscheck.py
python3 cli/crosscheck.py --cli-only
```

### 目录分工

| 目录 | 放什么 | 进版本库？ |
| --- | --- | --- |
| `build/` | 构建中间物：`hamc-<arch>`、`pyinstaller/` | 只有 `.gitkeep` |
| `dist/` | 发布产物：`Hammurabi-*`、`SHA256SUMS` | 不进 |

删掉 `build/` 永远是安全的——里面每一样都能重新生成。唯一的依赖是 `./tools/release.sh --no-build`：它复用那里的 Swift 二进制而不重新编译。


## 编辑器支持

[`tools/vscode/`](tools/vscode/) 是本仓库自带的 VS Code 扩展：语法高亮、语法检查
（错误进 Problems 面板并标在对应行）、侧栏实时预览。

```sh
# 开发用：链接进扩展目录（改代码立即生效，Reload Window 即可）
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.2.0

# 分发用：打成 .vsix，别人无需 clone 仓库
cd tools/vscode && npx @vscode/vsce package --no-dependencies
code --install-extension hammurabi-0.2.0.vsix
```

详见 [tools/vscode/README.md](tools/vscode/README.md)。

## 本地预览

### 边改边看：`hamc --serve`

```sh
hamc 文档.ham --serve                # http://127.0.0.1:8712/
hamc 文档.ham --serve --port 9000
```

浏览器只是**视图层**：每次请求都由同一个渲染器重新渲染，所以不存在
"第三个解析器"。页面每 0.5 秒问一次 `/__mtime`，源文件一变就重载并恢复
滚动位置；改出语法错误时页面显示错误信息，改回去自动恢复。

图片、样式这类相对路径**照原样有效**，因为其余请求直接从源文件所在目录读——
不需要像"写临时 HTML 再打开"那样把路径改写成 `file://` 绝对路径。

只监听 `127.0.0.1`，并校验 `Host` 头（挡 DNS rebinding）。

### 在网页里改：`--serve --edit`

```sh
hamc 文档.ham --serve --edit
```

左边是源文本（带行号），右边是 iframe 预览；`⌘S`（或 `Ctrl-S`）写回文件，
存完预览立刻跟着刷新。

- **默认只读**，不给 `--edit` 就没有写回端点。
- 保存带**乐观锁**：页面记着加载时的 `mtime`，期间文件被别处改了就不覆盖，
  返回 409 并问你"覆盖还是重新载入"。
- 按**原字节**写回，不规范化换行与空白（§6.3 空格即内容）。源文件若是 CRLF，
  页面会提示"保存后会变成 LF"。
- 只收 `application/json` 且校验 `Origin`，最便宜的 CSRF 挡板。
- **没有语法高亮**——纯文本框，不引入任何前端依赖。要高亮请用 VS Code 扩展。

写文件的能力只给了浏览器这一条窄缝：`.hl` 脚本不能 `--serve`，非 UTF-8 文件
不提供 `/__src`，一次保存有 8 MB 上限。

### 一次性的静态 HTML

```sh
hamc 文档.ham -o /tmp/doc.html && open /tmp/doc.html
```

### 桌面壳 HamPreview（Windows / Linux / macOS，可选）

不想自己编译就用安装包（都在 Release 里）：

```sh
# macOS（Apple Silicon）
brew install --cask hampreview
# 或下载 HamPreview-macOS-arm64.dmg，拖进「应用程序」
#   首次打开右键 →「打开」（ad-hoc 签名、未公证）

# Debian / Ubuntu
sudo dpkg -i HamPreview-Linux-amd64.deb
# 其他 Linux：chmod +x HamPreview-Linux-amd64.AppImage 后直接运行
```

自己编译：

```sh
cd App/Desktop/src-tauri && cargo build --release
./target/release/HamPreview 文档.ham
```

一个 Tauri 窗口，指向 `hamc --serve --edit` 起的 localhost。**壳里没有排版代码**：
它只负责找 hamc、起服务、读出端口、开窗口，退出时把子进程收干净。

界面本身是 `App/Desktop/ui/` 里的一份 HTML/CSS/JS，三平台共用——所以改界面
只改那一处。它比 `--serve` 多的是**双击就能看**与独立的窗口/文件关联；
少的是零依赖（壳需要 `hamc`；安装包里自带的是 **Python 版**，因为 Swift 版没有 `--serve`）。

`--serve` 仍然是主路径，壳是可选补充。

## Hammurabi Launcher（`.hl`）

`.hl` 正文就是 **Python**，不发明语法；两行文件头之后是普通 Python 源：

```ham
#!/usr/bin/env hamc
%!HL 0.2

for pkg in ["bat", "fzf"]:
    install(pkg)
require_tool("bat")
```

```sh
hamc examples/launcher.hl       # 执行
./examples/launcher.hl          # 或靠 shebang
```

函数来自 `ham` 库（随 `hamc` 安装到 `<prefix>/lib/ham.py`），
提供 `run`（不经 shell）/ `sh`（显式 POSIX）/ `which` / `exists` /
`fail` / `require_tool` / `require_path` / `read` / `write` / `say` / `install`。
也可以直接 `import ham` 写普通 `.py`。

## 语法高亮的语言

Swift 版按代码块信息串着色。内置 19 种语言与若干别名：

| 类别 | 信息串 |
| --- | --- |
| 通用 | `python` `swift` `javascript`(`js`) `typescript`(`ts`) `java` `kotlin` `ruby` `php` `lua` |
| 系统 | `c` `cpp`(`c++` `cc` `cxx`) `objective-c`(`objc`) `rust` `go` `haskell` `elixir` |
| C 家族文件 | `h` `hh` `h++` `hpp` `hxx`（头文件）`m` `mm`（Objective-C/C++） |
| 脚本 | `perl`(`pl` `pm` `t`，含 POD 注释) `sh` `bash` `zsh` `shell` `console` |
| 数据 | `json` `yaml`(`yml`) `toml` `sql` |

开头的点会被忽略，所以 ` ```.h ` 与 ` ```h ` 等价——需要时可以直接写文件扩展名。

配色取自 [WaveUI](https://github.com/SummerwaveOrg/WaveUI) 的 `Palette.swift`：
天蓝（关键字）、草绿（字符串）、琥珀（数字）、暖灰（注释）。

## 许可

[Apache-2.0](LICENSE)
