这里放**打进安装包的 hamc**（PyInstaller 打出来的单文件），由 CI 在构建 GUI 包时拷进来。

本地为空是正常的：`tauri.conf.json` 里 `bundle.resources` 写的是 `hamc/*`，
空目录匹配不到文件只会给个警告，不影响开发时的 `cargo run`
——那种情况走 `HAMC` 环境变量或 PATH 上的 hamc。
