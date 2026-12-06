cd ~/hakios/xnu-kernel-mtk-helio
sed -i 's/\r$//' loader/*.c loader/*.h loader/*.S loader/*.py tests/*.py tests/*.c
HAKIOS_BOARD=tb375fc bash loader/build.sh 2>&1 | grep -E "error|warning: [^u]|build.sh: tb"
python3 - <<'PY'
d=open('build/loader/mtkloader.bin','rb').read(); m=b'HAKIOS:UEPL-END\0'
print('marker at', [hex(i) for i in range(0,len(d)-15,16) if d[i:i+16]==m], 'slot', d[d.find(m)+16:d.find(m)+24].hex())
PY
git diff --stat ff0468c -- loader/start.S
bash tests/run.sh > /tmp/run.txt 2>&1; echo run rc=$?; grep -E "^Ran|^OK|FAIL|uefipl|tests:" /tmp/run.txt
