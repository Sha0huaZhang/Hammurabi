# Hammurabi for VS Code

Language support for [Hammurabi](https://github.com/Sha0huaZhang/Hammurabi) —
`.ham` and `.hammu` documents.

The extension **does not re-implement any rule**. Checking and previewing both
call `hamc`, so the editor, the command line and CI always agree (spec §7.05).

## What you get

| Feature | Details |
| --- | --- |
| Syntax highlighting | Headers, headings, `:::` blocks, line attributes, tables, lists, inline markup, escapes; code fences embed 23 languages |
| Diagnostics | Calls `hamc check` while you type (350 ms debounce) and on save; errors land on the right line in the Problems panel |
| Preview | `⌘⇧V` opens a side pane that re-renders as you edit; relative image paths resolve against the source file |
| Status bar | Problem count for the current document |
| `.hl` launchers | Its **own language**: the shebang and `%!HL` lines get their own scopes, the body embeds the Python grammar. Diagnostics come from `hamc check` (see below) |

### `.hl` is not mapped to Python, on purpose

`%!HL 1.0` is not valid Python, so mapping `.hl` to the `python` language makes
Pylance report a syntax error on that line in **every** launcher. The extension
therefore registers `.hl` as its own language: the header lines are plain
metadata, the body still embeds the Python grammar, and diagnostics come from
`hamc check` — which knows what a launcher header is and reports real problems.

The trade-off is no Pylance IntelliSense (completions, hover, go-to-definition)
inside launcher files. If you would rather keep IntelliSense and live with the
one squiggle, override the association in your settings:

```json
"files.associations": { "*.hl": "python" }
```

## Install

```sh
code --install-extension hammurabi-0.1.0.vsix
```

Or in VS Code: **Extensions → ⋯ → Install from VSIX…**

## Requirements

`hamc` must be on your `PATH`. Install it from the repository:

```sh
./tools/install-swift.sh        # macOS + Swift toolchain → ~/.local/bin/hamc
```

Without `hamc` the extension still highlights syntax, but diagnostics and
preview are disabled — and it says so instead of failing silently.

## Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `hammurabi.hamcPath` | `hamc` | Path to the `hamc` executable |
| `hammurabi.checkOnType` | `true` | Check while typing; when off, only on save |
| `hammurabi.previewLiveUpdate` | `true` | Preview follows edits |

## Two deliberate omissions

**No auto-closing for `@` or emphasis delimiters.** Auto-pairing `@` turns
`a@b.com` into `a@[]b.com`; because the `*` and `**` rules overlap, typing `**`
would produce `****`. Better to not pair than to constantly undo.

**No "Toggle Comment" command.** `.ham` has no comment syntax — `#` is a heading
(§6.7). If `⌘/` were offered it would turn body text into a heading, silently
changing the document's meaning. `language-configuration.json` therefore defines
no `lineComment`, and VS Code does not offer the command.

## Development

```sh
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.1.0   # reload window
npx @vscode/vsce package --no-dependencies                        # → .vsix
```

The grammar lives in `syntaxes/hammurabi.tmLanguage.json` and is validated by
actually tokenizing sample documents with `vscode-textmate` + `oniguruma`, not by
eyeballing.

---

[简体中文](./README.zh-Hans.md)
