//! Saving and opening through the dialogs of the system.
//!
//! The page never learns a path and cannot name one: it hands over the content and a proposed name, and
//! the user chooses the place. The only file that is written without a new dialog is the project that the
//! user opened or saved last.

use std::io::{Read, Write};
use std::sync::Mutex;

use serde::Serialize;
use tauri::{AppHandle, Manager, Runtime};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_fs::{FilePath, FsExt, OpenOptions};

use crate::engine::lock;

/// Larger files are no projects or palettes.
const MAX_OPENED: u64 = 4 << 20;

/// The project file that the user chose last.
#[derive(Default)]
pub struct Current(Mutex<Option<FilePath>>);

#[derive(Serialize)]
pub struct Opened {
    name: String,
    text: String,
}

/// Kinds of files, with the text for the dialog and the ending of the name.
fn kind(ending: &str) -> Option<(&'static str, &'static str)> {
    Some(match ending {
        "cartesian" => ("Cartesian project", "cartesian"),
        "palette" => ("Cartesian palette", "palette"),
        "svg" => ("SVG drawing", "svg"),
        "png" => ("PNG picture", "png"),
        "csv" => ("CSV table", "csv"),
        "txt" => ("Text", "txt"),
        "tex" => ("LaTeX", "tex"),
        _ => return None,
    })
}

/// A proposed name without folders and without characters that some system refuses.
fn plain_name(name: &str, ending: &str) -> String {
    let stem = name.strip_suffix(&format!(".{ending}")).unwrap_or(name);
    let clean: String = stem
        .chars()
        .map(|c| {
            if c.is_control() || "/\\:*?\"<>|".contains(c) {
                ' '
            } else {
                c
            }
        })
        .take(80)
        .collect();
    let clean = clean.trim_matches([' ', '.']);
    format!(
        "{}.{ending}",
        if clean.is_empty() { "Untitled" } else { clean }
    )
}

fn shown_name(path: &FilePath) -> String {
    let text = path.to_string();
    let last = text.rsplit(['/', '\\']).next().unwrap_or_default();
    // Android names files by addresses such as content://…/document/42.
    if text.starts_with("content:") {
        String::new()
    } else {
        last.to_string()
    }
}

fn write<R: Runtime>(app: &AppHandle<R>, path: &FilePath, bytes: &[u8]) -> Result<(), String> {
    let mut options = OpenOptions::new();
    options.write(true).create(true).truncate(true);
    app.fs()
        .open(path.clone(), options)
        .and_then(|mut file| file.write_all(bytes).and_then(|()| file.flush()))
        .map_err(|e| format!("The file could not be written: {e}."))
}

/// Saves `data` (Base64) and returns the name of the file, or nothing if the user closed the dialog. With
/// `again` a project goes into the file that was chosen last, without a dialog.
#[tauri::command]
pub async fn save_file<R: Runtime>(
    app: AppHandle<R>,
    name: String,
    ending: String,
    data: String,
    again: bool,
) -> Result<Option<String>, String> {
    let (label, ending) = kind(&ending).ok_or("This kind of file is not known.")?;
    let bytes = decode(&data).ok_or("The content of the file is damaged.")?;
    let is_project = ending == "cartesian";
    if again && is_project {
        let current = lock(&app.state::<Current>().0).clone();
        if let Some(path) = current {
            write(&app, &path, &bytes)?;
            return Ok(Some(shown_name(&path)));
        }
    }
    let dialog = app
        .dialog()
        .file()
        .set_file_name(plain_name(&name, ending))
        .add_filter(label, &[ending]);
    let chosen = tauri::async_runtime::spawn_blocking(move || dialog.blocking_save_file());
    let Some(path) = chosen.await.map_err(|e| e.to_string())? else {
        return Ok(None);
    };
    write(&app, &path, &bytes)?;
    let shown = shown_name(&path);
    if is_project {
        *lock(&app.state::<Current>().0) = Some(path);
    }
    Ok(Some(shown))
}

/// Lets the user choose a file and returns its name and text, or nothing if the dialog was closed.
#[tauri::command]
pub async fn open_file<R: Runtime>(
    app: AppHandle<R>,
    ending: String,
) -> Result<Option<Opened>, String> {
    let (label, ending) = kind(&ending).ok_or("This kind of file is not known.")?;
    let mut dialog = app.dialog().file();
    // Android and iOS do not know the ending and would offer no file.
    if cfg!(desktop) {
        dialog = dialog
            .add_filter(label, &[ending])
            .add_filter("All files", &["*"]);
    }
    let chosen = tauri::async_runtime::spawn_blocking(move || dialog.blocking_pick_file());
    let Some(path) = chosen.await.map_err(|e| e.to_string())? else {
        return Ok(None);
    };
    let mut options = OpenOptions::new();
    options.read(true);
    let mut bytes = Vec::new();
    app.fs()
        .open(path.clone(), options)
        .and_then(|file| file.take(MAX_OPENED + 1).read_to_end(&mut bytes))
        .map_err(|e| format!("The file could not be read: {e}."))?;
    if bytes.len() as u64 > MAX_OPENED {
        return Err("The file is larger than 4 MB.".into());
    }
    let text = String::from_utf8(bytes).map_err(|_| "The file is not a text file.")?;
    let name = shown_name(&path);
    if ending == "cartesian" {
        *lock(&app.state::<Current>().0) = Some(path);
    }
    Ok(Some(Opened { name, text }))
}

/// Forgets the chosen file, so that a new project cannot overwrite it.
#[tauri::command]
pub fn new_file(current: tauri::State<'_, Current>) {
    *lock(&current.0) = None;
}

fn decode(base64: &str) -> Option<Vec<u8>> {
    let digit = |b: u8| {
        Some(match b {
            b'A'..=b'Z' => b - b'A',
            b'a'..=b'z' => b - b'a' + 26,
            b'0'..=b'9' => b - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            _ => return None,
        } as u32)
    };
    let digits = base64.trim_end_matches('=').as_bytes();
    if digits.len() % 4 == 1 {
        return None;
    }
    let mut out = Vec::with_capacity(digits.len() / 4 * 3 + 2);
    for group in digits.chunks(4) {
        let mut word = 0;
        for &b in group {
            word = word << 6 | digit(b)?;
        }
        word <<= 6 * (4 - group.len());
        out.extend(&word.to_be_bytes()[1..group.len()]);
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base64_is_read() {
        for (text, bytes) in [
            ("", &b""[..]),
            ("Zg==", b"f"),
            ("Zm8=", b"fo"),
            ("Zm9v", b"foo"),
            ("+/8A", &[251, 255, 0]),
        ] {
            assert_eq!(decode(text).as_deref(), Some(bytes));
        }
        assert_eq!((decode("Z"), decode("Zm 9")), (None, None));
    }

    /// The page proposes a name; it must not lead into another folder.
    #[test]
    fn proposed_names_contain_no_folder() {
        for (name, expected) in [
            ("Circle", "Circle.svg"),
            ("Circle.svg", "Circle.svg"),
            ("../../etc/x", "etc x.svg"),
            ("C:\\x", "C  x.svg"),
            ("...", "Untitled.svg"),
        ] {
            assert_eq!(plain_name(name, "svg"), expected);
        }
        assert!(kind("exe").is_none());
    }
}
