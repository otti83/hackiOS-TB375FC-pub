# iPadOS 17.7.11 `bluetoothd`: why it exits with 1 after HCI 0c31 (v114)

Status: read-only static analysis, 2026-12-05. Nothing built or run. Binary: `/root/stage2/bt-v114/bluetoothd.orig`
(= stock 21H461 file). Addresses are bluetoothd VAs (file offset = VA − 0x100000000). Helpers: the working directory (not included) `btd3/`
(`x.sh`/`d.sh` wrap `xref.py`/`bdis.py`, `callers.py`, `desc.py` command descriptors, `q.py` pointers, `k10.py` 10 s constants).

## 0. Result

**The next init step after 0c31 is HCI_Write_Default_Erroneous_Data_Reporting (0x0c5b). bluetoothd refuses to send it, because
the MT6897 reply to Read_Local_Supported_Commands (0x1002) does not set octet 18 bit 3. The refusal (OI status 0x274 = 628) fails
the whole HCI init, and the stack-init function calls the "Bluetooth error - restarting" helper, which does `_exit(1)` at once.**
The "~10 s" is launchd's relaunch throttle, not a bluetoothd timer.

Device evidence (v114i `pmsg.txt` line 1548, run-records line 3084, both runs):
`51.61 bluetoothd[206] OI_HCICMD_WriteDefaultErroneousDataReporting (status=628)`, then the next instance logs from `61.97`.
Kernel log: no 0c5b on the wire. Exit reason `0/0x0` with rv 0x100 matches `_exit(1)`, not the `abort_with_payload` path.

## 1. Code path

| Step | Where | What |
|---|---|---|
| init chain table | `0x1008d4640` | [0] = done handler `0x100182be4`, then 26 step functions `0x100182c04` … `0x1001840a0`, then 0. **0c5b is the last step**; 0c31 is the step before it. |
| 0c5b step | `0x1001840a0` | `send(0x7c, cb 0x100184cf4, param 1)` via `0x100050934`. Non-zero return → logs "OI_HCICMD_WriteDefaultErroneousDataReporting" + status → `0x10023e254(chain, status)` |
| send check | `0x100050934` | descriptor `0x100925dc0 + idx*24` (`0x10005511c`); `[desc+4]` = octet/mask; tests the supported-commands bitmap at `0x100945820`; clear → **`mov w0,#0x274` at `0x100050ab8`** (no HCI write) |
| descriptor 0x7c | `0x100926960` | opcode `0x0c5b`, octet 18, mask `0x08` |
| chain fail | `0x10023e254` → `0x100182be4` | status ≠ 0 → HCI init state `[0x100945800]` = 3 |
| state → status | `0x100181ed8`, table `0x100721eea` | state 2 → 0 (done), 3 → `0x6c` (failed), 1 → `0x6d` (pending) |
| stack init (sync) | `0x10016bbc8`: `0x10016bdbc` loop (unlock, sleep `0x10010800c(10)`, relock, poll) | status ≠ 0 → `0x10016be24` logs "HCI initialization failed" → **`0x100107b90(0x6c, "HCI initialization failed")`** |
| restart + exit | `0x100107b90` | `0x100107bd4` logs `Bluetooth error - restarting { build=release, reason=%d, context="%s" }` (`0x100794c76`), then **`_exit(1)` at `0x100107bd0`** |

Other notes:
- The step callback `0x100184cf4` → chain advance `0x100181a48` also fails the chain on a **non-zero controller status** ("%s failed: %!"),
  so the controller must answer 0c5b with status 0. (0c31's callback is the only one that ignores "unsupported".)
- The async variant (callback `0x10016c020`) would go to `0x100107728` → `abort_with_payload(18, 2)`; our exit reason shows the sync path.
- Other `_exit(1)` restart callers (`0x100107b90` / `0x100107c30`): HCI command timeout `0x10004c39c` and `0x1000552cc` (reason
  0x27b), TS switch/remote error, Filter Accept List errors, policy timeout `0x1002404a4` (0x5dd), and the StackManager wrapper
  `0x100520098` (many callers, e.g. `StackManager::initTransport` 0xe81/0xe82). None fired here.
- The only 10 s timer near the stack is the stack-lock watchdog (`0x10004b8f4` arms, `0x100076154` checks; stall → "BT Stack Stuck",
  `0x1006725cc`). It needs the lock held across two 10 s ticks; not this case.
- After 0c5b succeeds the chain ends (done → state 2 → "Stack initialization complete" `0x10016c0a4`). No vendor command, BlueTool,
  AOP or power callback sits between 0c31 and the failure.

## 2. Fixes, ranked

1. **Kernel (`Mt6897BtDrv.cpp`), no bluetoothd change:**
   - In the Command Complete for **0x1002**, OR **octet 18 |= 0x08** before passing it up. That is return-parameter byte 19
     (byte 0 is the status), i.e. event bytes `0e 44 01 02 10 00 <64 octets>` → octet 18 is event offset 6+18.
     Optionally also `|= 0x04` (Read_Default_Erroneous_Data_Reporting, 0x0c5a) and answer it the same way.
   - Answer **0x0c5b locally** with `04 0e 04 01 5b 0c 00` and do not forward it (MTK support unknown; 16.5 did the same).
   - Expect then: "Stack initialization complete". Later 0x274 refusals for other commands show up as `(status=628)` rows; fix
     them the same way (descriptor table `0x100925dc0` gives octet/mask per command, `btd3/desc.py IDX`).
2. **bluetoothd one-word patch (alternative):** file `0x1840c4` `bl 0x100050934` (`97fb321c`, same in the v114 patched copy) → `b 0x100182cd8` (`17fffb05`).
   The 0c5b step then advances the chain with status 0 without sending anything. `0x100182cd8` is the WriteBdAddr step's "skip"
   tail (`mov w0,#0` → `b 0x100181a48`) and uses the same 0x30 frame (x19/x20 at +0x10, fp/lr at +0x20). Needs re-sign + trust cache.
   Verify the original word before patching.
