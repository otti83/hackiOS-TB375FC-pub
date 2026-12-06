for p in ["/root/stage2/device-tb375fc-17/package/Mt6897Ufs/Mt6897UfsBlock.cpp",
          "/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/package/Mt6897Ufs/Mt6897UfsBlock.cpp"]:
    b = open(p, "rb").read()
    n = 0
    for tail in [b"ring map failed", b"size %u)", b"ring bytes", b"%u bytes)"]:
        for nl in (b"\r\n", b"\n"):
            old = tail + nl + b'"'
            if old in b:
                n += b.count(old); b = b.replace(old, tail + bytes([92, 110, 34]))
    open(p, "wb").write(b)
    print(p, n)
