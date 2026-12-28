//! The parts of the window that belong to the system: title bar, clock, symbols and navigation bar. They have
//! to be readable beside a page whose colours need not be those of the system.

use std::sync::Mutex;
#[cfg(desktop)]
use std::sync::atomic::{AtomicBool, Ordering};

use serde::Deserialize;
#[cfg(desktop)]
use tauri::Manager;
use tauri::{AppHandle, Runtime, WebviewWindow};

use crate::engine::lock;

/// The choice in the settings of the application.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    #[default]
    System,
    Light,
    Dark,
}

/// The mode that the window has. A window that was never told anything follows the system.
#[derive(Default)]
pub struct Shown {
    mode: Mutex<Mode>,
    /// See [`remember_system`].
    #[cfg(desktop)]
    dark_by_file: AtomicBool,
}

/// Linux, before the page says anything: a desktop without a portal for settings can still be dark by a file of
/// GTK. The window starts dark then, but giving it back to the system later would make it light, because Tauri asks
/// only the portal. So this case is remembered.
#[cfg(target_os = "linux")]
pub fn remember_system<R: Runtime>(app: &AppHandle<R>) {
    use gtk::prelude::GtkSettingsExt;

    let dark = gtk::Settings::default().is_some_and(|s| s.is_gtk_application_prefer_dark_theme());
    // Tauri's answer comes from the portal, and is light without one.
    let portal = app.webview_windows().values().next().map(|w| w.theme());
    if dark && !matches!(portal, Some(Ok(tauri::Theme::Dark))) {
        app.state::<Shown>()
            .dark_by_file
            .store(true, Ordering::Relaxed);
    }
}

#[cfg(not(target_os = "linux"))]
pub fn remember_system<R: Runtime>(_app: &AppHandle<R>) {}

/// The page says how it looks: the choice of the user, whether that is dark at the moment, and the colour
/// (`#rrggbb`) next to the bars of the system.
#[tauri::command]
pub fn set_look<R: Runtime>(
    window: WebviewWindow<R>,
    shown: tauri::State<'_, Shown>,
    mode: Mode,
    dark: bool,
    ground: String,
) -> Result<(), String> {
    let ground = opaque(&ground).ok_or("The colour is not of the form #rrggbb.")?;
    let changed = std::mem::replace(&mut *lock(&shown.mode), mode) != mode;
    apply(&window, mode, changed, dark, ground).map_err(|e| e.to_string())
}

/// `#rrggbb` as the number that Android uses for an opaque colour.
fn opaque(colour: &str) -> Option<i32> {
    let digits = colour.strip_prefix('#').filter(|d| d.len() == 6)?;
    if !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let rgb = u32::from_str_radix(digits, 16).ok()?;
    Some((0xff00_0000 | rgb) as i32)
}

/// Computers: the title bar. The web view learns the choice as well, which changes nothing, because the page
/// follows the system only if the window does.
#[cfg(desktop)]
fn apply<R: Runtime>(
    window: &WebviewWindow<R>,
    mode: Mode,
    changed: bool,
    _dark: bool,
    _ground: i32,
) -> tauri::Result<()> {
    if !changed {
        return Ok(());
    }
    let dark_by_file = window.state::<Shown>().dark_by_file.load(Ordering::Relaxed);
    window.set_theme(match mode {
        Mode::System if dark_by_file => Some(tauri::Theme::Dark),
        Mode::System => None,
        Mode::Light => Some(tauri::Theme::Light),
        Mode::Dark => Some(tauri::Theme::Dark),
    })
}

/// Android: `MainActivity`, which app/scripts/android-prepare.mjs writes, colours clock, symbols and bars.
#[cfg(target_os = "android")]
fn apply<R: Runtime>(
    window: &WebviewWindow<R>,
    _mode: Mode,
    _changed: bool,
    dark: bool,
    ground: i32,
) -> tauri::Result<()> {
    window.with_webview(move |webview| {
        webview.jni_handle().exec(move |env, activity, _| {
            let values = [dark.into(), ground.into()];
            if env
                .call_method(activity, "showLook", "(ZI)V", &values)
                .is_err()
            {
                // Without this, the exception would end the application at the next call.
                let _ = env.exception_clear();
            }
        });
    })
}

/// Android, Back with nothing open: the application goes into the background and keeps its work.
#[tauri::command]
#[cfg_attr(not(target_os = "android"), allow(unused_variables))]
pub fn leave<R: Runtime>(window: WebviewWindow<R>) -> Result<(), String> {
    #[cfg(target_os = "android")]
    window
        .with_webview(|webview| {
            webview.jni_handle().exec(|env, activity, _| {
                if env.call_method(activity, "leave", "()V", &[]).is_err() {
                    let _ = env.exception_clear();
                }
            });
        })
        .map_err(|e| e.to_string())?;
    Ok(())
}

/// iOS: the clock takes the colour that fits the style of the window. 0 follows the system, 1 is light, 2 dark
/// (`UIUserInterfaceStyle`).
#[cfg(target_os = "ios")]
fn apply<R: Runtime>(
    window: &WebviewWindow<R>,
    mode: Mode,
    changed: bool,
    _dark: bool,
    _ground: i32,
) -> tauri::Result<()> {
    use objc2::{msg_send, runtime::AnyObject};

    if !changed {
        return Ok(());
    }
    let style: isize = match mode {
        Mode::System => 0,
        Mode::Light => 1,
        Mode::Dark => 2,
    };
    window.with_webview(move |webview| {
        // SAFETY: Tauri runs this on the main thread with the living web view. `window` and
        // `setOverrideUserInterfaceStyle:` exist on every UIView and UIWindow since iOS 13.
        unsafe {
            let view: *mut AnyObject = webview.inner().cast();
            let window: *mut AnyObject = msg_send![view, window];
            if !window.is_null() {
                let _: () = msg_send![window, setOverrideUserInterfaceStyle: style];
            }
        }
    })
}

#[cfg(test)]
mod tests {
    use serde::de::IntoDeserializer;
    use serde::de::value::{Error, StrDeserializer};

    use super::*;

    #[test]
    fn colours_are_read_and_nothing_else() {
        assert_eq!(opaque("#f1f4f2"), Some(0xfff1_f4f2_u32 as i32));
        assert_eq!(opaque("#000000"), Some(0xff00_0000_u32 as i32));
        for wrong in [
            "",
            "f1f4f2",
            "#f1f4f",
            "#f1f4f2a",
            "#+1f4f2",
            "#\u{e9}\u{e9}\u{e9}",
            "red",
        ] {
            assert_eq!(opaque(wrong), None, "{wrong}");
        }
    }

    #[test]
    fn modes_have_the_names_of_the_settings() {
        for (name, mode) in [
            ("system", Mode::System),
            ("light", Mode::Light),
            ("dark", Mode::Dark),
        ] {
            let read: StrDeserializer<'_, Error> = name.into_deserializer();
            assert_eq!(Mode::deserialize(read), Ok(mode));
        }
    }
}
