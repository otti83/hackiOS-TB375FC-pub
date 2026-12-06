cd /tmp
python3 - <<'PY'
d=open('/tmp/lk.bin','rb').read()
i=0xb4e12; s=d.rfind(b'\0',0,i)+1; e=d.find(b'\0',i); print(repr(d[s:e]))
PY
python3 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/work/lk/xref.py "$(python3 -c "
d=open('/tmp/lk.bin','rb').read(); i=0xb4e12; s=d.rfind(b'\0',0,i)+1; e=d.find(b'\0',i); print(d[s:e].decode())")"
