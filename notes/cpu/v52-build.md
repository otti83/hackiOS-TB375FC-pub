# v52 build (short version)

2026-12-02. Stage 2 of plan D (double buffering + OVL flip), and a per-frame time log. The device was not touched.

- Artifacts: `stage2b-out\loader-payload-boot_a-full-v52.bin` sha256 `7d3235cd…8ff8`. verify_candidate ALL PASSED (72). Inflated kernel field 53,336,528 B. payload `d406f721…`, kernel `f43d46a0…`.
- The v52 commit of the device repo (after v51's 4f83ce7). `patches/v52-patch.py`, `scripts/v52-menu.sh`, `scripts/build-metal-plugin.sh` (FLIP_DEST), `board.toml` (owner trust pin). `/root/stage2/v52-kbuild.sh` (log 173), `172a-metal-plugin-v52.log`, `172b-gpu-test-v52.log`, `mk-v52.sh`, `127-candidate-v52.sh`.
- Default m8g = v51 + ` sheng-fb-flip=1` (982 B). The other entries (m8v etc.) have the same arguments as v51. v34's add-ons / trust were set aside in `/root/stage2/metal-plugin-out-v34-saved` and `gpu-test-out-v34-saved`.

## Mechanism (same as v51 if `sheng-fb-flip=1` is absent)
1. **Preparation** (`hakios_flip_prepare`, before attaching the presenter): read OVL0/OVL1. It is enabled only if: only layer 0 is enabled; OVL0's L0_ADDR is LK's surface; the offset of the second surface (OVL0's L1_ADDR − L0_ADDR, 0x14d8000 in v49) is the same in OVL1; it is on a 4 KiB boundary; there is at least one surface; and the end of the surface lies within LK's reservation (0x3e90000, the dts's framebuffer@fc16f000). If not, v51's single surface.
2. The **scanout range** is made to cover 2 surfaces (including the gap, about 43 MB) and passed to the presenter (`NGPMode.bytes` = that length). The GPU's copy destination is "the surface not currently displayed". The **plugin side** (build-time patch FLIP_DEST, in the same style as v34's STATUS_GATE) uses `NGPSwap.reserved` as the byte offset of the destination and also checks that it is within the BO's length. → The plugin's cdhash changed, so the add-ons, the owner trust bundle and the board.toml pin are new (agreement confirmed in mk-v52).
3. **Flip** (`hakios_flip_show`, copied from buntOS-TB375FC's patch 0197): after the GPU copy completes, write both OVLs' L0_ADDR (shadow) (OVL0 = start of the surface, OVL1 = that + 0x16d4 as before; in practice the value read + offset), and wait until each OVL has finished reading the old surface (FLOW_CTRL_DBG's FSM is IDLE / WAIT_SOF; otherwise read the working side with EN bit20 and compare). Up to 40 ms (100 µs busy waits). Only after the wait ends is completion returned to the display driver (the next frame is released).
4. **On failure**: on any of GPU failure, abandon, presenter stop or latch timeout, go back to LK's first surface (flip once more) and stop flipping. From then on, v51's single surface (writing to the surface that stays visible even when falling back to a CPU copy).
5. **Log**: `K-flip: prepare: …` (the OVL values), `TB375FC DISPLAY: GPU hand-off presenter attached with two LK buffers` (on failure, redo with one surface), `K-flip: shot N on … latched … mean … max …` (each shot), and `K-flip: t=…s seq … buf … offer->hand … hand->done … flip … us (latched) since-prev-offer … us` once per frame in the unlock window (htsyn's −1 s to +14 s and +119 to +134 s, up to 400 lines). v51's "only 3 frames are visible" problem can be measured by the offer interval (since-prev-offer) and each section.
6. K-fb's thumbnails read the surface currently displayed (through the presenter's span map).

## Cautions
- Whether the second surface (0xfd647000) is free is verified only by two facts: OVL0's L1_ADDR points at it (LK allocated 2), and it is inside the reservation. If LK uses it for something else, that part is damaged (it should only harm the screen contents).
- The gap (about 0x2e000) is also included in the GPU's BO. Nothing is written to it.
- At the end (STOP→PSCI / WDT), the run may end while still displaying the second surface. The Android side is expected to reinitialize the display (to be seen on the device).
