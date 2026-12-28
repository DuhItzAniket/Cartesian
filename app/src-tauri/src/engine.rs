//! Runs packed requests of the page. Reading a formula answers at once; plots wait for a free place.

use std::collections::HashSet;
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::time::Instant;

use cartesian_bridge::{ENGINE_VERSION, Error, ErrorKind, answer, encode_error};
use tauri::ipc::Response;

/// Jobs that are known to the application, by the number that the page gave them.
pub struct Jobs {
    waiting: Mutex<HashSet<u64>>,
    /// Places for plots that may run at the same time.
    places: Mutex<usize>,
    freed: Condvar,
}

/// A panic of an engine must not make the application unusable, hence no poisoned locks.
pub fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// One place, given back when it is dropped, also after a panic.
struct Place<'a>(&'a Jobs);

impl Drop for Place<'_> {
    fn drop(&mut self) {
        *lock(&self.0.places) += 1;
        self.0.freed.notify_one();
    }
}

impl Default for Jobs {
    fn default() -> Self {
        let threads = std::thread::available_parallelism().map_or(2, |n| n.get());
        Self::with_places((threads - 1).clamp(1, 3))
    }
}

impl Jobs {
    fn with_places(places: usize) -> Self {
        Jobs {
            waiting: Mutex::default(),
            places: Mutex::new(places),
            freed: Condvar::new(),
        }
    }

    fn announce(&self, id: u64) {
        lock(&self.waiting).insert(id);
    }

    fn cancel(&self, id: u64) {
        lock(&self.waiting).remove(&id);
    }

    /// Runs `work` when a place is free, or returns `None` if the job was withdrawn before.
    fn run<T>(&self, id: u64, work: impl FnOnce() -> T) -> Option<T> {
        let mut places = lock(&self.places);
        while *places == 0 {
            places = self
                .freed
                .wait(places)
                .unwrap_or_else(PoisonError::into_inner);
        }
        *places -= 1;
        drop(places);
        let _place = Place(self);
        // A statement of its own, so that `waiting` is free again before the work begins. The
        // window needs it for `cancel`.
        let wanted = lock(&self.waiting).remove(&id);
        wanted.then(work)
    }
}

/// Time in the engine in milliseconds as `f64`, length of the version as `u32`, the version, and
/// the packed answer. `src/engine/native-engine.ts` reads it.
fn timed_answer(request: &[u8]) -> Vec<u8> {
    let start = Instant::now();
    let packed = answer(request);
    with_head(start.elapsed().as_secs_f64() * 1e3, &packed)
}

fn with_head(milliseconds: f64, packed: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(12 + ENGINE_VERSION.len() + packed.len());
    out.extend(milliseconds.to_le_bytes());
    out.extend((ENGINE_VERSION.len() as u32).to_le_bytes());
    out.extend(ENGINE_VERSION.as_bytes());
    out.extend(packed);
    out
}

/// Plots and sign tests; the first byte of a request is its job.
fn is_long(request: &[u8]) -> bool {
    matches!(request.first(), Some(2 | 4))
}

#[tauri::command]
pub async fn compute(
    jobs: tauri::State<'_, Arc<Jobs>>,
    id: u64,
    request: Vec<u8>,
) -> Result<Response, String> {
    let jobs = Arc::clone(&jobs);
    jobs.announce(id);
    let done = tauri::async_runtime::spawn_blocking(move || {
        if is_long(&request) {
            return jobs.run(id, || timed_answer(&request));
        }
        jobs.cancel(id);
        Some(timed_answer(&request))
    });
    match done.await {
        Ok(Some(bytes)) => Ok(Response::new(bytes)),
        Ok(None) => Err("withdrawn".into()),
        Err(_) => {
            let message = "The engine stopped because of an internal error.";
            let error = Error::new(ErrorKind::Internal, message);
            Ok(Response::new(with_head(0.0, &encode_error(&error))))
        }
    }
}

#[tauri::command]
pub fn cancel(jobs: tauri::State<'_, Arc<Jobs>>, id: u64) {
    jobs.cancel(id);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc;
    use std::time::Duration;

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
        let jobs = Arc::new(Jobs::with_places(1));
        jobs.announce(1);
        let window = Arc::clone(&jobs);
        let free = jobs.run(1, || {
            let (done, wait) = mpsc::channel();
            std::thread::spawn(move || {
                window.cancel(1);
                window.announce(2);
                window.cancel(2);
                let _ = done.send(());
            });
            wait.recv_timeout(Duration::from_secs(5)).is_ok()
        });
        assert_eq!(free, Some(true), "the window waits for the engine");
    }

    #[test]
    fn no_more_plots_run_at_once_than_there_are_places() {
        let jobs = Arc::new(Jobs::with_places(2));
        let (running, most) = (Arc::new(Mutex::new(0)), Arc::new(Mutex::new(0)));
        let threads: Vec<_> = (0..8)
            .map(|id| {
                let (jobs, running, most) = (jobs.clone(), running.clone(), most.clone());
                jobs.announce(id);
                std::thread::spawn(move || {
                    jobs.run(id, || {
                        let now = {
                            let mut n = lock(&running);
                            *n += 1;
                            *n
                        };
                        let mut m = lock(&most);
                        *m = now.max(*m);
                        drop(m);
                        std::thread::sleep(Duration::from_millis(20));
                        *lock(&running) -= 1;
                    })
                })
            })
            .collect();
        for t in threads {
            assert!(t.join().unwrap().is_some());
        }
        assert_eq!((*lock(&most), *lock(&jobs.places)), (2, 2));
    }

    #[test]
    fn jobs_run_after_a_panic() {
        let jobs = Arc::new(Jobs::with_places(1));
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
        let mut request = vec![0; 64];
        request[0] = 1;
        request.extend(b"x = y");
        assert!(!is_long(&request));
        let bytes = timed_answer(&request);
        assert!(f64::from_le_bytes(bytes[..8].try_into().unwrap()) > 0.0);
        let end = 12 + ENGINE_VERSION.len();
        assert_eq!(&bytes[12..end], ENGINE_VERSION.as_bytes());
        assert!(bytes[end..].starts_with(b"{\"ok\":true"));
    }
}
