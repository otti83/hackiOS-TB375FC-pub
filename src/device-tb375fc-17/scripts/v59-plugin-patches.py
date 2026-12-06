#!/usr/bin/env python3
r'''HakiOS v59 build-time patches for the Metal plug-in (called by scripts/build-metal-plugin.sh after v57-plugin-patches.py plugin <dir>):
a status line every 5 s from the render server's plug-in (log only):
  "z5: c<commits>/<failures> d<completed> last-commit <s> ago, last-complete <s> ago, threads in pipeline/library creation <n>, passes <n> draws <n>"
The front end counts the commit and completion times and how many threads sit inside nmb_*_pipeline_new* / nmb_library_new; the plug-in prints the line
through mlog every 5 s from a detached thread (started next to statusThread, i.e. only in the render server's process).
Usage: v59-plugin-patches.py plugin <plug-in source dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]
assert mode == 'plugin'


def patch(path, edits):
    s = open(path).read()
    for a, b in edits:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w').write(s)


f = root + '/frontend/NativeBridgeMetalFrontend.mm'
patch(f, [
    ('static std::atomic<uint64_t> gCommits,gCommitFailures,gPipelines,gProblems,gCompleted,gWaitTimeouts;\n',
     'static std::atomic<uint64_t> gCommits,gCommitFailures,gPipelines,gProblems,gCompleted,gWaitTimeouts;\n'
     '// HakiOS v59 (freeze diagnostics, log only): when the last commit / completion happened (uptime us) and how many threads are inside a pipeline or\n'
     '// library creation right now (the compiles are synchronous).\n'
     'static std::atomic<uint64_t> gLastCommitUs,gLastCompleteUs;static std::atomic<int> gInPipeline;\n'
     'struct HkPipeGuard {HkPipeGuard(){gInPipeline.fetch_add(1);}~HkPipeGuard(){gInPipeline.fetch_sub(1);}};\n'),
    (' NmbLibrary *handle=nmb_library_new(gDevice,bytes,size,false);gTimeLibrary.add(libraryBegan);',
     ' HkPipeGuard hkGuard_;NmbLibrary *handle=nmb_library_new(gDevice,bytes,size,false);gTimeLibrary.add(libraryBegan);'),
    (' NmbLibrary *handle=nmb_library_new(gDevice,bytes.bytes,bytes.length,false);gTimeLibrary.add(libraryBegan);',
     ' HkPipeGuard hkGuard_;NmbLibrary *handle=nmb_library_new(gDevice,bytes.bytes,bytes.length,false);gTimeLibrary.add(libraryBegan);'),
    (' NmbRenderPipeline *handle=nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);',
     ' HkPipeGuard hkGuard_;NmbRenderPipeline *handle=nmb_render_pipeline_new_with_options(gDevice,p,&creation);gTimePipeline.add(pipelineBegan);'),
    (' NmbComputePipeline *handle=nmb_compute_pipeline_new_with_options(gDevice,[(NBFunction *)function handle],&creation);',
     ' HkPipeGuard hkGuard_;NmbComputePipeline *handle=nmb_compute_pipeline_new_with_options(gDevice,[(NBFunction *)function handle],&creation);'),
    (' NmbComputePipeline *handle=nmb_compute_pipeline_new_with_descriptor(gDevice,&p,&creation);\n',
     ' HkPipeGuard hkGuard_;NmbComputePipeline *handle=nmb_compute_pipeline_new_with_descriptor(gDevice,&p,&creation);\n'),
    ('const uint32_t index=(uint32_t)(gCommits.fetch_add(1)+1);self.commitIndex=index;',
     'const uint32_t index=(uint32_t)(gCommits.fetch_add(1)+1);self.commitIndex=index;gLastCommitUs.store(nowUs());'),
    ('static void completed(void *context) {\n gCompleted++;\n',
     'static void completed(void *context) {\n gCompleted++;gLastCompleteUs.store(nowUs());\n'),
])
s = open(f).read()
s += r'''
// HakiOS v59: the 5 s status line (see the plug-in's z5Thread).
extern "C" size_t hakios_z5_line(char *out,size_t size) {
 const uint64_t now=nowUs(),lc=gLastCommitUs.load(),ld=gLastCompleteUs.load();
 char a[24],b[24];
 if(lc)snprintf(a,sizeof a,"%.1fs ago",(now-lc)/1e6);else snprintf(a,sizeof a,"never");
 if(ld)snprintf(b,sizeof b,"%.1fs ago",(now-ld)/1e6);else snprintf(b,sizeof b,"never");
 return (size_t)snprintf(out,size,"z5: c%llu/%llu d%llu last-commit %s, last-complete %s, threads in pipeline/library creation %d, passes %llu draws %llu",
  (unsigned long long)gCommits.load(),(unsigned long long)gCommitFailures.load(),(unsigned long long)gCompleted.load(),a,b,gInPipeline.load(),
  (unsigned long long)gPasses.load(),(unsigned long long)gDraws.load());
}
'''
open(f, 'w').write(s)

p = root + '/NativeMaliMetalPlugin.mm'
patch(p, [
    ('void *statusThread(void *) {',
     'extern "C" size_t hakios_z5_line(char *out, size_t size);   // NativeBridgeMetalFrontend.mm\n'
     '// HakiOS v59: every 5 s one line about the render server\'s commits (log only).\n'
     'void *z5Thread(void *) {\n'
     '    for (;;) {\n'
     '        sleep(5);\n'
     '        char line[300];\n'
     '        if (hakios_z5_line(line, sizeof line)) mlog("%s", line);\n'
     '    }\n'
     '    return nullptr;\n'
     '}\n\n'
     'void *statusThread(void *) {'),
    ('''        if (device && server) {
            pthread_t thread;
            if (pthread_create(&thread, nullptr, statusThread, nullptr) == 0)
                pthread_detach(thread);
        }
''', '''        if (device && server) {
            pthread_t thread;
            if (pthread_create(&thread, nullptr, statusThread, nullptr) == 0)
                pthread_detach(thread);
            if (pthread_create(&thread, nullptr, z5Thread, nullptr) == 0)   // v59
                pthread_detach(thread);
        }
'''),
])
print('v59 plug-in: z5 status line')
