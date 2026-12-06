# Inline asm audit: per function, the system-register instructions in a shipped kernel.
K=$1
for s in _hk_out_enter _hakios_before_wfi _hakios_bp_irq_exit _hk_sgi_probe _hk_pulse_irqstate _hk_xc_pulse _hk_now _hk_pulse \
         _native_legacy_disp_ticks __ZN19NativeLegacyDisplay7kickOnceEv __ZN6ArmCpu9signalCPUEP5IOCPU _armcpu_ipi_selftest; do
  sym=$(llvm-nm $K | awk -v s="$s" '$3==s {print $3; exit}')
  if [ -z "$sym" ]; then echo "$s: (no symbol: inlined)"; continue; fi
  r=$(llvm-objdump -d --no-show-raw-insn --disassemble-symbols=$s $K 2>/dev/null | grep -i -o -E "(mrs|msr)\s+[^,]+,\s*[A-Za-z0-9_#]+|isb|dsb\s+[a-z]+" | sed -E 's/\s+/ /g; s/ x[0-9]+,//; s/, x[0-9]+//' | sort | uniq -c | tr '\n' ';')
  echo "$s: $r"
done
echo "whole kernel: MRS CNTVCT $(llvm-objdump -d --no-show-raw-insn $K | grep -c -i 'mrs.*CNTVCT_EL0'), MRS CNTPCT $(llvm-objdump -d --no-show-raw-insn $K | grep -c -i 'mrs.*CNTPCT_EL0'), MSR ICC_SGI1R $(llvm-objdump -d --no-show-raw-insn $K | grep -c -i 'msr.*ICC_SGI1R_EL1')"
