// HamPreview —— Hammurabi 的桌面壳（Windows / Linux / macOS）
//
// 这个程序**不解析 .ham，也不渲染 HTML**。它只做四件事：
//   1. 找到 hamc（Python 参考实现）
//   2. 起 `hamc <文件> --serve --port 0 --edit`，从 stderr 里读出它挑的端口
//   3. 开一个窗口指着那个 localhost
//   4. 退出时把子进程收干净
//
// 排版逻辑一律留在 hamc 里——这是 App/Linux/.gitkeep 与 App/Windows/.gitkeep
// 里早就定下的规矩：GUI 只负责"开一个窗口 + 指向 localhost"。
// macOS 那边是 SwiftUI 直接调 HamCore，没有这一层 HTTP，但同样不重写排版。

#![cfg_attr(all(not(debug_assertions), target_os = "windows"), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

/// 等 hamc 报出端口的耐心：正常情况下几百毫秒，冷启动（杀毒软件扫描
/// PyInstaller 的 onefile 解包）可能到几秒，15 秒足够。
const STARTUP_TIMEOUT: Duration = Duration::from_secs(15);

fn main() {
    let server: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    #[cfg(unix)]
    install_signal_handlers(server.clone());

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        // 提示页上的「选择文件…」按钮通过 IPC 调 `pick_document`；命令要拿到
        // 子进程句柄，才能把旧服务收干净后换文档。
        .manage(ServerHandle(server.clone()))
        .invoke_handler(tauri::generate_handler![pick_document])
        .setup({
            let server = server.clone();
            move |app| {
                // `--version` 只为自动冒烟存在：安装包能不能用，CI 需要一条
                // 不需要真开窗口就能判定的依据——顺带把"找到的 hamc 是哪个"
                // 一起打出来，资源没打进包时一眼就能看见。
                if std::env::args().any(|a| a == "--version" || a == "-V") {
                    // 找不到资源时最容易被误判成"打包没把 hamc 塞进去"，
                    // 所以把资源目录本身也报出来：路径对不对一看就知道。
                    match app
                        .handle()
                        .path()
                        .resolve("hamc", tauri::path::BaseDirectory::Resource)
                    {
                        Ok(d) => println!("resources: {} (dir={})", d.display(), d.is_dir()),
                        Err(e) => println!("resources: <{e}>"),
                    }
                    let hamc = find_hamc(app.handle());
                    println!("HamPreview {}", env!("CARGO_PKG_VERSION"));
                    println!(
                        "hamc: {} ({})",
                        hamc.display(),
                        if hamc.is_file() { "found" } else { "missing" }
                    );
                    std::process::exit(0);
                }

                // 双击图标启动时没有 argv 文件，`hamc --serve` 会因为缺文件参数
                // 立刻退出来，壳只能干等 15 秒再报错——这不是用户的问题，是壳
                // 该处理的情况：开一页提示，等 Open 事件或拖拽送文件进来。
                let source = source_path();
                start_or_prompt(app, &server, source.as_deref())
            }
        })
        .build(tauri::generate_context!())
        .expect("Tauri 初始化失败");

    app.run(move |handle, event| {
        // `RunEvent::Opened` 只有 macOS / iOS 有：这两个平台把"双击文件"
        // 做成 Apple Event，文件不经过 argv。不处理的话双击 .ham 只会看到空窗口。
        #[cfg(any(target_os = "macos", target_os = "ios"))]
        if let RunEvent::Opened { urls } = &event {
            if let Some(path) = first_file_path(urls) {
                if let Err(msg) = open_document(handle, &server, &path) {
                    let _ = show_message(handle, "HamPreview — 启动失败", &msg, true);
                }
            }
        }
        #[cfg(not(any(target_os = "macos", target_os = "ios")))]
        let _ = &handle;

        if let RunEvent::Exit = event {
            if let Some(mut child) = server.lock().unwrap().take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    });
}

/// 让 `pick_document` 拿到正在跑的 hamc 子进程。
struct ServerHandle(Arc<Mutex<Option<Child>>>);

/// 双击图标启动时那个「选择文件…」按钮的后端。
///
/// 用 `async fn`：Tauri 的阻塞式原生弹窗**不能**在主线程上调（macOS 上会死锁），
/// 而 async 命令跑在工作线程里，所以这里可以安全地用 `blocking_pick_file`。
#[tauri::command]
async fn pick_document(
    app: tauri::AppHandle,
    shell: tauri::State<'_, ServerHandle>,
) -> Result<(), String> {
    use tauri_plugin_dialog::DialogExt;

    let picked = app
        .dialog()
        .file()
        .set_title("打开 Hammurabi 文档")
        .add_filter("Hammurabi 文档", &["ham"])
        .blocking_pick_file();

    // 用户点取消：什么都不做，提示页留着让他再点一次
    let Some(file) = picked else { return Ok(()) };
    let path = file.into_path().map_err(|e| e.to_string())?;
    open_document(&app, &shell.0, &path.to_string_lossy())
}

/// 外部信号也要把子进程带走。
///
/// 光靠 `RunEvent::Exit` 只覆盖"关窗口 / Cmd+Q"这类正常退出：从终端里
/// Ctrl-C 或者被 kill 掉时，Tauri 收不到那个事件，Python 服务器会变成孤儿
/// ——本机实测过，SIGTERM 之后 `hamc --serve` 还挂在端口上。
///
/// 处理函数里只能置标志位：信号上下文不允许分配、加锁、开进程。
/// 真正的清理交给一个普通线程。
#[cfg(unix)]
fn install_signal_handlers(server: Arc<Mutex<Option<Child>>>) {
    use std::sync::atomic::{AtomicBool, Ordering};
    static HIT: AtomicBool = AtomicBool::new(false);

    extern "C" fn on_signal(_sig: libc::c_int) {
        HIT.store(true, Ordering::SeqCst);
    }

    unsafe {
        // 先转成 *const () 再转整数：函数项直接 as 整数要走双跳，否则 2024 版
        // 会报 "direct cast of function item into an integer"。
        let handler = on_signal as *const () as libc::sighandler_t;
        libc::signal(libc::SIGTERM, handler);
        libc::signal(libc::SIGINT, handler);
        // 终端挂断也别留下孤儿
        libc::signal(libc::SIGHUP, handler);
    }

    std::thread::spawn(move || loop {
        std::thread::sleep(Duration::from_millis(100));
        if HIT.load(Ordering::SeqCst) {
            if let Some(mut child) = server.lock().unwrap().take() {
                let _ = child.kill();
                let _ = child.wait();
            }
            std::process::exit(0);
        }
    });
}

/// 起预览服务器，返回它的 URL 与子进程句柄。
fn start_preview(
    app: &tauri::AppHandle,
    source: Option<&str>,
) -> Result<(String, Child), String> {
    let hamc = find_hamc(app);

    let mut cmd = Command::new(&hamc);
    cmd.args(["--serve", "--port", "0", "--edit"]);
    if let Some(src) = source {
        cmd.arg(src);
    }
    let mut child = cmd
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| {
            format!(
                "找不到或无法运行 hamc：{}\n\n{}\n\n请把 hamc（Windows 上是 Hammurabi.exe）放在本程序旁边，\n或用环境变量 HAMC 指向它。",
                hamc.display(),
                e
            )
        })?;

    let stderr = child
        .stderr
        .take()
        .ok_or_else(|| "拿不到 hamc 的 stderr".to_string())?;
    let (tx, rx) = mpsc::channel::<String>();
    let debug = std::env::var("HAMMURABI_DEBUG").ok().as_deref() == Some("1");

    std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            if debug {
                eprintln!("[hamc] {line}");
            }
            if let Some(url) = extract_url(&line) {
                let _ = tx.send(url);
            }
        }
    });

    match rx.recv_timeout(STARTUP_TIMEOUT) {
        Ok(url) => Ok((url, child)),
        Err(_) => {
            let _ = child.kill();
            Err(format!(
                "等 {} 秒也没等到 hamc 报出端口。\n\n命令：{} --serve --port 0 --edit {}\n\n设 HAMMURABI_DEBUG=1 再跑一次可以看到 hamc 的全部输出。",
                STARTUP_TIMEOUT.as_secs(),
                hamc.display(),
                source.unwrap_or("<未指定文件>")
            ))
        }
    }
}

/// 有文件就开文档；没有就开一页提示，等 Open 事件或拖拽把文件送进来。
fn start_or_prompt(
    app: &tauri::App,
    server: &Arc<Mutex<Option<Child>>>,
    source: Option<&str>,
) -> Result<(), Box<dyn std::error::Error>> {
    match source {
        Some(src) => {
            if let Err(msg) = open_document(app.handle(), server, src) {
                show_message(app.handle(), "HamPreview — 启动失败", &msg, true)?;
            }
        }
        None => {
            // 双启动竞态：双击文件时 macOS 的 Open 事件可能先到，`open_document`
            // 已经把文档窗口建好了；setup 随后跑到这里，若再建一页提示就会把它
            // 盖掉（实测：正文还在，标题却变成"请打开文档"）。已经有窗口就什么都不做。
            if app.get_webview_window("main").is_some() {
                return Ok(());
            }
            let win = show_message(
                app.handle(),
                "HamPreview — 请打开文档",
                "没有指定文档。\n\n双击任意 .ham 文件，或在文件上右键 →「打开方式」→ HamPreview；\n也可以直接把文件拖进这个窗口。",
                false,
            )?;
            register_drop(win, server.clone());
        }
    }
    Ok(())
}

/// 起服务并把窗口指向它；旧的服务先收干净。
fn open_document(
    app: &tauri::AppHandle,
    server: &Arc<Mutex<Option<Child>>>,
    source: &str,
) -> Result<(), String> {
    let (raw, child) = start_preview(app, Some(source))?;
    if let Some(mut old) = server.lock().unwrap().replace(child) {
        let _ = old.kill();
        let _ = old.wait();
    }
    let url = tauri::Url::parse(&raw).map_err(|e| format!("hamc 报出的地址无法解析：{raw}（{e}）"))?;

    // 换文档时**关掉旧窗口、新建一个**，而不是 `navigate`。
    // 实测：把用 `WebviewUrl::App("error.html")` 建出来的提示窗口 navigate 到
    // http://127.0.0.1:<port> 会静默失败——hamc 已经在跑、窗口里还是那页提示，
    // 没有任何错误。新建窗口没有这条限制（启动时带文件就是新建的，一直正常）。
    // 打字机式的重建只在这一刻发生一次，代价可以接受。
    if let Some(old) = app.get_webview_window("main") {
        let _ = old.destroy();
    }
    WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
        .title("HamPreview")
        .inner_size(1200.0, 800.0)
        .min_inner_size(640.0, 460.0)
        .build()
        .map_err(|e| format!("无法创建窗口：{e}"))?;
    Ok(())
}

/// 双击启动时没有终端可看，错误与提示必须落在窗口里。
fn show_message(
    app: &tauri::AppHandle,
    title: &str,
    msg: &str,
    danger: bool,
) -> Result<tauri::WebviewWindow, Box<dyn std::error::Error>> {
    let win = match app.get_webview_window("main") {
        Some(w) => w,
        None => WebviewWindowBuilder::new(
            app,
            "main",
            // 不是 index.html：那一页是**被服务器喂数据**的编辑器，
            // 在壳自己的 origin 上会拿不到 /__src。提示页单独一份。
            WebviewUrl::App("error.html".into()),
        )
        .title(title)
        .inner_size(720.0, 380.0)
        .min_inner_size(480.0, 260.0)
        .build()?,
    };
    let _ = win.set_title(title);
    // 出错时把「选择文件…」收掉：既然是 hamc 起不来，再选一个文件也还是起不来，
    // 留着按钮只会让人多点几次。只有"没有文档"那种提示才保留它。
    let js = format!(
        "var m = document.getElementById('msg'); m.textContent = {}; m.style.color = {}; if ({hide}) {{ if (window.__hideActions) window.__hideActions(); }}",
        serde_json_string(msg),
        if danger { "'#a00'" } else { "'#333'" },
        hide = if danger { "true" } else { "false" }
    );
    let _ = win.eval(&js);
    Ok(win)
}

/// 没有文件时的兜底：把 .ham 拖进窗口也能打开。
fn register_drop(win: tauri::WebviewWindow, server: Arc<Mutex<Option<Child>>>) {
    let handle = win.clone();
    win.on_window_event(move |event| {
        if let tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) = event {
            let picked = paths.iter().find(|p| {
                p.extension()
                    .map(|e| e.eq_ignore_ascii_case("ham"))
                    .unwrap_or(false)
            });
            if let Some(p) = picked {
                if let Err(msg) =
                    open_document(handle.app_handle(), &server, &p.to_string_lossy())
                {
                    let js = format!(
                        "document.getElementById('msg').textContent = {};",
                        serde_json_string(&msg)
                    );
                    let _ = handle.eval(&js);
                }
            }
        }
    });
}

/// Open 事件给的是 `file://` URL；取第一个能转成本地路径的。
/// 只有 macOS / iOS 会派发这个事件。
#[cfg(any(target_os = "macos", target_os = "ios"))]
fn first_file_path(urls: &[tauri::Url]) -> Option<String> {
    urls.iter()
        .filter_map(|u| u.to_file_path().ok())
        .map(|p| p.to_string_lossy().into_owned())
        .next()
}

/// 从 hamc 的 stderr 里抠出 `http://127.0.0.1:端口/`。
///
/// hamc 那一行前面还有本地化的前缀（"预览（可编辑）：" / "serving (editable):"），
/// 所以不按前缀匹配，只认 URL 本身——这样再多语言也不会失配。
fn extract_url(line: &str) -> Option<String> {
    let start = line.find("http://127.0.0.1:")?;
    let rest = &line[start..];
    let end = rest
        .find(|c: char| c.is_whitespace() || c == '　')
        .unwrap_or(rest.len());
    let url = &rest[..end];
    // 端口必须真的是数字，否则可能是别的东西印出来的 URL
    let port = url.trim_start_matches("http://127.0.0.1:").trim_end_matches('/');
    if port.parse::<u16>().is_ok() {
        Some(format!("http://127.0.0.1:{port}/"))
    } else {
        None
    }
}

/// 要预览的文件：命令行第一个不带 `-` 的参数。
fn source_path() -> Option<String> {
    let mut args = std::env::args().skip(1);
    args.find(|a| !a.starts_with('-'))
}

/// 找 hamc。顺序：`HAMC` 环境变量 → 包内 resources → 自己旁边 → PATH。
///
/// 「包内」这一档是给安装包用的：CI 把 PyInstaller 打出来的 hamc 放进
/// `src-tauri/hamc/`，Tauri 会把它当 resource 塞进包里（Linux 在 /usr/lib、
/// Windows 在 exe 同级）。用户装完不该还需要自己装一份 Python。
/// `resource_dir()` 在 macOS 上直接 exec `.app/Contents/MacOS/<exe>` 时会报
/// `unknown path`（不是通过 LaunchServices 启动时拿不到 bundle 路径），
/// 于是包内资源这一档整体失效，最后落到 PATH 上的某个旧 hamc。
/// 这里退一步自己算：`Contents/MacOS/x` 的上一级的 `Resources`。
fn resource_dir_from_exe() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let macos = exe.parent()?;
    if macos.file_name()? == "MacOS" {
        let res = macos.parent()?.join("Resources");
        if res.is_dir() {
            return Some(res);
        }
    }
    None
}

fn find_hamc(app: &tauri::AppHandle) -> PathBuf {
    if let Ok(p) = std::env::var("HAMC") {
        if !p.trim().is_empty() {
            return PathBuf::from(p);
        }
    }

    let names: [&str; 4] = ["hamc.exe", "hamc", "Hammurabi.exe", "Hammurabi"];

    let mut search_dirs: Vec<PathBuf> = Vec::new();
    if let Ok(dir) = app.path().resolve("hamc", tauri::path::BaseDirectory::Resource) {
        search_dirs.push(dir);
    }
    if let Some(res) = resource_dir_from_exe() {
        let dir = res.join("hamc");
        if !search_dirs.contains(&dir) {
            search_dirs.push(dir);
        }
    }

    for dir in &search_dirs {
        for name in names {
            let cand = dir.join(name);
            if cand.is_file() {
                return cand;
            }
        }
    }

    if let Some(dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(PathBuf::from)) {
        for name in names {
            let cand = dir.join(name);
            if cand.is_file() {
                return cand;
            }
        }
    }

    if let Ok(path) = std::env::var("PATH") {
        for dir in std::env::split_paths(&path) {
            for name in names {
                let cand = dir.join(name);
                if cand.is_file() {
                    return cand;
                }
            }
        }
    }

    // 交给 spawn 去报错，错误文案里会带上这个路径
    PathBuf::from(names[1])
}

/// 把字符串包成 JSON 字面量，好安全地塞进 eval 的 JS 里。
fn serde_json_string(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_url_with_localized_prefix() {
        assert_eq!(
            extract_url("预览（可编辑）：http://127.0.0.1:8712/"),
            Some("http://127.0.0.1:8712/".into())
        );
        assert_eq!(
            extract_url("serving (editable): http://127.0.0.1:52311/"),
            Some("http://127.0.0.1:52311/".into())
        );
    }

    #[test]
    fn ignores_lines_without_a_real_port() {
        assert_eq!(extract_url("改文件会自动刷新；Ctrl-C 停止"), None);
        assert_eq!(extract_url("http://127.0.0.1:abc/"), None);
        assert_eq!(extract_url("https://127.0.0.1:80/"), None);
    }

    #[test]
    fn escapes_for_js() {
        assert_eq!(serde_json_string("a\"b\\c\nd"), "\"a\\\"b\\\\c\\nd\"");
    }
}
