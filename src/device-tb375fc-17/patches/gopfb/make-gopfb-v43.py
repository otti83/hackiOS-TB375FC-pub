#!/usr/bin/env python3
"""HakiOS v43 (notes/cpu/v43-build.md): the board copy drivers/GopFramebuffer on top of v41 = v42 rev 2 (make-gopfb-v42.py history in
notes/cpu/v42-build.md section 8) + reviewer v42 review 2, items 1 and 3.
1. The stale-GPU-completion counter is a relaxed atomic add (reviewer v41 item 2).
2. boot-arg gopfb-fastcopy=1 (absent or 0: the v41 path, unchanged):
   - Two mappings of the scanout: bootMapping stays the uncached (Device) mapping of v41, used by every path until the take-over;
     a second, write-combining mapping (gFcMap) is made and CONFIRMED (AT S1E1W on its first and last page: PAR_EL1.F = 0 and
     ATTR = 0x44, Normal inner+outer non-cacheable). Refused or unconfirmed: no WC mapping, v41 path for good.
   - The take-over (once, right after the first successful native_legacy_prepare_scanout, before any write through gFcMap):
       a. the kernel must report the hand-over of the HakiOS screen log as clean (hakios_screen_owner() == 1: hk_fb released and the
          ownership recorded while holding hk_lock, i.e. no drawing in progress, within 50 ms). From then on hakios_bp_bind refuses
          any re-attach (kernel gen43.py), so the console call below can no longer re-bind the Device VA (v42 rev 2's flaw);
       b. XNU's video console is paused (PE_initialize_console(nullptr, kPEDisableScreen): gc_pause under the vcputc lock, no
          vcputc / progress drawing afterwards; its trailing boot_progress_bind is refused by a.);
       c. the owner is read again (still 1) and the K-fb thumbnail reader is switched to gFcMap (seq_cst handshake with
          package/Tb375fcTouchDiag.cpp: a shot on the physical window ends first).
     Only then is gFcTaken set; from then on EVERY write path (blank fill, half-float, the scalar and diff copies, the fast copy) uses
     gFcMap (hkScanoutVA), so all CPU accesses to the buffer are Normal-NC. If a. or c. fails: handover failure, no WC for good, the
     v41 Device path continues (consistent with the console's and the thumbnails' accesses).
   - The full-frame BGRA copy: NEON 64-byte loads/stores ("+&r" pointers) in row bands on this thread and helper threads (gopfb-fcthreads
     bands in all, 1..8, default 4); 16-byte aligned source and destination; each band cleans+invalidates its source rows (pieces
     below 1 GiB) and ends with DSB SY.
   - Helper stop (review 2 item 3): the job is static; this thread waits up to 250 ms for every helper, then (counted, "late") up to
     1 s in all. Only a confirmed stop (busy == 0) lets the frame retire and the next transfer start. Without it, the display stops
     presenting for good (gFcHold: kickOnce transfers nothing more, the swap is not retired, the source mapping is never released, so
     the surface is neither returned nor overwritten by a new transfer) and asks the kernel for the existing STOP
     (hakios_request_stop: the pulse ends the run at its next tick with hold + PSCI SYSTEM_RESET), i.e. the test ends.
   - A refused retirement is retried once, then released explicitly when the transfer generation is unchanged (as rev 2).
   Counters: hakios_fastcopy[] (printed by the package, K-fc). The diff copy (sheng-fb-diff=1) and half-float frames keep the scalar paths.
Usage: make-gopfb-v43.py <board copy dir (v41)>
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
// [0] frames copied by the fast path, [1] the WC mapping: 1 confirmed, 2 refused, 3 mapped but not confirmed (2, 3: no WC, v41 path),
// [2] PAR_EL1 of its first page (the attribute byte in bits 63:56), [3] helper threads running (atomic), [4] frames whose sampled source
// changed under the copy, [5] fast copy ticks total, [6] longest, [7] ticks this thread waited for the helpers after its own band (total),
// [8] bands of the last frame, [9] frames that took a scalar path while the fast path was on (geometry, alignment, diff copy, half),
// [10] sampled blocks compared, [11] the last frame's copy ticks, [12] helper waits over 250 ms that still ended within 1 s (late),
// [13] refused retirements released explicitly, [14] the take-over: 1 done, 2 handover failure (screen log not handed over under its
// lock, owner value in [2]'s place is kept), 3 helper stop unconfirmed (presenting held, STOP requested), [15] ms the take-over waited for
// a thumbnail shot on the physical path.
extern "C" {volatile uint64_t hakios_fastcopy[16];}
// The scanout as the thumbnail reader must use it once the display has taken it over (0 before; package/Tb375fcTouchDiag.cpp).
extern "C" {volatile uintptr_t hakios_scanout_wc_va;volatile uint64_t hakios_scanout_wc_pa;volatile uint32_t hakios_fb_phys_busy;}
static unsigned fcMode() {
    static int mode=-1;
    if(mode<0){unsigned v=0;PE_parse_boot_argn("gopfb-fastcopy",&v,sizeof v);mode=int(v&1);}   // rev 2: bit 1 (early retire) removed
    return unsigned(mode);
}
static bool gFcWC,gFcTaken,gFcHold;  // WC mapping confirmed; buffer taken over; presenting stopped for good (helper stop unconfirmed)
static IOMemoryMap *gFcMap;          // v43: the confirmed write-combining mapping of the scanout (bootMapping stays uncached)
extern "C" uint32_t hakios_screen_owner(void);              // v43 kernel (gen43.py): 1 = the screen log was handed over under its lock
extern "C" void hakios_request_stop(const char *reason);    // v43 kernel: the existing STOP at the pulse's next tick
struct FcJob {uintptr_t dst;uint64_t dstStride;uintptr_t src;uint64_t srcStride;uint32_t width,height,bands;};
static FcJob gFcJob;                 // static: a helper that is late still reads valid memory
static IOLock *gFcLock;
static uint64_t gFcGeneration;
static unsigned gFcBusy,gFcStarted,gFcHelpers;
static IOMemoryMap *gFcOrphan;       // the source mapping of a frame whose helper stop was not confirmed: kept for good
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
// Copies the frame described by gFcJob. Returns false when the helpers' stop could not be confirmed within 1 s (gFcJob is then never
// written again); a wait over 250 ms that still ends is counted as late. *waited = ticks this thread waited after its own band.
static bool fcCopy(uint64_t *waited) {
    *waited=0;
    if(gFcJob.bands<=1){fcBand(gFcJob,0);return true;}
    IOLockLock(gFcLock);
    gFcBusy=gFcStarted;++gFcGeneration;
    IOLockWakeup(gFcLock,&gFcGeneration,false);
    IOLockUnlock(gFcLock);
    fcBand(gFcJob,0);
    uint64_t t0;__asm__ volatile("isb\n\tmrs %0, cntvct_el0":"=r"(t0));
    uint64_t soon,last;
    clock_interval_to_deadline(250,kMillisecondScale,&soon);
    clock_interval_to_deadline(1000,kMillisecondScale,&last);
    bool ok=true,late=false;
    IOLockLock(gFcLock);
    while(gFcBusy) {
        const uint64_t until=late?last:soon;
        if(IOLockSleepDeadline(gFcLock,&gFcBusy,until,THREAD_UNINT)==THREAD_TIMED_OUT && gFcBusy) {
            if(late){ok=false;break;}
            late=true;
        }
    }
    IOLockUnlock(gFcLock);
    if(ok && late)hakios_fastcopy[12]=hakios_fastcopy[12]+1;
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
static void fcTakeOver() {
    if(gFcTaken || !gFcWC || !gFcMap)return;
    // a. the screen log handed over under its lock (kernel gen43.py); from now on it cannot re-attach.
    uint32_t owner=hakios_screen_owner();
    if(owner!=1){gFcWC=false;hakios_fastcopy[14]=2;hakios_fastcopy[2]=owner;return;}
    // b. XNU's video console: paused; its trailing boot_progress_bind is refused because of a.
    PE_initialize_console(nullptr,kPEDisableScreen);
    // c. still owned, then the thumbnail reader.
    owner=hakios_screen_owner();
    if(owner!=1){gFcWC=false;hakios_fastcopy[14]=2;hakios_fastcopy[2]=owner;return;}
    __atomic_store_n(&hakios_scanout_wc_pa,uint64_t(gFcMap->getPhysicalAddress()),__ATOMIC_SEQ_CST);
    __atomic_store_n(&hakios_scanout_wc_va,uintptr_t(gFcMap->getVirtualAddress()),__ATOMIC_SEQ_CST);
    unsigned ms=0;
    while(__atomic_load_n(&hakios_fb_phys_busy,__ATOMIC_SEQ_CST)){IOSleep(1);++ms;}
    hakios_fastcopy[15]=ms;hakios_fastcopy[14]=1;
    gFcTaken=true;
}
// Every write path calls this instead of native_legacy_prepare_scanout: with a confirmed WC mapping the take-over follows the first success.
static bool hkPrepareScanout(IOMemoryMap *) {
    if(!native_legacy_prepare_scanout())return false;
    if(gFcWC && !gFcTaken)fcTakeOver();
    return true;
}
// The scanout as every write path must use it: the WC mapping after the take-over, the uncached boot mapping before (and without it).
static inline IOVirtualAddress hkScanoutVA(IOMemoryMap *boot) {
    return gFcTaken?gFcMap->getVirtualAddress():boot->getVirtualAddress();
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
        const bool hkFast=fcMode() && gFcTaken && !gFcHold && !half && hkDiff!=1 && width>=16 &&
                          !(bootMapping->getVirtualAddress()&15) && !(video.v_rowBytes&15) && !(source->getVirtualAddress()&15) && !(sourceStride&15);
        if(fcMode() && gFcTaken && !hkFast)hakios_fastcopy[9]=hakios_fastcopy[9]+1;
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
                // v43 (reviewer v42 review 2 item 3): a helper's stop is not confirmed within 1 s. It may still read this surface and write the
                // scanout, so nothing may be returned or transferred again: keep the source mapping for good, do not retire this swap,
                // stop presenting (gFcHold) and end the test with the kernel's STOP (next pulse tick: hold, PSCI SYSTEM_RESET).
                gFcHold=true;gFcOrphan=source;source=nullptr;hakios_fastcopy[14]=3;
                native_legacy_transfer_observed(kIOReturnTimeout,request,0);
                hakios_request_stop("display: fast-copy helper not stopped 1 s after the frame (presenting held)");
                return;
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
        // v43: the boot mapping stays uncached (all paths until the take-over); the WC mapping is a second one, used only after it.
        if(fcMode() && !gFcMap) {
            IOMemoryMap *wc=provider->mapDeviceMemoryWithIndex(0,kIOMapWriteCombineCache);
            if(!wc) hakios_fastcopy[1]=2;
            else {
                const uint64_t first=fcPar(uintptr_t(wc->getVirtualAddress()));
                const uint64_t last=fcPar(uintptr_t(wc->getVirtualAddress()+wc->getLength()-1));
                hakios_fastcopy[2]=first;
                if(fcIsWC(first) && fcIsWC(last) && wc->getPhysicalAddress()==video.v_baseAddr && wc->getLength()==video.v_rowBytes*video.v_height) {
                    gFcMap=wc;gFcWC=true;hakios_fastcopy[1]=1;
                } else {hakios_fastcopy[1]=3;OSSafeReleaseNULL(wc);}
            }
        }
        IOMemoryMap *mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapInhibitCache);
        if(!mapping)return false;''')
# a mapping that turns out invalid below must not keep gFcWC
rep('''        OSSafeReleaseNULL(mapping);return valid;
    }''', '''        if(!valid){gFcWC=false;OSSafeReleaseNULL(gFcMap);}   // HakiOS v43: no scanout, no WC mapping
        OSSafeReleaseNULL(mapping);return valid;
    }''')
# v43: every write path uses hkScanoutVA (the WC mapping after the take-over); startHardware uses its own local mapping
n_va = s.count('bootMapping->getVirtualAddress()')
s = s.replace('bootMapping->getVirtualAddress()', 'hkScanoutVA(bootMapping)')
assert n_va >= 7 and s.count('hkScanoutVA(bootMapping)') == n_va, n_va
# v43: a held display transfers nothing more
rep('''        if(transferred){stat(2);return;}''', '''        if(transferred){stat(2);return;}
        if(gFcHold){stat(3);return;}   // HakiOS v43: the fast copy's helper stop was not confirmed; presenting stopped, STOP requested''')
assert not re.search(r'__asm__ volatile ?\("[^"]*;', s), 'a ";" inside an asm string'
p.write_text(s)
print('board copy v43 written:', p)
