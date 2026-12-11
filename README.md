# Hammurabi

> A typesetting-grade plain-text document format for programmers: write
> PDF-quality layouts as text, stay precisely controllable by AI agents,
> extend and simplify Markdown.

**English** · [简体中文](./README.zh-Hans.md) · [this file as `.ham`](./README.ham)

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

## Installing `hamc`

**Prebuilt binaries** (recommended): grab one from
[Releases](https://github.com/Sha0huaZhang/Hammurabi/releases/latest) and put
`bin/hamc` on your `PATH`.

| Package | Platform | Notes |
| --- | --- | --- |
| `Hammurabi-macOS-arm64.tar.gz` | Apple Silicon, macOS ≥ 12.0 | Swift build, ships `lib/ham.py` (needed by `.hl`) |
| `Hammurabi-macOS-amd64.tar.gz` | Intel, macOS ≥ 12.0 | same |
| `Hammurabi-Linux-amd64` | Linux x86_64 | single file, no extension, `chmod +x` and run |
| `Hammurabi.exe` | Windows x64 | single file, double-click |
| `Hammurabi-Linux-<arch>-onedir.tar.gz`<br>`Hammurabi-Windows-amd64-onedir.zip` | same | **~3x faster startup** (113 ms vs 385 ms); only needed if you use the editor and find diagnostics slow |
| `Hammurabi-Source.tar.gz` | anything with python3 | source + launcher wrapper, 165 KB; **the only build with `--serve` / `--edit`**, ships `bin/hamc` (POSIX) and `bin/hamc.cmd` (Windows) |
| `Hammurabi.vsix` | VS Code extension | not a command-line tool |

**From source** (needs macOS and a Swift toolchain):

```sh
./tools/install-swift.sh          # → ~/.local/bin/hamc
./tools/install-swift.sh --help   # PREFIX usage is documented in the script
```

On other platforms use the Python build; it is standard library only — see
"Python reference implementation" below.

## Usage

```sh
hamc doc.ham                 # in a terminal → render and open in a browser
hamc doc.ham -o out.html     # write a file, then print how to view it
hamc doc.ham --open          # render and open in a browser
hamc doc.ham --stdout        # write HTML to stdout
hamc doc.ham --plain         # disable syntax highlighting
hamc doc.ham --serve         # local server that reloads as you edit
hamc doc.ham --serve --edit  # ...and you can edit in the page, Cmd-S to save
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
| `--serve` | — | serve a local live preview — **Python build only** |
| `--edit` | — | with `--serve`: edit in the page, `Cmd-S` writes back (read-only by default) |
| `--port PORT`<br>`--port=PORT` | `0`–`65535` | with `--serve`; defaults to `8712`, `0` picks any free port |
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
- `--serve` does its own display, so it rejects `-o` / `--stdout` (exit code 2);
  `--open` is still meaningful — start the server and open a browser with it.
- `--port` / `--edit` on their own are usage errors; they only mean something under `--serve`.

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
| Swift (reference) | `cli/swift/` → `hamc` | rendering, checking, running `.hl` |
| Python (second) | `cli/python/hammc/` + `cli/python/hamc.py` | full CLI parity, including `.hl`; standard library only |

Both produce **byte-identical body HTML** (the Swift build adds syntax-highlight
colours on top). A script guards that invariant, and also compares CLI
behaviour — exit code, stdout and stderr — across 44 cases in both languages:

```sh
python3 cli/crosscheck.py
python3 cli/crosscheck.py --cli-only
```

### Where things go

| Directory | What lives there | In git? |
| --- | --- | --- |
| `build/` | build intermediates — `hamc-<arch>`, `pyinstaller/` | only `.gitkeep` |
| `dist/` | release artifacts — `Hammurabi-*`, `SHA256SUMS` | no |

Deleting `build/` is always safe: everything inside can be regenerated. The one
dependency is `./tools/release.sh --no-build`, which reuses the Swift binaries
from there instead of recompiling.


## Editor support

[`tools/vscode/`](tools/vscode/) is a VS Code extension shipped in this repo:
syntax highlighting, diagnostics (errors land in the Problems panel on the right
line) and a live preview pane.

```sh
# for development: link it into the extensions directory
ln -s "$PWD/tools/vscode" ~/.vscode/extensions/hammurabi-0.2.0

# for sharing: build a .vsix so others do not need to clone the repo
cd tools/vscode && npx @vscode/vsce package --no-dependencies
code --install-extension hammurabi-0.2.0.vsix
```

See [tools/vscode/README.md](tools/vscode/README.md) for details.

## Local preview

### Live preview: `hamc --serve`

```sh
hamc doc.ham --serve                 # http://127.0.0.1:8712/
hamc doc.ham --serve --port 9000
```

The browser is only a **view layer**: every request re-renders through the same
renderer, so there is no third parser to keep in sync. The page asks
`/__mtime` twice a second and reloads — restoring scroll position — as soon as
the source changes. If you break the syntax mid-edit, the page shows the error
and recovers by itself once you fix it.

Relative paths just work: images and stylesheets are served straight out of the
source file's directory, so there is no need to rewrite them to absolute
`file://` paths the way "write a temp HTML file, then open it" requires.

It binds to `127.0.0.1` only and validates the `Host` header (DNS rebinding).

### Editing in the page: `--serve --edit`

```sh
hamc doc.ham --serve --edit
```

Source on the left (with line numbers), preview in an iframe on the right.
`Cmd-S` (or `Ctrl-S`) writes the file back and the preview follows immediately.

- **Read-only by default** — without `--edit` there is no write endpoint at all.
- Saves use an **optimistic lock**: the page remembers the `mtime` it loaded, and
  if the file changed underneath it the server returns 409 and asks whether to
  overwrite or reload.
- **Exact bytes are written back** — no newline or whitespace normalisation
  (§6.3: spaces are content). A CRLF source is flagged in the page, because
  saving it will produce LF.
- Only `application/json` is accepted, and `Origin` is checked — the cheapest
  CSRF barrier available.
- **No syntax highlighting** — a plain textarea, zero front-end dependencies. Use
  the VS Code extension for highlighting.

The write path is deliberately narrow: `.hl` scripts cannot be served, non-UTF-8
files get no `/__src`, and a single save is capped at 8 MB.

### One-shot static HTML

```sh
hamc doc.ham -o /tmp/doc.html && open /tmp/doc.html
```

### Desktop shell (Windows / Linux / macOS, optional)

```sh
cd App/Desktop/src-tauri && cargo build --release
./target/release/hammurabi-desktop doc.ham
```

A Tauri window pointed at the localhost that `hamc --serve --edit` serves. **The
shell contains no layout code**: it finds hamc, starts the server, reads the port,
opens a window, and reaps the child on exit.

The UI itself is one HTML/CSS/JS set in `App/Desktop/ui/`, shared by all three
platforms — so a UI change happens in exactly one place. It adds **double-click to
view** plus a real window and file association over `--serve`; what it costs is
zero-dependency startup (it needs `hamc`, which on macOS means the Python one).

`--serve` remains the main path; the shell is an optional nicety.

## Hammurabi Launcher (`.hl`)

The body of a `.hl` file is plain **Python** — no new syntax is invented; after
the two header lines comes ordinary Python source:

```ham
#!/usr/bin/env hamc
%!HL 0.2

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
| Systems | `c` `cpp`(`c++` `cc` `cxx`) `objective-c`(`objc`) `rust` `go` `haskell` `elixir` |
| C-family files | `h` `hh` `h++` `hpp` `hxx` (headers) `m` `mm` (Objective-C/C++) |
| Scripting | `perl`(`pl` `pm` `t`, POD comments included) `sh` `bash` `zsh` `shell` `console` |
| Data | `json` `yaml`(`yml`) `toml` `sql` |

A leading dot is ignored, so ` ```.h ` and ` ```h ` are the same thing — you can
write the info string as the file extension when that reads more naturally.

## Licence

[Apache-2.0](LICENSE)
