# Draft: UniXNU ArmCpu inline asm drops the instructions after `;` (proposed upstream report)

2026-12-02. **Draft only; nothing has been posted anywhere.** The user decides whether to post it and where (an issue or a PR in UniXNU/UniXNU).
It does not include device identification, raw log data, or our board-specific code.

## Summary
UniXNU `drivers/ArmCpu/ArmCpu.cpp` (checked at `696e092`) has 17 inline-asm strings that put several instructions on one line separated by `;`.
For the Mach-O arm64 assembler used for the kernel, `;` **starts a comment**. Only the first instruction of each string is emitted. The rest is
dropped silently, with no error or warning.

## Impact (from the source and the disassembly of a shipped kernel)
- `counter()` (`:145`, `"isb; mrs %0, cntvct_el0"`) emits only the ISB. The return value is whatever the register held.
  - `waitClear` gives up only when polls > 100000 **and** `counter() - started > CNTFRQ`. With an undefined counter, when (or whether) the 1 s
    limit applies is undefined.
- `signalCPU` (`:693`) and `armcpu_ipi_selftest` (`:792`) emit `dsb ishst` but **not `msr icc_sgi1r_el1`**, so no SGI IPI is ever sent.
  - On our board (MediaTek MT6897, GICv3) secondary CPUs never received an IPI and stayed SIGPdisabled in XNU.
  - We first blamed the hypervisor and added an SPI-based IPI path.
  - With the fix, 8 cores ran 600 s on SGI IPIs (1,298,699 sent / 1,287,807 taken).
- `:739` (`"mrs %0, daif; msr daifset, #2; isb"`) reads DAIF but never masks IRQs.
- `:753` (selfprobe) also has its operands swapped. `%0` is the output (the timestamp) and the input `sgi` is `%1`. Once the `;` is fixed it would
  write the timestamp register to ICC_SGI1R_EL1.
- The others (`:385, :401, :678, :763, :775, :784, :798, :807, :829`, …) emit their first MSR but lose the trailing ISB / DSB SY.
  - For example, the ISB the architecture requires after writing ICC_SRE_EL1 is lost.

## How to check
1. Disassemble the kernel (`llvm-objdump -d`) and look for `msr ICC_SGI1R_EL1` and `mrs …, CNTVCT_EL0` in the ArmCpu functions. Before the fix
   neither is there.
2. Minimal case: `__asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(v));` built for `--target=arm64-apple-ios` contains only the ISB.

## Suggested fix
- Separate instructions with `"\n\t"`, for example `"dsb ishst\n\tmsr icc_sgi1r_el1, %0\n\tisb"`.
- `counter()`: `__builtin_arm_isb(0xf); return __builtin_arm_rsr64("CNTVCT_EL0");`.
- selfprobe: `msr icc_sgi1r_el1, %1` … `mrs %0, cntvct_el0`.
- A build check that rejects `;` inside asm strings would prevent a recurrence, for example `grep -n '__asm__ volatile ("[^"]*;'`.

We applied and verified the fix on our board's copy as four patches (A–D). For upstream it can be a single patch.
