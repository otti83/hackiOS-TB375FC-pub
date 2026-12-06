K=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v17/payload-kernel.macho
for s in "Data store (16 GiB seed)" "store open %llu" "K-ufs6: window device published" "SHNGROOT: partition hakios"; do printf '%s: ' "$s"; grep -c -a -F "$s" $K; done
cd /root/stage2/device-tb375fc-17
for t in mt6897_ufs_static_test mt6897_ufs_window_test mt6897_ufs_chunk_test mt6897_ring_runid_test; do
  printf '%s: ' $t; python3 tests/$t.py > /tmp/t.out 2>&1; echo "rc=$? $(tail -1 /tmp/t.out)"
done
python3 tests/mt6897_ufs_root_test.py /mnt/c/Users/<user>/Desktop/HakiOS/third_party/ufs-compare/ShengUfs /root/stage2/hakios-manifest.bin | tail -1
