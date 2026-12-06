#!/usr/bin/env python3
r'''HakiOS v78 build-time patches (after v75..v77). Off without their boot-arg bits (mpl):
  bit 64  M2V_PASSTIME=<from>:<to>  GPU time of every render pass of at least 2 Mpx (Vulkan timestamps before and after the pass, read back by a thread and logged as
          "pl: gt q<n> t=<uptime> <w>x<h> us <gpu us> gap <us since the end of the previous timed pass>"; at most 80 passes in the window of the pass log);
          the front end logs, for the same passes, "pl: fn <id> <fragment function>" once per function and "pl: dd q<n> n<draws> o<line>: <fn>.<b|o><vertices>/<scissor w>x<h> ..." with one token per
          draw (b = blending enabled). Per-draw GPU timestamps are not taken: on a tiler the draws of a pass run tile by tile at its end, a draw has no interval of its own.
  bit 32  also M2V_NO_SRGB_TWIN=1: the display surfaces' shadows (private, Metal usage exactly RenderTarget|ShaderRead, >= 2 Mpx) list no sRGB twin view, so their image is
          not MUTABLE_FORMAT; and the image log gets "pl: imgm" lines (the memory requirement of big OPTIMAL images against the linear size: a different size means PanVK laid it out
          compressed).
Usage: v78-plugin-patches.py plugin|frontend <plug-in source dir>  |  rust <metal2vulkan dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


PASS_TIME_RS = r'''//! HakiOS v78: the GPU time of the big render passes (M2V_PASSTIME=<from>:<to>, uptime seconds; boot-arg mpl bit 64). A timestamp is written before a pass of at least 2 Mpx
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
'''

if mode == 'plugin':
    patch(root + '/NativeMaliMetalPlugin.mm', [
        ('    if (mplv & 32) setenv("NATIVE_METAL_SHADOW", "1", 1);   // v77: AFBC-capable shadows of the display surfaces\n',
         '    if (mplv & 32) { setenv("NATIVE_METAL_SHADOW", "1", 1); setenv("M2V_NO_SRGB_TWIN", "1", 1); }   // v77: AFBC-capable shadows of the display surfaces; v78: made without the sRGB twin view\n', 1),
        ('        setenv("NATIVE_METAL_PASSLOG", w, 1);\n',
         '        setenv("NATIVE_METAL_PASSLOG", w, 1);\n        if (mplv & 64) setenv("M2V_PASSTIME", w, 1);   // v78: GPU time of the big passes in the same window\n', 1),
    ])
    print('plugin: mpl bit 64 (pass timestamps), bit 32 also M2V_NO_SRGB_TWIN')
elif mode == 'frontend':
    patch(root + '/frontend/NativeBridgeMetalFrontend.mm', [
        ('@property(nonatomic) uint32_t hkDraws,hkBlend;\n@property(nonatomic) BOOL hkBlendOn;\n',
         '@property(nonatomic) uint32_t hkDraws,hkBlend;\n@property(nonatomic) BOOL hkBlendOn;\n'
         '@property(nonatomic,strong) NSMutableString *hkTok;   // v78: one token per draw of a timed pass\n'
         '@property(nonatomic) uint32_t hkSeq,hkVc,hkFn,hkRtW,hkRtH,hkScW,hkScH;\n', 1),
        ('@property(nonatomic) BOOL hkBlend;              // v76: a colour attachment of the pipeline has blending enabled\n',
         '@property(nonatomic) BOOL hkBlend;              // v76: a colour attachment of the pipeline has blending enabled\n'
         '@property(nonatomic) uint32_t hkFn;             // v78: the id of its fragment function name (hkFnId)\n', 1),
        ('extern "C" void hakios_plugin_log(const char *line);   // HakiOS v57 (NativeMaliMetalPlugin.mm)\n',
         'extern "C" void hakios_plugin_log(const char *line);   // HakiOS v57 (NativeMaliMetalPlugin.mm)\n'
         r'''// ---- HakiOS v78: draw descriptors of the timed passes (see v78-plugin-patches.py)
static std::mutex gHkFnMu;
static NSMutableDictionary *gHkFnIds;      // fragment function name -> id (1...)
static uint64_t gHkFnLogged[4];            // ids whose "pl: fn" line was written
static std::atomic<unsigned> gHkTimedSeq{0},gHkDdLines{0};
static uint32_t hkFnId(NSString *name) {
 if(!name)return 0;
 std::lock_guard<std::mutex> lock(gHkFnMu);
 if(!gHkFnIds)gHkFnIds=[NSMutableDictionary dictionary];
 NSNumber *known=gHkFnIds[name];
 if(known)return known.unsignedIntValue;
 const uint32_t id=(uint32_t)gHkFnIds.count+1;
 gHkFnIds[name]=@(id);
 return id;
}
static void hkFnLog(uint32_t id) {
 if(!id || id>=256)return;
 NSString *found=nil;
 {
  std::lock_guard<std::mutex> lock(gHkFnMu);
  if(gHkFnLogged[id>>6]&(1ull<<(id&63)))return;
  gHkFnLogged[id>>6]|=1ull<<(id&63);
  for(NSString *name in gHkFnIds)if([gHkFnIds[name] unsignedIntValue]==id){found=name;break;}
 }
 if(!found)return;
 char l[200];snprintf(l,sizeof l,"pl: fn %u %.150s",id,found.UTF8String);
 hakios_plugin_log(l);
}
static void hkNoteDrawTok(NBEncoder *e) {
 hkFnLog(e.hkFn);
 [e.hkTok appendFormat:@"%u.%c%u/%ux%u ",e.hkFn,e.hkBlendOn?'b':'o',e.hkVc,e.hkScW,e.hkScH];
 e.hkVc=0;
}
''', 1),
        (' for(unsigned hk=0;hk<8;hk++)if(d.colorAttachments[hk].blendingEnabled)state.hkBlend=YES;   // v76\n',
         ' for(unsigned hk=0;hk<8;hk++)if(d.colorAttachments[hk].blendingEnabled)state.hkBlend=YES;   // v76\n state.hkFn=hkFnId(d.fragmentFunction.name);   // v78\n', 1),
        (' self.hkBlendOn=((NBRenderPipeline *)state).hkBlend;   // v76\n',
         ' self.hkBlendOn=((NBRenderPipeline *)state).hkBlend;   // v76\n self.hkFn=((NBRenderPipeline *)state).hkFn;   // v78\n', 1),
        (' self.hkDraws++;if(self.hkBlendOn)self.hkBlend++;   // v76\n',
         ' self.hkDraws++;if(self.hkBlendOn)self.hkBlend++;   // v76\n if(self.hkTok)hkNoteDrawTok(self);   // v78\n', 3),
        ('- (void)drawPrimitives:(MTLPrimitiveType)t vertexStart:(NSUInteger)s vertexCount:(NSUInteger)n instanceCount:(NSUInteger)i baseInstance:(NSUInteger)b {\n',
         '- (void)drawPrimitives:(MTLPrimitiveType)t vertexStart:(NSUInteger)s vertexCount:(NSUInteger)n instanceCount:(NSUInteger)i baseInstance:(NSUInteger)b {\n self.hkVc=(uint32_t)n;   // v78\n', 1),
        ('                instanceCount:(NSUInteger)i baseVertex:(NSInteger)v baseInstance:(NSUInteger)bi {\n',
         '                instanceCount:(NSUInteger)i baseVertex:(NSInteger)v baseInstance:(NSUInteger)bi {\n self.hkVc=(uint32_t)n;   // v78 (the index count)\n', 1),
        (' const std::array<uint64_t,4> values={r.x,r.y,r.width,r.height};\n',
         ' const std::array<uint64_t,4> values={r.x,r.y,r.width,r.height};\n self.hkScW=(uint32_t)r.width;self.hkScH=(uint32_t)r.height;   // v78\n', 1),
        (' NBRenderEncoder *hkEnc=[NBRenderEncoder new];hkEnc.hkLine=hkPl;   // v76\n',
         ' NBRenderEncoder *hkEnc=[NBRenderEncoder new];hkEnc.hkLine=hkPl;   // v76\n'
         ' hkEnc.hkRtW=(uint32_t)d.renderTargetWidth;hkEnc.hkRtH=(uint32_t)d.renderTargetHeight;hkEnc.hkScW=hkEnc.hkRtW;hkEnc.hkScH=hkEnc.hkRtH;   // v78\n'
         ' if(hkPl && d.colorAttachments[0].texture && (uint64_t)d.colorAttachments[0].texture.width*d.colorAttachments[0].texture.height>=2000000) {   // v78: a big pass of the pass-log window\n'
         '  hkEnc.hkTok=[NSMutableString string];hkEnc.hkSeq=++gHkTimedSeq;\n'
         '  hkEnc.hkLine=[hkPl stringByAppendingFormat:@" q%u",hkEnc.hkSeq];\n'
         ' }\n', 1),
        (' if(self.hkLine){char hkl[200];snprintf(hkl,sizeof hkl,"%s D%u B%u",self.hkLine.UTF8String,self.hkDraws,self.hkBlend);hakios_plugin_log(hkl);self.hkLine=nil;}   // v76\n',
         ' if(self.hkLine){char hkl[200];snprintf(hkl,sizeof hkl,"%s D%u B%u",self.hkLine.UTF8String,self.hkDraws,self.hkBlend);hakios_plugin_log(hkl);self.hkLine=nil;}   // v76\n'
         r''' if(self.hkTok.length) {   // v78: the draws of a timed pass, a line of tokens at a time
  NSString *all=self.hkTok;NSUInteger pos=0,lines=0;
  while(pos<all.length && gHkDdLines.load()<140) {
   NSUInteger len=MIN((NSUInteger)160,all.length-pos);
   if(pos+len<all.length) {
    NSRange space=[all rangeOfString:@" " options:NSBackwardsSearch range:NSMakeRange(pos,len)];
    if(space.location!=NSNotFound && space.location>pos)len=space.location+1-pos;
   }
   char l[200];snprintf(l,sizeof l,"pl: dd q%u n%u o%lu: %s",self.hkSeq,self.hkDraws,(unsigned long)lines,[all substringWithRange:NSMakeRange(pos,len)].UTF8String);
   gHkDdLines++;hakios_plugin_log(l);pos+=len;lines++;
  }
  self.hkTok=nil;
 }
''', 1),
    ])
    print('frontend: draw descriptor tokens, fragment function table')
elif mode == 'rust':
    src = root + '/crates/metal2vulkan-runtime/src/'
    open(src + 'pass_time.rs', 'w').write(PASS_TIME_RS)
    patch(src + 'lib.rs', [('mod gpu_time;\n', 'mod gpu_time;\nmod pass_time;   // HakiOS v78\n', 1)])
    patch(src + 'render/pass_steps.rs', [
        ('        let positioned = self.instances.get(index).and_then(|i| i.positioned);\n',
         '        // HakiOS v78: the GPU time of a big pass (M2V_PASSTIME): its start timestamp, outside the render pass.\n'
         '        // SAFETY: the caller\'s contract: `command_buffer` records outside a render pass.\n'
         '        unsafe { crate::pass_time::begin(raw, command_buffer, index, self.render_area.extent) };\n'
         '        let positioned = self.instances.get(index).and_then(|i| i.positioned);\n', 1),
        ('        // SAFETY: the caller\'s contract.\n        unsafe {\n            let reformat = self\n',
         '        // SAFETY: the caller\'s contract.\n        unsafe {\n            crate::pass_time::end(raw, command_buffer, index);   // HakiOS v78\n            let reformat = self\n', 1),
    ])
    patch(src + 'device/mod.rs', [(
        '        // SAFETY: as above, `calibration` enabled; the loader serves `vkGetDeviceProcAddr` once\n',
        '        crate::pass_time::set_period(limits.timestamp_period);   // HakiOS v78\n'
        '        // SAFETY: as above, `calibration` enabled; the loader serves `vkGetDeviceProcAddr` once\n', 1)])
    patch(src + 'image_plan.rs', [(
        '    if let Some(twin) = srgb_twin(pf) {\n',
        '    if let Some(twin) = srgb_twin(pf).filter(|_| !hakios_no_twin(usage, layout)) {\n', 1)])
    with open(src + 'image_plan.rs', 'a') as f:
        f.write('''
/// HakiOS v78 (M2V_NO_SRGB_TWIN, boot-arg mpl bit 32): a private 2D colour texture of one level whose Metal usage is exactly `RenderTarget | ShaderRead` and of at least
/// 2 Mpx (the display surfaces' shadows) lists no sRGB twin view, so its image is not `MUTABLE_FORMAT` and a driver that compresses images may compress it (PanVK: AFBC).
fn hakios_no_twin(usage: TextureUsage, layout: &TextureLayout) -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    let wanted = TextureUsage::RENDER_TARGET | TextureUsage::SHADER_READ;
    *ON.get_or_init(|| std::env::var_os("M2V_NO_SRGB_TWIN").is_some())
        && usage.contains(wanted)
        && usage.difference(wanted).is_empty()
        && layout.texture_type == TextureType::Type2D
        && layout.levels == 1
        && layout.layers == 1
        && layout.samples <= 1
        && u64::from(layout.extent[0]) * u64::from(layout.extent[1]) >= 2_000_000
}
''')
    patch(src + 'creation.rs', [
        ('    // SAFETY: the caller\'s.\n    unsafe { device.create_image(info, None) }.map_err(vulkan)\n}\n',
         '    // SAFETY: the caller\'s.\n    let made = unsafe { device.create_image(info, None) }.map_err(vulkan)?;\n    hakios_log_image_made(device, info, made);   // HakiOS v78\n    Ok(made)\n}\n', 1),
        ('#[cfg(not(target_os = "ios"))]\nfn hakios_log_image(_info: &vk::ImageCreateInfo<\'_>) {}\n',
         '#[cfg(not(target_os = "ios"))]\nfn hakios_log_image(_info: &vk::ImageCreateInfo<\'_>) {}\n'
         r'''
/// HakiOS v78 (M2V_IMGLOG): what the driver made of a big OPTIMAL colour image: its memory requirement against the linear size of its pixels. A size that is not the
/// linear one means the driver laid the image out another way (PanVK: AFBC adds its header blocks and pads the tiles).
#[cfg(target_os = "ios")]
fn hakios_log_image_made(device: &ash::Device, info: &vk::ImageCreateInfo<'_>, image: vk::Image) {
    use std::sync::atomic::{AtomicU32, Ordering};
    extern "C" {
        fn hakios_plugin_log(line: *const std::os::raw::c_char);
    }
    static COUNT: AtomicU32 = AtomicU32::new(0);
    if std::env::var_os("M2V_IMGLOG").is_none()
        || info.tiling != vk::ImageTiling::OPTIMAL
        || info.image_type != vk::ImageType::TYPE_2D
        || u64::from(info.extent.width) * u64::from(info.extent.height) < 2_000_000
        || COUNT.fetch_add(1, Ordering::Relaxed) >= 40
    {
        return;
    }
    // SAFETY: the image was just made by this device.
    let need = unsafe { device.get_image_memory_requirements(image) };
    let linear = u64::from(info.extent.width) * u64::from(info.extent.height) * 4;
    let line = format!(
        "pl: imgm {}x{} f{} u{:x} F{:x} rq {}/{} lin {} {}\0",
        info.extent.width,
        info.extent.height,
        info.format.as_raw(),
        info.usage.as_raw(),
        info.flags.as_raw(),
        need.size,
        need.alignment,
        linear,
        if need.size == linear { "LINEAR-SIZED" } else { "not linear-sized (compressed/tiled)" },
    );
    // SAFETY: a NUL-terminated string; the plug-in's logger copies it.
    unsafe { hakios_plugin_log(line.as_ptr() as *const std::os::raw::c_char) };
}

#[cfg(not(target_os = "ios"))]
fn hakios_log_image_made(_device: &ash::Device, _info: &vk::ImageCreateInfo<'_>, _image: vk::Image) {}
''', 1),
    ])
    print('rust: pass_time.rs, hooks in pass_steps / device, no sRGB twin for the shadows, imgm log')
else:
    raise SystemExit('mode?')
