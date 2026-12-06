# GPUEB IPI wire protocol (MT6897 / TB375FC): up to powering on the GPU

Written: 2026-12-01. Read and analysis only. The device was not touched.
Goal: from XNU without Linux, send `CMD_INIT_SHARED_MEM` → `CMD_POWER_CONTROL(on)` with a small client, and confirm that MFG1 power is on.

**Priority of evidence**: `third_party/gpu-ko/*.ko` extracted from the device (vermagic `6.1.78-android14-11-g7bdcff1596b7`) is authoritative.
- The same-named `third_party/lenovo/.../vendor_dlkm/*.ko` files **differ in binary in all 3 cases** (checked with cmp). Use them only as reference.
- Source was used as a supplement. `mt6897-devs_android_kernel_device_modules_6.1` is a sparse checkout, so files were pulled out with `git show HEAD:<path>`.
- Notation: [Confirmed] means checked in a binary or the DT. [Inferred] means reasoning.
- Disassembly was taken with `llvm-objdump-18 -d -r --symbolize-operands`. "function+0xNN" below is an address in that .ko's `.text`.

---

## 0. Key points

1. **The message has no header.** An 8-word (32 B) payload is written directly into the pin's slot. `mtk_ipi_msg_hd` is not used (direct/SMEM mode).
2. **The first word of the payload is the "IPI magic".** It is in neither the old source nor tb375fc-linux. GPUEB puts the magic in GPR[13] (`0x13c2fd50`), and the AP reads it once and then resets it to 0.
3. The payload shape is `{u32 magic; u32 cmd_id; u32 target; u32 pad; union(8 B aligned) u; }`, 32 B. The content of `INIT_SHARED_MEM` is **`{u64 base; u32 size}`** (same as the mt6897-devs version). It is not the 4-field shape of r44.
4. The send slot of IPI_ID_GPUFREQ is `0x13c2fd90` (8 words), the receive slot is `0x13c2fe68` (8 words), and the pin bit is `1<<1`.
5. The shared memory is **`0x7fe70000`, size `0x4000`** (MEM_ID_GPUFREQ). The AP fills this range with 0 before sending.
6. Power determination: MFG0 is bit1 of `SPM_XPU_PWR_STATUS (0x1C001FC0)`, MFG1 is bit1 of `MFG_RPC_PWR_CON_STATUS (0x13F91200)`.
7. **GPUEB itself is inside MFG0.** Do not touch GPUEB's SRAM (including the mbox) while MFG0 is off.

---

## 1. mtk-mbox format (this SoC)

### 1.1 Addresses [Confirmed: DT `TB375FC_dtb.dts:8317-8336`, matches /proc/iomem]

| reg-name | Physical address | Length | Role |
|---|---|---|---|
| `gpueb_base` | `0x13c00000` | `0x30000` | The whole GPUEB SRAM |
| `gpueb_gpr_base` | `0x13c2fd1c` | `0x64` | 25 GPRs. `gpueb_get_gpr_addr(i) = base + 4*i` |
| `gpueb_reg_base` | `0x13c60000` | `0x2000` | GPUEB CFGREG (WDT etc.). **Not the mbox SRAM** |
| `mbox0_base` | **`0x13c2fd80`** | `0x280` | Shared SRAM of mbox0. `0xa0` slots × 4 B |
| `mbox0_send` | `0x13c62000` | 4 | AP→EB send status (pending bits). Read |
| `mbox0_set` | `0x13c62004` | 4 | Raises the AP→EB interrupt. Write `1<<pin` |
| `mbox0_clr` | `0x13c62074` | 4 | Clears the EB→AP interrupt. Write `1<<pin` |
| `mbox0_recv` | `0x13c62078` | 4 | EB→AP receive status. Read |
| IRQ | SPI `0x24c` = 588, level-high | | `interrupt-names = "mbox0"` |

- The old notes (mali-reuse-analysis.md §4.2 and §4.6) said "mbox0's SRAM is `0x13c60000`". **This is wrong**; `0x13c60000` is `gpueb_reg_base`. The correct SRAM is `0x13c2fd80`, at the end of GPUEB's SRAM.
- `mbox-count = 1`, `mbox-size = 0xa0`, `slot-size = 4`, `ts-mbox = 0` [Confirmed: DT:8321-8324].

### 1.2 Driver behavior (mtk-mbox.ko) [Confirmed]

The size of `struct mtk_mbox_info` is `0x68`. The offsets are: `slot` +0x10, `base` +0x20, `set_irq_reg` +0x28, `clr_irq_reg` +0x30, `init_base_reg` +0x38, `send_status_reg` +0x40, `recv_status_reg` +0x48, `mbox_lock` +0x50.

- **Write** `mtk_mbox_write` (+0xbf4 on): the destination is `base + slot*4`. Because `mbdev->memcpy_to_tiny` is NULL, it does **a 32-bit str `(len+3)/4` times** (+0xca8 to +0xcc8). gpueb.ko does not set a memcpy hook (there is no reference to `gpueb_mboxdev+0x38/0x40`).
- **Check whether sending is possible** `mtk_mbox_check_send_irq` (+0xfe0): reads `send_status_reg` (or `set_irq_reg` if absent), and if `& (1<<pin_index)` is not 0, treats it as busy.
- **Raise the interrupt** `mtk_mbox_trigger_irq` (+0xf38): `writel(1<<pin, set_irq_reg)`.
- **Check receive** `mtk_mbox_read_recv_irq` (+0x1148): reads `recv_status_reg` (or `clr_irq_reg` if absent).
- **Clear the interrupt** `mtk_mbox_clr_irq` (+0xe58): `writel(bits, clr_irq_reg)`.
- **Polling** `mtk_mbox_polling` (+0x1308): reads the recv status. If `& (1<<recv_pin_index)` is set, it **first writes only that bit to clr**, and then reads `msg_size*4` B from `recv_pin->offset`.
- The send procedure is in `mtk_rpmsg_mbox.c: mtk_mbox_send` [confirmed in source. This function is outside the 4 .ko files (on the mtk_tinysys_ipi side)]. In order: confirm that the pin bit of the send status is 0 → `mtk_mbox_write(slot = pin_send->offset, len*4)` → `mb()` → `trigger_irq(1<<send_pin_index)`.
- **There is no header.** `mtk_mbox_write_hd` (`mtk_ipi_msg_hd`) is used only in queue mode. gpueb uses `opt = MBOX_OPT_SMEM`, and the ISR also goes through the direct branch [gpueb_ipi.c:169 in the source and the ISR in mtk-mbox.c. In the binary's gpueb_ipi_init, `strb` sets `enable=1, is64d=0`].

### 1.3 How pins and slots are determined [Confirmed: gpueb.ko `gpueb_mbox_setup_pin_table` +0x320 to +0x410]

- The send-table is triples of `(chan_id, mbox, msg_size)`, and the recv-table is 5-tuples of `(chan_id, mbox, msg_size, recv_opt, cb_ctx_opt)` [Confirmed: `÷3` (`0xaaab`) and `÷5` (`0xcccd`) in gpueb_ipi_init]. `pin_index = chan_id`.
- The offset is, per mbox, **a running total with the send pins packed in table order, followed by the recv pins** (in words). The recv loop continues from the last send value (w8 is carried over from +0x398 on).
- The set/clr bit is `1 << pin_index` (= chan_id). Send and recv use the same number.

---

## 2. GPUEB pin table (mbox0 only) [Confirmed: computed from DT:8325-8328 and the rule in §1.3]

| chan/pin | Name | send: word position / size | recv: word position / size / recv_opt |
|---|---|---|---|
| 0 | IPI_ID_FAST_DVFS_EVENT | 0 / 4 | 54 / 4 / 0 (message) |
| **1** | **IPI_ID_GPUFREQ** | **4 / 8** | **58 / 8 / 1 (ACK)** |
| 2 | IPI_ID_SLEEP | 12 / 3 | 66 / 1 / 0 |
| 3 | IPI_ID_TIMER | 15 / 6 | 67 / 1 / 0 |
| 4 | IPI_ID_FHCTL | 21 / 9 | 68 / 1 / 1 |
| 5 | IPI_ID_CCF | 30 / 4 | 69 / 4 / 1 |
| 6 | IPI_ID_GPUMPU | 34 / 6 | 73 / 1 / 1 |
| 7 | IPI_ID_FAST_DVFS | 40 / 6 | 74 / 6 / 1 |
| 8 | CH_IPIR_C_MET | 46 / 1 | 80 / 4 / 0 |
| 9 | CH_IPIS_C_MET | 47 / 4 | 84 / 1 / 1 |
| 10 | IPI_ID_BRISKET | 51 / 3 | 85 / 3 / 1 |

The send side totals 54 words and the receive side 34 words, 88 in all ≤ 0xa0.

**About IPI_ID_GPUFREQ**
- Send slot: `0x13c2fd80 + 4*4` = **`0x13c2fd90` to `0x13c2fdaf`** (8 words).
- Receive slot: `0x13c2fd80 + 58*4` = **`0x13c2fe68` to `0x13c2fe87`** (8 words).
- To send, write `0x2` to `0x13c62004`. Whether a reply has come is checked with `0x13c62078 & 0x2`, and when it has, write `0x2` to `0x13c62074` to clear it.
- The wrapper looks up the pin by name. `gpueb_get_send_PIN_ID_by_name("IPI_ID_GPUFREQ")` returns the chan_id 1 [Confirmed: wrapper probe +0x33a0; gpueb.ko +0xe5c returns `pin_send[i].chan_id` (+0xc)].
- The receive buffer is registered with `mtk_ipi_register(ipidev, 1, NULL, NULL, &recv_buf)`. recv_buf is at `.bss+0x48` of the wrapper and is 32 B [Confirmed: probe +0x33c8].

---

## 3. gpufreq IPI payload (the device's mtk_gpufreq_wrapper.ko)

### 3.1 CMD numbers [Confirmed: relocations of the name table `.rodata+0x190` referenced by `gpufreq_ipi_to_gpueb`]

0 INIT_SHARED_MEM, 1 GET_FREQ_BY_IDX, 2 GET_POWER_BY_IDX, 3 GET_OPPIDX_BY_FREQ, 4 GET_LEAKAGE_POWER, 5 SET_LIMIT, **6 POWER_CONTROL**, 7 ACTIVE_SLEEP_CONTROL, 8 COMMIT, 9 DUAL_COMMIT, 10 PDCA_CONFIG, 11 UPDATE_DEBUG_OPP_INFO, 12 SWITCH_LIMIT, 13 FIX_TARGET_OPPIDX, 14 FIX_DUAL_TARGET_OPPIDX, 15 FIX_CUSTOM_FREQ_VOLT, 16 FIX_DUAL_CUSTOM_FREQ_VOLT, 17 SET_MFGSYS_CONFIG, 18 MSSV_COMMIT, 19 CMD_NUM.

- This matches mt6897-devs `gpufreq_ipi.h`. It differs from the tb375fc-linux table (COMMIT=7, CMD_NUM=20) from number 7 on.
- The range check is `cmp w2, #0x13` / `b.hs`, which makes 19 and above EINVAL [Confirmed: `gpufreq_ipi_to_gpueb` +0x1120].

### 3.2 Structure shape (32 B = 8 words) [Confirmed]

| Byte position | Contents | Evidence |
|---|---|---|
| +0x00 | **`ipi_magic`** (u32). `gpufreq_ipi_to_gpueb` overwrites it every time just before sending | +0x112c to +0x1138: `.bss+0x7c` → `[x0]` |
| +0x04 | `cmd_id` (u32) | +0x1120: `ldr w2,[x0,#4]` |
| +0x08 | `target` (u32). 0 = TARGET_DEFAULT | commit +0x1b80 |
| +0x0c | padding (0) | |
| +0x10 | union. Placed on an 8 B boundary. `power`, `oppidx`, `return_value`, `shared_mem.base` (u64), etc. | power_control +0x1828, commit +0x1b84 |
| +0x18 | `shared_mem.size` (u32) | probe +0x341c |
| +0x1c | padding (0) | |

- The send call is `mtk_ipi_send_compl(gpueb_ipidev, pin=1, opt=1 (IPI_SEND_POLLING), &data, len=8 (words), timeout=10000 ms)` [Confirmed: +0x1144 to +0x1158. `IPI_SEND_POLLING=1` is at mtk_tinysys_ipi.h:14].
- If the return value is not 0, the AP dumps the infra state and then falls into `brk #0x800` (BUG) [Confirmed: +0x115c → +0x118c to +0x11d0].

### 3.3 CMD_INIT_SHARED_MEM (`gpufreq_wrapper_pdrv_probe` +0x32b4 to +0x3424) [Confirmed]

1. From the gpueb node (`compatible "mediatek,gpueb"`) it reads `gpueb_mem_addr` (u64) and `gpueb_mem_size` (u64). It also reads index 1 of `gpueb-mem-table` (= the size of MEM_ID_GPUFREQ, `0x4000`).
2. It maps with `ioremap_prot(gpueb_mem_addr, gpueb_mem_size, Normal-NC)` (AttrIndx=2, i.e. WC-equivalent).
3. From the start it does `memset(virt, 0, 0x4000)`.
4. It reads `magic = readl(gpueb_get_gpr_addr(13))`. If 0, it stops with "fail to init ipi magic number". If not 0, it **clears it with `writel(0, same GPR)`**. This was confirmed by the inlined `writel` writing the constant 0 (wrapper +0x36b8).
5. The message sent (a sequence of words) is **`{magic, 0, 0, 0, base_lo, base_hi, 0x4000, 0}`**.
6. After sending, the content of the reply is **not examined** (it only looks at whether the IPI succeeded).

### 3.4 CMD_POWER_CONTROL (`gpufreq_power_control` +0x17b0 to +0x1864) [Confirmed]

- As preconditions, the shared memory must be non-NULL, and **`shared_status->power_control` (+0xc4) must be non-zero**. If it is 0, it returns 0 without sending the IPI. kbase also calls `gpufreq_power_ctrl_enable()` (which reads +0xc4).
- The message sent is **`{magic, 6, 0, 0, power, 0, 0, 0}`**. `power` is `GPU_PWR_ON = 1`, `GPU_PWR_OFF = 0`.
- Success is judged by the IPI return value being 0 and **`return_value` (int) at +0x10 of the reply buffer being 0 or greater**. If negative, "fail to control power state". The value it returns is this return_value (presumed to be a power reference count).
- kbase (prebuilt r44) imports only `gpufreq_power_control` and `gpufreq_power_ctrl_enable`, and does not use `active_sleep_control`. POWER_CONTROL alone is enough to turn the power on [confirmed in the prebuilt. The device's kbase was not extracted].

### 3.5 Values visible in the shared status (written by GPUEB) [Confirmed: the offsets of the wrapper's getters match the source's `struct gpufreq_shared_status`]

+0x00 `magic`, +0x08 `cur_oppidx_stack`, +0x10 `opp_num_stack`, +0x1c `power_count` [Inferred: source], +0x24 `mtcmos_count` [Inferred], +0x48 `cur_fstack`, **+0xc4 `power_control`**, +0xd0 `shader_present`.

---

## 4. Physical address of the shared memory [Confirmed + Inferred]

- `gpueb-mem-table = <0x0 0x4000 0x1 0x180000>`, with the names `MEM_ID_GPUFREQ`, `MEM_ID_LOG` [Confirmed: DT:8333-8334]. The blocks are laid out in order from `gpueb_mem_addr` [source gpueb_reserved_mem.c:226-235].
- `gpueb_mem_addr` and `gpueb_mem_size` are **not** in the static DT. LK injects them at run time [Confirmed: LK has this string and "invalid GPUEB_SHARED (addr, size)"]. The values are taken to be the same as `me_GPUEB_SHARED` seen in the reserved-memory in /proc [Inferred. Almost certain. tb375fc-linux mt6897.dtsi:547-548 has the same values].
- As a result, **MEM_ID_GPUFREQ = `0x7fe70000` to `0x7fe73fff` (0x4000 B)**. MEM_ID_LOG is 0x180000 B from `0x7fe74000`, which overruns the reserved region by 0x4000, but the logger is disabled (`gpueb-logger-support = 0`).
- The DRAM visible from GPUEB is only `0x4000_0000` to `0x7_FFFF_FFFF` [source: range check in gpueb_reserved_mem.c].
- XNU should **map it as Normal-NC (or Device)** and read and write without going through the cache.

---

## 5. Registers that determine MFG power [Confirmed: mtk_gpufreq_mt6897.ko]

- Base addresses: `.bss+0x140` = `mfg_rpc` (`0x13f90000`), `.bss+0x1c0` = `sleep` (`0x1c001000`). Confirmed at probe +0x88a0 to +0x8910.
- `MFG_0_14_PWR_STATUS = (readl(MFG_RPC+0x1200) & 0x7ede) | ((readl(SPM+0xfc0) >> 1) & 1)` (`__gpufreq_pdrv_probe` +0x8980 to +0x89ac, `__gpufreq_update_debug_opp_info` +0x5624 to +0x5658).
  - **MFG0** = **bit1** of `SPM_XPU_PWR_STATUS 0x1C001FC0`
  - **MFG1** = **bit1** of `MFG_RPC_PWR_CON_STATUS 0x13F91200`. Bit n represents MFGn. As the mask 0x7ede shows, MFG5 and MFG8 do not exist.
- What the same function dumps as auxiliary: `MFG_RPC_MFG1_PWR_CON 0x13F91070` (+0x89a8), `SPM_SPM2GPUPM_CON 0x1C001410` (+0x8958).
  - Bits of MFG1_PWR_CON [source gpufreq_mt6897.c:3690-3760]: bit0 RST_B, bit1 ISO, bit2 PWR_ON, bit3 PWR_ON_2ND, bit4 CLK_DIS, bit8 SRAM_PDN, bit12 SRAM_PDN_ACK, bit30 PWR_ACK, bit31 PWR_ACK_2ND.
  - Expected values with power on: bit30=1, bit31=1, bit0=1, bit1=0, bit4=0, bit8=0 [Inferred].
- Because PDCA is enabled, the GPU itself turns on MFG2-14 as needed. It is not abnormal for MFG2 and later to be off right after power-on [Inferred: gpufreq_mt6897.h `GPUFREQ_PDCA_ENABLE 1`].

---

## 6. Preconditions and risks

1. **First confirm that MFG0 is on.** GPUEB is inside MFG0. LK has the strings "GPUEB(MFG0) NOT power-on!!!" and "GPUEB SRAM is power-down" [Confirmed: strings of lk_a.bin]. If bit1 of `0x1C001FC0` is 0, **abort without touching** the GPR, mbox SRAM, or mbox registers [Inferred: risk of the bus hanging].
2. **IPI magic**: GPR[13] = `0x13c2fd50`. We infer that GPUEB's FW writes it when it boots. After Android boots, the wrapper clears it to 0, so reading it on Android gives 0.
   - On the XNU path (LK → XNU), the Android wrapper does not run, so the value should remain [Inferred].
   - **Abort if it is 0** (the Android wrapper behaves the same).
   - Writing 0 after reading is to match the wrapper's behavior. After a reboot, LK reloads GPUEB and the magic is fresh [Inferred: LK's "load gpueb" and "GPUEB boot-up timed out"].
   - Whether GPUEB checks the magic is unknown, because we do not have the FW.
3. **There is no separate "ready" handshake.** What the gpueb.ko probe does is only: mapping the GPR, initializing IPI, initializing reserved memory, logger, debug, and timesync. There is no processing that watches the GPR and waits [Confirmed: `__mt_gpueb_pdrv_probe` +0x1c to +0x2d0].
   - That GPUEB's FW is already running is guaranteed by LK waiting for boot-up [Inferred: LK's strings].
   - The only gpufreq command the wrapper sends before the power operation is INIT_SHARED_MEM.
4. **Do not enable the mbox IRQ (SPI 588, level-high) in the GIC.** Polling is enough. If enabled with nothing to handle it, the interrupt keeps firing [Inferred].
5. Things that GPUEB sends on its own also set bits in the receive status: pins 0, 2, 3, and 8, which have recv_opt=0. **Clear only bit1** and do not touch the other bits [Inferred].
   - If bit1 is left over before sending, it is fine to clear it as stale and then start [Inferred. The wrapper does not make this check].
6. Before sending, confirm that `0x13c62000 & 0x2` is 0. If not 0, GPUEB has not yet consumed the previous message, so wait with a time limit [Confirmed: logic on the rpmsg side].
7. **Read `0x13000000` (the GPU registers) only after confirming that MFG1 is on.** Reading while it is off may hang the bus [Inferred. Same as the previous notes].
8. XNU and DarwinBoot must not overwrite `0x7fe70000` to `0x7fff0000` (me_GPUEB_SHARED), `0x7f200000` to `0x7f400000` (me_gpu_reserved), or `0x7ec00000` to `0x7f200000` (GPUmputab_PMA). The GPUEB-FW mblock may also be allocated separately [Inferred: LK's "GPUEB-FW mblock allocation"].
9. tb375fc-linux's `gpueb_power.c` and `gpufreq_ipi.h` **do not fit this device**. They have no magic, the payload shape is different (the 4-field shape of r44), and the CMD numbers are shifted from number 7 on. Do not use them as reference.

---

## 7. Client procedure (in a form that can be turned directly into an implementation)

What to map (all Device-nGnRE):
- `0x1c001000` (4 KiB)
- `0x13f91000` (4 KiB. Contains 0x070 and 0x200)
- `0x13c2f000` (4 KiB. Contains the GPR `0xd1c-0xd7f` and the mbox SRAM `0xd80-0xfff`)
- `0x13c62000` (4 KiB)

Map the shared memory `0x7fe70000` (0x4000) as Normal-NC.

1. Read and record `s0 = rd(0x1c001fc0)` and `r0 = rd(0x13f91200)`. If `(s0>>1)&1 == 0` (MFG0 is off), abort. If `r0 & 2` is already 1, record that (the steps below may continue).
2. Read `magic = rd(0x13c2fd50)`. If 0, abort. If not 0, write `wr(0x13c2fd50, 0)`.
3. Fill the shared memory `0x7fe70000..+0x4000` with 0 and put in a `dsb sy`.
4. Define `send(cmd)` as follows.
   - (a) Wait until `rd(0x13c62000) & 2` becomes 0 (with a time limit).
   - (b) Write 8 words to `0x13c2fd90`, 32 bits at a time.
   - (c) `dsb sy`.
   - (d) `wr(0x13c62004, 2)`.
   - (e) Poll `rd(0x13c62078) & 2` with a time limit (~10 s).
   - (f) When it is set, write `wr(0x13c62074, 2)` and read 8 words from `0x13c2fe68`.
5. Send INIT: `send({magic, 0, 0, 0, 0x7fe70000, 0, 0x4000, 0})`.
6. Read and record `+0x00` (magic), `+0x10` (opp_num), `+0xc4` (power_control), and `+0xd0` (shader_present) of the shared memory. If `+0xc4 == 0`, it means Android uses a configuration that does no power operation. In that case, record it and finish without sending [Inferred].
7. Send POWER_CONTROL: `send({magic, 6, 0, 0, 1, 0, 0, 0})`. Treat word 4 of the reply (+0x10) as an int; 0 or greater is success.
8. Re-read `0x1c001fc0`, `0x13f91200`, and `0x13f91070`. If `0x13f91200 & 2` is 1, MFG1 is on. Only then, read GPU_ID and so on at `0x13000000`.
9. (Optional) At the end, turn the power off to restore the state with `send({magic, 6, 0, 0, 0, 0, 0, 0})`. Then return to Android.

---

## 8. Unconfirmed points

- We have not seen the actual `gpueb_mem_addr` on the device (`/proc/device-tree/soc/gpueb@13c00000/gpueb_mem_addr`). Next time we are in Android, we want to confirm it by reading only.
- It is unknown whether the magic comes back in word 0 of the reply.
- How GPUEB's FW behaves (whether it checks the magic, what happens if it receives INIT twice, whether it rewrites GPR13) is unknown, because we do not have the FW.

## 9. References (local)

- Binaries: `third_party/gpu-ko/{gpueb,mtk-mbox,mtk_gpufreq_wrapper,mtk_gpufreq_mt6897}.ko`
- DT: `third_party/mt6897/decoded/TB375FC_dtb.dts:1427-1434, 8317-8336`
- Source (`git show`): `drivers/gpu/mediatek/gpueb/{gpueb_ipi.c,gpueb_reserved_mem.c}`, `drivers/soc/mediatek/{mtk-mbox.c,mtk_tinysys_ipi.c}`, `drivers/rpmsg/mtk_rpmsg_mbox.c`, `drivers/gpu/mediatek/gpufreq/v2/include/{gpufreq_ipi.h,gpufreq_v2.h,gpufreq_reg_mt6897.h,gpufreq_mt6897.h}`, `gpufreq_mt6897.c`
- LK: `notes/pstore-analysis/lk_a.bin` (strings only)
