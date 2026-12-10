# Hammurabi for VS Code

[English](./README.md) · **简体中文**

`.ham` / `.hammu` 的语言支持。**不重写任何判定逻辑**——检查与预览都调用 `hamc`，
所以编辑器、命令行、CI 看到的结果永远一致（规范 §7.05）。

## 提供什么

| 能力 | 说明 |
| --- | --- |
| 语法高亮 | TextMate 语法：文件头、标题、`:::` 块、行级属性、表格、列表、行内标记，代码块内嵌 23 种语言 |
| 语法检查 | 编辑时（350ms 防抖）与保存时调用 `hamc check`，错误进 Problems 面板并标在对应行 |
| 预览 | `⌘⇧V` 侧栏预览，跟随编辑实时重渲染；相对图片按源文件目录解析 |
| 状态栏 | 右侧显示当前文档的问题数 |
| `.hl` 启动器 | **独立语言**：shebang 与 `%!HL` 两行有自己的 scope，正文内嵌 Python 语法；诊断由 `hamc check` 提供（见下） |

### `.hl` 故意不映射到 Python

`%!HL 1.0` 不是合法 Python，所以把 `.hl` 当 `python` 语言会让 Pylance 在
**每一个**启动器里都报一条语法错误。扩展因此给 `.hl` 注册独立语言：头两行
是元数据，正文仍然内嵌 Python 语法，诊断改由 `hamc check` 提供——它认识这个
文件头，报的是真问题。

代价是启动器文件里没有 Pylance 的补全/悬停/跳转。如果你更想要 IntelliSense、
愿意忍那一条波浪线，在设置里覆盖关联即可：

```json
"files.associations": { "*.hl": "python" }
```

## 安装（未发布，用链接方式）

```sh
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.1.0
```

然后在 VS Code 里 `⌘⇧P` → **Developer: Reload Window**。

卸载：

```sh
rm ~/.vscode/extensions/hammurabi-0.1.0     # 只删链接，不碰仓库
```

## 分发给别人

**符号链接只对你自己的机器有效**——它指向你的仓库路径，别人 clone 到别处就断。
要让别人用上，打 `.vsix`：

```sh
cd tools/vscode
npx @vscode/vsce package --no-dependencies     # → hammurabi-0.1.0.vsix（约 21 KB）
```

对方装：

```sh
code --install-extension hammurabi-0.1.0.vsix
```

或者 VS Code 界面里 **Extensions → ⋯ → Install from VSIX…**，双击 `.vsix` 也行。

**但扩展本身只是个外壳**——它调用的 `hamc` 必须在 `PATH` 上。所以分发链条是两段：

1. `hamc`（Swift 实现，`./tools/install-swift.sh`；目前需要 macOS + Swift 工具链）
2. 扩展（上面这个 `.vsix`）

`hamc` 缺位时扩展不会静默失败：会弹出「找不到 hamc」并给出去设置的按钮。

## 设置

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `hammurabi.hamcPath` | `hamc` | `hamc` 可执行文件路径 |
| `hammurabi.checkOnType` | `true` | 关闭后只在保存时检查 |
| `hammurabi.previewLiveUpdate` | `true` | 预览是否跟随编辑 |

## 两个刻意的取舍

**不自动配对 `@` 与强调定界符。** `a@b.com` 会被补成 `a@[]b.com`；`**` 与 `*`
两条规则重叠时会把 `**` 补成 `****`。宁可不配对，也不要天天误删。

**不提供「切换注释」。** `.ham` 没有注释语法——`#` 是标题（§6.7）。若提供 `⌘/`，
它会把正文变成标题，属于**静默改语义**；所以 `language-configuration.json` 里
干脆不定义 `lineComment`，VS Code 就不会给这个命令。
