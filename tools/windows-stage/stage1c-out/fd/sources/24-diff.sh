#!/bin/bash
# Stage 1c: diff of every file changed against the stage-0b (0xFC16F000) tree.
B=/root/stage1c; W=$B/work; M=$W/Mu-Silicium
P=$M/Platforms/Lenovo/tb375fcPkg
S=$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib
U=$W/tree/package/UniXNUPkg/Library/UniXNULib
{
  for pair in "tb375fc.dsc:$P/tb375fc.dsc" "MemoryMapLib.c:$P/Library/MemoryMapLib/MemoryMapLib.c" \
              "PlatformSec.c:$S/PlatformSec.c" "PlatformHelper.S:$S/AArch64/PlatformHelper.S" \
              "PlatformSecLib.inf:$S/PlatformSecLib.inf" "Sec.c:$M/Silicon/Silicium/SiliciumPkg/Sec/Sec.c" \
              "Config.c:$U/Config.c" "Main.c:$U/Main.c"; do
    diff -u --label "stage0b/${pair#*:$W/}" --label "stage1c/${pair#*:$W/}" "$W/orig/${pair%%:*}" "${pair#*:}"
  done
  for f in "$P"/Library/RamoopsSerialPortLib/*; do diff -u /dev/null "$f" --label /dev/null --label "stage1c/${f#$W/}"; done
} > "$B/stage1c-vs-stage0b.diff"
grep -c '^+++' "$B/stage1c-vs-stage0b.diff"; wc -l "$B/stage1c-vs-stage0b.diff"
