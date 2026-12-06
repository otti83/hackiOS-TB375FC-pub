//! HakiOS v78: the GPU time of the big render passes (M2V_PASSTIME=<from>:<to>, uptime seconds; boot-arg mpl bit 64). A timestamp is written before a pass of at least 2 Mpx
//! (after everything before it) and after it (`render/pass_steps.rs`: `begin`, `after`); a thread reads them back and logs one line a pass through the plug-in's logger.
//! Per-draw timestamps are not taken: a tiler runs the draws of a pass tile by tile at its end, so a draw has no interval of its own.
use ash::vk;
use ash::vk::Handle;
use std::collections::HashMap;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Mutex, OnceLock};

const MAX_PASSES: u32 = 80;
static PERIOD: AtomicU32 = AtomicU32::new(0);

/// Nanoseconds a timestamp tick is (`timestampPeriod`), told by the device when it is made.
pub(crate) fn set_period(period: f32) {
    PERIOD.store(period.to_bits(), Ordering::Relaxed);
}

struct Pending {
    first: u32,
    seq: u32,
    width: u32,
    height: u32,
    up: f64,
}

struct State {
    from: f64,
    to: f64,
    device: Option<ash::Device>,
    pool: vk::QueryPool,
    next: u32,
    seq: u32,
    open: HashMap<(u64, usize), (u32, u32, u32, u32, f64)>,
    pending: Vec<Pending>,
    last_end: u64,
    reader: bool,
}

static STATE: OnceLock<Option<Mutex<State>>> = OnceLock::new();

fn state() -> Option<&'static Mutex<State>> {
    STATE
        .get_or_init(|| {
            let value = std::env::var("M2V_PASSTIME").ok()?;
            let (from, to) = value.split_once(':')?;
            Some(Mutex::new(State {
                from: from.parse().ok()?,
                to: to.parse().ok()?,
                device: None,
                pool: vk::QueryPool::null(),
                next: 0,
                seq: 0,
                open: HashMap::new(),
                pending: Vec::new(),
                last_end: 0,
                reader: false,
            }))
        })
        .as_ref()
}

#[cfg(target_os = "ios")]
fn uptime() -> f64 {
    extern "C" {
        fn clock_gettime_nsec_np(clock_id: u32) -> u64;
    }
    // SAFETY: a plain libc call; 8 is CLOCK_UPTIME_RAW.
    unsafe { clock_gettime_nsec_np(8) as f64 / 1e9 }
}

#[cfg(not(target_os = "ios"))]
fn uptime() -> f64 {
    0.0
}

#[cfg(target_os = "ios")]
fn log(line: &str) {
    extern "C" {
        fn hakios_plugin_log(line: *const std::os::raw::c_char);
    }
    let mut text = String::from(line);
    text.truncate(190);
    text.push('\0');
    // SAFETY: a NUL-terminated string; the plug-in's logger copies it.
    unsafe { hakios_plugin_log(text.as_ptr() as *const std::os::raw::c_char) };
}

#[cfg(not(target_os = "ios"))]
fn log(_line: &str) {}

/// Before instance `index` of a pass in `cb` begins (outside a render pass): its start timestamp, when its render area is big and the uptime is in the window.
///
/// # Safety
///
/// `cb` is recording outside a render pass, on a queue that writes timestamps.
pub(crate) unsafe fn begin(raw: &ash::Device, cb: vk::CommandBuffer, index: usize, extent: vk::Extent2D) {
    let Some(shared) = state() else { return };
    if u64::from(extent.width) * u64::from(extent.height) < 2_000_000 {
        return;
    }
    let up = uptime();
    let Ok(mut s) = shared.lock() else { return };
    if up < s.from || up >= s.to || s.seq >= MAX_PASSES {
        return;
    }
    let key = (cb.as_raw(), index);
    if s.open.contains_key(&key) {
        return;
    }
    if s.pool == vk::QueryPool::null() {
        let info = vk::QueryPoolCreateInfo::default()
            .query_type(vk::QueryType::TIMESTAMP)
            .query_count(2 * MAX_PASSES);
        // SAFETY: the caller's device; `info` is valid.
        match unsafe { raw.create_query_pool(&info, None) } {
            Ok(pool) => {
                s.pool = pool;
                s.device = Some(raw.clone());
            }
            Err(_) => {
                s.seq = MAX_PASSES;
                return;
            }
        }
    }
    let first = s.next;
    s.next += 2;
    s.seq += 1;
    let seq = s.seq;
    let pool = s.pool;
    // SAFETY: the caller's contract; the pair of queries is fresh (the pool holds one pair a pass, at most MAX_PASSES of them).
    unsafe {
        raw.cmd_reset_query_pool(cb, pool, first, 2);
        raw.cmd_write_timestamp(cb, vk::PipelineStageFlags::BOTTOM_OF_PIPE, pool, first);
    }
    s.open.insert(key, (first, seq, extent.width, extent.height, up));
}

/// After the render pass of instance `index` ended in `cb`: its end timestamp, and the pass is read back by the thread.
///
/// # Safety
///
/// `cb` is recording outside a render pass.
pub(crate) unsafe fn end(raw: &ash::Device, cb: vk::CommandBuffer, index: usize) {
    let Some(shared) = state() else { return };
    let Ok(mut s) = shared.lock() else { return };
    let Some((first, seq, width, height, up)) = s.open.remove(&(cb.as_raw(), index)) else {
        return;
    };
    let pool = s.pool;
    // SAFETY: the caller's contract; the pair was reset and written by `begin` in this command buffer.
    unsafe { raw.cmd_write_timestamp(cb, vk::PipelineStageFlags::BOTTOM_OF_PIPE, pool, first + 1) };
    s.pending.push(Pending { first, seq, width, height, up });
    if !s.reader {
        s.reader = true;
        let _ = std::thread::Builder::new()
            .name("m2v-passtime".into())
            .spawn(reader);
    }
}

fn reader() {
    loop {
        std::thread::sleep(std::time::Duration::from_millis(250));
        let Some(shared) = state() else { return };
        let Ok(mut s) = shared.lock() else { return };
        let Some(device) = s.device.clone() else { continue };
        let pool = s.pool;
        let period = f64::from(f32::from_bits(PERIOD.load(Ordering::Relaxed)));
        let pending = std::mem::take(&mut s.pending);
        let mut keep = Vec::new();
        for p in pending {
            // Each query's value, then its availability.
            let mut results = [[0u64; 2]; 2];
            // SAFETY: the pair was written by work that may still be running; the results are 64-bit with availability, two words a query.
            let read = unsafe {
                device.get_query_pool_results(
                    pool,
                    p.first,
                    &mut results,
                    vk::QueryResultFlags::TYPE_64 | vk::QueryResultFlags::WITH_AVAILABILITY,
                )
            };
            let ready = matches!(read, Ok(()) | Err(vk::Result::NOT_READY))
                && results[0][1] != 0
                && results[1][1] != 0;
            if !ready {
                keep.push(p);
                continue;
            }
            let (start, end) = (results[0][0], results[1][0]);
            let us = (end.saturating_sub(start) as f64 * period / 1000.0) as u64;
            let gap = if s.last_end != 0 && start >= s.last_end {
                ((start - s.last_end) as f64 * period / 1000.0) as u64
            } else {
                0
            };
            s.last_end = end;
            log(&format!(
                "pl: gt q{} t={:.3} {}x{} us {} gap {}",
                p.seq, p.up, p.width, p.height, us, gap
            ));
        }
        s.pending = keep;
    }
}
