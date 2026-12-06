#!/usr/bin/env python3
"""Stage 0: pack boot.img with UniXNU's own scripts/unixnu/bootimg.py (5dc00d2), unmodified.

bootimg.build() expects a CLI context; only ctx.board and ctx.work are read. ctx.board is
billyham07's board.toml (UniXNU-tb375fc cc4da0e), whose [firmware] config = "tb375fc" selects
Resources/Configs/tb375fc.toml in the Mu-Silicium checkout, exactly as `./unixnu bootimg` would.
"""
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

UNIXNU, UEFI, FD, DTB, BOARD, OUT = (Path(p) for p in sys.argv[1:7])
sys.path.insert(0, str(UNIXNU))
from scripts.unixnu import bootimg  # noqa: E402

board = tomllib.loads(BOARD.read_text())
ctx = SimpleNamespace(board=board, work=OUT)
out = bootimg.build(ctx, UEFI, FD, DTB, ramdisk=None, output=OUT / 'boot.img')
print(out)
