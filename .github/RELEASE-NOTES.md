# Release notes 写法

**英文在前，中文在后**，中间用一条 `---` 分隔。理由：仓库的 README 与
`.ham` 示例是英文优先（`README.md`），规范与内部注释是中文，release 页面
是外人看到的第一屏，所以跟 README 走。

顺序固定为：

1. 一句话说清「格式有没有变」（`The format is still 1.0` / 有没有破坏性改动）
2. 每个改动一个小节，`## Fixed: …` / `## New: …`（中文侧用 `## 修：…` / `## 新：…`）
3. **我该下载哪一个** —— 这是整篇最重要的一节，写成四步：
   ① 按系统选（表格列出每个平台对应哪个文件 + 体积）
   ② 要不要 `-onedir`（只对编辑器用户有意义，给出实测耗时对比，
      并明确写「只跑命令行的话，这四个文件完全不用看」）
   ③ 怎么跑（每个平台给可直接复制的命令；注意 Linux 必须装成 `hamc`
      这个名字，否则 `.hl` 的 shebang 解析不到）
   ④ 校验怎么验（见下条）
   还要给「不确定自己是哪种」的判定方法（关于本机 → 芯片 / `uname -m`）
4. **校验** —— 不单独发 `SHA256SUMS` 附件：GitHub 每个附件自带 sha256（API
   里是 `assets[].digest`）。正文末尾放一张「文件名 / 体积 / SHA256」表，
   再给一条可直接粘的命令：
   `shasum -a 256 <文件>`（macOS）或 `sha256sum <文件>`（Linux）
5. 完整变更指向 `CHANGELOG.md`

`---` 之后是同一份内容的中文版，结构逐节对应，不增不减。

## 产物命名契约（**已冻结，不要再改**）

下游（`wave` 等）按文件名收产物，改名等于让对方失效。以下 10 个名字是**固定集合**：
增删可以，**改名不行**。

| 文件名 | 形态 | 谁用 |
| --- | --- | --- |
| `Hammurabi-macOS-arm64.tar.gz` | 归档（Swift，含 `bin/hamc` + `lib/ham.py`） | Apple Silicon |
| `Hammurabi-macOS-amd64.tar.gz` | 同上 | Intel Mac |
| `Hammurabi.exe` | 单文件，无归档 | Windows x64 |
| `Hammurabi-Windows-amd64-onedir.zip` | 归档（onedir） | Windows x64，要快 |
| `Hammurabi-Linux-amd64` | 单文件，**无扩展名** | Linux x86_64 |
| `Hammurabi-Linux-amd64-onedir.tar.gz` | 归档（onedir） | 同上，要快 |
| `Hammurabi-Linux-arm64` | 单文件，**无扩展名** | Linux arm64 |
| `Hammurabi-Linux-arm64-onedir.tar.gz` | 归档（onedir） | 同上，要快 |
| `Hammurabi-Source.tar.gz` | 源码 + 启动包装，需 python3 | 任何平台 |
| `Hammurabi.vsix` | VS Code 扩展 | 不是命令行工具 |

规则：

1. **不带版本号。** 版本由 tag 承载；带版本号就得每次改下游。
2. **`<项目>-<OS>-<架构>`**，OS 首字母大写（`Linux` / `macOS` / `Windows`）。照
   `Sha0huaZhang/Columbula` 的规则，故意偏离两处：我们的产物是目录所以要归档扩展名，
   纯 Python 包用 `-Source` 作例外。
3. **`Hammurabi.exe` 不带 `-Windows` 后缀**——`.exe` 本身就是平台标识。
4. 程序内部一律叫 `hamc`，**文件名和程序名不同是刻意的**：文件名给下载者看，程序名给
   `#!/usr/bin/env hamc` 看。
5. 归档里的顶层目录用同一个名字（`Hammurabi-macOS-arm64/bin/hamc`、
   `Hammurabi-dir/Hammurabi`），不另起。
6. 不做 PowerPC（macOS 最后一个 PowerPC 是 10.5，Swift 版最低 12.0）。

**新增形态时**：加新名字，别动老名字；正文的下载表与 SHA256 表同步加行。

## 几条硬要求

- **不写没验过的话。** 例如 Intel 包若未在真机跑过，就写「在 arm64 上经 Rosetta
  实测，未在真机验证」，不要写「已测试」。
- **预编译产物还没挂上去时要说清楚**，别让人以为文件丢了。
- 正文的 SHA256 表必须覆盖该 release 里的**每一个**附件；任何一个重新上传后
  要**整表重算重贴**（只改一行会让表和文件对不上——踩过）。
- 附件名不带版本号，版本由 tag 承载；不要在正文里重复版本号去称呼文件。
- 命令与输出用代码块，平台差异写在括号里（`macOS; xdg-open on Linux`）。
