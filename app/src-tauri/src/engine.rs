//! Runs packed requests of the page. Reading a formula answers at once; plots and shapes wait for a free place.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::time::Instant;

use cartesian_bridge::{ENGINE_VERSION, Error, ErrorKind, answer_unless, encode_error};
use tauri::ipc::Response;

/// What the thread of a job and the others tell each other.
#[derive(Clone, Default)]
struct Stop(Arc<Signals>);

#[derive(Default)]
struct Signals {
    /// Set when nobody waits for the answer of the job any more.
    stop: AtomicBool,
    /// Share that is done, as the bits of an `f64`.
    progress: AtomicU64,
}

impl Stop {
    fn set(&self) {
        self.0.stop.store(true, Ordering::Relaxed);
    }

    fn is_set(&self) -> bool {
        self.0.stop.load(Ordering::Relaxed)
    }

    fn report(&self, share: f64) {
        self.0.progress.store(share.to_bits(), Ordering::Relaxed);
    }

    fn progress(&self) -> f64 {
        f64::from_bits(self.0.progress.load(Ordering::Relaxed))
    }
}

/// Jobs that are known to the application, by the number that the page gave them.
pub struct Jobs {
    known: Mutex<HashMap<u64, Stop>>,
    /// For plots and other long jobs that may run at the same time.
    places: Places,
    /// For a search for laws. It can take many seconds, and plots must not wait for it.
    search: Places,
}

/// Jobs that may run at the same time; the others wait.
struct Places {
    free: Mutex<usize>,
    changed: Condvar,
}

impl Places {
    fn new(free: usize) -> Self {
        Places {
            free: Mutex::new(free),
            changed: Condvar::new(),
        }
    }
}

/// A panic of an engine must not make the application unusable, hence no poisoned locks.
pub fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// One place, given back when it is dropped, also after a panic.
struct Place<'a>(&'a Places);

impl Drop for Place<'_> {
    fn drop(&mut self) {
        *lock(&self.0.free) += 1;
        self.0.changed.notify_all();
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
            known: Mutex::default(),
            places: Places::new(places),
            search: Places::new(1),
        }
    }

    fn announce(&self, id: u64) -> Stop {
        let stop = Stop::default();
        lock(&self.known).insert(id, stop.clone());
        stop
    }

    /// Ends a job, whether it waits or runs. It never waits itself, because the window calls it.
    fn cancel(&self, id: u64) {
        if let Some(stop) = lock(&self.known).remove(&id) {
            stop.set();
            // The lock makes sure that no job is just between its question and its sleep.
            for places in [&self.places, &self.search] {
                drop(lock(&places.free));
                places.changed.notify_all();
            }
        }
    }

    /// Runs `work` when a place for plots is free. `work` returns `None` if it noticed that it was stopped.
    fn run<T>(&self, id: u64, stop: &Stop, work: impl FnOnce() -> Option<T>) -> Option<T> {
        self.run_in(&self.places, id, stop, work)
    }

    fn run_in<T>(
        &self,
        places: &Places,
        id: u64,
        stop: &Stop,
        work: impl FnOnce() -> Option<T>,
    ) -> Option<T> {
        let mut free = lock(&places.free);
        while *free == 0 && !stop.is_set() {
            free = places
                .changed
                .wait(free)
                .unwrap_or_else(PoisonError::into_inner);
        }
        if stop.is_set() {
            return None;
        }
        *free -= 1;
        drop(free);
        let _place = Place(places);
        self.finish(id, work)
    }

    /// Runs `work` at once, whatever else runs.
    fn run_beside<T>(&self, id: u64, work: impl FnOnce() -> Option<T>) -> Option<T> {
        self.finish(id, work)
    }

    fn finish<T>(&self, id: u64, work: impl FnOnce() -> Option<T>) -> Option<T> {
        let done = work();
        lock(&self.known).remove(&id);
        done
    }

    /// Share of a job that is done, or `None` if it has ended.
    fn progress(&self, id: u64) -> Option<f64> {
        lock(&self.known).get(&id).map(Stop::progress)
    }
}

/// Time in the engine in milliseconds as `f64`, length of the version as `u32`, the version, and
/// the packed answer. `src/engine/native-engine.ts` reads it.
fn timed_answer(request: &[u8], stop: &Stop) -> Option<Vec<u8>> {
    let start = Instant::now();
    let packed = answer_unless(request, &|| stop.is_set(), &|share| stop.report(share))?;
    Some(with_head(start.elapsed().as_secs_f64() * 1e3, &packed))
}

fn with_head(milliseconds: f64, packed: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(12 + ENGINE_VERSION.len() + packed.len());
    out.extend(milliseconds.to_le_bytes());
    out.extend((ENGINE_VERSION.len() as u32).to_le_bytes());
    out.extend(ENGINE_VERSION.as_bytes());
    out.extend(packed);
    out
}

/// Jobs that share the places for plots: plots, sign tests, surfaces, polytopes, simplified and derived
/// equations, and opening or restoring a run; the first byte of a request is its job. A section is not among
/// them: it usually cuts a surface that is still there, and moves with the finger. Nor is a piece of a run
/// (22): it takes a few hundredths of a second, and the picture would stand still behind a plot.
fn is_long(request: &[u8]) -> bool {
    matches!(request.first(), Some(2 | 4 | 5 | 7 | 10 | 11 | 21 | 26))
}

/// A search for laws has a place of its own.
fn is_search(request: &[u8]) -> bool {
    request.first() == Some(&9)
}

#[tauri::command]
pub async fn compute(
    jobs: tauri::State<'_, Arc<Jobs>>,
    id: u64,
    request: Vec<u8>,
) -> Result<Response, String> {
    let jobs = Arc::clone(&jobs);
    let stop = jobs.announce(id);
    let done = tauri::async_runtime::spawn_blocking(move || {
        let work = || timed_answer(&request, &stop);
        if is_long(&request) {
            jobs.run(id, &stop, work)
        } else if is_search(&request) {
            jobs.run_in(&jobs.search, id, &stop, work)
        } else {
            jobs.run_beside(id, work)
        }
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

/// Share of a job that is done, from 0 to 1, or nothing if it has ended.
#[tauri::command]
pub fn progress(jobs: tauri::State<'_, Arc<Jobs>>, id: u64) -> Option<f64> {
    jobs.progress(id)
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
        let (first, second) = (jobs.announce(1), jobs.announce(2));
        jobs.cancel(1);
        assert_eq!(jobs.run(1, &first, || Some("ran")), None);
        assert_eq!(jobs.run(2, &second, || Some("ran")), Some("ran"));
        assert!(lock(&jobs.known).is_empty());
    }

    /// `cancel` runs on the thread of the window. If it waited for the plot, the window would freeze.
    #[test]
    fn other_jobs_can_be_announced_and_withdrawn_while_one_runs() {
        let jobs = Arc::new(Jobs::with_places(1));
        let stop = jobs.announce(1);
        let window = Arc::clone(&jobs);
        let free = jobs.run(1, &stop, || {
            let (done, wait) = mpsc::channel();
            std::thread::spawn(move || {
                window.announce(2);
                window.cancel(2);
                let _ = done.send(());
            });
            Some(wait.recv_timeout(Duration::from_secs(5)).is_ok())
        });
        assert_eq!(free, Some(true), "the window waits for the engine");
    }

    /// A packed request for a plot at depth 11 that takes the better part of a minute.
    fn slow_request() -> Vec<u8> {
        let terms: Vec<String> = (0..99).map(|i| format!("(x+{i})^y")).collect();
        plot_request(11, &format!("0*({}) = 0", terms.join("+")))
    }

    fn plot_request(depth: u32, equation: &str) -> Vec<u8> {
        let mut out = Vec::new();
        for word in [2, depth, 0, 0, 0, 0, 0, 0] {
            out.extend(u32::to_le_bytes(word));
        }
        for bound in [-5.0, 5.0, -5.0, 5.0] {
            out.extend(f64::to_le_bytes(bound));
        }
        out.extend(equation.as_bytes());
        out
    }

    /// Several slow plots are given up one after the other, as while zooming. A fast one that follows
    /// must not wait for their end.
    #[test]
    fn a_fast_plot_does_not_wait_for_abandoned_slow_ones() {
        let jobs = Arc::new(Jobs::with_places(2));
        let slow: Vec<_> = (0..6)
            .map(|id| {
                let (jobs, stop) = (Arc::clone(&jobs), jobs.announce(id));
                std::thread::spawn(move || {
                    jobs.run(id, &stop, || timed_answer(&slow_request(), &stop))
                })
            })
            .collect();
        std::thread::sleep(Duration::from_millis(100));
        let start = Instant::now();
        (0..6).for_each(|id| jobs.cancel(id));
        let stop = jobs.announce(7);
        let circle = plot_request(8, "x^2 + y^2 = 9");
        assert!(
            jobs.run(7, &stop, || timed_answer(&circle, &stop))
                .is_some()
        );
        assert!(slow.into_iter().all(|t| t.join().unwrap().is_none()));
        assert!(
            start.elapsed() < Duration::from_secs(3),
            "{:?}",
            start.elapsed()
        );
        assert_eq!(*lock(&jobs.places.free), 2);
        assert!(lock(&jobs.known).is_empty());
    }

    /// A packed request for a surface with this many cells per axis.
    fn surface_request(job: u32, cells: u32, equation: &str) -> Vec<u8> {
        let mut out = Vec::new();
        for word in [job, cells, 0, 0, cells, cells, 0, 0] {
            out.extend(u32::to_le_bytes(word));
        }
        for number in [-2.0, 2.0, -2.0, 2.0, -2.0, 2.0, 0.0, 0.0, 1.0, 0.5] {
            out.extend(f64::to_le_bytes(number));
        }
        out.extend(equation.as_bytes());
        out
    }

    /// The window asks for the progress of a surface and withdraws it while it is computed.
    #[test]
    fn surfaces_report_their_progress_and_can_be_withdrawn() {
        let jobs = Arc::new(Jobs::with_places(1));
        let stop = jobs.announce(1);
        let other = Arc::clone(&jobs);
        let worker = std::thread::spawn(move || {
            // 27 million points: seconds, if nobody stops it.
            let request = surface_request(5, 300, "sin(3x) + sin(4y) + exp(sin(5z)) = 1");
            other.run(1, &stop, || timed_answer(&request, &stop))
        });
        let start = Instant::now();
        let mut share = 0.0;
        while share == 0.0 && start.elapsed() < Duration::from_secs(20) {
            share = jobs.progress(1).unwrap_or(0.0);
            std::thread::yield_now();
        }
        assert!(share > 0.0 && share < 1.0, "{share}");
        jobs.cancel(1);
        assert!(worker.join().unwrap().is_none());
        assert_eq!(jobs.progress(1), None);
        assert_eq!(*lock(&jobs.places.free), 1);
    }

    /// The first byte tells what waits for a place.
    #[test]
    fn sections_do_not_wait() {
        assert!(is_long(&surface_request(5, 8, "x = y")));
        assert!(!is_long(&surface_request(6, 8, "x = y")));
        let jobs = Jobs::with_places(0);
        let stop = jobs.announce(1);
        let request = surface_request(6, 8, "x^2 + y^2 + z^2 = 1");
        let answer = jobs
            .run_beside(1, || timed_answer(&request, &stop))
            .unwrap();
        let start = 12 + ENGINE_VERSION.len();
        assert_eq!(answer[start + 4..start + 8], [0; 4], "an error");
        assert!(lock(&jobs.known).is_empty());
    }

    /// A plot needs no place of a search, and a search none of a plot. Two searches wait for each other, and one
    /// that waits can be withdrawn.
    #[test]
    fn a_search_for_laws_and_plots_do_not_wait_for_each_other() {
        let long: Vec<u8> = (0..=30).filter(|job| is_long(&[*job])).collect();
        assert_eq!(long, [2, 4, 5, 7, 10, 11, 21, 26]);
        assert!(is_search(&[9, 0, 0, 0]) && !is_search(&[22, 0, 0, 0]));
        let jobs = Arc::new(Jobs::with_places(1));
        let (search, plot, second) = (jobs.announce(1), jobs.announce(2), jobs.announce(3));
        let done = jobs.run_in(&jobs.search, 1, &search, || {
            let plotted = jobs.run(2, &plot, || Some("plot"));
            let (other, stop) = (Arc::clone(&jobs), second.clone());
            let waits = std::thread::spawn(move || {
                other.run_in(&other.search, 3, &stop, || Some("second search"))
            });
            std::thread::sleep(Duration::from_millis(50));
            jobs.cancel(3);
            Some((plotted, waits.join().unwrap()))
        });
        assert_eq!(done, Some((Some("plot"), None)));
        assert_eq!((*lock(&jobs.search.free), *lock(&jobs.places.free)), (1, 1));
        assert!(lock(&jobs.known).is_empty());
    }

    #[test]
    fn no_more_plots_run_at_once_than_there_are_places() {
        let jobs = Arc::new(Jobs::with_places(2));
        let (running, most) = (Arc::new(Mutex::new(0)), Arc::new(Mutex::new(0)));
        let threads: Vec<_> = (0..8)
            .map(|id| {
                let (jobs, running, most) = (jobs.clone(), running.clone(), most.clone());
                let stop = jobs.announce(id);
                std::thread::spawn(move || {
                    jobs.run(id, &stop, || {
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
                        Some(())
                    })
                })
            })
            .collect();
        for t in threads {
            assert!(t.join().unwrap().is_some());
        }
        assert_eq!((*lock(&most), *lock(&jobs.places.free)), (2, 2));
    }

    #[test]
    fn jobs_run_after_a_panic() {
        let jobs = Arc::new(Jobs::with_places(1));
        let stop = jobs.announce(1);
        let other = Arc::clone(&jobs);
        assert!(
            std::thread::spawn(move || other.run::<()>(1, &stop, || panic!("test")))
                .join()
                .is_err()
        );
        let stop = jobs.announce(2);
        assert_eq!(jobs.run(2, &stop, || Some(5)), Some(5));
    }

    #[test]
    fn answers_start_with_time_and_version() {
        let mut request = vec![0; 64];
        request[0] = 1;
        request.extend(b"x = y");
        assert!(!is_long(&request));
        let bytes = timed_answer(&request, &Stop::default()).unwrap();
        assert!(f64::from_le_bytes(bytes[..8].try_into().unwrap()) > 0.0);
        let end = 12 + ENGINE_VERSION.len();
        assert_eq!(&bytes[12..end], ENGINE_VERSION.as_bytes());
        assert!(bytes[end..].starts_with(b"{\"ok\":true"));
    }
}
