#!/usr/bin/env python3
"""HakiOS v110: the Wi-Fi test credentials for Mt6897WifiFw's join stage (notes/wireless/wificonn-design.md §1).
Usage: gen-wifi-cred.py <conf> <out.c>. <conf> is a private local file outside Git: line 1 SSID, line 2 WPA2 passphrase,
line 3 country (2 letters). Only the SSID, the PMK (PBKDF2-HMAC-SHA1, 4096 rounds) and the country are written; the passphrase
is not. Without the file, zeros (no join). Prints only "present"/"absent": never a value or a length."""
import hashlib, os, sys

conf, out = sys.argv[1], sys.argv[2]
ssid, pmk, country = b'', bytes(32), b'\0\0'
if os.path.isfile(conf):
    lines = open(conf, 'rb').read().decode('utf-8').splitlines()
    s, p, c = lines[0].encode(), lines[1].encode(), lines[2].strip().encode()
    assert 1 <= len(s) <= 32, 'ssid length'
    assert 8 <= len(p) <= 63 and all(0x20 <= b < 0x7f for b in p), 'passphrase'
    assert len(c) == 2 and c.isalpha(), 'country'
    ssid, pmk, country = s, hashlib.pbkdf2_hmac('sha1', p, s, 4096, 32), c.upper()
arr = lambda b, n: ','.join(str(x) for x in (b + bytes(n - len(b))))
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.fchmod(fd, 0o600)   # R5 (reviewer v110): an existing file keeps its old mode with O_CREAT; force 0600
with os.fdopen(fd, 'w') as f:
    f.write('#include <stdint.h>\n')
    f.write('const uint8_t hakios_wifi_ssid[32] = {%s};\n' % arr(ssid, 32))
    f.write('const uint32_t hakios_wifi_ssid_len = %d;\n' % len(ssid))
    f.write('const uint8_t hakios_wifi_pmk[32] = {%s};\n' % arr(pmk, 32))
    f.write('const char hakios_wifi_country[2] = {%s};\n' % arr(country, 2))
print('wifi credentials: %s' % ('present' if ssid else 'absent'))
