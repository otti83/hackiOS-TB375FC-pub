# v65hk / v65h results (2026-12-03 04:39 and 04:46, entry g vk-bench, 8 cores, GPU 820 MHz)
- 4 KiB pages (v65hk, mali-pool=0 mali-contig=0) and 2 MiB blocks (v65h, with pool) were the same in every item.

  | Item | v65hk (4 KiB) | v65h (2 MiB) |
  |---|---|---|
  | Pass lower bound (0 fills) | 2.525 ms | 2.526 ms |
  | source-over blend (per fill) | 0.449 ms | 0.438 ms |
  | ALU-heavy (per fill) | 0.149 ms | 0.149 ms |

- **Conclusion: the page size (TLB) hypothesis was wrong.**
- What was learned:
  - A 1072x1904 (2.04 Mpx, 8.2 MB) pass takes 2.5 ms per run regardless of its contents (about 0.8 Gpx/s, equivalent to about 3.3 GB/s).
  - Blend is about 4.6 Gpx/s.
  - This is well below the theoretical value of Mali-G615 MC5.
- Next things to investigate:
  - The number of shader cores in use (CSG core mask, shader_present).
  - Whether the pass lower bound depends on the clock.
