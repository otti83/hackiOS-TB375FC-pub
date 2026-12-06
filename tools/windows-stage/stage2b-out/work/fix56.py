p='/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources/56-sec-x19.py'
t=open(p).read()
t=t.replace("""        if m and not m.group(3).startswith('.'):
            syms.setdefault(int(m.group(1), 16), m.group(3))""","""        if m and not m.group(3).startswith('.') and '/' not in m.group(3) and ':(' not in m.group(3):
            syms.setdefault(int(m.group(1), 16), m.group(3))""")
t=t.replace("""    check(fd[0:4] == struct.pack('<I', 0x14000000 | ((0xa038 // 4) & 0x3ffffff)) or True, 'FD offset 0: the branch to SEC')
""","")
open(p,'w').write(t); print('ok')
