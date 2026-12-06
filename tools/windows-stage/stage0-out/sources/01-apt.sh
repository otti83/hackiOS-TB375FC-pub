#!/bin/bash
# Stage 0: install build prerequisites from the official Ubuntu archive only.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
mkdir -p /root/stage0/logs
{
apt-get update
apt-get install -y --no-install-recommends \
  build-essential git ca-certificates python3 python3-venv python3-pip \
  clang lld llvm uuid-dev nasm acpica-tools device-tree-compiler \
  qemu-system-arm xxd file bsdmainutils gzip
clang --version; ld.lld --version; dtc --version; python3 --version; qemu-system-aarch64 --version
} 2>&1 | tee /root/stage0/logs/01-apt.log
