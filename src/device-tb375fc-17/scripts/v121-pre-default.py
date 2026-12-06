#!/usr/bin/env python3
"""HakiOS v121 (own): v120 pipeline pre-creation on by default in the render server; mpre=0 turns it off.
(v120d: the first bottom-edge swipe after boot made no pipeline on the render thread, 0.5 ms vs 35 ms; its frames 35/4/4 ms vs 22/21/14.)
The everyday m8g args are 998 B, so a default needs no boot-arg. usage: v121-pre-default.py <metal-plugin dir>"""
import sys
from pathlib import Path
p = Path(sys.argv[1]) / 'NativeMaliMetalPlugin.mm'
s = p.read_text()
a = '''            if (server && bootArgValue("mpre", mp, sizeof mp) && mp[0] == '1')'''
b = '''            if (server && !(bootArgValue("mpre", mp, sizeof mp) && mp[0] == '0'))   // v121: on unless mpre=0'''
if b not in s:
    assert s.count(a) == 1
    s = s.replace(a, b)
    p.write_text(s)
print('v121 applied')
