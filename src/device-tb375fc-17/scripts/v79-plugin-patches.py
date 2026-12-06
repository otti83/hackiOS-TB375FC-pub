#!/usr/bin/env python3
r'''HakiOS v79 build-time patches (after v75..v78). Off without their boot-arg bits (mpl):
  bit 128  shader diagnostics. While the front end makes a render pipeline whose fragment function name contains "fixed_frag_lph" it prints "HKWATCH begin <name>" and, after the
           creation, "HKWATCH end" on stderr, and counts the creation as "watched". The render server's stderr is a pipe read by a plug-in thread, which forwards the lines
           between the markers (at most 220) through the plug-in log as "pl: sdb <line>". In a watched creation:
             - Mesa prints its compiler statistics (BIFROST_MESA_DEBUG=statsfull: instructions, registers, spills, pipe usage: A / FMA / CVT / SFU / LS / V / T);
             - the runtime prints for each fragment module made "HKSPV n<words> inst blk bcond spec specid relaxed f16t f64t cvt smp ext fop caps entry" (what the translator hands PanVK:
               SPIR-V size, spec constants, RelaxedPrecision decorations, 16-bit float types, conversions, image samples...), and the module itself as base64 lines
               "HKSPV64 <n> <chunk>" (the first one; decode and `spirv-dis` on the PC).
  bit 256  ablation for timing only (the picture is wrong): the draws of the pipeline fixed_frag_lph_cph are left out (NATIVE_METAL_SKIP_PIPELINE).
Usage: v79-plugin-patches.py plugin|frontend <plug-in source dir>  |  rust <metal2vulkan dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


SPV_DIAG_RS = r'''//! HakiOS v79 (M2V_SPVLOG=1, boot-arg mpl bit 128): what the translator hands PanVK for a fragment function the front end is watching (a render pipeline made between its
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
'''


if mode == 'plugin':
    patch(root + '/NativeMaliMetalPlugin.mm', [
        ('    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n',
         '    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n'
         '    if (mplv & 128) setenv("M2V_SPVLOG", "1", 1);   // v79f: SPIR-V statistics of the watched pipelines, through the plug-in log (no stderr tap, no Mesa env: v79 was killed by the sandbox, reason 25/0xdd)\n'
         '    if (mplv & 256) setenv("NATIVE_METAL_SKIP_PIPELINE", "fixed_frag_lph_cph", 1);   // v79: ablation, timing only\n', 1),
    ])
    print('plugin: mpl bit 128 (shader diagnostics, stderr tap), bit 256 (skip fixed_frag_lph_cph)')
elif mode == 'frontend':
    patch(root + '/frontend/NativeBridgeMetalFrontend.mm', [
        ('static std::atomic<unsigned> gHkTimedSeq{0},gHkDdLines{0};\n',
         'static std::atomic<unsigned> gHkTimedSeq{0},gHkDdLines{0};\n'
         r'''// v79 (M2V_SPVLOG): a render pipeline whose fragment function is "fixed_frag_lph..." is made between two marker lines on stderr; the runtime and Mesa print their statistics inside.
static std::atomic<int> gHkWatchDepth{0};
extern "C" bool hakios_watch_on(void) {return gHkWatchDepth.load()>0;}
struct HkWatch {
 bool on=false;
 explicit HkWatch(NSString *name) {
  static const bool enabled=getenv("M2V_SPVLOG")!=nullptr;
  if(enabled && name && [name containsString:@"fixed_frag_lph"]) {
   on=true;gHkWatchDepth++;
  }
 }
 ~HkWatch() {if(on)gHkWatchDepth--;}
};
''', 1),
        (' HkPipeGuard hkGuard_;NmbRenderPipeline *handle=nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);\n',
         ' HkPipeGuard hkGuard_;HkWatch hkWatch_(d.fragmentFunction.name);NmbRenderPipeline *handle=nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);\n', 1),
    ])
    print('frontend: watch markers around the creation of the fixed_frag_lph pipelines')
elif mode == 'rust':
    src = root + '/crates/metal2vulkan-runtime/src/'
    open(src + 'spv_diag.rs', 'w').write(SPV_DIAG_RS)
    patch(src + 'lib.rs', [('mod pass_time;   // HakiOS v78\n', 'mod pass_time;   // HakiOS v78\nmod spv_diag;   // HakiOS v79\n', 1)])
    patch(src + 'pipeline/objects.rs', [(
        '        let raw = unsafe { shared.vk().create_shader_module(&info, None) }.map_err(vulkan)?;\n        Ok::<_, Error>(ShaderModule { raw })\n',
        '        let raw = unsafe { shared.vk().create_shader_module(&info, None) }.map_err(vulkan)?;\n        crate::spv_diag::note(spirv);   // HakiOS v79 (M2V_SPVLOG)\n        Ok::<_, Error>(ShaderModule { raw })\n', 1)])
    print('rust: spv_diag.rs (SPIR-V statistics and dump of the watched fragment modules)')
else:
    raise SystemExit('mode?')
