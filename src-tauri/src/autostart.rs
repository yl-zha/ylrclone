#[cfg(target_os = "linux")]
use std::path::PathBuf;
use std::process::Command;

use tauri::AppHandle;

fn hide_console(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    #[cfg(not(windows))]
    {
        let _ = cmd;
    }
}

#[cfg(windows)]
const RUN_KEY: &str = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";
#[cfg(windows)]
const VALUE_NAME: &str = "ylrclone";

#[cfg(windows)]
fn read_value() -> Option<String> {
    let mut cmd = Command::new("reg");
    cmd.args(["query", RUN_KEY, "/v", VALUE_NAME]);
    hide_console(&mut cmd);
    let output = cmd.output().ok()?;
    if !output.status.success() {
        return None;
    }
    let text = String::from_utf8_lossy(&output.stdout);
    for line in text.lines() {
        if line.contains(VALUE_NAME) && line.contains("REG_SZ") {
            if let Some(index) = line.find("REG_SZ") {
                let value = line[index + "REG_SZ".len()..].trim();
                if !value.is_empty() {
                    return Some(value.to_string());
                }
            }
        }
    }
    None
}

#[cfg(windows)]
pub fn is_enabled(_app: &AppHandle) -> bool {
    read_value().is_some()
}

/// 旧版本的自启项带了 `--hidden` 参数，现在这个参数没用了（启动本来就进托盘）。
/// 顺手把老注册表项里的 `--hidden` 抹掉，省得留个看不懂的死参数。
#[cfg(windows)]
pub fn strip_legacy_hidden_flag(app: &AppHandle) -> bool {
    match read_value() {
        Some(value) if value.contains("--hidden") => {
            // set_enabled 会用当前的 exe 路径重写一遍，正好把 --hidden 冲掉
            let _ = set_enabled(app, true);
            true
        }
        _ => false,
    }
}

#[cfg(windows)]
pub fn set_enabled(_app: &AppHandle, enable: bool) -> Result<bool, String> {
    if enable {
        let exe = std::env::current_exe().map_err(|e| format!("无法定位程序路径：{e}"))?;
        let value = format!("\"{}\"", exe.display());
        let mut cmd = Command::new("reg");
        cmd.args(["add", RUN_KEY, "/v", VALUE_NAME, "/t", "REG_SZ", "/d"])
            .arg(value)
            .arg("/f");
        hide_console(&mut cmd);
        let output = cmd.output().map_err(|e| format!("写入开机自启失败：{e}"))?;
        if !output.status.success() {
            return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
        }
    } else {
        let mut cmd = Command::new("reg");
        cmd.args(["delete", RUN_KEY, "/v", VALUE_NAME, "/f"]);
        hide_console(&mut cmd);
        let _ = cmd.output();
    }
    Ok(enable)
}

#[cfg(target_os = "linux")]
fn desktop_file() -> Option<PathBuf> {
    let home = std::env::var_os("HOME")?;
    Some(PathBuf::from(home).join(".config/autostart/ylrclone.desktop"))
}

#[cfg(target_os = "linux")]
fn desktop_content(exe: &std::path::Path) -> String {
    format!(
        "[Desktop Entry]\nType=Application\nName=ylrclone\nExec=\"{}\"\nX-GNOME-Autostart-enabled=true\n",
        exe.display()
    )
}

#[cfg(target_os = "linux")]
pub fn is_enabled(_app: &AppHandle) -> bool {
    desktop_file().map(|path| path.is_file()).unwrap_or(false)
}

#[cfg(target_os = "linux")]
pub fn set_enabled(_app: &AppHandle, enable: bool) -> Result<bool, String> {
    let Some(path) = desktop_file() else {
        return Err("找不到 HOME 目录".to_string());
    };
    if enable {
        let exe = std::env::current_exe().map_err(|e| format!("无法定位程序路径：{e}"))?;
        if let Some(parent) = path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        std::fs::write(&path, desktop_content(&exe))
            .map_err(|e| format!("写入自启文件失败：{e}"))?;
    } else {
        let _ = std::fs::remove_file(&path);
    }
    Ok(enable)
}

/// Linux 上同理：老的 .desktop 里带 --hidden 的，抹掉。
#[cfg(target_os = "linux")]
pub fn strip_legacy_hidden_flag(_app: &AppHandle) -> bool {
    let Some(path) = desktop_file() else {
        return false;
    };
    let Ok(text) = std::fs::read_to_string(&path) else {
        return false;
    };
    if !text.contains("--hidden") {
        return false;
    }
    let cleaned = text.replace(" --hidden", "").replace("--hidden", "");
    std::fs::write(&path, cleaned).is_ok()
}

#[cfg(target_os = "macos")]
pub fn is_enabled(_app: &AppHandle) -> bool {
    false
}

#[cfg(target_os = "macos")]
pub fn set_enabled(_app: &AppHandle, _enable: bool) -> Result<bool, String> {
    Err("macOS 暂不支持开机自启".to_string())
}

#[cfg(target_os = "macos")]
pub fn strip_legacy_hidden_flag(_app: &AppHandle) -> bool {
    false
}
