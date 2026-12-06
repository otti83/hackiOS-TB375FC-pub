# v77 design memo: make CA's screen-sized render target an AFBC private image (after v76's log confirms a LINEAR host import)

## Premise (to be confirmed with v76's log)
- `pl: img ...` line: is the screen-sized (2944x1840) image `tL h1` (LINEAR, host import) or `tO h0 a1` (optimal, private, AFBC-capable)?
- `pl: t=… p<n> rt… c0 WxH f<MTL format> l<load> s<store> … sf<IOSurface ID> b<buffer origin> sm<storage mode> u<usage> D<draws> B<blend draws>` line: for each pass, which surface and whether Load / Store.
  - Metal enumeration values: load 0 = DontCare, 1 = Load, 2 = Clear. store 0 = DontCare, 1 = Store, 2 = MultisampleResolve, 3 = StoreAndMultisampleResolve.
  - If `sf` is not 0, it comes from an IOSurface, that is, a host-import LINEAR. If `sf` is 0 and `b` is 0, it is private.

## Design (if a LINEAR host import is confirmed)
1. Inside metal2vulkan, hold the texture of CA's screen-sized render target (from an IOSurface, RenderTarget in usage, BGRA8) as 2 images:
   - The actual render target: private, OPTIMAL, AFBC (no STORAGE, the same condition as `M2V_UNKNOWN_NO_STORAGE`).
   - The IOSurface side (host import, LINEAR): not used for drawing passes.
2. Handling when something reads the IOSurface from outside:
   - The readers are the presenter's blit (existing) and another CA pass (sampled as a texture).
   - Rule: at the end of a pass that wrote to an IOSurface-backed target, insert a "conversion copy" (vkCmdCopyImage, AFBC decompression) from the AFBC image to the IOSurface side. The conversion is done once, full screen.
   - The copy bandwidth is expected to be one read (AFBC is compressed) and one write (about 22 MB), rather than the two passes of Load + Store (about 43 MB).
   - If a later pass only samples the target, no copy is needed (it can be sampled as AFBC). In that case nothing is written to the IOSurface side (a lazy scheme that converts when a reader appears).
3. When another process reads the IOSurface directly:
   - Check whether the kernel's IOSurface side can detect that another process opens the IOSurface's ID (IOSurfaceLookup). If it cannot, always insert the conversion copy for the surface handed to the presenter.
4. Correctness check: compare the K-fb thumbnails (synth+60 seconds) and the pass times (gpu ms of the K lines) with `hgfix` held, against v76 / v76o.

## Unconfirmed items (waiting for v76's result)
- Is the screen-sized surface really a LINEAR host import (`tL h1` in `pl: img`)?
- Per-pass GPU time is not implemented this time (it needs the addition of timestamp queries). Substitute the per-command-buffer gpu ms of the K lines.
