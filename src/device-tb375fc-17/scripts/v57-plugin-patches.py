#!/usr/bin/env python3
r'''HakiOS v57 build-time patches for the Metal plug-in (called by scripts/build-metal-plugin.sh; everything is off unless a boot-arg turns it on).
  rust   <metal2vulkan clone>   queue_plan(): env M2V_MAX_QUEUES (1..4, default 4 = unchanged) limits the VkQueues the logical queues share round robin.
                                With 1, the render server's MTLCommandQueue and the presenter's blit queue are ONE VkQueue = one CSF group: no group switch
                                between the render job and the blit job (v56 trace: g1 = render, g2 = blit, same address space; K lines: 0.7 / 2.9 ms gaps).
  plugin <plug-in source dir>   boot-arg mq=1 -> setenv M2V_MAX_QUEUES=1 (the plug-in's constructor, before any device exists);
                                boot-arg mpl=1 -> a one-line log per render pass (cb index, target, colour/depth/stencil load+store, draws before it) for the
                                window htsyn+0.8 .. htsyn+3.0 s of uptime (the unlock animation), at most 300 lines, through the plug-in's mlog.
Usage: v57-plugin-patches.py rust|plugin <dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b in edits:
        assert s.count(a) == 1, (path, a[:80])
        s = s.replace(a, b)
    open(path, 'w').write(s)


if mode == 'rust':
    patch(root + '/crates/metal2vulkan-runtime/src/device/create.rs', [(
        '    let present = order.split_off(order.len().min(MAX_QUEUES as usize));',
        '    // HakiOS v57: M2V_MAX_QUEUES (1..=4) takes fewer VkQueues for the round robin; the rest become presenting queues as before.\n'
        '    let max_queues = std::env::var("M2V_MAX_QUEUES").ok().and_then(|v| v.parse::<usize>().ok()).filter(|n| (1..=MAX_QUEUES as usize).contains(n)).unwrap_or(MAX_QUEUES as usize);\n'
        '    let present = order.split_off(order.len().min(max_queues));')])
    print('rust: M2V_MAX_QUEUES in queue_plan')
elif mode == 'plugin':
    p = root + '/NativeMaliMetalPlugin.mm'
    old = '__attribute__((constructor)) static void hakios_panvk_v11(void) { setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 0); }\n'
    new = r'''// HakiOS v57: the value of "name=value" in the kernel boot-args (before any device exists).
static int hakios_bootarg_val(const char *name, char *out, size_t n) {
    char args[2048] = {};
    size_t size = sizeof args - 1;
    if (sysctlbyname("kern.bootargs", args, &size, NULL, 0) != 0) return 0;
    const size_t l = strlen(name);
    for (const char *at = args; (at = strstr(at, name)); at += l) {
        if ((at != args && at[-1] != ' ') || at[l] != '=') continue;
        const char *v = at + l + 1;
        size_t k = strcspn(v, " ");
        if (k >= n) k = n - 1;
        memcpy(out, v, k);
        out[k] = 0;
        return 1;
    }
    return 0;
}
__attribute__((constructor)) static void hakios_panvk_v11(void) {
    setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 0);
    char v[32];
    // mq=1: one VkQueue (one CSF group) for every Metal command queue of the process (metal2vulkan: M2V_MAX_QUEUES).
    if (hakios_bootarg_val("mq", v, sizeof v) && v[0] == '1') setenv("M2V_MAX_QUEUES", "1", 1);
    // mpl=1: the render passes of the unlock animation are logged (window = the synthetic swipe htsyn, default 240 s, +0.8 .. +3.0 s of uptime).
    if (hakios_bootarg_val("mpl", v, sizeof v) && v[0] == '1') {
        int synth = 240;
        char s[32];
        if (hakios_bootarg_val("htsyn", s, sizeof s) && atoi(s) > 0) synth = atoi(s);
        char w[64];
        snprintf(w, sizeof w, "%d.8:%d.0", synth, synth + 3);
        setenv("NATIVE_METAL_PASSLOG", w, 1);
    }
}
'''
    patch(p, [(old, new)])
    # a C entry point for the front end (same binary) to write a line to the kernel log
    s = open(p).read()
    s += '\nextern "C" void hakios_plugin_log(const char *line) { mlog("%s", line); }   // HakiOS v57: for the front end\n'
    open(p, 'w').write(s)
    f = root + '/frontend/NativeBridgeMetalFrontend.mm'
    patch(f, [(' NmbRenderPassDescriptor pass={};\n _dumpPasses++;\n', r''' NmbRenderPassDescriptor pass={};
 _dumpPasses++;
 {   // HakiOS v57 (boot-arg mpl=1): one line per render pass in the unlock window
  // thread-safe: C++ magic statics for the parse, an atomic counter for the line limit (the encoders are made on several threads)
  struct PassLogCfg {bool on;double from,to;};
  static const PassLogCfg plc=[]{PassLogCfg c={false,0,0};const char *pv=getenv("NATIVE_METAL_PASSLOG");if(pv && sscanf(pv,"%lf:%lf",&c.from,&c.to)==2)c.on=true;return c;}();
  static std::atomic<unsigned> plines(0);
  if(plc.on && plines.load(std::memory_order_relaxed)<300) {
   const double up=(double)clock_gettime_nsec_np(CLOCK_UPTIME_RAW)/1e9;
   if(up>=plc.from && up<plc.to && plines.fetch_add(1,std::memory_order_relaxed)<300) {
    MTLRenderPassColorAttachmentDescriptor *c0=d.colorAttachments[0];
    char line[300];
    snprintf(line,sizeof line,"pl: t=%.3f cb%llu pass%u rt %lux%lu c0 %lux%lu f%lu load%lu store%lu%s depth l%lu s%lu stencil l%lu s%lu draws-before %u",up,
     (unsigned long long)(gAppCommits.load()+1),_dumpPasses,(unsigned long)d.renderTargetWidth,(unsigned long)d.renderTargetHeight,
     (unsigned long)(c0.texture?c0.texture.width:0),(unsigned long)(c0.texture?c0.texture.height:0),(unsigned long)(c0.texture?c0.texture.pixelFormat:0),
     (unsigned long)c0.loadAction,(unsigned long)c0.storeAction,c0.resolveTexture?" resolve":"",
     (unsigned long)(d.depthAttachment.texture?d.depthAttachment.loadAction:9),(unsigned long)(d.depthAttachment.texture?d.depthAttachment.storeAction:9),
     (unsigned long)(d.stencilAttachment.texture?d.stencilAttachment.loadAction:9),(unsigned long)(d.stencilAttachment.texture?d.stencilAttachment.storeAction:9),
     (unsigned)encodedWork.draws);
    hakios_plugin_log(line);
   }
  }
 }
''')])
    s = open(f).read()
    # the declaration of the plug-in's C entry point, before the class implementation that uses it
    anchor = 'static std::atomic<uint64_t> gAppCommits;\n'
    assert s.count(anchor) == 1
    s = s.replace(anchor, 'extern "C" void hakios_plugin_log(const char *line);   // HakiOS v57 (NativeMaliMetalPlugin.mm)\n' + anchor)
    open(f, 'w').write(s)
    print('plugin: boot-args mq / mpl, pass log')
else:
    sys.exit('usage')
