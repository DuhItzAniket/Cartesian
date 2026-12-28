//! The application: a window with the page, the engine behind `compute`, `progress` and `cancel`, and files behind
//! the dialogs of the system.

use std::sync::Arc;

mod engine;
mod files;
mod look;

/// The picture of the window and in the task bar while the application runs. The icon in the menus of the
/// system belongs to the installed files and does not change.
#[cfg(desktop)]
#[tauri::command]
fn set_logo(window: tauri::WebviewWindow, light: bool) -> Result<(), String> {
    let icon = if light {
        tauri::include_image!("icons/window-light.png")
    } else {
        tauri::include_image!("icons/128x128.png")
    };
    window.set_icon(icon).map_err(|e| e.to_string())
}

#[cfg(not(desktop))]
#[tauri::command]
fn set_logo(light: bool) {
    let _ = light;
}

/// The page may only show itself. The content security policy already forbids it to load anything
/// from the network; this forbids it to leave.
fn is_own_page(url: &tauri::Url) -> bool {
    let own = url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost");
    own || (cfg!(dev) && url.host_str() == Some("localhost"))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let stay = tauri::plugin::Builder::<tauri::Wry>::new("stay")
        .on_navigation(|_, url| is_own_page(url))
        .build();
    tauri::Builder::default()
        .plugin(stay)
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(Arc::new(engine::Jobs::default()))
        .manage(files::Current::default())
        .manage(look::Shown::default())
        .setup(|app| {
            look::remember_system(app.handle());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            engine::compute,
            engine::cancel,
            engine::progress,
            files::save_files,
            files::save_project,
            files::open_file,
            files::accept_file,
            files::forget_files,
            look::set_look,
            look::leave,
            set_logo
        ])
        .run(tauri::generate_context!())
        .expect("the window could not be opened");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_own_page_may_be_shown() {
        for (url, expected) in [
            ("tauri://localhost", true),
            ("http://tauri.localhost/index.html", true),
            ("https://example.org/", false),
            ("https://tauri.localhost.example.org/", false),
            ("file:///etc/hosts", false),
        ] {
            assert_eq!(is_own_page(&url.parse().unwrap()), expected, "{url}");
        }
    }
}
