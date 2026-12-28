//! The application: a window with the page, and the engine behind two commands.

use std::collections::HashSet;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::time::Instant;

use cartesian_bridge::{
    ENGINE_VERSION, Error, ErrorKind, Request, View, encode, plot as engine_plot,
};
use tauri::ipc::Response;

/// Jobs that are known to the application, by the number that the page gave them.
#[derive(Default)]
struct Jobs {
    waiting: Mutex<HashSet<u64>>,
    /// Held during a computation: one plot at a time, so that outdated ones can be skipped.
    engine: Mutex<()>,
}

/// A panic of an engine must not make the application unusable, hence no poisoned locks.
fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

impl Jobs {
    fn announce(&self, id: u64) {
        lock(&self.waiting).insert(id);
    }

    fn cancel(&self, id: u64) {
        lock(&self.waiting).remove(&id);
    }

    /// Runs `work` when the engine is free, or returns `None` if the job was withdrawn before.
    fn run<T>(&self, id: u64, work: impl FnOnce() -> T) -> Option<T> {
        let _engine = lock(&self.engine);
        // A statement of its own, so that `waiting` is free again before the work begins. The
        // window needs it for `cancel`.
        let wanted = lock(&self.waiting).remove(&id);
        wanted.then(work)
    }
}

/// Time in the engine in milliseconds as `f64`, length of the version as `u32`, the version, and
/// the packed answer. `src/engine/native-engine.ts` reads it.
fn answer(request: &Request) -> Vec<u8> {
    let start = Instant::now();
    let packed = encode(&engine_plot(request));
    let milliseconds = start.elapsed().as_secs_f64() * 1e3;
    with_head(milliseconds, &packed)
}

fn with_head(milliseconds: f64, packed: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(12 + ENGINE_VERSION.len() + packed.len());
    out.extend(milliseconds.to_le_bytes());
    out.extend((ENGINE_VERSION.len() as u32).to_le_bytes());
    out.extend(ENGINE_VERSION.as_bytes());
    out.extend(packed);
    out
}

fn read_view(bounds: &[String]) -> Option<View> {
    let numbers: Vec<f64> = bounds
        .iter()
        .map(|b| b.parse().ok())
        .collect::<Option<_>>()?;
    let [x_min, x_max, y_min, y_max] = numbers[..] else {
        return None;
    };
    Some(View {
        x_min,
        x_max,
        y_min,
        y_max,
    })
}

#[tauri::command]
async fn plot(
    jobs: tauri::State<'_, Arc<Jobs>>,
    id: u64,
    equation: String,
    bounds: Vec<String>,
    depth: u32,
    fingerprint: bool,
) -> Result<Response, String> {
    let view = read_view(&bounds).ok_or("the bounds are not four numbers")?;
    let jobs = Arc::clone(&jobs);
    jobs.announce(id);
    let done = tauri::async_runtime::spawn_blocking(move || {
        jobs.run(id, || {
            answer(&Request {
                equation: &equation,
                view,
                depth,
                fingerprint,
            })
        })
    });
    match done.await {
        Ok(Some(bytes)) => Ok(Response::new(bytes)),
        Ok(None) => Err("withdrawn".into()),
        Err(_) => {
            let message = "The engine stopped because of an internal error.".into();
            let error = Error {
                kind: ErrorKind::Internal,
                position: None,
                message,
            };
            Ok(Response::new(with_head(0.0, &encode(&Err(error)))))
        }
    }
}

#[tauri::command]
fn cancel(jobs: tauri::State<'_, Arc<Jobs>>, id: u64) {
    jobs.cancel(id);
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
        .manage(Arc::new(Jobs::default()))
        .invoke_handler(tauri::generate_handler![plot, cancel])
        .run(tauri::generate_context!())
        .expect("the window could not be opened");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn withdrawn_jobs_do_not_run() {
        let jobs = Jobs::default();
        jobs.announce(1);
        jobs.announce(2);
        jobs.cancel(1);
        assert_eq!(jobs.run(1, || "ran"), None);
        assert_eq!(jobs.run(2, || "ran"), Some("ran"));
        assert!(lock(&jobs.waiting).is_empty());
    }

    /// `cancel` runs on the thread of the window. If it waited for the plot, the window would freeze.
    #[test]
    fn other_jobs_can_be_announced_and_withdrawn_while_one_runs() {
        let jobs = Arc::new(Jobs::default());
        jobs.announce(1);
        let window = Arc::clone(&jobs);
        let free = jobs.run(1, || {
            let (done, wait) = std::sync::mpsc::channel();
            std::thread::spawn(move || {
                window.cancel(1);
                window.announce(2);
                window.cancel(2);
                let _ = done.send(());
            });
            wait.recv_timeout(std::time::Duration::from_secs(5)).is_ok()
        });
        assert_eq!(free, Some(true), "the window waits for the engine");
    }

    #[test]
    fn jobs_run_after_a_panic() {
        let jobs = Arc::new(Jobs::default());
        jobs.announce(1);
        let other = Arc::clone(&jobs);
        assert!(
            std::thread::spawn(move || other.run(1, || panic!("test")))
                .join()
                .is_err()
        );
        jobs.announce(2);
        assert_eq!(jobs.run(2, || 5), Some(5));
    }

    #[test]
    fn answers_start_with_time_and_version() {
        let view = read_view(&[
            "-1".into(),
            "1".into(),
            "-0.1".into(),
            "0.30000000000000004".into(),
        ])
        .unwrap();
        assert_eq!(view.y_max, 0.1 + 0.2);
        let bytes = answer(&Request {
            equation: "x = y",
            view,
            depth: 2,
            fingerprint: false,
        });
        assert!(f64::from_le_bytes(bytes[..8].try_into().unwrap()) > 0.0);
        let end = 12 + ENGINE_VERSION.len();
        assert_eq!(&bytes[12..end], ENGINE_VERSION.as_bytes());
        assert_eq!(bytes[end..end + 4], cartesian_bridge::LAYOUT.to_le_bytes());
        assert!(read_view(&["1".into()]).is_none());
    }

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
