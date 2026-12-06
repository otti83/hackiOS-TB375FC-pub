// HakiOS v10, QEMU ONLY (never for the device): a tiny EL2 shim for `-M virt,virtualization=on`, so that the FD,
// DarwinBoot and XNU run at EL1 as on the TB375FC while QEMU's PSCI conduit is SMC. Then XNU's `smc #0` with
// x0 = 0x84000009 really resets QEMU (with `-action reboot=shutdown,shutdown=pause` the VM pauses and the
// monitor reports it). Any HVC from EL1 is forwarded as an SMC (PSCI); any other trap to EL2 parks at `b .`.
// Loaded at 0x4a000000; enters the FD at 0x40000000 with x0 = the DTB (0x47c80000), DAIF masked.
	.text
	.globl	_start
_start:
	adr	x9, el2_vectors
	msr	vbar_el2, x9
	mov	x9, #(1 << 31)			// HCR_EL2.RW = AArch64 EL1; TSC = 0 (EL1 SMC goes to QEMU's PSCI)
	msr	hcr_el2, x9
	mov	x9, #3				// CNTHCTL_EL2: EL1PCTEN | EL1PCEN
	msr	cnthctl_el2, x9
	msr	cntvoff_el2, xzr
	mov	x9, #0x33ff			// CPTR_EL2: RES1 bits only, no FP/SIMD trap
	msr	cptr_el2, x9
	mrs	x9, S3_4_C12_C9_5		// ICC_SRE_EL2
	orr	x9, x9, #0xf			// SRE | DFB | DIB | Enable (EL1 may use the GICv3 system registers)
	msr	S3_4_C12_C9_5, x9
	isb
	msr	vttbr_el2, xzr
	mrs	x9, midr_el1
	msr	vpidr_el2, x9
	mrs	x9, mpidr_el1
	msr	vmpidr_el2, x9
	ldr	x9, =0x30d00800			// SCTLR_EL1: RES1 bits, MMU and caches off
	msr	sctlr_el1, x9
	mov	x9, #0x3c5			// EL1h, D A I F masked
	msr	spsr_el2, x9
	ldr	x9, =0x40000000
	msr	elr_el2, x9
	ldr	x0, =0x47c80000
	mov	x1, xzr
	mov	x2, xzr
	mov	x3, xzr
	isb
	eret

	.balign	2048
el2_vectors:
	.rept	8				// current EL (SP0, SPx): sync, irq, fiq, serror
	b	.
	.balign	128
	.endr
	// lower EL, AArch64: sync
	msr	tpidr_el2, x9			// keep EL1's x9
	mrs	x9, esr_el2
	lsr	x9, x9, #26
	cmp	x9, #0x16			// EC = HVC64
	b.ne	.
	mrs	x9, tpidr_el2
	smc	#0				// forward the PSCI call (x0..x3) to QEMU's SMC conduit
	eret
	.balign	128
	.rept	7
	b	.
	.balign	128
	.endr
	.ltorg
