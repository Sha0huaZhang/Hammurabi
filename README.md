# Hammurabi

> A typesetting-grade plain-text document format for programmers: write
> PDF-quality layouts as text, stay precisely controllable by AI agents,
> extend and simplify Markdown.

**English** · [简体中文](./README.zh-Hans.md)

Extension `.ham`, magic `%!HAM`. The specification lives in [docs/SPEC.md](docs/SPEC.md)
(Chinese only for now). The same cheatsheet is also available as Markdown
([examples/syntax.md](examples/syntax.md)) for a side-by-side comparison of the two syntaxes.

## Examples

- [Syntax cheatsheet](examples/syntax.ham) — everything on one page; Markdown counterpart: [syntax.md](examples/syntax.md)
- [Feature tour](examples/features.ham) — headings, bold, alignment, fences, escapes
- [Inline emphasis](examples/emphasis.ham) — italic, bold, bold-italic, strikethrough, underline
- [Code](examples/code.ham) — inline code and fenced blocks
- [Six semantic blocks](examples/semantics.ham) — `::: Note` / `Warning` / `Tip` / `Rule` / `Aside` / `Epigraph`
- [Quotes and lists](examples/blocks.ham) — `>` quotes, `-` lists, `1.` ordered lists
- [Links, tables, tasks](examples/media.ham) — `[a](b)`, `|` tables, `- [x]`
- [Numbering and footnotes](examples/numbering.ham) — `::: Figure` + `^Caption` auto-numbering, `@Footnote[…]`
- [Wudianpo](examples/wudianpo.ham) — Chinese opera script layout (aria lines, character table, stage directions)
- [Hamlet, Act III Sc. I](examples/hamlet.ham) — two-speaker dialogue (public-domain First Folio text)
- [Bilingual dialogue](examples/dialogue.ham) — original sample showing mixed-script typesetting
- [The Golden Flower · Chinese](examples/golden-flower.zh.ham) — Tagore, tr. Zheng Zhenduo
- [The Champa Flower · English](examples/golden-flower.en.ham) — Rabindranath Tagore, *The Crescent Moon* (1913)
- [Summerwave README · English](examples/Summerwave-README.en.ham) / [Chinese](examples/Summerwave-README.zh.ham) — a real project README rewritten
- [`.hammu` alias](examples/hello.hammu) — an extension fully equivalent to `.ham`

## Installing `hamc`

```sh
./tools/install-swift.sh          # → ~/.local/bin/hamc
./tools/install-swift.sh --help   # PREFIX usage is documented in the script
```

Requires macOS and a Swift toolchain. On other platforms the Python reference
implementation is the only option for now.

## Usage

```sh
hamc doc.ham                 # in a terminal → render and open in a browser
hamc doc.ham -o out.html     # write a file, then print how to view it
hamc doc.ham --open          # render and open in a browser
hamc doc.ham --stdout        # write HTML to stdout
hamc doc.ham --plain         # disable syntax highlighting
hamc check doc.ham           # check only; prints file:line: error: …
hamc --test                  # built-in self-test
```

One input file at a time; **input first, `-o` last**.

### What `hamc` does

Four jobs, one binary:

| Invocation | Job |
| --- | --- |
| `hamc FILE.ham` | render to HTML |
| `hamc check FILE…` | validate only — never renders, never executes; accepts several files |
| `hamc FILE.hl` | run as a Python script (§8) |
| `hamc --test` | built-in self-test |

### Every option

| Option | Value | Effect |
| --- | --- | --- |
| `-o PATH`<br>`--output PATH`<br>`--output=PATH` | path | write to `PATH`; does not open it, prints how to view |
| `--open` | — | open in a browser after rendering; with `-o`, opens that file |
| `--stdout` | — | force HTML to stdout (automatic when piped) |
| `--plain` | — | disable syntax highlighting — **Swift build only**; a no-op in the Python build |
| `--lang zh\|en`<br>`--lang=zh\|en` | `zh` / `en` | message language |
| `-V`<br>`--version` | — | print the tool version |
| `-v` | — | **reserved for `--verbose`**; prints an error pointing at `-V` |
| `-h`<br>`--help` | — | show this help |
| `--test` | — | run the built-in self-test |

Notes:

- Options may come before or after the file name. Only `-o` is order-sensitive:
  it consumes the **next argument** as its value, whatever that argument is.
- **`-V` is version; `-v` is not.** That is the `curl` / `python` / `ssh`
  convention: uppercase for version, lowercase kept for verbose.
- Exactly one input file. Two positionals are a usage error — and if one of them
  looks like an output path, the message spells out the intended command.
- `.hl` accepts none of `-o` / `--open` / `--stdout` / `--plain`: those are
  rendering options. Passing one exits with code 2 rather than being ignored.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | okay |
| `1` | content error — bad `.ham`, failed `check`, or the script itself failed |
| `2` | usage error — unknown option, missing value, wrong argument order |
| `3` | unsupported format version |

A `.hl` script's own exit code is passed straight through, so `3` **from a
script** means "the script exited 3", not "unsupported version".

Messages follow the system language (Chinese / English), and can be forced:

```sh
hamc --lang en doc.ham       # or HAM_LANG=en hamc doc.ham
```

Behaviour follows stdout: **a terminal opens a browser, a pipe emits HTML**.
Nothing gets dumped into your terminal by accident, and `hamc a.ham > a.html`
still works in scripts.

Relative paths resolve against the **`.ham` file**, not the output file:
`hamc doc.ham -o out/doc.html` rewrites `images/a.png` so it still points into
the source tree. Writing a preview to a temp directory uses `file://` URLs
instead.

## Two implementations

| Implementation | Location | Role |
| --- | --- | --- |
| Swift (reference) | `tools/swift/` → `hamc` | rendering, checking, running `.hl` |
| Python (second) | `docs/reference/` + `python/hamc.py` | full CLI parity, including `.hl`; standard library only |

Both produce **byte-identical body HTML** (the Swift build adds syntax-highlight
colours on top). A script guards that invariant, and also compares CLI
behaviour — exit code, stdout and stderr — across 21 cases in both languages:

```sh
python3 tools/crosscheck.py
python3 tools/crosscheck.py --cli-only
```

注意它只能证明"两份实现一致"。例如 CJK 判定所需的码位表若两家共用同一张
手抄表，就会一起错——所以真理源必须来自第三方：

```sh
prove tools/oracle/t/                                  # 校验生成器本身
perl tools/oracle/cjk-ranges.pl > docs/reference/testdata/cjk-ranges.txt
```

## Editor support

[`tools/vscode/`](tools/vscode/) is a VS Code extension shipped in this repo:
syntax highlighting, diagnostics (errors land in the Problems panel on the right
line) and a live preview pane.

```sh
# for development: link it into the extensions directory
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.1.0

# for sharing: build a .vsix so others do not need to clone the repo
cd tools/vscode && npx @vscode/vsce package --no-dependencies
code --install-extension hammurabi-0.1.0.vsix
```

See [tools/vscode/README.md](tools/vscode/README.md) for details.

## Local preview

`tools/preview.py` is a minimal HTML previewer (non-normative, for eyeballing layout):

```sh
python3 tools/preview.py examples/features.ham > /tmp/features.html
open /tmp/features.html        # macOS; xdg-open on Linux
```

Standard library only: read `.ham` → parse to an AST → emit static HTML with inline CSS.

### macOS preview app

```sh
./tools/app/build.sh          # → ~/Applications/HamPreview.app
open -a HamPreview examples/hamlet.ham
```

SwiftUI + WKWebView, reusing the same `HamCore` rendering path (no layout is
reimplemented). Open or drop a `.ham` file, view source side by side, and the
preview follows edits on disk.

## Hammurabi Launcher (`.hl`)

The body of a `.hl` file is plain **Python** — no new syntax is invented; after
the two header lines comes ordinary Python source:

```ham
#!/usr/bin/env hamc
%!HL 1.0

for pkg in ["bat", "fzf"]:
    install(pkg)
require_tool("bat")
```

```sh
hamc examples/launcher.hl       # execute
./examples/launcher.hl          # or via shebang
```

The helpers come from the `ham` library (installed next to `hamc` as
`<prefix>/lib/ham.py`): `run` (no shell), `sh` (explicit POSIX), `which`,
`exists`, `fail`, `require_tool`, `require_path`, `read`, `write`, `say`,
`install`. You can also `import ham` from an ordinary `.py`.

## Highlighted languages

The Swift build colours code blocks by their info string. Nineteen languages
plus aliases:

| Kind | Info strings |
| --- | --- |
| General | `python` `swift` `javascript`(`js`) `typescript`(`ts`) `java` `kotlin` `ruby` `php` `lua` |
| Systems | `c`(`cpp` `c++` `objective-c` `objc`) `rust` `go` `haskell` `elixir` |
| Scripting | `perl`(`pl` `pm`, POD comments included) `sh` `bash` `zsh` `shell` `console` |
| Data | `json` `yaml`(`yml`) `toml` `sql` |

Colours are taken from `Palette.swift` in [WaveUI](https://github.com/SummerwaveOrg/WaveUI):
sky blue for keywords, grass green for strings, amber for numbers, warm grey for comments.

## Licence

[Apache-2.0](LICENSE)
