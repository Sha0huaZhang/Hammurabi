// Hammurabi for VS Code —— 语法高亮由 TextMate 语法提供，本文件只负责
// 「语法检查」与「预览」两件事，全部通过调用 hamc 完成。
//
// 设计原则：**不在扩展里重写任何判定逻辑**。检查与渲染都交给 hamc，
// 因此编辑器里看到的结果与命令行、CI 完全一致（规范 §7.05）。

const vscode = require('vscode');
const { execFile } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const LANG = 'hammurabi';
// `.hl` 是独立语言（不是借 python）：正文还是 Python，但头两行不是。
// 这样 Pylance 不会去解析它，`%!HL 1.0` 也就不会变成一条假错误；
// 诊断改由 `hamc check` 提供——它认识这个文件头，报的是真问题。
const LAUNCHER_LANG = 'hammurabi-launcher';
const CHECK_LANGS = new Set([LANG, LAUNCHER_LANG]);
const DIAG_SOURCE = 'hammurabi';

/** @type {vscode.DiagnosticCollection} */
let diagnostics;
/** @type {vscode.StatusBarItem} */
let status;
/** @type {vscode.OutputChannel} */
let output;

const checking = new Set();

function cfg() {
  return vscode.workspace.getConfiguration('hammurabi');
}

function hamcPath() {
  return cfg().get('hamcPath') || 'hamc';
}

/**
 * 执行一次 hamc。永不 reject：把失败折叠成 {code, stdout, stderr}，
 * 因为「hamc 不存在」和「文档有问题」需要不同的提示方式。
 */
function runHamc(args) {
  return new Promise((resolve) => {
    execFile(hamcPath(), args, { maxBuffer: 32 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err && err.code === 'ENOENT') {
        resolve({ missing: true, code: -1, stdout, stderr });
        return;
      }
      const code = err && typeof err.code === 'number' ? err.code : err ? 1 : 0;
      resolve({ missing: false, code, stdout, stderr });
    });
  });
}

function reportMissing() {
  const msg = `找不到 hamc（当前设置：${hamcPath()}）。请先安装，或在设置里填 hammurabi.hamcPath。`;
  vscode.window.showErrorMessage(msg, '打开设置').then((pick) => {
    if (pick === '打开设置') {
      vscode.commands.executeCommand('workbench.action.openSettings', 'hammurabi.hamcPath');
    }
  });
}

/**
 * 把当前缓冲区写到临时文件再检查，这样**未保存的编辑**也能立刻得到反馈。
 * 检查只做词法与结构判定，不解析图片/链接的磁盘存在性，因此临时副本是安全的。
 */
function bufferToTemp(doc) {
  const dir = path.join(os.tmpdir(), 'hammurabi-check');
  fs.mkdirSync(dir, { recursive: true });
  const hash = crypto.createHash('sha1').update(doc.uri.toString()).digest('hex').slice(0, 12);
  const ext = path.extname(doc.uri.fsPath) || '.ham';
  const file = path.join(dir, `${hash}${ext}`);
  fs.writeFileSync(file, doc.getText(), 'utf8');
  return file;
}

/** 解析 `路径:行号: error: 消息` 与 `路径: error: 消息`（规范 §7.05）。 */
function parseProblems(text) {
  const out = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = line.match(/^(.*?):(\d+):\s*error:\s*(.*)$/);
    if (m) {
      out.push({ line: Number(m[2]), message: m[3] });
      continue;
    }
    const n = line.match(/^(.*?):\s*error:\s*(.*)$/);
    if (n) out.push({ line: 0, message: n[2] });
  }
  return out;
}

function toDiagnostics(doc, problems) {
  const diags = [];
  for (const p of problems) {
    // hamc 的 1 基行号 → VS Code 的 0 基；行号缺失(0)时标到第 1 行整行
    const idx = p.line > 0 ? Math.min(p.line - 1, Math.max(doc.lineCount - 1, 0)) : 0;
    const line = doc.lineAt(idx);
    diags.push(new vscode.Diagnostic(
      line.range,
      p.message,
      vscode.DiagnosticSeverity.Error
    ));
  }
  return diags;
}

async function checkDocument(doc) {
  if (!doc || !CHECK_LANGS.has(doc.languageId) || doc.uri.scheme !== 'file') return;
  const key = doc.uri.toString();
  if (checking.has(key)) return;
  checking.add(key);
  try {
    const temp = bufferToTemp(doc);
    const r = await runHamc(['check', temp]);
    if (r.missing) {
      reportMissing();
      diagnostics.set(doc.uri, []);
      return;
    }
    if (r.code === 3) {
      vscode.window.showWarningMessage('这个文件要求的 Hammurabi 版本高于本机 hamc 支持的版本。');
    }
    const problems = parseProblems(r.stderr);
    diagnostics.set(doc.uri, toDiagnostics(doc, problems));
    if (problems.length === 0) {
      if (doc.isDirty) status.text = '$(check) Hammurabi（未保存）';
      else status.text = '$(check) Hammurabi';
      status.tooltip = '无问题';
    } else {
      status.text = `$(error) Hammurabi ${problems.length}`;
      status.tooltip = problems
        .map((p) => (p.line ? `${p.line}: ${p.message}` : p.message))
        .join('\n');
    }
    output.appendLine(`[check] ${path.basename(doc.uri.fsPath)} → ${problems.length} 个问题`);
    for (const p of problems) output.appendLine(`  ${p.line}: ${p.message}`);
  } finally {
    checking.delete(key);
  }
}

// MARK: - 预览

class Preview {
  /** @param {vscode.Uri} docUri */
  constructor(docUri) {
    this.docUri = docUri;
    this.panel = vscode.window.createWebviewPanel(
      'hammurabiPreview',
      'Hammurabi 预览',
      vscode.ViewColumn.Beside,
      { enableScripts: false, retainContextWhenHidden: true }
    );
    this.panel.onDidDispose(() => Preview.current = undefined, null, Preview.disposables);
    this.panel.webview.html = '<!doctype html><meta charset=utf-8><body style="font-family:-apple-system;padding:2em;color:#888">渲染中…</body>';
  }

  /** 把渲染结果里的相对路径改写成 webview 可访问的 URI。 */
  rewrite(html) {
    const dir = path.dirname(this.docUri.fsPath);
    const webview = this.panel.webview;
    return html.replace(/(\b(?:src|href))="([^"]+)"/g, (all, attr, url) => {
      if (/^(?:[a-z][a-z0-9+.-]*:|#|\/\/)/i.test(url)) return all;
      let decoded = url;
      try { decoded = decodeURIComponent(url); } catch { /* 保持原样 */ }
      const abs = path.resolve(dir, decoded);
      return `${attr}="${webview.asWebviewUri(vscode.Uri.file(abs))}"`;
    });
  }

  frame(body, cspSource) {
    return `<!doctype html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; img-src ${cspSource} data: https:; style-src ${cspSource} 'unsafe-inline'; media-src ${cspSource}">
<style>html{color-scheme:light dark}</style>
${body}`;
  }

  async render(doc) {
    if (!doc) return;
    const temp = bufferToTemp(doc);
    const r = await runHamc([temp, '--stdout']);
    const csp = this.panel.webview.cspSource;
    if (r.missing) {
      this.panel.webview.html = this.frame(
        '<body style="font-family:-apple-system;padding:2em">找不到 hamc，无法渲染。</body>', csp);
      return;
    }
    if (r.code !== 0) {
      const problems = parseProblems(r.stderr);
      const esc = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
      const body = `<body style="font-family:ui-monospace,-apple-system;padding:1.5em;color:#c33">
        <h3 style="margin:0 0 .6em">渲染失败</h3>
        ${problems.length
          ? problems.map((p) => `<div>${p.line ? `<b>${p.line}</b>　` : ''}${esc(p.message)}</div>`).join('')
          : `<pre style="white-space:pre-wrap">${esc(r.stderr.trim() || '未知错误')}</pre>`}
      </body>`;
      this.panel.webview.html = this.frame(body, csp);
      return;
    }
    this.panel.webview.html = this.frame(this.rewrite(r.stdout), csp);
  }
}

// MARK: - 激活

function activate(context) {
  output = vscode.window.createOutputChannel('Hammurabi');
  diagnostics = vscode.languages.createDiagnosticCollection(LANG);
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  status.command = 'hammurabi.check';
  status.text = '$(check) Hammurabi';
  status.show();

  context.subscriptions.push(output, diagnostics, status);

  const checkActive = () => {
    const doc = vscode.window.activeTextEditor?.document;
    if (doc) checkDocument(doc);
  };

  context.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument((doc) => checkDocument(doc)),
    vscode.workspace.onDidSaveTextDocument((doc) => checkDocument(doc)),
    vscode.workspace.onDidCloseTextDocument((doc) => diagnostics.delete(doc.uri)),
    vscode.window.onDidChangeActiveTextEditor(() => checkActive()),
    vscode.workspace.onDidChangeTextDocument((e) => {
      if (!CHECK_LANGS.has(e.document.languageId)) return;
      if (!cfg().get('checkOnType')) return;
      if (e.document.languageId === LANG) Preview.liveUpdate(e.document);
      // 每次输入都重排定时器：停下来 350ms 才真正检查
      clearTimeout(Preview.checkTimer);
      Preview.checkTimer = setTimeout(() => checkDocument(e.document), 350);
    })
  );

  // 已打开的文档在激活时补检一次
  for (const doc of vscode.workspace.textDocuments) checkDocument(doc);

  context.subscriptions.push(
    vscode.commands.registerCommand('hammurabi.check', checkActive),

    vscode.commands.registerCommand('hammurabi.preview', async () => {
      const doc = vscode.window.activeTextEditor?.document;
      if (!doc || doc.languageId !== LANG) {
        vscode.window.showInformationMessage(
          doc && doc.languageId === LAUNCHER_LANG
            ? '.hl 是脚本，没有排版可预览；它由 hamc 执行（规范 §8）。'
            : '先打开一个 .ham 文件。'
        );
        return;
      }
      if (!Preview.current) Preview.current = new Preview(doc.uri);
      Preview.current.docUri = doc.uri;
      Preview.current.panel.reveal(vscode.ViewColumn.Beside, true);
      await Preview.current.render(doc);
    }),

    vscode.commands.registerCommand('hammurabi.openInBrowser', async () => {
      const doc = vscode.window.activeTextEditor?.document;
      if (!doc || doc.languageId !== LANG) return;
      if (doc.isDirty) await doc.save();
      const r = await runHamc([doc.uri.fsPath, '--open']);
      if (r.missing) reportMissing();
      else if (r.code !== 0) {
        vscode.window.showErrorMessage(parseProblems(r.stderr).map((p) => p.message).join('；') || '渲染失败');
      }
    })
  );

  Preview.disposables = context.subscriptions;
}

Preview.current = undefined;
Preview.checkTimer = undefined;
Preview.disposables = [];
Preview.liveUpdate = (doc) => {
  if (!Preview.current || !cfg().get('previewLiveUpdate')) return;
  if (Preview.current.docUri.toString() !== doc.uri.toString()) return;
  clearTimeout(Preview.renderTimer);
  Preview.renderTimer = setTimeout(() => Preview.current?.render(doc), 250);
};

function deactivate() {
  diagnostics?.dispose();
}

module.exports = { activate, deactivate };
