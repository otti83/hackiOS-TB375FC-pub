#!/usr/bin/env python3
r'''HakiOS v77 build-time patches for the Metal plug-in (after the v75 / v76 ones). Off without boot-arg mpl bit 32 (NATIVE_METAL_SHADOW=1).
The display surfaces (the IOSurfaces of backboardd that the presenter consumes) get a private OPTIMAL "shadow" image that AFBC can compress:
  - the presenter thread asks the kernel (MALI_GOP_KEY) which host buffer holds the pages of the frame it was just offered; that buffer's address
    names the IOSurface, which is thereby a display surface (learned, not guessed);
  - from then on, a render pass whose only attachment is such a surface (colour 0, BGRA8, no resolve, no depth/stencil) renders into the surface's shadow
    instead (the shadow is first filled from the surface by one blit in that command buffer), and textures bound for sampling are swapped the same way;
  - the presenter copies the shadow straight into the scanout buffer (copyFromTexture:toBuffer:), the IOSurface itself is not written any more;
  - a surface that is rendered another way later loses its shadow (the surface is written again).
The IOSurface is therefore STALE while it has a shadow: only the presenter reads display surfaces here (SpringBoard / screenshots reading it back see the
frame from before the shadow was made).
Usage: v77-plugin-patches.py plugin|frontend <plug-in source dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


if mode == 'plugin':
    p = root + '/NativeMaliMetalPlugin.mm'
    patch(p, [
        ('    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n',
         '    if (mplv & 8) setenv("M2V_IMGLOG", "1", 1);   // v76: one "pl: img" line per VkImage\n'
         '    if (mplv & 32) setenv("NATIVE_METAL_SHADOW", "1", 1);   // v77: AFBC-capable shadows of the display surfaces\n', 1),
        # declaration (before its use in the presenter thread)
        ('void *presenterThread(void *argument) {\n',
         'extern "C" id hakios_shadow_for_key(uint64_t key);   // HakiOS v77 (the front end): the shadow of the display surface imported at host address `key`, or nil\n'
         'void *presenterThread(void *argument) {\n', 1),
        # the key and the shadow per frame
        ('            id<MTLBuffer> frame = [device newBufferWithBytesNoCopy:(void *)(uintptr_t)swap.address length:srcBytes options:MTLResourceStorageModeShared deallocator:nil];\n',
         '            // HakiOS v77: which display surface is this frame? (the kernel names the host buffer that holds its pages); a shadow of it is copied instead\n'
         '            id<MTLTexture> shadow = nil;\n'
         '            static const bool shadowOn = getenv("NATIVE_METAL_SHADOW") != nullptr;\n'
         '            if (shadowOn) {\n'
         '                mali_gop_in kin = {MALI_GOP_KEY, 0, swap.address};\n'
         '                mali_gop_out kout = {};\n'
         '                size_t kSize = sizeof kout;\n'
         '                static unsigned told;\n'
         '                static std::unordered_map<uint64_t, uint64_t> keyOf;   // the frame mapping in this process (kept per surface by the display driver) -> host buffer address\n'
         '                uint64_t key = 0;\n'
         '                const int kr = k.call(connection, MALI_GOP, &kin, sizeof kin, &kout, &kSize);\n'
         '                if (kr == 0) keyOf[swap.address] = key = kout.swap.address;   // an answer; 0 = no host buffer over it\n'
         '                else if (keyOf.count(swap.address)) key = keyOf[swap.address];   // the kernel could not tell this time (busy): the last answer for this mapping\n'
         '                else mlog("pl: shadow frame %llu: key unknown (%#x), plain copy", (unsigned long long)swap.sequence, kr);\n'
         '                {\n'
         '                    shadow = key ? hakios_shadow_for_key(key) : nil;\n'
         '                    if (told < 12) { ++told; mlog("pl: shadow frame %llu: key %#llx obj %#llx shadow %s", (unsigned long long)swap.sequence, (unsigned long long)key, (unsigned long long)kout.swap.sequence, shadow ? "yes" : "no"); }\n'
         '                }\n'
         '                if (shadow && !(shadow.width == swap.width && shadow.height == swap.height && shadow.pixelFormat == MTLPixelFormatBGRA8Unorm && mode.stride >= swap.width * 4 && mode.stride % 4 == 0))\n'
         '                    shadow = nil;\n'
         '            }\n'
         '            id<MTLBuffer> frame = shadow ? nil : [device newBufferWithBytesNoCopy:(void *)(uintptr_t)swap.address length:srcBytes options:MTLResourceStorageModeShared deallocator:nil];\n', 1),
        ('            if (frame && swap.width == mode.width',
         '            if ((frame || shadow) && swap.width == mode.width', 1),
        ('                if (swap.stride == mode.stride && swap.stride * swap.height <= swap.bytes) {\n                    [blit copyFromBuffer:frame sourceOffset:0',
         '                if (shadow) {   // v77: straight from the AFBC-capable shadow into the scanout buffer\n'
         '                    [blit copyFromTexture:shadow sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0) sourceSize:MTLSizeMake(swap.width, swap.height, 1)\n'
         '                                 toBuffer:scanout destinationOffset:(uint64_t)swap.reserved destinationBytesPerRow:mode.stride destinationBytesPerImage:mode.stride * swap.height];\n'
         '                } else if (swap.stride == mode.stride && swap.stride * swap.height <= swap.bytes) {\n                    [blit copyFromBuffer:frame sourceOffset:0', 1),
    ])
    print('plugin: mpl bit 32 (shadows of the display surfaces), presenter copies the shadow')
elif mode == 'frontend':
    patch(root + '/frontend/NativeBridgeMetalFrontend.mm', [
        # registry, before the encoder classes
        ('// The render server counts the surfaces it textures in use while the textures live (countUse).\n',
         r'''// ---- HakiOS v77 (NATIVE_METAL_SHADOW=1): AFBC-capable shadows of the display surfaces (see v77-plugin-patches.py).
static bool hkShadowOnFn(){static const bool on=getenv("NATIVE_METAL_SHADOW")!=nullptr;return on;}   // lazy: the plug-in's constructor sets the variable
#define gHkShadowOn (hkShadowOnFn())
struct HkSurf {uint32_t id;uintptr_t base;size_t bytes;const void *tex;};
static std::mutex gHkMu;
extern "C" void hakios_plugin_log(const char *line);   // (declared again further down)
static std::vector<HkSurf> gHkSurfs;            // screen-size BGRA8 render-target surfaces made into textures (the candidates)
static std::unordered_set<uint32_t> gHkDisplay;           // the IOSurface IDs the display consumed
static NSMutableDictionary *gHkShadows;         // IOSurface ID -> its private shadow texture
static void hkNoteSurface(uint32_t id,uintptr_t base,size_t bytes,const void *tex) {
 std::lock_guard<std::mutex> lock(gHkMu);
 for(size_t i=0;i<gHkSurfs.size();) {   // another surface that used these addresses is gone: its display flag and shadow go with it
  const HkSurf &s=gHkSurfs[i];
  if(s.id!=id && base<s.base+s.bytes && s.base<base+bytes) {
   gHkDisplay.erase(s.id);if(gHkShadows)[gHkShadows removeObjectForKey:@(s.id)];
   gHkSurfs.erase(gHkSurfs.begin()+i);
  } else ++i;
 }
 for(HkSurf &s:gHkSurfs)if(s.id==id){s.tex=tex;return;}
 if(gHkSurfs.size()<32)gHkSurfs.push_back({id,base,bytes,tex});
 static unsigned told;
 if(told<8){++told;char l[160];snprintf(l,sizeof l,"pl: shadow cand sf%u base %#lx bytes %zu",id,(unsigned long)base,bytes);hakios_plugin_log(l);}   // v77b
}
// the presenter: which surface is the frame at host address `key`? it is a display surface from now on; its shadow if it has one
extern "C" id hakios_shadow_for_key(uint64_t key) {
 std::lock_guard<std::mutex> lock(gHkMu);
 uint32_t found=0;
 for(const HkSurf &s:gHkSurfs)if(key>=s.base && key<s.base+s.bytes){found=s.id;break;}
 if(!found) {
  static unsigned miss;
  if(miss<6){++miss;char l[160];snprintf(l,sizeof l,"pl: shadow miss: key %#llx matches none of the %zu candidates",(unsigned long long)key,gHkSurfs.size());hakios_plugin_log(l);}   // v77b
  return nil;
 }
 gHkDisplay.insert(found);
 return gHkShadows?gHkShadows[@(found)]:nil;
}
static const void *hkRegTex(uint32_t id,bool *found) {
 std::lock_guard<std::mutex> lock(gHkMu);
 for(const HkSurf &s:gHkSurfs)if(s.id==id){*found=true;return s.tex;}
 *found=false;return nullptr;
}
static id<MTLTexture> hkShadowOf(id<MTLTexture> t) {
 if(!gHkShadowOn || !t)return t;
 IOSurfaceRef surface=[(NBTexture *)t surface];
 if(!surface)return t;
 std::lock_guard<std::mutex> lock(gHkMu);
 id<MTLTexture> sh=gHkShadows?gHkShadows[@(IOSurfaceGetID(surface))]:nil;
 return sh?sh:t;
}
// The render server counts the surfaces it textures in use while the textures live (countUse).
''', 1),
        # record candidates
        (' gSurfaceTextures++;texture.surface=(IOSurfaceRef)CFRetain(surface);[texture countUse];return (id<MTLTexture>)texture;\n',
         ' gSurfaceTextures++;texture.surface=(IOSurfaceRef)CFRetain(surface);[texture countUse];\n'
         ' if(gHkShadowOn && plane==0 && (uint64_t)d.width*d.height>=2000000 && d.pixelFormat==MTLPixelFormatBGRA8Unorm)hkNoteSurface(IOSurfaceGetID(surface),(uintptr_t)base,bytes,(__bridge const void *)texture);   // v77b: the surface may be planar (one plane: Apple lossless BGRA) and carry any usage\n'
         ' return (id<MTLTexture>)texture;\n', 1),
        # sampling: the shadow replaces the surface
        ('- (void)texture:(id<MTLTexture>)texture index:(NSUInteger)index stage:(uint32_t)stage {\n if(texture && ![(id)texture isKindOfClass:[NBTexture class]]){[_commandBuffer refuse:@"foreign texture"];return;}\n',
         '- (void)texture:(id<MTLTexture>)texture index:(NSUInteger)index stage:(uint32_t)stage {\n if(texture && ![(id)texture isKindOfClass:[NBTexture class]]){[_commandBuffer refuse:@"foreign texture"];return;}\n'
         ' if(gHkShadowOn)texture=hkShadowOf(texture);   // v77\n', 1),
        # the pass: decide, make, fill
        (' NSString *hkPl=nil;   // v76: the pass-log line, logged at endEncoding\n',
         r''' NSString *hkPl=nil;   // v76: the pass-log line, logged at endEncoding
 NBTexture *hkOrig=nil,*hkShadow=nil;   // v77: a display surface rendered into its shadow
 if(gHkShadowOn) {
  MTLRenderPassColorAttachmentDescriptor *s0=d.colorAttachments[0];
  NBTexture *st=(s0.texture && [(id)s0.texture isKindOfClass:[NBTexture class]])?(NBTexture *)s0.texture:nil;
  if(st && st.surface) {
   const uint32_t sid=IOSurfaceGetID(st.surface);
   bool display;{std::lock_guard<std::mutex> lock(gHkMu);display=gHkDisplay.count(sid)!=0;}
   bool others=false;for(unsigned i=1;i<8;i++)if(d.colorAttachments[i].texture)others=true;
   // v77c: only colour 0 is swapped, so other colour attachments, depth and stencil do not matter (they were required to be absent in v77/v77b)
   const bool eligible=display && !s0.resolveTexture && s0.texture.pixelFormat==MTLPixelFormatBGRA8Unorm && s0.texture.width*s0.texture.height>=2000000
                       && s0.level==0 && s0.slice==0 && d.renderTargetArrayLength<=1;
   if(s0.texture.width*s0.texture.height>=2000000) {   // the first full-screen passes: what the hook compared
    static unsigned hkTold;
    if(hkTold<16) {
     ++hkTold;bool regFound=false;const void *regTex=hkRegTex(sid,&regFound);
     char hl[200];snprintf(hl,sizeof hl,"pl: shadow pass tex %p sf%u | reg %d tex %p | disp%d oth%d res%d dep%d sten%d fmt%lu l%lu s%lu arr%lu elig%d",(__bridge void *)st,sid,regFound?1:0,regTex,display?1:0,others?1:0,
              s0.resolveTexture?1:0,d.depthAttachment.texture?1:0,d.stencilAttachment.texture?1:0,(unsigned long)s0.texture.pixelFormat,(unsigned long)s0.level,(unsigned long)s0.slice,
              (unsigned long)d.renderTargetArrayLength,eligible?1:0);
     hakios_plugin_log(hl);
    }
   }
   if(eligible) {
    id<MTLTexture> sh=nil;
    {std::lock_guard<std::mutex> lock(gHkMu);sh=gHkShadows?gHkShadows[@(sid)]:nil;}
    if(sh && (sh.width!=s0.texture.width || sh.height!=s0.texture.height || sh.pixelFormat!=s0.texture.pixelFormat)) {
     {std::lock_guard<std::mutex> lock(gHkMu);[gHkShadows removeObjectForKey:@(sid)];}
     sh=nil;
    }
    if(!sh) {
     MTLTextureDescriptor *td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:s0.texture.pixelFormat width:s0.texture.width height:s0.texture.height mipmapped:NO];
     td.usage=MTLTextureUsageRenderTarget|MTLTextureUsageShaderRead;td.storageMode=MTLStorageModePrivate;
     sh=[(id<MTLDevice>)gDeviceObject newTextureWithDescriptor:td];
     id<MTLBlitCommandEncoder> fill=(sh && [(id)sh isKindOfClass:[NBTexture class]])?[self blitCommandEncoder]:nil;
     {static unsigned failTold;if(!fill && failTold<6){++failTold;char fl[120];snprintf(fl,sizeof fl,"pl: shadow create failed: texture %p fill %p",(__bridge void *)sh,(__bridge void *)fill);hakios_plugin_log(fl);}}   // the shadow starts as the surface is now (Load keeps what the surface held)
     if(fill) {
      [fill copyFromTexture:s0.texture toTexture:sh];[fill endEncoding];
      std::lock_guard<std::mutex> lock(gHkMu);
      if(!gHkShadows)gHkShadows=[NSMutableDictionary dictionary];
      if(gHkShadows[@(sid)])sh=gHkShadows[@(sid)];   // another thread was first: its shadow is used (this one stays unused)
      else gHkShadows[@(sid)]=sh;
     } else sh=nil;
    }
    if(sh){hkOrig=st;hkShadow=(NBTexture *)sh;}
   } else {
    id<MTLTexture> old=nil;
    {std::lock_guard<std::mutex> lock(gHkMu);if(gHkShadows)old=gHkShadows[@(sid)];if(old)[gHkShadows removeObjectForKey:@(sid)];}   // the surface is written another way: its shadow would be stale
    if(old && old.width==s0.texture.width && old.height==s0.texture.height && old.pixelFormat==s0.texture.pixelFormat && s0.loadAction!=MTLLoadActionClear) {
     id<MTLBlitCommandEncoder> back=[self blitCommandEncoder];   // the surface gets the newest pixels again before this pass loads or samples it
     if(back){[back copyFromTexture:old toTexture:s0.texture];[back endEncoding];}
    }
   }
  }
 }
''', 1),
        ('  NBTexture *texture=(NBTexture *)a.texture;if(texture.surface)[_surfaces addObject:texture];\n',
         '  NBTexture *texture=(NBTexture *)a.texture;if(hkShadow && texture==hkOrig)texture=hkShadow;if(texture.surface)[_surfaces addObject:texture];   // v77\n', 1),
        # the log: shadowed or not
        ('     (unsigned long)(c0.texture?c0.texture.usage:0));',
         '     (unsigned long)(c0.texture?c0.texture.usage:0));\n    {size_t hkn=strlen(line);snprintf(line+hkn,sizeof line-hkn," sh%d",hkShadow?1:0);}   // v77', 1),
    ])
    print('frontend: display surface shadows (registry, pass substitution, sampling substitution, fill blit)')
else:
    raise SystemExit('mode?')
