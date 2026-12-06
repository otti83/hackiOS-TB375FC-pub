S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
F=Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
echo "== stage-1d alpha vs stage-2b repro (unchanged tree)"
python3 -I $S/54-compare-fd.py /root/stage1d/work-alpha/$F /root/stage1d/work-alpha /root/stage2b/work-repro/$F /root/stage2b/work-repro
sha256sum /root/stage1d/work-alpha/$F
echo "== stage-2b repro vs stage-2b alpha (HOB patch)"
python3 -I $S/54-compare-fd.py /root/stage2b/work-repro/$F /root/stage2b/work-repro /root/stage2b/work-alpha/$F /root/stage2b/work-alpha
cat /root/stage2b/stage2b-alpha-vs-stage1d-alpha.diff | head -120
