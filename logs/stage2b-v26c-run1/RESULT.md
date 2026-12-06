# v26c run 1 (2026-12-01 14:39, unattended): mali=5 (m2b: hand-assembled shader)

- Run `f4a5b211af3d`, boot_a `bd0305e4…`. Ended with 600 s -> PSCI -> Android (14:50).
- m2 PASSED.
- **m2b FAILED**: the dispatch ran to completion (extract 320/320, end marker matched). However, the value the shader should write stayed at 0xdeadbeef (expected 0xc0ffee42).
  - This shader is an instruction sequence hand-assembled by Ken-u/Mali for Valhall **v10** (G610). The G615 is **v11**, so I expected it to fail because of differences in instruction format (as noted for stage 3 in mali-reuse-analysis.md §5.4).
  - A dispatch with the shader load address deliberately wrong reported an AS1 MMU fault (0x20001c2, address 0x30000000). So the GPU does fetch the shader, and the fault path works correctly.
  - shader ready is 0x30012; of present 0x130012, stack 2 (bit 20) is not ready. This is something to investigate later.
- Plan: skip m2b and move on to testing with Mesa's Valhall compiler (which supports v11).
