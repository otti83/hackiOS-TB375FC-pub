#!/usr/bin/env python3
"""HakiOS v118 (own): shader cache warm-up in the render server (boot-arg mwarm=1).

The v117b sampler showed the render thread's first frames of a gesture waiting in the metal2vulkan shader cache's file reads (open, read, the
access-time touch, close: about 12 ms over the first three frames of the bottom-edge swipe, on files nothing had read since boot). With
mwarm=1 a background thread of backboardd (utility QoS), 5 s after the device opened, walks the cache directory it opened and reads every file
once (at most 256 MiB), so a later hit is served from memory. Nothing in the cache changes (reads only; the access times are the runtime's).

usage: v118-warm.py <metal-plugin dir>"""
import sys
from pathlib import Path


def rep(s, a, b, what):
    assert s.count(a) == 1, (what, s.count(a))
    return s.replace(a, b)


d = Path(sys.argv[1])
p = d / 'NativeMaliMetalPlugin.mm'
s = p.read_text()
if 'cacheWarmThread' not in s:
    s = rep(s, '''id openDevice(unsigned port) {
''', '''// HakiOS v118: mwarm=1, the render server reads its shader cache once in the background (see scripts/v118-warm.py).
static char gWarmDir[PATH_MAX];
static void *cacheWarmThread(void *) {
    // v118b: default QoS (utility I/O is throttled behind every other read) and a line when it starts, so a run shows it ran.
    sleep(5);
    const uint64_t began = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    mlog("warm: start %s", gWarmDir);
    std::vector<std::string> dirs{gWarmDir};
    uint64_t files = 0, bytes = 0, failed = 0;
    static char buffer[1 << 16];
    while (!dirs.empty() && bytes < (128ull << 20)) {
        const std::string dir = dirs.back();
        dirs.pop_back();
        DIR *handle = opendir(dir.c_str());
        if (!handle) { ++failed; continue; }
        while (struct dirent *entry = readdir(handle)) {
            if (entry->d_name[0] == '.') continue;
            const std::string path = dir + "/" + entry->d_name;
            if (entry->d_type == DT_DIR) { dirs.push_back(path); continue; }
            if (entry->d_type != DT_REG) continue;
            const int fd = open(path.c_str(), O_RDONLY);
            if (fd < 0) { ++failed; continue; }
            ssize_t n;
            while ((n = read(fd, buffer, sizeof buffer)) > 0) bytes += (uint64_t)n;
            close(fd);
            if (++files % 1000 == 0)
                mlog("warm: %llu files, %llu KiB so far", (unsigned long long)files, (unsigned long long)(bytes >> 10));
        }
        closedir(handle);
    }
    mlog("warm: shader cache %s: %llu files, %llu KiB read in %llu ms (%llu failed)", gWarmDir, (unsigned long long)files,
         (unsigned long long)(bytes >> 10), (unsigned long long)((clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - began) / 1000000), (unsigned long long)failed);
    return nullptr;
}

id openDevice(unsigned port) {
''', 'thread')
    s = rep(s, '''                device = native_bridge_metal_open(icd, candidates[i], registryID, missing);
''', '''                device = native_bridge_metal_open(icd, candidates[i], registryID, missing);
                if (char w[4]; device && server && bootArgValue("mwarm", w, sizeof w) && w[0] == '1' && !gWarmDir[0]) {   // v118
                    strlcpy(gWarmDir, candidates[i], sizeof gWarmDir);
                    pthread_t warm;
                    if (pthread_create(&warm, nullptr, cacheWarmThread, nullptr) == 0) pthread_detach(warm);
                }
''', 'start')
if 'warm: start' not in s:   # v118b over a v118a copy of the source
    s = rep(s, '''    pthread_set_qos_class_self_np(QOS_CLASS_UTILITY, 0);
    sleep(5);
    const uint64_t began = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
''', '''    sleep(5);
    const uint64_t began = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
    mlog("warm: start %s", gWarmDir);
''', 'b-start')
    s = rep(s, '''            ++files;
        }''', '''            if (++files % 1000 == 0)
                mlog("warm: %llu files, %llu KiB so far", (unsigned long long)files, (unsigned long long)(bytes >> 10));
        }''', 'b-progress')
    s = s.replace('bytes < (256ull << 20)', 'bytes < (128ull << 20)')
p.write_text(s)
print('v118b applied')
