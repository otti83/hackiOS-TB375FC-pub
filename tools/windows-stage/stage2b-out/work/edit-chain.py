import sys
p = sys.argv[1]
t = open(p, encoding='utf-8').read()
def sub(old, new):
    global t
    assert t.count(old) == 1, old
    t = t.replace(old, new)
sub('EXTRA=(${LOADER_FLAGS:-})\n',
    'EXTRA=(${LOADER_FLAGS:-})\n'
    '# uefi-payload-postfail: the test-only hook that damages the copy (mtkloader.c UEFI_TEST_BREAK_COPY; never in a device build)\n'
    '[ "$WHAT" = uefi-payload-postfail ] && EXTRA+=(-DUEFI_TEST_BREAK_COPY=1)\n')
sub('uefi-payload|uefi-payload-android) UEFI=', 'uefi-payload|uefi-payload-android|uefi-payload-postfail) UEFI=')
sub('if [ "$WHAT" = uefi-payload ]; then\n', 'if [ "$WHAT" = uefi-payload ] || [ "$WHAT" = uefi-payload-postfail ]; then\n')
sub('\tR=~/hakios/qemu-uefi-payload\n', '\tR=~/hakios/qemu-$WHAT\n'
    '\tRESET_AT=0x$(llvm-nm "$W/prog.elf" | awk \'$3 == "psci_system_reset" { print $1 }\')\n'
    '\tCASES=${UEFI_CASES:-good noflag noinitrd badmagic badcrc}\n'
    '\t[ "$WHAT" = uefi-payload-postfail ] && CASES=postfail\n')
sub('for c in ${UEFI_CASES:-good noflag noinitrd badmagic badcrc}; do', 'for c in $CASES; do')
sub('\t\tgood) CHECK=(--expect uefi --nonce 0123456789abcdef --full',
    '\t\tpostfail) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef --reason "the copy is damaged"\n'
    '\t\t                 --replay "$W/pmsg-b.bin") ;;\n'
    '\t\tgood) CHECK=(--expect uefi --nonce 0123456789abcdef --count-nonce-writes --full')
open(p, 'w', encoding='utf-8').write(t)
print('edited')
