#!/usr/bin/env python3
r'''HakiOS v76 build-time patches for the Metal plug-in (called by scripts/build-metal-plugin.sh after the v75 ones). All off without their mpl bit:
  plugin    boot-arg mpl bits: 8 = M2V_IMGLOG=1 (one compact "pl: img ..." line per VkImage creation, 250 at most),
                               16 = M2V_UNKNOWN_NO_STORAGE=1 + M2V_DONTCARE_DISCARD=1 (the two metal2vulkan opt-ins below)
  frontend  the pass-log line moves from the start to the END of the pass and gets "draws N bl M" (draws of the pass, of them with blending enabled
            on colour attachment 0..7 of the pipeline); a pipeline remembers whether any of its colour attachments blends
  rust      creation.rs: the image log; texture_descriptor.rs effective_usage: with M2V_UNKNOWN_NO_STORAGE a texture of Metal usage Unknown is
            ShaderRead | RenderTarget | PixelFormatView (no ShaderWrite: no STORAGE usage, so PanVK may give it AFBC);
            render_target.rs DontCare::of: with M2V_DONTCARE_DISCARD a DontCare store is VK_ATTACHMENT_STORE_OP_DONT_CARE on every device.
Usage: v76-plugin-patches.py plugin|frontend <plug-in source dir>  |  rust <metal2vulkan dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


if mode == 'plugin':
    patch(root + '/NativeMaliMetalPlugin.mm', [(
        '    if (mplv & 4) setenv("NATIVE_METAL_SKIP_PIPELINE", "apply_apl_dimming./p3_clamp./luma_boost.", 1);',
        '    if (mplv & 4) setenv("NATIVE_METAL_SKIP_PIPELINE", "apply_apl_dimming./p3_clamp./luma_boost.", 1);\n'
        '    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n'
        '    if (mplv & 16) { setenv("M2V_UNKNOWN_NO_STORAGE", "1", 1); setenv("M2V_DONTCARE_DISCARD", "1", 1); }   // v76: metal2vulkan opt-ins\n', 1)])
    print('plugin: mpl bits 8 (image log) and 16 (Unknown usage without storage, DontCare store discarded)')
elif mode == 'frontend':
    f = root + '/frontend/NativeBridgeMetalFrontend.mm'
    patch(f, [
        # properties
        ('@property(nonatomic) uint32_t dumpDraws;\n',
         '@property(nonatomic) uint32_t dumpDraws;\n'
         '@property(nonatomic,copy) NSString *hkLine;   // v76: the pass-log line, written at endEncoding with the draw counts\n'
         '@property(nonatomic) uint32_t hkDraws,hkBlend;\n@property(nonatomic) BOOL hkBlendOn;\n', 1),
        ('@property(nonatomic) BOOL skipDraws;            // NATIVE_METAL_SKIP_PIPELINE: its label matches, the draws made with it are left out\n',
         '@property(nonatomic) BOOL skipDraws;            // NATIVE_METAL_SKIP_PIPELINE: its label matches, the draws made with it are left out\n'
         '@property(nonatomic) BOOL hkBlend;              // v76: a colour attachment of the pipeline has blending enabled\n', 1),
        # pipeline creation
        ('state.skipDraws=skipPipelineLabel(d.label) || (d.fragmentFunction.name && skipPipelineLabel(d.fragmentFunction.name));   // v75: also by fragment function name\n',
         'state.skipDraws=skipPipelineLabel(d.label) || (d.fragmentFunction.name && skipPipelineLabel(d.fragmentFunction.name));   // v75: also by fragment function name\n'
         ' for(unsigned hk=0;hk<8;hk++)if(d.colorAttachments[hk].blendingEnabled)state.hkBlend=YES;   // v76\n', 1),
        # set pipeline
        (' _skipPipeline=((NBRenderPipeline *)state).skipDraws;\n',
         ' _skipPipeline=((NBRenderPipeline *)state).skipDraws;\n self.hkBlendOn=((NBRenderPipeline *)state).hkBlend;   // v76\n', 1),
        # draws
        (' gDraws++;self.commandBuffer->encodedWork.draws++;if(gDrawStats)[self noteDraw];\n',
         ' gDraws++;self.commandBuffer->encodedWork.draws++;if(gDrawStats)[self noteDraw];\n self.hkDraws++;if(self.hkBlendOn)self.hkBlend++;   // v76\n', 3),
        # begin: keep the line instead of logging it
        (' NmbRenderPassDescriptor pass={};\n _dumpPasses++;\n',
         ' NmbRenderPassDescriptor pass={};\n NSString *hkPl=nil;   // v76: the pass-log line, logged at endEncoding\n _dumpPasses++;\n', 1),
        ('    hakios_plugin_log(line);\n',
         '    hkPl=[NSString stringWithUTF8String:line];   // v76: logged at endEncoding (draws, draws with blending)\n', 1),
        (' return [self encoder:[NBRenderEncoder new] make:^{return nmb_render_encoder_new(handle,&pass);} what:@"renderCommandEncoder"];\n',
         ' NBRenderEncoder *hkEnc=[NBRenderEncoder new];hkEnc.hkLine=hkPl;   // v76\n'
         ' return [self encoder:hkEnc make:^{return nmb_render_encoder_new(handle,&pass);} what:@"renderCommandEncoder"];\n', 1),
        # end
        ('- (void)endEncoding {\n if(self.label.length)',
         '- (void)endEncoding {\n'
         ' if(self.hkLine){char hkl[420];snprintf(hkl,sizeof hkl,"%s draws %u bl %u",self.hkLine.UTF8String,self.hkDraws,self.hkBlend);hakios_plugin_log(hkl);self.hkLine=nil;}   // v76\n'
         ' if(self.label.length)', 1),
    ])
    # the kernel's log line holds 200 bytes (mali_log_in.text): the pass line is rewritten compact, with the colour attachment 0's IOSurface ID (sf, 0 = none),
    # whether the texture is made over a buffer (b), its Metal storage mode (sm) and usage (u): "host-imported or private" is sf != 0 / b
    s = open(f).read()
    i = s.index('snprintf(line,sizeof line,"pl: t=')
    j = s.index('(unsigned)encodedWork.draws);', i) + len('(unsigned)encodedWork.draws);')
    new = (
        'NBTexture *hkT0=(c0.texture && [(id)c0.texture isKindOfClass:[NBTexture class]])?(NBTexture *)c0.texture:nil;   // v76\n'
        '    snprintf(line,sizeof line,"pl: t=%.3f cb%llu p%u rt%lux%lu c0 %lux%lu f%lu l%lu s%lu%s d%lu/%lu st%lu/%lu sf%u b%d sm%lu u%lx",up,\n'
        '     (unsigned long long)(gAppCommits.load()+1),_dumpPasses,(unsigned long)d.renderTargetWidth,(unsigned long)d.renderTargetHeight,\n'
        '     (unsigned long)(c0.texture?c0.texture.width:0),(unsigned long)(c0.texture?c0.texture.height:0),(unsigned long)(c0.texture?c0.texture.pixelFormat:0),\n'
        '     (unsigned long)c0.loadAction,(unsigned long)c0.storeAction,c0.resolveTexture?" rs":"",\n'
        '     (unsigned long)(d.depthAttachment.texture?d.depthAttachment.loadAction:9),(unsigned long)(d.depthAttachment.texture?d.depthAttachment.storeAction:9),\n'
        '     (unsigned long)(d.stencilAttachment.texture?d.stencilAttachment.loadAction:9),(unsigned long)(d.stencilAttachment.texture?d.stencilAttachment.storeAction:9),\n'
        '     hkT0&&hkT0.surface?(unsigned)IOSurfaceGetID(hkT0.surface):0u,hkT0&&hkT0.buffer?1:0,(unsigned long)(c0.texture?c0.texture.storageMode:9),\n'
        '     (unsigned long)(c0.texture?c0.texture.usage:0));')
    s = s[:i] + new + s[j:]
    s = s.replace('char hkl[420];snprintf(hkl,sizeof hkl,"%s draws %u bl %u"', 'char hkl[200];snprintf(hkl,sizeof hkl,"%s D%u B%u"')
    open(f, 'w').write(s)
    print('frontend: pass line at endEncoding, compact (< 200 B), with the IOSurface ID, buffer-backed flag, storage mode, usage, draws and blended draws')
elif mode == 'rust':
    patch(root + '/crates/metal2vulkan-runtime/src/creation.rs', [
        ('pub(crate) unsafe fn image(\n    device: &ash::Device,\n    info: &vk::ImageCreateInfo<\'_>,\n) -> Result<vk::Image, Error> {\n    outside_host_step(HostStepObject::Image)?;\n',
         'pub(crate) unsafe fn image(\n    device: &ash::Device,\n    info: &vk::ImageCreateInfo<\'_>,\n) -> Result<vk::Image, Error> {\n    outside_host_step(HostStepObject::Image)?;\n    hakios_log_image(info);\n', 1),
        ('    outside_host_step(HostStepObject::Image)?;\n    // SAFETY: the caller\'s.\n    match unsafe { device.create_image(info, None) } {',
         '    outside_host_step(HostStepObject::Image)?;\n    hakios_log_image(info);\n    // SAFETY: the caller\'s.\n    match unsafe { device.create_image(info, None) } {', 1),
        ('/// A `VkImage` of `info`, made by `device`; refused in a host step.\n',
         r'''/// HakiOS v76 (M2V_IMGLOG=1, boot-arg mpl bit 8): one compact line per VkImage creation through the plug-in's log ("pl: img" lines pass the kernel's
/// mlogoff=15 filter; at most 250). t = tiling O(ptimal) L(inear) D(rm modifier), h = the image is made for host-allocation import
/// (VK_EXT_external_memory_host), d = a DRM modifier list is given, e = external handle types, a = AFBC is possible for it (optimal, no storage usage,
/// no host transfer: PanVK's own further conditions are not checked), u = usage bits, F = create flags, f = VkFormat, S = samples.
#[cfg(target_os = "ios")]
fn hakios_log_image(info: &vk::ImageCreateInfo<'_>) {
    use std::sync::atomic::{AtomicU32, Ordering};
    use std::sync::OnceLock;
    extern "C" {
        fn hakios_plugin_log(line: *const std::os::raw::c_char);
        fn getprogname() -> *const std::os::raw::c_char;
    }
    static ON: OnceLock<bool> = OnceLock::new();
    static COUNT: AtomicU32 = AtomicU32::new(0);
    if !*ON.get_or_init(|| std::env::var_os("M2V_IMGLOG").is_some()) {
        return;
    }
    if COUNT.fetch_add(1, Ordering::Relaxed) >= 250 {
        return;
    }
    let (mut host, mut drm, mut ext) = (0u8, 0u8, 0u32);
    let mut p = info.p_next as *const vk::BaseInStructure;
    let mut guard = 0;
    while !p.is_null() && guard < 16 {
        // SAFETY: the chain of a valid VkImageCreateInfo: every link starts with sType and pNext.
        let s = unsafe { &*p };
        match s.s_type {
            vk::StructureType::EXTERNAL_MEMORY_IMAGE_CREATE_INFO => {
                // SAFETY: that sType names this structure.
                let e = unsafe { &*(p as *const vk::ExternalMemoryImageCreateInfo) };
                ext = e.handle_types.as_raw();
                if e.handle_types.contains(vk::ExternalMemoryHandleTypeFlags::HOST_ALLOCATION_EXT) {
                    host = 1;
                }
            }
            vk::StructureType::IMAGE_DRM_FORMAT_MODIFIER_LIST_CREATE_INFO_EXT
            | vk::StructureType::IMAGE_DRM_FORMAT_MODIFIER_EXPLICIT_CREATE_INFO_EXT => drm = 1,
            _ => {}
        }
        p = s.p_next;
        guard += 1;
    }
    let tiling = match info.tiling {
        vk::ImageTiling::OPTIMAL => 'O',
        vk::ImageTiling::LINEAR => 'L',
        vk::ImageTiling::DRM_FORMAT_MODIFIER_EXT => 'D',
        _ => '?',
    };
    let afbc = info.tiling == vk::ImageTiling::OPTIMAL
        && !info.usage.contains(vk::ImageUsageFlags::STORAGE)
       ;
    // SAFETY: getprogname returns a NUL-terminated string that lives for the process.
    let name = unsafe { std::ffi::CStr::from_ptr(getprogname()) }.to_string_lossy();
    let name: String = name.chars().take(10).collect();
    let line = format!(
        "pl: img {} {}x{}x{} L{} M{} S{} f{} u{:x} F{:x} t{} h{} d{} e{:x} a{}\0",
        name,
        info.extent.width,
        info.extent.height,
        info.extent.depth,
        info.array_layers,
        info.mip_levels,
        info.samples.as_raw(),
        info.format.as_raw(),
        info.usage.as_raw(),
        info.flags.as_raw(),
        tiling,
        host,
        drm,
        ext,
        afbc as u8,
    );
    // SAFETY: a NUL-terminated string; the plug-in's logger copies it.
    unsafe { hakios_plugin_log(line.as_ptr() as *const std::os::raw::c_char) };
}

#[cfg(not(target_os = "ios"))]
fn hakios_log_image(_info: &vk::ImageCreateInfo<'_>) {}

/// A `VkImage` of `info`, made by `device`; refused in a host step.
''', 1)])
    patch(root + '/crates/metal2vulkan-runtime/src/texture_descriptor.rs', [(
        'pub(super) fn effective_usage(usage: TextureUsage) -> TextureUsage {\n    if usage.is_empty() {\n        TextureUsage::SHADER_READ\n',
        'pub(super) fn effective_usage(usage: TextureUsage) -> TextureUsage {\n'
        '    // HakiOS v76 (M2V_UNKNOWN_NO_STORAGE, boot-arg mpl bit 16): Unknown is ShaderRead | RenderTarget | PixelFormatView (no ShaderWrite, so no STORAGE\n'
        '    // usage and the image may be AFBC). A texture a program then binds as storage is refused by the runtime instead of working.\n'
        '    static NO_STORAGE: std::sync::OnceLock<bool> = std::sync::OnceLock::new();\n'
        '    if usage.is_empty() && *NO_STORAGE.get_or_init(|| std::env::var_os("M2V_UNKNOWN_NO_STORAGE").is_some()) {\n'
        '        return TextureUsage::SHADER_READ | TextureUsage::RENDER_TARGET | TextureUsage::PIXEL_FORMAT_VIEW;\n'
        '    }\n'
        '    if usage.is_empty() {\n        TextureUsage::SHADER_READ\n', 1)])
    patch(root + '/crates/metal2vulkan-runtime/src/render_target.rs', [(
        '    pub(super) fn of(device: &Device) -> Self {\n        let facts = &device.properties().driver_facts;\n        match facts.contains(&DriverFact::DontCareStoreIsOneOfMetals)\n            || facts.contains(&DriverFact::DontCareStoreIsMetals)\n',
        '    pub(super) fn of(device: &Device) -> Self {\n        let facts = &device.properties().driver_facts;\n'
        '        // HakiOS v76 (M2V_DONTCARE_DISCARD, boot-arg mpl bit 16): a DontCare store is DONT_CARE on every device. If CoreAnimation later reads such a target: garbage.\n'
        '        static DISCARD: std::sync::OnceLock<bool> = std::sync::OnceLock::new();\n'
        '        let forced = *DISCARD.get_or_init(|| std::env::var_os("M2V_DONTCARE_DISCARD").is_some());\n'
        '        match forced\n            || facts.contains(&DriverFact::DontCareStoreIsOneOfMetals)\n            || facts.contains(&DriverFact::DontCareStoreIsMetals)\n', 1)])
    print('rust: image log, Unknown usage without storage, DontCare discard')
else:
    raise SystemExit('mode?')
