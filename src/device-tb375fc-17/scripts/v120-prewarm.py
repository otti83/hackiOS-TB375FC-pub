#!/usr/bin/env python3
"""HakiOS v120 (own): render pipeline pre-creation in the render server (boot-arg mpre=1).

v119c: the first frames of the first bottom-edge swipe after boot spent ~25 ms of ~57 ms making six QuartzCore render pipelines on the
render thread (3-5 ms each, with every cache hit). With mpre=1 the render server:
- records each render pipeline it makes (a key: both functions' library path, name, specialization flags and constant values, the label,
  the 8 color attachments, depth/stencil formats, samples, topology, rasterization, the vertex layout; exactly what renderDescriptor reads)
  in <cache>/hk-prewarm.txt, appended on a background queue, once per key;
- 6 s after the device opened, on a utility thread, makes every recorded pipeline again from the same metallib files and keeps the states
  in a memo; a key the replay makes that differs from its line is not kept (counted as a mismatch);
- answers a pipeline request whose key is in the memo with the memo's state.
Only pipelines without linked functions, tessellation, archives, options or reflection, from libraries made from a file, take part.
usage: v120-prewarm.py <metal-plugin dir>"""
import sys
from pathlib import Path
def rep(s, a, b, what):
    assert s.count(a) == 1, (what, s.count(a))
    return s.replace(a, b)
d = Path(sys.argv[1])
p = d / 'NativeMaliMetalPlugin.mm'
s = p.read_text()
if 'NATIVE_METAL_PREWARM' not in s:
    s = rep(s, '''        {
            char sa[12];   // v117b: msamp=<s>, the render thread sampler's window
''', '''        {
            char mp[4];   // HakiOS v120: mpre=1, render pipeline pre-creation in the render server (frontend hkPre*)
            if (server && bootArgValue("mpre", mp, sizeof mp) && mp[0] == '1')
                setenv("NATIVE_METAL_PREWARM", "1", 1);
        }
        {
            char sa[12];   // v117b: msamp=<s>, the render thread sampler's window
''', 'plugin')
    p.write_text(s)
f = d / 'frontend' / 'NativeBridgeMetalFrontend.mm'
s = f.read_text()
if 'hkPreKey' not in s:
    s = rep(s, '''@property(nonatomic) size_t length;
- (id<MTLFunction>)nb_newFunctionWithName''', '''@property(nonatomic) size_t length;
@property(nonatomic,copy) NSString *hkPath;   // v120: the file it was made from (nil: from data or source)
- (id<MTLFunction>)nb_newFunctionWithName''', 'lib prop')
    s = rep(s, '''@property(nonatomic,strong) NSData *bitCodeHashData;
''', '''@property(nonatomic,strong) NSData *bitCodeHashData;
@property(nonatomic) BOOL hkSpecialized,hkZeroRest;   // v120: made with constant values / with the zero-rest form
''', 'fn prop')
    s = rep(s, '''function.constantsText=text;function.library=self;function.constantValues=snapshot;if(error)*error=nil;return (id<MTLFunction>)function;''',
            '''function.constantsText=text;function.library=self;function.constantValues=snapshot;function.hkSpecialized=YES;function.hkZeroRest=zeroRest;
 if(error)*error=nil;return (id<MTLFunction>)function;''', 'fn flags')
    s = rep(s, '''library.storage=bytes;library.bytes=(const uint8_t *)bytes.bytes;library.length=bytes.length;
 if(error)*error=nil;return (id<MTLLibrary>)library;''', '''library.storage=bytes;library.bytes=(const uint8_t *)bytes.bytes;library.length=bytes.length;
 library.hkPath=path;   // v120
 if(error)*error=nil;return (id<MTLLibrary>)library;''', 'lib path')
    s = rep(s, 'static bool renderDescriptor(MTLRenderPipelineDescriptor *d,NBRenderDescriptor *p,NSError **error) {\n', r'''// ---- HakiOS v120: render pipeline pre-creation (mpre=1, render server) ----
static bool gHkPreOn;static std::string gHkPrePath;
static NSMutableDictionary<NSString *,id> *gHkPreMemo;static NSMutableSet<NSString *> *gHkPreKnown;
static dispatch_queue_t gHkPreQueue;static thread_local bool tHkReplaying;
static std::atomic<uint32_t> gHkPreHits{0},gHkPreMisses{0},gHkPreIneligible{0},gHkPreRecorded{0},gHkPreMade{0},gHkPreFailed{0},gHkPreMismatch{0};
static bool hkPreFn(id f,std::string &out) {
 if(!f){out+="-\t-\t0\t\t";return true;}
 if(![f isKindOfClass:[NBFunction class]])return false;
 NBFunction *n=(NBFunction *)f;if(!n.handle || !n.library.hkPath || !n.name)return false;
 out+=n.library.hkPath.UTF8String;out+='\t';out+=n.name.UTF8String;out+='\t';out+=(char)('0'+(n.hkSpecialized?1:0)+(n.hkZeroRest?2:0));out+='\t';
 out+=n.constantsText;out+='\t';return true;
}
static bool hkPreNoLinked(MTLLinkedFunctions *l) {return !l || (!l.functions.count && !l.privateFunctions.count && !l.binaryFunctions.count && !l.groups.count);}
// The key: every field renderDescriptor reads (and the label, which the state keeps), tab separated, in a form hkPreReplay reads back.
static bool hkPreKey(MTLRenderPipelineDescriptor *d,std::string &key) {
 if(!d.vertexFunction || !hkPreNoLinked(d.vertexLinkedFunctions) || !hkPreNoLinked(d.fragmentLinkedFunctions))return false;
 if([(id)d.vertexFunction isKindOfClass:[NBFunction class]] && [(NBFunction *)d.vertexFunction handle] &&
    nmb_function_patch_type([(NBFunction *)d.vertexFunction handle])!=MTLPatchTypeNone)return false;
 key="P1\t";
 if(!hkPreFn(d.vertexFunction,key) || !hkPreFn(d.fragmentFunction,key))return false;
 if(d.label.length && [d.label rangeOfCharacterFromSet:[NSCharacterSet newlineCharacterSet]].location==NSNotFound &&
    [d.label rangeOfString:@"\t"].location==NSNotFound)key+=d.label.UTF8String;else if(d.label.length)return false;else key+="-";
 key+='\t';
 char item[160];
 for(unsigned i=0;i<8;i++) {
  MTLRenderPipelineColorAttachmentDescriptor *a=d.colorAttachments[i];
  snprintf(item,sizeof item,"%s%lu,%lu,%d,%lu,%lu,%lu,%lu,%lu,%lu",i?";":"",(unsigned long)a.pixelFormat,(unsigned long)a.writeMask,(int)a.blendingEnabled,
      (unsigned long)a.sourceRGBBlendFactor,(unsigned long)a.destinationRGBBlendFactor,(unsigned long)a.rgbBlendOperation,(unsigned long)a.sourceAlphaBlendFactor,
      (unsigned long)a.destinationAlphaBlendFactor,(unsigned long)a.alphaBlendOperation);key+=item;
 }
 snprintf(item,sizeof item,"\t%lu,%lu,%lu,%lu,%d\t",(unsigned long)d.depthAttachmentPixelFormat,(unsigned long)d.stencilAttachmentPixelFormat,
     (unsigned long)d.rasterSampleCount,(unsigned long)d.inputPrimitiveTopology,(int)d.rasterizationEnabled);key+=item;
 bool any=false;
 if(MTLVertexDescriptor *v=d.vertexDescriptor)for(unsigned i=0;i<31;i++) {
  MTLVertexAttributeDescriptor *a=v.attributes[i];if(a.format==MTLVertexFormatInvalid)continue;
  unsigned long stride=0,step=0,rate=0;
  if(a.bufferIndex<31){MTLVertexBufferLayoutDescriptor *l=v.layouts[a.bufferIndex];stride=l.stride;step=(unsigned long)l.stepFunction;rate=l.stepRate;}
  snprintf(item,sizeof item,"%s%u,%lu,%lu,%lu,%lu,%lu,%lu",any?";":"",i,(unsigned long)a.format,(unsigned long)a.offset,(unsigned long)a.bufferIndex,stride,step,rate);
  key+=item;any=true;
 }
 if(!any)key+="-";
 return true;
}
static id hkPreFind(const std::string &key) {
 NSString *k=[NSString stringWithUTF8String:key.c_str()];if(!k)return nil;
 @synchronized(gHkPreMemo){return gHkPreMemo[k];}
}
static void hkPreRecord(const std::string &key,id state) {
 NSString *k=[NSString stringWithUTF8String:key.c_str()];if(!k)return;
 if(tHkReplaying){@synchronized(gHkPreMemo){gHkPreMemo[k]=state;}return;}
 bool fresh=false;
 @synchronized(gHkPreKnown){if(![gHkPreKnown containsObject:k] && gHkPreKnown.count<4000){[gHkPreKnown addObject:k];fresh=true;}}
 if(!fresh)return;
 gHkPreRecorded++;
 std::string line=key+"\n";const std::string path=gHkPrePath;
 dispatch_async(gHkPreQueue,^{if(FILE *f=fopen(path.c_str(),"a")){fwrite(line.data(),1,line.size(),f);fclose(f);}});
}
static std::vector<std::string> hkPreSplit(const std::string &s,char c) {
 std::vector<std::string> out;size_t at=0;
 for(;;){size_t n=s.find(c,at);out.push_back(s.substr(at,n==std::string::npos?std::string::npos:n-at));if(n==std::string::npos)break;at=n+1;}
 return out;
}
static NSMutableDictionary<NSString *,id> *gHkPreLibraries;
static id hkPreFunction(const std::string &path,const std::string &name,const std::string &flags,const std::string &consts) {
 if(path=="-")return nil;
 NSString *p=[NSString stringWithUTF8String:path.c_str()];
 id library=gHkPreLibraries[p];
 if(!library){NSError *e=nil;library=[(id<MTLDevice>)gDeviceObject newLibraryWithFile:p error:&e];if(!library)return nil;gHkPreLibraries[p]=library;}
 NSString *n=[NSString stringWithUTF8String:name.c_str()];
 const int fl=flags.empty()?0:flags[0]-'0';
 if(!(fl&1))return [(id<MTLLibrary>)library newFunctionWithName:n];
 MTLFunctionConstantValues *values=[MTLFunctionConstantValues new];
 if(!consts.empty())for(const std::string &item:hkPreSplit(consts,' ')) {
  const size_t b=item.rfind(':');if(b==std::string::npos || !b)return nil;
  const size_t a=item.rfind(':',b-1);if(a==std::string::npos)return nil;
  const std::string who=item.substr(0,a),hex=item.substr(b+1);const unsigned long type=strtoul(item.substr(a+1,b-a-1).c_str(),nullptr,10);
  std::vector<uint8_t> bytes(hex.size()/2);
  for(size_t i=0;i<bytes.size();i++)bytes[i]=(uint8_t)strtoul(hex.substr(i*2,2).c_str(),nullptr,16);
  if(bytes.empty() || bytes.size()!=constantBytes(type))return nil;
  if(who.size()>1 && who[0]=='#')[values setConstantValue:bytes.data() type:(MTLDataType)type atIndex:strtoul(who.c_str()+1,nullptr,10)];
  else [values setConstantValue:bytes.data() type:(MTLDataType)type withName:[NSString stringWithUTF8String:who.c_str()]];
 }
 NSError *e=nil;
 return [(NBLibrary *)library nb_newFunctionWithName:n constantValues:values zeroRest:(fl&2)?YES:NO error:&e];
}
// One recorded line made again: true when the device made it and its key is the line's (hkPreRecord kept it in the memo).
static bool hkPreReplay(const std::string &line) {
 const std::vector<std::string> f=hkPreSplit(line,'\t');
 if(f.size()!=13 || f[0]!="P1")return false;
 @autoreleasepool {
  MTLRenderPipelineDescriptor *d=[MTLRenderPipelineDescriptor new];
  id vf=hkPreFunction(f[1],f[2],f[3],f[4]);if(!vf)return false;
  id ff=nil;if(f[5]!="-"){ff=hkPreFunction(f[5],f[6],f[7],f[8]);if(!ff)return false;}
  d.vertexFunction=vf;d.fragmentFunction=ff;
  if(f[9]!="-")d.label=[NSString stringWithUTF8String:f[9].c_str()];
  const std::vector<std::string> colors=hkPreSplit(f[10],';');if(colors.size()!=8)return false;
  for(unsigned i=0;i<8;i++) {
   unsigned long v[9];int b;
   if(sscanf(colors[i].c_str(),"%lu,%lu,%d,%lu,%lu,%lu,%lu,%lu,%lu",&v[0],&v[1],&b,&v[3],&v[4],&v[5],&v[6],&v[7],&v[8])!=9)return false;
   MTLRenderPipelineColorAttachmentDescriptor *a=d.colorAttachments[i];
   a.pixelFormat=(MTLPixelFormat)v[0];a.writeMask=(MTLColorWriteMask)v[1];a.blendingEnabled=b!=0;a.sourceRGBBlendFactor=(MTLBlendFactor)v[3];
   a.destinationRGBBlendFactor=(MTLBlendFactor)v[4];a.rgbBlendOperation=(MTLBlendOperation)v[5];a.sourceAlphaBlendFactor=(MTLBlendFactor)v[6];
   a.destinationAlphaBlendFactor=(MTLBlendFactor)v[7];a.alphaBlendOperation=(MTLBlendOperation)v[8];
  }
  unsigned long depth,stencil,samples,topology;int raster;
  if(sscanf(f[11].c_str(),"%lu,%lu,%lu,%lu,%d",&depth,&stencil,&samples,&topology,&raster)!=5)return false;
  d.depthAttachmentPixelFormat=(MTLPixelFormat)depth;d.stencilAttachmentPixelFormat=(MTLPixelFormat)stencil;d.rasterSampleCount=samples;
  d.inputPrimitiveTopology=(MTLPrimitiveTopologyClass)topology;d.rasterizationEnabled=raster!=0;
  if(f[12]!="-")for(const std::string &item:hkPreSplit(f[12],';')) {
   unsigned long i,format,offset,buffer,stride,step,rate;
   if(sscanf(item.c_str(),"%lu,%lu,%lu,%lu,%lu,%lu,%lu",&i,&format,&offset,&buffer,&stride,&step,&rate)!=7 || i>=31 || buffer>=31)return false;
   MTLVertexAttributeDescriptor *a=d.vertexDescriptor.attributes[i];a.format=(MTLVertexFormat)format;a.offset=offset;a.bufferIndex=buffer;
   MTLVertexBufferLayoutDescriptor *l=d.vertexDescriptor.layouts[buffer];l.stride=stride;l.stepFunction=(MTLVertexStepFunction)step;l.stepRate=rate;
  }
  std::string again;
  if(!hkPreKey(d,again) || again!=line){gHkPreMismatch++;return false;}
  tHkReplaying=true;NSError *e=nil;
  id state=[(id<MTLDevice>)gDeviceObject newRenderPipelineStateWithDescriptor:d options:MTLPipelineOptionNone reflection:nil error:&e];
  tHkReplaying=false;
  return state!=nil;
 }
}
static void *hkPreThread(void *) {
 pthread_setname_np("hk-prewarm");
 pthread_set_qos_class_self_np(QOS_CLASS_UTILITY,0);
 sleep(6);
 const uint64_t began=nowUs();
 NSArray<NSString *> *lines;@synchronized(gHkPreKnown){lines=gHkPreKnown.allObjects;}
 gHkPreLibraries=[NSMutableDictionary dictionary];
 for(NSString *line in lines) {
  if(hkPreFind(line.UTF8String))continue;
  if(hkPreReplay(line.UTF8String))gHkPreMade++;else gHkPreFailed++;
 }
 gHkPreLibraries=nil;
 char text[200];snprintf(text,sizeof text,"K-pre: replayed %u of %lu recorded pipelines in %llu ms (%u failed, %u key mismatches)",gHkPreMade.load(),
     (unsigned long)lines.count,(unsigned long long)((nowUs()-began)/1000),gHkPreFailed.load(),gHkPreMismatch.load());
 forwardConsole(text);
 return nullptr;
}
static void hkPreStart(const char *cache) {
 if(!cache || !getenv("NATIVE_METAL_PREWARM"))return;
 gHkPrePath=std::string(cache)+"/hk-prewarm.txt";
 gHkPreMemo=[NSMutableDictionary dictionary];gHkPreKnown=[NSMutableSet set];
 gHkPreQueue=dispatch_queue_create("hk-prewarm-record",dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL,QOS_CLASS_UTILITY,0));
 if(FILE *f=fopen(gHkPrePath.c_str(),"r")) {
  std::string all;char buffer[65536];size_t n;while((n=fread(buffer,1,sizeof buffer,f))>0)all.append(buffer,n);fclose(f);
  for(const std::string &line:hkPreSplit(all,'\n'))if(line.size()>3 && gHkPreKnown.count<4000)if(NSString *k=[NSString stringWithUTF8String:line.c_str()])[gHkPreKnown addObject:k];
 }
 gHkPreOn=true;
 pthread_t thread;if(pthread_create(&thread,nullptr,hkPreThread,nullptr)==0)pthread_detach(thread);
}
static void hkPreStats() {
 if(!gHkPreOn)return;
 char text[200];snprintf(text,sizeof text,"K-pre: hits %u, misses %u, ineligible %u, recorded %u, replayed %u (%u failed, %u mismatches)",gHkPreHits.load(),
     gHkPreMisses.load(),gHkPreIneligible.load(),gHkPreRecorded.load(),gHkPreMade.load(),gHkPreFailed.load(),gHkPreMismatch.load());
 forwardConsole(text);
}
static bool renderDescriptor(MTLRenderPipelineDescriptor *d,NBRenderDescriptor *p,NSError **error) {
''', 'helpers')
    s = rep(s, ''' if(reflection)*reflection=nil;
 auto *p=new NBRenderDescriptor();
 if(!renderDescriptor(d,p,error)) {''', ''' if(reflection)*reflection=nil;
 std::string hkKey;   // v120
 if(gHkPreOn) {
  if(!(reflection && wantsReflection(options)) && options==MTLPipelineOptionNone && !d.binaryArchives.count && hkPreKey(d,hkKey)) {
   if(id hit=hkPreFind(hkKey)){gHkPreHits++;if(error)*error=nil;return (id<MTLRenderPipelineState>)hit;}
   if(!tHkReplaying)gHkPreMisses++;
  } else {hkKey.clear();gHkPreIneligible++;}
 }
 auto *p=new NBRenderDescriptor();
 if(!renderDescriptor(d,p,error)) {''', 'lookup')
    s = rep(s, ''' if(dumpRange().first)state.dumpInfo=renderDumpInfo(d);
 return (id<MTLRenderPipelineState>)state;''', ''' if(dumpRange().first)state.dumpInfo=renderDumpInfo(d);
 if(!hkKey.empty())hkPreRecord(hkKey,state);   // v120
 return (id<MTLRenderPipelineState>)state;''', 'record')
    s = rep(s, ''' if(cache && getenv("NATIVE_METAL_JOURNAL")){gJournalPath=std::string(cache)+"/pipelines.log";gJournalBegan=nowUs();}''',
            ''' if(cache && getenv("NATIVE_METAL_JOURNAL")){gJournalPath=std::string(cache)+"/pipelines.log";gJournalBegan=nowUs();}
 if(!gNarrowXR)hkPreStart(cache);   // v120: the render server only''', 'start')
    s = rep(s, 'static void hkPipeDump() {\n', 'static void hkPreStats();\nstatic void hkPipeDump() {\n hkPreStats();\n', 'stats')
    f.write_text(s)
print('v120 applied')
