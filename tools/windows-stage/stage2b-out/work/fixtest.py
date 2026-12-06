p='/home/<user>/hakios/xnu-kernel-mtk-helio/tests/chainboot_test.py'
t=open(p).read()
for o,n in [
("""    slot_used = False""","""    mark = True     # the program carries mtkloader.c's empty "HAKIOS:UEPL-END" length slot"""),
("""            if not self.slot_used:
                prog = prog[:0x40] + bytes(8) + prog[0x48:]    # start.S: the empty exact-length word at 0x40""",
"""            if self.mark:
                prog = prog[:0x200] + b'HAKIOS:UEPL-END\0' + bytes(8) + prog[0x218:]"""),
("""        self.assertEqual(struct.unpack_from('<Q', blob, 0x40)[0], len(blob), 'word 0x40: the exact blob length')""",
"""        self.assertEqual(blob[0x200:0x210], b'HAKIOS:UEPL-END\0')
        self.assertEqual(struct.unpack_from('<Q', blob, 0x210)[0], len(blob), 'after the marker: the exact blob length')"""),
("""            self.slot_used = True                       # a program without the empty word at 0x40""",
"""            self.mark = False                           # a program without the length slot"""),
("""            self.slot_used = False""","""            self.mark = True"""),
("""            self.assertIn('exact-length word', r.stderr)""","""            self.assertIn('length slot', r.stderr)"""),
]:
    assert t.count(o)==1, o
    t=t.replace(o,n)
open(p,'w').write(t); print('ok')
