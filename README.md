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

```sh
swift tools/swift/ZkRender.swift examples/features.zk > /tmp/features.html
swift tools/swift/ZkRender.swift --test       # 自检
```

两个实现的输出逐字节一致（`cmp` 验证），任何一侧偏离规范都会被立刻发现。
