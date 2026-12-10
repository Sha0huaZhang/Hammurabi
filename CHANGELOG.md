# 变更日志

本项目的版本号分两层：**`hamc` 的版本**（本文件记录的东西）与**格式版本**
（文件头里的 `%!HAM 1.0` / `%!HL 1.0`）。两者独立演进——工具可以更新很多次
而格式不动，格式升到 2.0 时工具版本不必跟着跳（§4、§5.10）。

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
