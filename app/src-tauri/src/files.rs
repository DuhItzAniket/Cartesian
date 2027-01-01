//! Saving and opening through the dialogs of the system.
//!
//! The page never learns a path and cannot name one: it hands over the content and a proposed name, and
//! the user chooses the place. Without a dialog of their own are written only: a project into the file that the
//! user has chosen for it, and, on computers, files that belong to a chosen one, with the same name beside it.

use std::collections::HashMap;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, Runtime, WebviewWindow};
use tauri_plugin_dialog::{DialogExt, FileDialogBuilder};
#[cfg(desktop)]
use tauri_plugin_dialog::{MessageDialogButtons, MessageDialogKind, MessageDialogResult};
use tauri_plugin_fs::{FilePath, FsExt, OpenOptions};

use crate::engine::lock;

/// Larger files are no projects or palettes.
const MAX_OPENED: u64 = 4 << 20;

/// The files of the projects that were open since the page has started, by the number that the page gives them.
/// Undo can lead back to a former project, and saving then goes into its own file.
#[derive(Default)]
pub struct Current {
    paths: Mutex<HashMap<u32, FilePath>>,
    /// A file that was read, until the page says whether it holds a project. Until then it belongs to none, so
    /// that saving cannot destroy a file that was refused.
    offered: Mutex<Option<FilePath>>,
    /// A dialog of the system is open.
    asking: AtomicBool,
}

impl Current {
    fn choose(&self, document: u32, path: FilePath) {
        lock(&self.paths).insert(document, path);
    }

    fn offer(&self, path: FilePath) {
        *lock(&self.offered) = Some(path);
    }

    fn accept(&self, document: u32) {
        if let Some(path) = lock(&self.offered).take() {
            self.choose(document, path);
        }
    }

    fn forget(&self) {
        *lock(&self.offered) = None;
        lock(&self.paths).clear();
    }

    fn path(&self, document: u32) -> Option<FilePath> {
        lock(&self.paths).get(&document).cloned()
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
    if !text.starts_with("content:") {
        return text
            .rsplit(['/', '\\'])
            .next()
            .unwrap_or_default()
            .to_string();
    }
    // Android names files by addresses. Some end with the way to the file, such as
    // content://…/document/primary%3ADownload%2Ffigure.svg, others with a number.
    let last = percent_decoded(text.rsplit('/').next().unwrap_or_default());
    let name = last.rsplit(['/', ':']).next().unwrap_or_default();
    match name.rsplit_once('.') {
        Some((stem, ending)) if !stem.is_empty() && kind(ending).is_some() => name.to_string(),
        _ => String::new(),
    }
}

fn percent_decoded(text: &str) -> String {
    let digit = |b: Option<&u8>| b.and_then(|&b| (b as char).to_digit(16));
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut at = 0;
    while at < bytes.len() {
        if bytes[at] == b'%'
            && let (Some(high), Some(low)) = (digit(bytes.get(at + 1)), digit(bytes.get(at + 2)))
        {
            out.push((16 * high + low) as u8);
            at += 3;
        } else {
            out.push(bytes[at]);
            at += 1;
        }
    }
    String::from_utf8_lossy(&out).into_owned()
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

/// Lets the user choose where a file goes.
async fn choose_place<R: Runtime>(
    window: &WebviewWindow<R>,
    name: &str,
    ending: &str,
) -> Result<Option<FilePath>, String> {
    let (label, ending) = kind(ending).ok_or("This kind of file is not known.")?;
    let dialog = dialog(window)
        .set_file_name(plain_name(name, ending))
        .add_filter(label, &[ending]);
    tauri::async_runtime::spawn_blocking(move || dialog.blocking_save_file())
        .await
        .map_err(|e| e.to_string())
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

/// One of several files that are saved together, with its content in Base64.
#[derive(Deserialize)]
pub struct Part {
    ending: String,
    data: String,
}

/// Names of the files after saving.
#[derive(Debug, Default, PartialEq, Serialize)]
pub struct Saved {
    written: Vec<String>,
    /// Files that were there before and that the user wanted to keep, or for which he chose no place.
    left: Vec<String>,
}

/// Saves files that belong together, such as a figure and its caption, and says which were written, or returns
/// nothing if the user closed the dialog. On computers the user chooses name and place of the first one, and the
/// others get the same name with their own endings in the same folder; if files with these names exist, one
/// question asks about them before anything is written, and can still end the saving. Phones give an application access to single files only,
/// so that every file has a dialog there.
#[tauri::command]
pub async fn save_files<R: Runtime>(
    app: AppHandle<R>,
    window: WebviewWindow<R>,
    name: String,
    files: Vec<Part>,
) -> Result<Option<Saved>, String> {
    let mut parts = Vec::new();
    for Part { ending, data } in &files {
        let (_, ending) = kind(ending).ok_or("This kind of file is not known.")?;
        let bytes = decode(data).ok_or("The content of the file is damaged.")?;
        parts.push((ending, bytes));
    }
    let Some((ending, first)) = parts.first() else {
        return Err("There is nothing to save.".into());
    };
    let current = app.state::<Current>();
    let _asking = current.ask()?;
    let Some(path) = choose_place(&window, &name, ending).await? else {
        return Ok(None);
    };
    #[cfg(desktop)]
    if let Some(path) = path.as_path() {
        let path = path.to_path_buf();
        let window = window.clone();
        let saved = tauri::async_runtime::spawn_blocking(move || {
            write_together(&path, &parts, |names| ask_about(&window, names))
        });
        return saved.await.map_err(|e| e.to_string())?;
    }
    write(&app, &path, first)?;
    let mut saved = Saved::default();
    let chosen = Some(shown_name(&path)).filter(|n| !n.is_empty());
    let name = chosen.unwrap_or_else(|| plain_name(&name, ending));
    let stem = name
        .strip_suffix(&format!(".{ending}"))
        .unwrap_or(&name)
        .to_string();
    saved.written.push(name);
    for (ending, bytes) in &parts[1..] {
        let name = plain_name(&stem, ending);
        match choose_place(&window, &stem, ending).await? {
            Some(path) => {
                write(&app, &path, bytes)
                    .map_err(|e| format!("Saved: {}. {name}: {e}", saved.written.join(", ")))?;
                let shown = shown_name(&path);
                saved
                    .written
                    .push(if shown.is_empty() { name } else { shown });
            }
            None => saved.left.push(name),
        }
    }
    Ok(Some(saved))
}

/// What happens to files that are already there.
#[cfg(desktop)]
#[derive(Clone, Copy, Debug, PartialEq)]
enum Existing {
    Keep,
    Replace,
    /// Nothing at all is written.
    Cancel,
}

/// Asks once about files that are already there. The systems take the first button for the key Return, so that is
/// the one that destroys nothing; Escape and closing the window are the last one.
#[cfg(desktop)]
fn ask_about<R: Runtime>(window: &WebviewWindow<R>, names: &[String]) -> Existing {
    let (keep, question) = if names.len() > 1 {
        ("Keep them", "Keep these files, or replace them as well?")
    } else {
        ("Keep it", "Keep this file, or replace it as well?")
    };
    let answer = window
        .dialog()
        .message(format!(
            "The folder already contains {}. {question}",
            names.join(" and ")
        ))
        .title("Files with these names exist")
        .kind(MessageDialogKind::Warning)
        .parent(window)
        .buttons(MessageDialogButtons::YesNoCancelCustom(
            keep.into(),
            REPLACE.into(),
            "Cancel".into(),
        ))
        .blocking_show_with_result();
    existing(&answer, keep)
}

#[cfg(desktop)]
const REPLACE: &str = "Replace";

/// Only the button with this word replaces anything, and whatever is not known writes nothing.
#[cfg(desktop)]
fn existing(answer: &MessageDialogResult, keep: &str) -> Existing {
    match answer {
        MessageDialogResult::Custom(text) if text == REPLACE => Existing::Replace,
        MessageDialogResult::Custom(text) if text == keep => Existing::Keep,
        _ => Existing::Cancel,
    }
}

/// Writes the first part to `path` and the others beside it. The dialog of the system has already asked about
/// `path` itself; `ask` is called once about the others that exist. Returns nothing if it ends the saving.
#[cfg(desktop)]
fn write_together(
    path: &Path,
    parts: &[(&str, Vec<u8>)],
    ask: impl FnOnce(&[String]) -> Existing,
) -> Result<Option<Saved>, String> {
    let name = |p: &Path| {
        p.file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned()
    };
    let [(ending, first), others @ ..] = parts else {
        return Err("There is nothing to save.".into());
    };
    // "Figure 1.2" without an ending is a whole name, "Figure.svg" is one with an ending.
    let full = name(path);
    let stem = match full.rsplit_once('.') {
        Some((stem, last)) if last.eq_ignore_ascii_case(ending) && !stem.is_empty() => stem,
        _ => &full,
    };
    let others: Vec<_> = others
        .iter()
        .map(|(ending, bytes)| (path.with_file_name(format!("{stem}.{ending}")), bytes))
        .collect();
    let there = |p: &Path| p.symlink_metadata().is_ok();
    let existing: Vec<String> = others
        .iter()
        .filter(|(p, _)| there(p))
        .map(|(p, _)| name(p))
        .collect();
    let answer = if existing.is_empty() {
        Existing::Replace
    } else {
        ask(&existing)
    };
    if answer == Existing::Cancel {
        return Ok(None);
    }

    let mut saved = Saved::default();
    let fault = |saved: &Saved, name: &str, e: std::io::Error| {
        let before = match saved.written.join(", ") {
            names if names.is_empty() => names,
            names => format!("Saved: {names}. "),
        };
        format!("{before}{name} could not be written: {e}.")
    };
    replace(path, first).map_err(|e| fault(&saved, &full, e))?;
    saved.written.push(full.clone());
    for (path, bytes) in others {
        let name = name(&path);
        if answer == Existing::Keep && existing.contains(&name) {
            saved.left.push(name);
            continue;
        }
        replace(&path, bytes).map_err(|e| fault(&saved, &name, e))?;
        saved.written.push(name);
    }
    Ok(Some(saved))
}

/// Saves the project with the number `document` (content in Base64) and returns the name of the file, or nothing
/// if the user closed the dialog. With `again` it goes into the file that was chosen for it, without a dialog.
#[tauri::command]
pub async fn save_project<R: Runtime>(
    app: AppHandle<R>,
    window: WebviewWindow<R>,
    document: u32,
    name: String,
    data: String,
    again: bool,
) -> Result<Option<String>, String> {
    let bytes = decode(&data).ok_or("The content of the file is damaged.")?;
    let current = app.state::<Current>();
    if again && let Some(path) = current.path(document) {
        write(&app, &path, &bytes)?;
        return Ok(Some(shown_name(&path)));
    }
    let _asking = current.ask()?;
    let Some(path) = choose_place(&window, &name, "cartesian").await? else {
        return Ok(None);
    };
    write(&app, &path, &bytes)?;
    let shown = shown_name(&path);
    current.choose(document, path);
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
        let endings: &[&str] = match ending {
            "csv" => &["csv", "tsv", "txt", "dat"],
            _ => &[ending],
        };
        dialog = dialog
            .add_filter(label, endings)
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
    let text = match ending {
        "csv" => table_text(bytes),
        _ => String::from_utf8(bytes).map_err(|_| "The file is not a text file.")?,
    };
    let name = shown_name(&path);
    if ending == "cartesian" {
        current.offer(path);
    }
    Ok(Some(Opened { name, text }))
}

/// Programs write tables as UTF-8, as UTF-16 with a mark at the start, or in an old encoding of one byte, in
/// which only names of columns can hold other letters. `decodeTable` in `src/data/table.ts` does the same.
fn table_text(bytes: Vec<u8>) -> String {
    let unit: fn([u8; 2]) -> u16 = match bytes.get(..2) {
        Some([0xff, 0xfe]) => u16::from_le_bytes,
        Some([0xfe, 0xff]) => u16::from_be_bytes,
        _ => {
            return String::from_utf8(bytes)
                .unwrap_or_else(|e| e.as_bytes().iter().map(|b| windows_1252(*b)).collect());
        }
    };
    let (pairs, _) = bytes[2..].as_chunks();
    let units: Vec<u16> = pairs.iter().map(|pair| unit(*pair)).collect();
    String::from_utf16_lossy(&units)
}

/// As Latin-1, but with letters and signs such as the dash for a minus in the place of 32 control characters. Five
/// of them stay, as in browsers.
fn windows_1252(byte: u8) -> char {
    const SIGNS: [char; 32] = [
        '€', '\u{81}', '‚', 'ƒ', '„', '…', '†', '‡', 'ˆ', '‰', 'Š', '‹', 'Œ', '\u{8d}', 'Ž',
        '\u{8f}', '\u{90}', '‘', '’', '“', '”', '•', '–', '—', '˜', '™', 'š', '›', 'œ', '\u{9d}',
        'ž', 'Ÿ',
    ];
    match byte {
        0x80..=0x9f => SIGNS[usize::from(byte - 0x80)],
        _ => char::from(byte),
    }
}

/// The page could read the file that was opened last: it holds the project with this number, and saving goes
/// into it from now on.
#[tauri::command]
pub fn accept_file(current: tauri::State<'_, Current>, document: u32) {
    current.accept(document);
}

/// The page starts, and its numbers start again: no project has a file.
#[tauri::command]
pub fn forget_files(current: tauri::State<'_, Current>) {
    current.forget();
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

    /// A file that the page refused must never be written by the next "Save", and every project keeps its own.
    #[test]
    fn a_refused_file_belongs_to_no_project() {
        let path = |name: &str| FilePath::Path(name.into());
        let current = Current::default();
        let now = |document| current.path(document).map(|p| p.to_string());
        current.offer(path("refused"));
        assert_eq!(now(1), None);
        current.offer(path("mine"));
        current.accept(1);
        assert_eq!(now(1).as_deref(), Some("mine"));
        current.offer(path("refused"));
        assert_eq!(now(1).as_deref(), Some("mine"));
        current.offer(path("other"));
        current.accept(2);
        assert_eq!(
            (now(1).as_deref(), now(2).as_deref()),
            (Some("mine"), Some("other"))
        );
        // Nothing was offered since.
        current.accept(3);
        assert_eq!(now(3), None);
        current.forget();
        current.accept(1);
        assert_eq!((now(1), now(2)), (None, None));
    }

    #[test]
    fn tables_come_in_several_encodings() {
        let text = "L\u{e4}nge;Kraft\n1,5;2\n";
        let wide = |mark: [u8; 2], bytes: fn(u16) -> [u8; 2]| {
            let units = text.encode_utf16().flat_map(bytes);
            mark.into_iter().chain(units).collect::<Vec<u8>>()
        };
        let latin = text.chars().map(|c| c as u8).collect();
        for bytes in [
            text.as_bytes().to_vec(),
            latin,
            wide([0xff, 0xfe], u16::to_le_bytes),
            wide([0xfe, 0xff], u16::to_be_bytes),
        ] {
            assert_eq!(table_text(bytes), text);
        }
        assert_eq!(table_text(vec![0xff, 0xfe, 0x31]), "");
        // The same bytes as in tests/table.test.ts.
        let all: Vec<u8> = (0x80..=0x9f).collect();
        let signs = "€\u{81}‚ƒ„…†‡ˆ‰Š‹Œ\u{8d}Ž\u{8f}\u{90}‘’“”•–—˜™š›œ\u{9d}žŸ";
        assert_eq!(table_text(all), signs);
    }

    #[test]
    fn files_that_belong_together_get_one_name() {
        let folder =
            std::env::temp_dir().join(format!("cartesian-together-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let read = |name: &str| std::fs::read_to_string(folder.join(name)).unwrap_or_default();
        let parts = |text: &str| {
            ["svg", "txt", "cartesian"]
                .map(|ending| (ending, format!("{text} {ending}").into_bytes()))
        };
        let never = |names: &[String]| panic!("asked about {names:?}");
        let saved = |written: &[&str], left: &[&str]| {
            Some(Saved {
                written: written.iter().map(|s| s.to_string()).collect(),
                left: left.iter().map(|s| s.to_string()).collect(),
            })
        };
        let done = write_together(&folder.join("My figure.svg"), &parts("1"), never).unwrap();
        assert_eq!(
            done,
            saved(
                &["My figure.svg", "My figure.txt", "My figure.cartesian"],
                &[]
            )
        );
        assert_eq!(read("My figure.txt"), "1 txt");

        // The question comes once, before anything is written, and names only what is there.
        std::fs::remove_file(folder.join("My figure.cartesian")).unwrap();
        let done = write_together(&folder.join("My figure.svg"), &parts("2"), |names| {
            assert_eq!(names, ["My figure.txt"]);
            assert_eq!(read("My figure.svg"), "1 svg");
            Existing::Keep
        });
        assert_eq!(
            done.unwrap(),
            saved(
                &["My figure.svg", "My figure.cartesian"],
                &["My figure.txt"]
            )
        );
        assert_eq!(
            (read("My figure.svg"), read("My figure.txt")),
            ("2 svg".into(), "1 txt".into())
        );
        let stopped = write_together(&folder.join("My figure.svg"), &parts("3"), |_| {
            Existing::Cancel
        });
        assert_eq!(stopped, Ok(None));
        assert_eq!(read("My figure.svg"), "2 svg");
        let done = write_together(&folder.join("My figure.svg"), &parts("3"), |names| {
            assert_eq!(names.len(), 2);
            Existing::Replace
        });
        assert_eq!(done.unwrap().unwrap().left, [""; 0]);
        assert_eq!(read("My figure.txt"), "3 txt");

        // Names with other points, without the ending, or with it in capitals.
        for (name, caption) in [
            ("Fig 1.2", "Fig 1.2.txt"),
            ("A.SVG", "A.txt"),
            (".svg", ".svg.txt"),
        ] {
            write_together(&folder.join(name), &parts("x"), never).unwrap();
            assert_eq!(
                (read(name), read(caption)),
                ("x svg".into(), "x txt".into()),
                "{name}"
            );
        }
        // A folder with the name of a caption: the answer says what was written and what was not.
        std::fs::create_dir(folder.join("B.txt")).unwrap();
        let fault =
            write_together(&folder.join("B.svg"), &parts("x"), |_| Existing::Replace).unwrap_err();
        assert!(
            fault.starts_with("Saved: B.svg. B.txt could not be written"),
            "{fault}"
        );
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn only_one_answer_replaces_files() {
        let custom = |text: &str| MessageDialogResult::Custom(text.into());
        assert_eq!(existing(&custom("Replace"), "Keep it"), Existing::Replace);
        assert_eq!(existing(&custom("Keep it"), "Keep it"), Existing::Keep);
        for other in [
            custom("Cancel"),
            MessageDialogResult::Cancel,
            MessageDialogResult::Ok,
            MessageDialogResult::Yes,
        ] {
            assert_eq!(existing(&other, "Keep it"), Existing::Cancel, "{other:?}");
        }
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
    fn addresses_of_android_become_names_only_if_they_hold_one() {
        for (address, name) in [
            (
                "content://a/document/primary%3ADownload%2FMy%20figure.svg",
                "My figure.svg",
            ),
            (
                "content://a/document/primary%3AK%C3%B6rper.cartesian",
                "K\u{f6}rper.cartesian",
            ),
            ("content://a/document/msf%3A42", ""),
            ("content://a/document/1000", ""),
            ("content://a/document/raw%3A%2Fx%2F.svg", ""),
            ("content://a/document/%", ""),
        ] {
            assert_eq!(
                shown_name(&FilePath::Url(address.parse().unwrap())),
                name,
                "{address}"
            );
        }
        assert_eq!(shown_name(&FilePath::Path("a/b.svg".into())), "b.svg");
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
