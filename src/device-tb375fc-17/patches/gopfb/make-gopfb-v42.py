#!/usr/bin/env python3
"""HakiOS v42 (notes/cpu/v42-build.md; notes/display/fast-present-plan.md option iii): the board copy drivers/GopFramebuffer on top of v41.
Revision 2 (reviewer v42 review, items 1-4).
1. reviewer v41 item 2: the stale-GPU-completion counter is a relaxed atomic add (the probe reads it with a relaxed atomic load).
2. boot-arg gopfb-fastcopy=1 (absent or 0: the v41 path, byte for byte the same behaviour):
   - The scanout is mapped write-combining (kIOMapWriteCombineCache = VM_WIMG_WCOMB = Normal non-cacheable). The mapping is CONFIRMED
     by translating its first and last page with AT S1E1W: PAR_EL1.F must be 0 and PAR_EL1.ATTR must be 0x44 (Normal, inner and
     outer non-cacheable). Refused or not confirmed: the uncached mapping of v41 and the v41 scalar copy (no NEON store ever goes to
     Device memory).
   - One attribute for every CPU access (review 2 item 1): before the first write through the WC mapping (the first
     native_legacy_prepare_scanout that succeeds) the display takes the buffer over: the HakiOS screen log has already yielded
     (prepare_scanout -> hakios_screen_yield), XNU's video console is paused and switched to serial (PE_initialize_console(...,
     kPEDisableScreen): gc_pause -> no vcputc / progress drawing; the ramoops ring hook runs before that check and continues), and
     the K-fb thumbnail reader is switched from ml_phys_read_word (Device) to this mapping (hakios_scanout_wc_va, with a Dekker
     handshake: a shot that already started on the physical path finishes before the first WC write).
   - The full-frame BGRA copy runs as NEON 64-byte loads/stores in row bands: this thread band 0, helper threads the others
     (gopfb-fcthreads bands in all, 1..8, default 4). Source and destination start and stride must be 16-byte aligned. Each band
     cleans+invalidates the source bytes it reads (in pieces below 1 GiB) and ends with DSB SY.
   - A helper that does not finish within 250 ms switches the fast path off for good: the job lives in static storage and the
     source mapping is kept (never released), so a late helper reads valid memory and writes only the scanout; the frame is
     retired normally (it may show part of the previous frame).
   - After the copy the swap retires as in v41 (finishTransfer). If retirement is enabled but refused (activateOnlyPendingSwap: the
     request is no longer the pending head), it is retried once; if still refused and no cancel ran meanwhile (transfer generation
     unchanged), the request is dropped from the validated set and the latch released explicitly (counted), so the display does not
     wait for the family's 5 s timeout with transferred set.
   - Early retire (v42 rev 1 bit 1) is removed (review 2 item 4: no ownership or fence keeps the producer off the surface).
   Counters: hakios_fastcopy[] (printed by the package, K-fc). The diff copy (sheng-fb-diff=1) and half-float frames keep the v41 path.
Usage: make-gopfb-v42.py <board copy dir (v41)>
"""
import re
import sys
from pathlib import Path

p = Path(sys.argv[1]) / 'NativeLegacyDisplay.cpp'
s = p.read_text()


def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:120])
    s = s.replace(a, b)


# 1. the stale counter
rep('if(!request || sequence!=hkGpuSeq){hakios_gpu_stale_completions=hakios_gpu_stale_completions+1;return;}',
    'if(!request || sequence!=hkGpuSeq){__atomic_fetch_add(&hakios_gpu_stale_completions,1u,__ATOMIC_RELAXED);return;}   // v42: relaxed atomic (reviewer v41 item 2)')

# 2a. every write path (before the helpers are inserted: their hkPrepareScanout calls the original): the take-over after the first successful prepare
n_before = s.count('native_legacy_prepare_scanout()')
s = s.replace('if(!native_legacy_prepare_scanout())', 'if(!hkPrepareScanout(bootMapping))')
assert n_before >= 3 and s.count('native_legacy_prepare_scanout()') == 0 and s.count('if(!hkPrepareScanout(bootMapping))') == n_before, n_before

# 2. the fast copy
rep('extern "C" void flush_dcache64(addr64_t addr,unsigned count,int phys);\n', r'''extern "C" void flush_dcache64(addr64_t addr,unsigned count,int phys);
// ---- HakiOS v42 rev 2 (patches/gopfb/make-gopfb-v42.py): boot-arg gopfb-fastcopy=1: a confirmed write-combining scanout mapping, taken over
// from every other CPU accessor before its first write, and a NEON copy in row bands on this thread and helper threads.
#include <IOKit/IOLocks.h>
extern "C" kern_return_t kernel_thread_start(thread_continue_t continuation,void *parameter,thread_t *new_thread);
extern "C" void thread_deallocate(thread_t thread);
// [0] frames copied by the fast path, [1] scanout mapping: 1 WC confirmed, 2 WC refused, 3 WC mapped but not confirmed (both: uncached,
// v41 path), [2] PAR_EL1 of the first page (the attribute byte in bits 63:56), [3] helper threads running (atomic), [4] frames whose
// sampled source changed under the copy (the client wrote it during the copy), [5] fast copy ticks total, [6] longest, [7] ticks this
// thread waited for the helpers after its own band (total), [8] bands of the last frame, [9] frames that took the v41 path although the
// fast path was on (geometry, alignment, diff copy), [10] sampled blocks compared, [11] the last frame's copy ticks, [12] helper waits
// that timed out (the fast path is then off), [13] refused retirements released explicitly, [14] the take-over: 1 done, [15] ms the
// take-over waited for a thumbnail shot on the physical path.
extern "C" {volatile uint64_t hakios_fastcopy[16];}
// The scanout as the thumbnail reader must use it once the display has taken it over (0 before; package/Tb375fcTouchDiag.cpp).
extern "C" {volatile uintptr_t hakios_scanout_wc_va;volatile uint64_t hakios_scanout_wc_pa;volatile uint32_t hakios_fb_phys_busy;}
static unsigned fcMode() {
    static int mode=-1;
    if(mode<0){unsigned v=0;PE_parse_boot_argn("gopfb-fastcopy",&v,sizeof v);mode=int(v&1);}   // rev 2: bit 1 (early retire) removed
    return unsigned(mode);
}
static bool gFcWC,gFcTaken,gFcOff;   // WC confirmed; buffer taken over; fast path off for good (a helper timed out)
struct FcJob {uintptr_t dst;uint64_t dstStride;uintptr_t src;uint64_t srcStride;uint32_t width,height,bands;};
static FcJob gFcJob;                 // static: a helper that is late still reads valid memory
static IOLock *gFcLock;
static uint64_t gFcGeneration;
static unsigned gFcBusy,gFcStarted,gFcHelpers;
static IOMemoryMap *gFcOrphan;       // the source mapping of a frame whose helper timed out: kept for good
// AT S1E1W of one byte of the mapping: PAR_EL1.F (bit 0) 0 and ATTR (63:56) 0x44 = Normal, inner and outer non-cacheable.
static uint64_t fcPar(uintptr_t va) {
    const boolean_t ie=ml_set_interrupts_enabled(FALSE);
    uint64_t par;
    __asm__ volatile("at s1e1w, %1\n\tisb\n\tmrs %0, par_el1" : "=r"(par) : "r"(va) : "memory");
    ml_set_interrupts_enabled(ie);
    return par;
}
static bool fcIsWC(uint64_t par) {return !(par&1) && (par>>56)==0x44;}
// Clean+invalidate [a, a+n) in pieces below 1 GiB (flush_dcache64 takes an unsigned count).
static void fcFlush(uintptr_t a,uint64_t n) {
    while(n) {
        const uint64_t piece=n<(1ull<<30)?n:(1ull<<30);
        flush_dcache64(addr64_t(a),unsigned(piece),false);
        a+=piece;n-=piece;
    }
}
// One row: 64 bytes per step as two NEON load pairs and two store pairs (both pointers 16-byte aligned: checked by the caller); a tail
// that is not a multiple of 64 bytes is stored as 32-bit words. Kernel use of q0-q3 is safe: XNU saves q0-q31, FPSR and FPCR on every
// exception, EL1 included (osfmk/arm64/exception_asm.h SPILL_REGISTERS, locore.s restore), and nothing stays in them across the
// statement; the kernel itself already uses them at EL1 (hk_pulse: movi v0 / stp q0). This file is compiled with -mkernel (no
// FP/SIMD in compiler output): the two directives enable the q-register instructions for the assembler only. d and s are early-
// clobber ("+&r"): they are written before the last read of end, so no rebuild may give them end's register.
static inline void fcRow(uintptr_t d,uintptr_t s,uint64_t bytes) {
    const uint64_t body=bytes&~uint64_t(63);
    if(body) {
        const uintptr_t end=d+body;
        __asm__ volatile(
            ".arch_extension fp\n\t"
            ".arch_extension simd\n\t"
            "1:\n\t"
            "ldp q0, q1, [%1]\n\t"
            "ldp q2, q3, [%1, #32]\n\t"
            "add %1, %1, #64\n\t"
            "stp q0, q1, [%0]\n\t"
            "stp q2, q3, [%0, #32]\n\t"
            "add %0, %0, #64\n\t"
            "cmp %0, %2\n\t"
            "b.lo 1b"
            : "+&r"(d), "+&r"(s) : "r"(end) : "v0", "v1", "v2", "v3", "cc", "memory");
    }
    for(uint64_t i=0;i<bytes-body;i+=4){uint32_t v;__builtin_memcpy(&v,reinterpret_cast<const void *>(s+i),4);*reinterpret_cast<volatile uint32_t *>(d+i)=v;}
}
// Rows [height*band/bands, height*(band+1)/bands): clean+invalidate exactly the source bytes they read (lines from an earlier frame must not
// be reused; the surface is mapped cacheable for reading, as in v41), copy, then DSB SY so the band's stores are complete before it reports.
static void fcBand(const FcJob &j,unsigned band) {
    const uint32_t y0=uint32_t(uint64_t(j.height)*band/j.bands),y1=uint32_t(uint64_t(j.height)*(band+1)/j.bands);
    if(y0<y1) {
        fcFlush(j.src+uint64_t(y0)*j.srcStride,uint64_t(y1-y0-1)*j.srcStride+uint64_t(j.width)*4);
        __asm__ volatile("dsb sy" ::: "memory");
        for(uint32_t y=y0;y<y1;++y)fcRow(j.dst+uint64_t(y)*j.dstStride,j.src+uint64_t(y)*j.srcStride,uint64_t(j.width)*4);
    }
    __asm__ volatile("dsb sy" ::: "memory");
}
// A helper (MT6833 HakiOS MiniIOMobileFramebuffer helperMain): waits for a new generation, copies its band of the static job, says so.
static void fcHelper(void *,wait_result_t) {
    IOLockLock(gFcLock);
    const unsigned band=++gFcStarted;
    uint64_t seen=gFcGeneration;
    IOLockUnlock(gFcLock);
    __atomic_fetch_add(&hakios_fastcopy[3],1,__ATOMIC_RELAXED);
    for(;;) {
        IOLockLock(gFcLock);
        while(gFcGeneration==seen)IOLockSleep(gFcLock,&gFcGeneration,THREAD_UNINT);
        seen=gFcGeneration;
        IOLockUnlock(gFcLock);
        if(band<gFcJob.bands)fcBand(gFcJob,band);
        IOLockLock(gFcLock);
        if(--gFcBusy==0)IOLockWakeup(gFcLock,&gFcBusy,true);
        IOLockUnlock(gFcLock);
    }
}
// Called on the display's work loop only (the CPU copy path), so the creation needs no lock of its own.
static void fcStartHelpers() {
    if(gFcLock)return;
    gFcLock=IOLockAlloc();
    if(!gFcLock)return;
    unsigned bands=4;PE_parse_boot_argn("gopfb-fcthreads",&bands,sizeof bands);
    if(bands<1)bands=1;
    if(bands>8)bands=8;
    for(unsigned i=0;i+1<bands;++i) {
        thread_t thread=nullptr;
        if(kernel_thread_start(fcHelper,nullptr,&thread)!=KERN_SUCCESS)break;
        thread_deallocate(thread);
        ++gFcHelpers;
    }
}
// Bands for the next frame: every helper once all have started (a helper counts in gFcBusy only after it registered), else this thread alone.
static uint32_t fcBands() {
    if(!gFcLock)return 1;
    IOLockLock(gFcLock);
    const uint32_t n=gFcStarted==gFcHelpers?gFcStarted+1:1;
    IOLockUnlock(gFcLock);
    return n;
}
// Copies the frame described by gFcJob. Returns false when a helper did not finish within 250 ms (the fast path is then off for good and
// gFcJob is never written again); *waited = ticks this thread waited after its own band.
static bool fcCopy(uint64_t *waited) {
    *waited=0;
    if(gFcJob.bands<=1){fcBand(gFcJob,0);return true;}
    IOLockLock(gFcLock);
    gFcBusy=gFcStarted;++gFcGeneration;
    IOLockWakeup(gFcLock,&gFcGeneration,false);
    IOLockUnlock(gFcLock);
    fcBand(gFcJob,0);
    uint64_t t0;__asm__ volatile("isb\n\tmrs %0, cntvct_el0":"=r"(t0));
    uint64_t deadline;clock_interval_to_deadline(250,kMillisecondScale,&deadline);
    bool ok=true;
    IOLockLock(gFcLock);
    while(gFcBusy) {
        if(IOLockSleepDeadline(gFcLock,&gFcBusy,deadline,THREAD_UNINT)==THREAD_TIMED_OUT && gFcBusy){ok=false;break;}
    }
    IOLockUnlock(gFcLock);
    uint64_t t1;__asm__ volatile("isb\n\tmrs %0, cntvct_el0":"=r"(t1));
    *waited=t1-t0;
    return ok;
}
// After the copy: 16 rows evenly spaced, one 64-byte block each at a column that moves with the row. The block is invalidated and re-read
// from memory and compared with what the scanout holds. A difference means the client wrote this surface during the copy.
static bool fcSourceChanged(const FcJob &j) {
    if(j.width<16)return false;
    bool changed=false;
    for(unsigned k=0;k<16;++k) {
        const uint32_t y=uint32_t(uint64_t(j.height)*(2*k+1)/32);
        const uint64_t x=((uint64_t(j.width)*4-64)*k/15)&~uint64_t(15);
        const uintptr_t s=j.src+uint64_t(y)*j.srcStride+x;
        flush_dcache64(addr64_t(s),64,false);
        __asm__ volatile("dsb sy" ::: "memory");
        for(unsigned w=0;w<16;++w) {
            uint32_t a;__builtin_memcpy(&a,reinterpret_cast<const void *>(s+4*w),4);
            const uint32_t b=*reinterpret_cast<volatile uint32_t *>(j.dst+uint64_t(y)*j.dstStride+x+4*w);
            if(a!=b)changed=true;
        }
    }
    hakios_fastcopy[10]=hakios_fastcopy[10]+16;
    return changed;
}
// The take-over (once, before the first write through the WC mapping; work loop): the HakiOS screen log has yielded in
// native_legacy_prepare_scanout; pause XNU's video console; switch the thumbnail reader to this mapping and wait until a shot that
// already runs on the physical path has ended (seq_cst store/load pairs with Tb375fcTouchDiag.cpp fbThread).
static void fcTakeOver(IOMemoryMap *scanout) {
    if(gFcTaken || !gFcWC)return;
    gFcTaken=true;
    PE_initialize_console(nullptr,kPEDisableScreen);
    __atomic_store_n(&hakios_scanout_wc_pa,uint64_t(scanout->getPhysicalAddress()),__ATOMIC_SEQ_CST);
    __atomic_store_n(&hakios_scanout_wc_va,uintptr_t(scanout->getVirtualAddress()),__ATOMIC_SEQ_CST);
    unsigned ms=0;
    while(__atomic_load_n(&hakios_fb_phys_busy,__ATOMIC_SEQ_CST)){IOSleep(1);++ms;}
    hakios_fastcopy[15]=ms;hakios_fastcopy[14]=1;
}
// Every write path calls this instead of native_legacy_prepare_scanout: with a WC scanout the take-over follows the first success.
static bool hkPrepareScanout(IOMemoryMap *scanout) {
    if(!native_legacy_prepare_scanout())return false;
    if(gFcWC && !gFcTaken)fcTakeOver(scanout);
    return true;
}
// Transfer generation: changes at each fast-path transfer start and at each cancel (cancelSwapsAfterTimeout); a refused retirement is only
// released when no cancel ran since its transfer started.
static uint64_t gXferGen;
''')

# the source flush: the fast path flushes per band
rep('''        flush_dcache64((addr64_t)source->getVirtualAddress(),(unsigned)source->getLength(),false);
        if(half) {''', '''        // HakiOS v42: the fast copy (gopfb-fastcopy=1 with a confirmed WC scanout) flushes each band's source rows itself, in parallel;
        // every other path here, as in v41.
        unsigned hkDiff=0;PE_parse_boot_argn("sheng-fb-diff",&hkDiff,sizeof(hkDiff));
        const bool hkFast=fcMode() && gFcWC && !gFcOff && !half && hkDiff!=1 && width>=16 &&
                          !(bootMapping->getVirtualAddress()&15) && !(video.v_rowBytes&15) && !(source->getVirtualAddress()&15) && !(sourceStride&15);
        if(fcMode() && gFcWC && !hkFast)hakios_fastcopy[9]=hakios_fastcopy[9]+1;
        if(!hkFast)fcFlush(uintptr_t(source->getVirtualAddress()),source->getLength());
        if(half) {''')

rep('''        if(!hkPrepareScanout(bootMapping)) {
            OSSafeReleaseNULL(source);native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;
        }
        uint64_t copyStart;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyStart));
        uint64_t stored=UINT64_MAX;''', '''        if(!hkPrepareScanout(bootMapping)) {
            OSSafeReleaseNULL(source);native_legacy_transfer_observed(kIOReturnNotReady,request,0);return;
        }
        if(hkFast) {
            // HakiOS v42: the fast copy (see fcRow/fcBand). Timing as v41 (K-disp), but it now includes the source flush.
            fcStartHelpers();
            const uint64_t myGen=++gXferGen;
            gFcJob={uintptr_t(bootMapping->getVirtualAddress()),video.v_rowBytes,uintptr_t(source->getVirtualAddress()),sourceStride,
                    width,height,fcBands()};
            uint64_t fcStart;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(fcStart));
            shadowValid=false;
            uint64_t waited=0;
            const bool done=fcCopy(&waited);
            __asm__ volatile("dsb sy" ::: "memory");
            uint64_t fcEnd;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(fcEnd));
            if(!done) {
                // A helper is late: keep the source mapping (and so the surface's pages) for good, never touch gFcJob again, and use the v41
                // path from the next frame. This frame retires below (it may show part of the previous one).
                gFcOff=true;gFcOrphan=source;source=nullptr;hakios_fastcopy[12]=hakios_fastcopy[12]+1;
            } else if(fcSourceChanged(gFcJob)) {
                hakios_fastcopy[4]=hakios_fastcopy[4]+1;
            }
            const uint64_t ticks=fcEnd-fcStart;
            hakios_fastcopy[0]=hakios_fastcopy[0]+1;hakios_fastcopy[5]=hakios_fastcopy[5]+ticks;
            if(ticks>hakios_fastcopy[6])hakios_fastcopy[6]=ticks;
            hakios_fastcopy[7]=hakios_fastcopy[7]+waited;hakios_fastcopy[8]=gFcJob.bands;hakios_fastcopy[11]=ticks;
            native_legacy_copy_timing_observed(ticks,length);
            OSSafeReleaseNULL(source);transferred=true;
            native_legacy_transfer_observed(kIOReturnSuccess,request,length);
            // Retire as v41 (finishTransfer), but a refusal while retirement is enabled is retried once and then released explicitly.
            unsigned hkRetire=0,hkCpuPresent=0;
            PE_parse_boot_argn("offline-legacy-retire",&hkRetire,sizeof(hkRetire));
            PE_parse_boot_argn("offline-legacy-cpu-present",&hkCpuPresent,sizeof(hkCpuPresent));
            if(!(hkRetire==1 || hkCpuPresent==1))return;   // retirement disabled: the latch stays set, as in v41
            for(unsigned attempt=0;attempt<2;++attempt) {
                if(retireSwap(request,false)){transferred=false;kickSwapQueue();return;}
            }
            if(gXferGen!=myGen)return;   // a cancel ran meanwhile: it already released this transfer
            // activateOnlyPendingSwap refused twice: the request is no longer the family's pending head. Drop it from the validated set and
            // release the latch, so the next validated frame can go; the family completes or cancels its own head.
            removeValidated(request);hakios_fastcopy[13]=hakios_fastcopy[13]+1;
            transferred=false;kickSwapQueue();
            return;
        }
        uint64_t copyStart;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(copyStart));
        uint64_t stored=UINT64_MAX;''')

# a cancel changes the transfer generation
rep('''        native_legacy_swap_cancel();hkLatchGen=0;hkGpuGen=0;hkGpuSeq=0;   // HakiOS v40: every tracked generation is cancelled''',
    '''        native_legacy_swap_cancel();hkLatchGen=0;hkGpuGen=0;hkGpuSeq=0;   // HakiOS v40: every tracked generation is cancelled
        ++gXferGen;   // HakiOS v42: a refused retirement of an earlier transfer must not release anything now''')

# the write-combining scanout mapping, confirmed
rep('''        IOMemoryMap *mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapInhibitCache);
        if(!mapping)return false;''', '''        // HakiOS v42: gopfb-fastcopy=1 maps the scanout write-combining and confirms the attribute of its first and last page (AT S1E1W,
        // PAR_EL1.ATTR 0x44). Refused or not confirmed: uncached as before, and the fast path stays off.
        IOMemoryMap *mapping=nullptr;
        if(fcMode()) {
            mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapWriteCombineCache);
            if(!mapping) hakios_fastcopy[1]=2;
            else {
                const uint64_t first=fcPar(uintptr_t(mapping->getVirtualAddress()));
                const uint64_t last=fcPar(uintptr_t(mapping->getVirtualAddress()+mapping->getLength()-1));
                hakios_fastcopy[2]=first;
                if(fcIsWC(first) && fcIsWC(last)){gFcWC=true;hakios_fastcopy[1]=1;}
                else {hakios_fastcopy[1]=3;OSSafeReleaseNULL(mapping);}
            }
        }
        if(!mapping)mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapInhibitCache);
        if(!mapping)return false;''')
# a mapping that turns out invalid below must not keep gFcWC
rep('''        OSSafeReleaseNULL(mapping);return valid;
    }''', '''        if(!valid)gFcWC=false;   // HakiOS v42: the WC mapping was not installed
        OSSafeReleaseNULL(mapping);return valid;
    }''')
assert not re.search(r'__asm__ volatile ?\("[^"]*;', s), 'a ";" inside an asm string'
p.write_text(s)
print('board copy v42 (rev 2) written:', p)
