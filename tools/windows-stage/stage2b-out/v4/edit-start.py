p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/start.S'
t = open(p).read()
a = t.index('/*\n * mmu_off(): back to the loader')
b = t.index('/* copy_range16(dst, src, len)')
new = r'''/*
 * mmu_off_ranges(b0, n0, b1, n1, b2, n2): back to the loader's usual state after mmu_on (the UEFI payload's
 * decode). The MMU and the D-cache off at EL1 (the I-cache stays on); then the three ranges the decode's map
 * covers (mtkloader.c uefi_map_build: nothing else was cacheable) cleaned and invalidated by address to the
 * point of coherency, the TLB and the I-cache invalidated. No set/way operation. From registers only: nothing
 * is read from memory between the switch and the end of the maintenance (a stack line written while the
 * caches were on may still be only in a cache until then). x0..x5 the ranges; x9..x13 scratch.
 */
.macro civac_range base, len
    add     x12, \base, \len
    bic     x13, \base, x11
1:  cmp     x13, x12
    b.hs    2f
    dc      civac, x13
    add     x13, x13, x10
    b       1b
2:
.endm

.global mmu_off_ranges
mmu_off_ranges:
    mrs     x9, sctlr_el1
    bic     x9, x9, #0x1
    bic     x9, x9, #0x4
    msr     sctlr_el1, x9
    isb
    mrs     x10, ctr_el0
    ubfx    x10, x10, #16, #4
    mov     x11, #4
    lsl     x10, x11, x10           /* the smallest D-cache line */
    sub     x11, x10, #1
    civac_range x0, x1
    civac_range x2, x3
    civac_range x4, x5
    dsb     sy
    tlbi    vmalle1
    dsb     sy
    isb
    ic      iallu
    dsb     sy
    isb
    ret

'''
t = t[:a] + new + t[b:]
# the UEFI path's vectors: at the end of the text, after everything else
c = t.index('/* LK\'s x0..x3, DAIF, SP, SCTLR and VBAR at entry (primary_entry); in .data')
vec = r'''/*
 * The UEFI path's exception vectors (mtkloader.c boot_uefi installs them once the request's nonce is recorded):
 * every exception turns the MMU and the D-cache off at the current EL (no table is used after that), then
 * uefi_fault reports it on the fault stack inside this program and resets (PSCI SYSTEM_RESET). Never Android.
 */
.macro uvec off
    .balign 0x80
    mov     x0, #\off
    b       uefi_fault_common
.endm

    .balign 0x800
.global uefi_vectors
uefi_vectors:
    uvec 0x000
    uvec 0x080
    uvec 0x100
    uvec 0x180
    uvec 0x200
    uvec 0x280
    uvec 0x300
    uvec 0x380
    uvec 0x400
    uvec 0x480
    uvec 0x500
    uvec 0x580
    uvec 0x600
    uvec 0x680
    uvec 0x700
    uvec 0x780

uefi_fault_common:
    msr     daifset, #0xf
    mrs     x4, CurrentEL
    lsr     x4, x4, #2
    cmp     x4, #2
    b.ne    1f
    mrs     x9, sctlr_el2
    bic     x9, x9, #0x1
    bic     x9, x9, #0x4
    msr     sctlr_el2, x9
    isb
    mrs     x1, esr_el2
    mrs     x2, elr_el2
    mrs     x3, far_el2
    b       2f
1:  mrs     x9, sctlr_el1
    bic     x9, x9, #0x1
    bic     x9, x9, #0x4
    msr     sctlr_el1, x9
    isb
    mrs     x1, esr_el1
    mrs     x2, elr_el1
    mrs     x3, far_el1
2:  adr     x5, _start
    add     sp, x5, #0x38000      /* the fault stack, inside the image */
    bl      uefi_fault
3:  wfe
    b       3b

'''
t = t[:c] + vec + t[c:]
open(p, 'w').write(t)
print('ok')
