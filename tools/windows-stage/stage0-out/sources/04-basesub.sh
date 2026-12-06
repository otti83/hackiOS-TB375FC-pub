#!/bin/bash
# Stage 0: mu_basecore submodules needed by this build (same set liimagination used).
set -euo pipefail
cd /root/stage0/src/Mu-Silicium/Mu_Basecore
{
git submodule update --init \
  BaseTools/Source/C/BrotliCompress/brotli \
  MdeModulePkg/Library/BrotliCustomDecompressLib/brotli \
  MdePkg/Library/BaseFdtLib/libfdt \
  MdePkg/Library/MipiSysTLib/mipisyst \
  SecurityPkg/DeviceSecurity/SpdmLib/libspdm
git submodule status
} 2>&1 | tee /root/stage0/logs/04-basesub.log
cd /root/stage0/src/Mu-Silicium
ls; ls Silicon Silicon/* Platforms | head -50
ls BootShim Resources Resources/* 2>/dev/null | head -40
