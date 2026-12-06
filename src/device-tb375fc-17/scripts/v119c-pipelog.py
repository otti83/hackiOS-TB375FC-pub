#!/usr/bin/env python3
"""HakiOS v119c (own, diagnostic): with the sampler (msamp=<s>), record every render pipeline creation and function
specialization (when, how long, which, on which thread) in memory, and print the ones from 1 s before the msamp window on with the
sampler's dump ("K-pipe" lines). No file and no console line while recording. usage: v119c-pipelog.py <metal-plugin dir>"""
import sys
from pathlib import Path
def rep(s, a, b, what):
    assert s.count(a) == 1, (what, s.count(a))
    return s.replace(a, b)
d = Path(sys.argv[1])
f = d / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = f.read_text()
if 'K-pipe' not in s:
    s = rep(s, 'static void sampleConsoleDump() {\n', '''// HakiOS v119c: pipeline and specialization records for the sampler's dump.
struct HkPipeRec {uint64_t t;uint32_t us;char kind;bool render;char name[46];};
static HkPipeRec gHkPipe[512];static std::atomic<uint32_t> gHkPipeN{0};
static bool onRenderServerThread();
static void hkPipeNote(char kind,uint64_t began,const char *name) {
 if(!getenv("NATIVE_METAL_SAMPLER"))return;
 const uint32_t i=gHkPipeN.fetch_add(1);HkPipeRec &r=gHkPipe[i%512];
 r.t=began;r.us=(uint32_t)std::min<uint64_t>(nowUs()-began,0xffffffffu);r.kind=kind;r.render=onRenderServerThread();
 snprintf(r.name,sizeof r.name,"%s",name?name:"-");
}
static void hkPipeDump() {
 const uint32_t n=gHkPipeN.load();const uint64_t from=sampleAt()>1000000?sampleAt()-1000000:0;
 char line[240];uint64_t sum=0;unsigned k=0;
 for(uint32_t i=n>512?n-512:0;i<n;i++){const HkPipeRec &r=gHkPipe[i%512];if(r.t<from)continue;sum+=r.us;++k;
  snprintf(line,sizeof line,"K-pipe %c t=%llu.%03llu us=%u rt=%d %s",r.kind,(unsigned long long)(r.t/1000000),(unsigned long long)(r.t/1000%1000),r.us,r.render,r.name);forwardConsole(line);}
 snprintf(line,sizeof line,"K-pipe: %u records from %llu ms, %llu us in all (%u since boot)",k,(unsigned long long)(from/1000),(unsigned long long)sum,n);forwardConsole(line);
}
static void sampleConsoleDump() {
 hkPipeDump();
''', 'dump')
    s = rep(s, '''     (uint32_t)constants.size());gTimeFunction.add(functionBegan);''', '''     (uint32_t)constants.size());gTimeFunction.add(functionBegan);hkPipeNote('S',functionBegan,name.UTF8String);''', 'spec')
    s = rep(s, '''nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);''',
            '''nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);hkPipeNote('R',pipelineBegan,d.fragmentFunction.name.UTF8String);''', 'render')
    f.write_text(s)
print('v119c applied')
