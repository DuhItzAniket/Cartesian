//! Saving and opening through the dialogs of the system.
//!
//! The page never learns a path and cannot name one: it hands over the content and a proposed name, and
//! the user chooses the place. The only file that is written without a new dialog is the project that the
//! user saved last, or opened last and that the page could read.

use std::io::{Read, Write};
use std::path::Path;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering};

use serde::Serialize;
use tauri::{AppHandle, Manager, Runtime, WebviewWindow};
use tauri_plugin_dialog::{DialogExt, FileDialogBuilder};
use tauri_plugin_fs::{FilePath, FsExt, OpenOptions};

use crate::engine::lock;

/// Larger files are no projects or palettes.
const MAX_OPENED: u64 = 4 << 20;

/// The file of the project in the window.
#[derive(Default)]
pub struct Current {
    path: Mutex<Option<FilePath>>,
    /// A file that was read, until the page says whether it holds a project. Until then the former file
    /// stays the current one, so that saving cannot destroy a file that was refused.
    offered: Mutex<Option<FilePath>>,
    /// A dialog of the system is open.
    asking: AtomicBool,
}

impl Current {
    fn choose(&self, path: Option<FilePath>) {
        *lock(&self.offered) = None;
        *lock(&self.path) = path;
    }

    fn offer(&self, path: FilePath) {
        *lock(&self.offered) = Some(path);
    }

    fn accept(&self) {
        if let Some(path) = lock(&self.offered).take() {
            *lock(&self.path) = Some(path);
        }
    }

    fn path(&self) -> Option<FilePath> {
        lock(&self.path).clone()
    }

    /// Permission to open one dialog; the next one has to wait until it is dropped.
    fn ask(&self) -> Result<Asking<'_>, String> {
        if self.asking.swap(true, Ordering::Relaxed) {
            return Err("A dialog for files is already open.".into());
        }
        Ok(Asking(self))
    }
}

struct Asking<'a>(&'a Current);

impl Drop for Asking<'_> {
    fn drop(&mut self) {
        self.0.asking.store(false, Ordering::Relaxed);
    }
}

/// A dialog that belongs to the window: it stays above it, and the window takes no input meanwhile.
fn dialog<R: Runtime>(window: &WebviewWindow<R>) -> FileDialogBuilder<R> {
    let dialog = window.dialog().file();
    #[cfg(desktop)]
    let dialog = dialog.set_parent(window);
    dialog
}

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
        "stl" => ("STL shape", "stl"),
        "obj" => ("OBJ shape", "obj"),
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
    let done = match path.as_path() {
        Some(path) if cfg!(desktop) => replace(path, bytes),
        _ => {
            let mut options = OpenOptions::new();
            options.write(true).create(true).truncate(true);
            app.fs()
                .open(path.clone(), options)
                .and_then(|mut file| file.write_all(bytes).and_then(|()| file.flush()))
        }
    };
    done.map_err(|e| format!("The file could not be written: {e}."))
}

/// Writes a new file beside the old one and then gives it the name of the old one, so that a full disk or a
/// power failure leaves the old file as it was.
fn replace(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    // A link stays a link; the file that it names is replaced.
    let path = path.canonicalize().unwrap_or_else(|_| path.to_path_buf());
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    let part = path.with_file_name(format!(".{name}.{}.part", std::process::id()));
    let Ok(mut file) = std::fs::File::create_new(&part) else {
        // The folder accepts no new file, but the file itself may be writable.
        return std::fs::write(&path, bytes);
    };
    let written = file.write_all(bytes).and_then(|()| file.sync_all());
    drop(file);
    if let Ok(old) = std::fs::metadata(&path) {
        let _ = std::fs::set_permissions(&part, old.permissions());
    }
    written
        .and_then(|()| std::fs::rename(&part, &path))
        .inspect_err(|_| {
            let _ = std::fs::remove_file(&part);
        })
}

/// Saves `data` (Base64) and returns the name of the file, or nothing if the user closed the dialog. With
/// `again` a project goes into the file that was chosen last, without a dialog.
#[tauri::command]
pub async fn save_file<R: Runtime>(
    app: AppHandle<R>,
    window: WebviewWindow<R>,
    name: String,
    ending: String,
    data: String,
    again: bool,
) -> Result<Option<String>, String> {
    let (label, ending) = kind(&ending).ok_or("This kind of file is not known.")?;
    let bytes = decode(&data).ok_or("The content of the file is damaged.")?;
    let is_project = ending == "cartesian";
    let current = app.state::<Current>();
    if again
        && is_project
        && let Some(path) = current.path()
    {
        write(&app, &path, &bytes)?;
        return Ok(Some(shown_name(&path)));
    }
    let _asking = current.ask()?;
    let dialog = dialog(&window)
        .set_file_name(plain_name(&name, ending))
        .add_filter(label, &[ending]);
    let chosen = tauri::async_runtime::spawn_blocking(move || dialog.blocking_save_file());
    let Some(path) = chosen.await.map_err(|e| e.to_string())? else {
        return Ok(None);
    };
    write(&app, &path, &bytes)?;
    let shown = shown_name(&path);
    if is_project {
        current.choose(Some(path));
    }
    Ok(Some(shown))
}

/// Lets the user choose a file and returns its name and text, or nothing if the dialog was closed. A project
/// becomes the current file only with [`accept_file`].
#[tauri::command]
pub async fn open_file<R: Runtime>(
    app: AppHandle<R>,
    window: WebviewWindow<R>,
    ending: String,
) -> Result<Option<Opened>, String> {
    let (label, ending) = kind(&ending).ok_or("This kind of file is not known.")?;
    let current = app.state::<Current>();
    let _asking = current.ask()?;
    let mut dialog = dialog(&window);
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
        current.offer(path);
    }
    Ok(Some(Opened { name, text }))
}

/// The page could read the project that was opened last; saving goes into its file from now on.
#[tauri::command]
pub fn accept_file(current: tauri::State<'_, Current>) {
    current.accept();
}

/// Forgets the chosen file, so that a new project cannot overwrite it.
#[tauri::command]
pub fn new_file(current: tauri::State<'_, Current>) {
    current.choose(None);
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

    /// A file that the page refused must never be written by the next "Save".
    #[test]
    fn a_refused_file_does_not_become_the_current_one() {
        let path = |name: &str| FilePath::Path(name.into());
        let current = Current::default();
        let now = |c: &Current| c.path().map(|p| p.to_string());
        current.offer(path("refused"));
        assert_eq!(now(&current), None);
        current.offer(path("mine"));
        current.accept();
        assert_eq!(now(&current).as_deref(), Some("mine"));
        current.offer(path("refused"));
        assert_eq!(now(&current).as_deref(), Some("mine"));
        current.choose(None);
        current.accept();
        assert_eq!(now(&current), None);
    }

    #[test]
    fn only_one_dialog_is_open_at_a_time() {
        let current = Current::default();
        let first = current.ask();
        assert!(first.is_ok() && current.ask().is_err());
        drop(first);
        assert!(current.ask().is_ok());
    }

    #[test]
    fn a_file_is_replaced_as_a_whole() {
        let folder = std::env::temp_dir().join(format!("cartesian-files-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let file = folder.join("a.cartesian");
        replace(&file, b"first").unwrap();
        replace(&file, b"2nd").unwrap();
        assert_eq!(std::fs::read(&file).unwrap(), b"2nd");
        // Nothing else stays in the folder, also if the name belongs to a folder.
        assert!(replace(&folder, b"x").is_err());
        assert_eq!(std::fs::read_dir(&folder).unwrap().count(), 1);
        #[cfg(unix)]
        {
            use std::os::unix::fs::{PermissionsExt, symlink};
            std::fs::set_permissions(&file, PermissionsExt::from_mode(0o600)).unwrap();
            let link = folder.join("link");
            symlink(&file, &link).unwrap();
            replace(&link, b"third").unwrap();
            assert!(link.is_symlink());
            assert_eq!(std::fs::read(&file).unwrap(), b"third");
            let mode = std::fs::metadata(&file).unwrap().permissions().mode();
            assert_eq!(mode & 0o777, 0o600);
        }
        std::fs::remove_dir_all(&folder).unwrap();
    }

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
