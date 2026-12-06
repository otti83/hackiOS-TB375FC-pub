p = '/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh'
t = open(p).read()


def sub(o, n):
    global t
    assert t.count(o) == 1, o[:160]
    t = t.replace(o, n)


sub('''[ "$WHAT" = uefi-payload-postfail ] && EXTRA+=(-DUEFI_TEST_BREAK_COPY=1)
''', '''[ "$WHAT" = uefi-payload-postfail ] && EXTRA+=(-DUEFI_TEST_BREAK_COPY=1)
# uefi-payload-fault: the test-only exception hooks (mtkloader.c UEFI_TEST_FAULT; never in a device build):
#   FAULT=1 a load the decode's map does not cover, with the MMU and caches on; FAULT=2 an undefined instruction
#   with half of the RAM-disk window written
[ "$WHAT" = uefi-payload-fault ] && EXTRA+=(-DUEFI_TEST_FAULT=${FAULT:-1})
''')
sub('''uefi-payload|uefi-payload-android|uefi-payload-postfail) UEFI=''', '''uefi-payload|uefi-payload-android|uefi-payload-postfail|uefi-payload-fault) UEFI=''')
sub('''if [ "$WHAT" = uefi-payload ] || [ "$WHAT" = uefi-payload-postfail ]; then''',
    '''if [ "$WHAT" = uefi-payload ] || [ "$WHAT" = uefi-payload-postfail ] || [ "$WHAT" = uefi-payload-fault ]; then''')
sub('''	[ "$WHAT" = uefi-payload-postfail ] && CASES=postfail
''', '''	[ "$WHAT" = uefi-payload-postfail ] && CASES=postfail
	[ "$WHAT" = uefi-payload-fault ] && CASES=fault${FAULT:-1}
''')
sub('''		postfail) CHECK=(''', '''		fault1) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef
		               --reason "during the LZMA decode (MMU and caches on): a reset instead" --replay "$W/pmsg-b.bin") ;;
		fault2) CHECK=(--expect reset --reset-at "$RESET_AT" --nonce 0123456789abcdef
		               --reason "during the RAM-disk window: a reset instead" --replay "$W/pmsg-b.bin") ;;
		postfail) CHECK=(''')
t = t.replace('''#     uefi-payload-android: the image''', '''#     uefi-payload-fault: FAULT=1 or 2 (above): the exception must end in psci_system_reset with the nonce
#          recorded, never in Android; then the flagged snapshot replayed with DRAM kept: Android, "nonce already taken"
#     uefi-payload-android: the image''', 1)
open(p, 'w').write(t)
print('ok')
