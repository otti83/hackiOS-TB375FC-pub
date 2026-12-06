//! HakiOS v79 (M2V_SPVLOG=1, boot-arg mpl bit 128): what the translator hands PanVK for a fragment function the front end is watching (a render pipeline made between its
//! "watch" markers): the SPIR-V's statistics on one line and the module itself as base64 lines, on stderr, where the plug-in's tap forwards them to the log.

#[cfg(target_os = "ios")]
fn watching() -> bool {
    extern "C" {
        fn hakios_watch_on() -> bool;
    }
    // SAFETY: a plain function of the front end, no arguments.
    unsafe { hakios_watch_on() }
}

#[cfg(not(target_os = "ios"))]
fn watching() -> bool {
    false
}

#[cfg(target_os = "ios")]
fn out(line: &str) {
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
fn out(_line: &str) {}

fn on() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("M2V_SPVLOG").is_some())
}

static DUMPED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// The words of a module just made for a pipeline: its statistics (a fragment module of at least 300 words, while a watched pipeline is being made).
pub(crate) fn note(words: &[u32]) {
    if !on() || words.len() < 300 || words[0] != 0x0723_0203 || !watching() {
        return;
    }
    let (mut at, mut fragment, mut entry) = (5usize, false, String::new());
    let (mut inst, mut blocks, mut bcond, mut spec, mut specid) = (0u32, 0u32, 0u32, 0u32, 0u32);
    let (mut relaxed, mut f16, mut f64t, mut cvt, mut samples, mut ext, mut fops) = (0u32, 0u32, 0u32, 0u32, 0u32, 0u32, 0u32);
    let mut caps: Vec<u32> = Vec::new();
    while at < words.len() {
        let w = words[at];
        let count = (w >> 16) as usize;
        let op = w & 0xffff;
        if count == 0 || at + count > words.len() {
            break;
        }
        inst += 1;
        match op {
            15 => {
                if count > 3 && words[at + 1] == 4 {
                    fragment = true;
                    let mut name = Vec::new();
                    'name: for &word in &words[at + 3..at + count] {
                        for byte in word.to_le_bytes() {
                            if byte == 0 {
                                break 'name;
                            }
                            name.push(byte);
                        }
                    }
                    entry = String::from_utf8_lossy(&name).into_owned();
                }
            }
            17 => {
                if caps.len() < 14 && count >= 2 {
                    caps.push(words[at + 1]);
                }
            }
            22 => {
                if count >= 3 {
                    match words[at + 2] {
                        16 => f16 += 1,
                        64 => f64t += 1,
                        _ => {}
                    }
                }
            }
            71 => {
                if count >= 3 {
                    match words[at + 2] {
                        0 => relaxed += 1,
                        1 => specid += 1,
                        _ => {}
                    }
                }
            }
            48..=52 => spec += 1,
            248 => blocks += 1,
            250 => bcond += 1,
            87..=97 => samples += 1,
            115 => cvt += 1,
            12 => ext += 1,
            129 | 131 | 133 | 136 => fops += 1,
            _ => {}
        }
        at += count;
    }
    if !fragment {
        return;
    }
    out(&format!(
        "pl: spv n{} inst{} blk{} bc{} spec{} sid{} rlx{} f16t{} f64t{} cvt{} smp{} ext{} fop{} caps{:?} {}",
        words.len(),
        inst,
        blocks,
        bcond,
        spec,
        specid,
        relaxed,
        f16,
        f64t,
        cvt,
        samples,
        ext,
        fops,
        caps,
        entry
    ));
    if words.len() >= 900 && !DUMPED.swap(true, std::sync::atomic::Ordering::Relaxed) {
        dump(words);
    }
}

fn dump(words: &[u32]) {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bytes: Vec<u8> = words.iter().flat_map(|w| w.to_le_bytes()).collect();
    out(&format!("pl: spv64 begin bytes {}", bytes.len()));
    for (line, chunk) in bytes.chunks(114).enumerate() {
        let mut text = String::with_capacity(160);
        for triple in chunk.chunks(3) {
            let b = [triple[0], *triple.get(1).unwrap_or(&0), *triple.get(2).unwrap_or(&0)];
            let n = (u32::from(b[0]) << 16) | (u32::from(b[1]) << 8) | u32::from(b[2]);
            text.push(TABLE[((n >> 18) & 63) as usize] as char);
            text.push(TABLE[((n >> 12) & 63) as usize] as char);
            text.push(if triple.len() > 1 { TABLE[((n >> 6) & 63) as usize] as char } else { '=' });
            text.push(if triple.len() > 2 { TABLE[(n & 63) as usize] as char } else { '=' });
        }
        out(&format!("pl: spv64 {} {}", line, text));
    }
}
