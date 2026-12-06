#!/bin/bash
# Android path, unchanged? The loader of REF (default ff0468c, before any payload work) and of the working tree are
# compiled for tb375fc with one section per function; for each function on the no-request boot, the machine code
# bytes and the relocations (offset, type, symbol; a string literal's addend is not compared: new strings shift it)
# are compared. start.S: every symbol of the old object, its bytes up to the next symbol and its relocations.
#   EXTRA=-fno-inline  each function as its own code (mtkloader_main does not then contain boot_uefi)
set -eu
REF=${REF:-ff0468c}
cd ~/hakios/xnu-kernel-mtk-helio
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
HAKIOS_BOARD=tb375fc bash loader/build.sh > /dev/null 2>&1
P=build/boards/tb375fc
mkdir -p "$T/old"
for f in $(git ls-tree --name-only "$REF" loader/); do git show "$REF:$f" > "$T/old/$(basename "$f")"; done
F=(--target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -mgeneral-regs-only -mstrict-align -Os -w
   -fpie -fvisibility=hidden -ffunction-sections ${EXTRA:-} -I"$P" -Ibuild/loader)
clang "${F[@]}" -I"$T/old" -c "$T/old/mtkloader.c" -o "$T/old.o"
clang "${F[@]}" -c loader/mtkloader.c -o "$T/new.o"
clang "${F[@]}" -c "$T/old/start.S" -o "$T/olds.o"
clang "${F[@]}" -c loader/start.S -o "$T/news.o"
echo "== reference $REF ($(git rev-parse --short "$REF")) vs the working tree ($(git rev-parse --short HEAD) + changes), flags: -Os ${EXTRA:-}"
same=0; diff=0
FNS="loader_fault chain_android boot_choice pmsg_requests pmsg_touched marker_get marker_set rescue_log display_find fbcon_init
     plog_reset uart_putc out_putc out dbg_putc fbcon_putc fb_rect mtkloader_main"
[ -n "${EXTRA:-}" ] && FNS="$FNS boot_uefi uefi_find"
for fn in $FNS; do
	for v in old new; do
		llvm-objcopy --dump-section ".text.$fn=$T/$v.$fn.bin" "$T/$v.o" "$T/$v.tmp.o" 2>/dev/null || : > "$T/$v.$fn.bin"
		llvm-readelf -r "$T/$v.o" 2>/dev/null | awk -v s=".rela.text.$fn" '
			/^Relocation section/ { on = index($0, "'"'"'" s "'"'"'") > 0; next }
			on && NF >= 5 && $1 ~ /^[0-9a-f]+$/ { sub(/\.L\.str\.[0-9]+/, ".L.str", $5); print $1, $3, $5 }' > "$T/$v.$fn.rel"
	done
	n=$(stat -c %s "$T/new.$fn.bin")
	if [ "$n" = 0 ]; then echo "--    $fn: not a section of its own (inlined)"; continue; fi
	if cmp -s "$T/old.$fn.bin" "$T/new.$fn.bin" && cmp -s "$T/old.$fn.rel" "$T/new.$fn.rel"; then
		echo "same  $fn: $n bytes of code, $(wc -l < "$T/new.$fn.rel") relocations"; same=$((same + 1))
	else
		echo "DIFF  $fn: $n vs $(stat -c %s "$T/old.$fn.bin") bytes"; diff=$((diff + 1))
	fi
done
echo "== $same functions identical, $diff differ"
# start.S, symbol by symbol (the old file's symbols in .text.boot)
python3 - "$T/olds.o" "$T/news.o" <<'PY'
import subprocess, sys
def syms(o):
    out = subprocess.run(['llvm-nm', '-n', '--defined-only', o], capture_output=True, text=True).stdout.split('\n')
    s = [(int(l.split()[0], 16), l.split()[2]) for l in out if len(l.split()) == 3 and l.split()[1] in 'tT']
    return s
def text(o):
    subprocess.run(['llvm-objcopy', '--dump-section', f'.text.boot={o}.tb', o, o + '.x'], check=True)
    return open(o + '.tb', 'rb').read()
def rels(o):
    out = subprocess.run(['llvm-readelf', '-r', o], capture_output=True, text=True).stdout
    on, r = False, []
    for l in out.split('\n'):
        if l.startswith('Relocation section'):
            on = "'.rela.text.boot'" in l
            continue
        f = l.split()
        if on and len(f) >= 5 and all(c in '0123456789abcdef' for c in f[0]):
            r.append((int(f[0], 16), f[2], f[4]))
    return r
o, n = sys.argv[1:3]
so, sn = syms(o), dict((name, a) for a, name in syms(n))
to, tn, ro, rn = text(o), text(n), rels(o), rels(n)
same = diff = 0
for i, (a, name) in enumerate(so):
    e = so[i + 1][0] if i + 1 < len(so) else len(to)
    if name not in sn:
        print(f'GONE  start.S {name}'); diff += 1; continue
    b = sn[name]
    ok = to[a:e] == tn[b:b + e - a]
    r1 = [(x - a, t, s) for x, t, s in ro if a <= x < e]
    r2 = [(x - b, t, s) for x, t, s in rn if b <= x < b + e - a]
    if ok and r1 == r2:
        same += 1
    else:
        print(f'DIFF  start.S {name} ({e - a} bytes, at {a:#x} -> {b:#x})'); diff += 1
print(f'== start.S: {same} symbols identical (bytes and relocations), {diff} differ; new symbols: '
      + ', '.join(sorted(set(sn) - set(nm for _, nm in so))))
PY
