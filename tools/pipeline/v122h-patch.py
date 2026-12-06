import sys
p = sys.argv[1]
s = open(p, 'rb').read().decode('latin-1')


def rep(a, c):
    global s
    assert s.count(a) == 1, a[:80]
    s = s.replace(a, c)


# 1. texture log: every surface texture shape (BGRA included) and every refusal; plain textures and no-copy memory are not kept
rep('''            const bool bgra = sfmt && !strncmp(sfmt + 5, "42475241", 8);
''', '')
rep('if (refused || (sfmt && !bgra) || !strcmp(kind, "memory")) {',
    'if (refused || (sfmt && !strcmp(kind, "surface"))) {   // v122h: v122g kept plain textures, which used the share by 100 s')

# 2. SpringBoard after 60 s, runningboardd always: only rows with the words of snapshots, failures, terminations and gestures
rep('''        const bool early = uptime() < 60;''',
    r'''        if (process == "SpringBoard" || process == "runningboardd") {   // v122h
            static const char *const sbWords[] = {"snapshot", "splash", "xbapp", "png", "ktx", "iosurface", "fail", "error", "invalid",
                                                   "unable", "terminat", "kill", "exit", "crash", "gesture", "toenvironmentmode", "jetsam",
                                                   "watchdog", "died", "removing process"};
            bool wanted = process == "SpringBoard" && uptime() < 60;
            for (const char *w : sbWords) wanted = wanted || hasWord(m, w);
            if (!wanted) {free(text); return true;}
        }
        const bool early = uptime() < 60;''')
rep('if (p == "SpringBoard") return 400;   // v122f   // v122', 'if (p == "SpringBoard") return 300;   // v122h   // v122f   // v122')
rep('if (p == "runningboardd" || p == "chronod" || p == "diagnosticextensionsd" || p == "pkd") return 8;   // v122b',
    'if (p == "runningboardd") return 60;   // v122h\n    if (p == "chronod" || p == "diagnosticextensionsd" || p == "pkd") return 8;   // v122b')
# MobileSafari: its own rows were 96 of v122g's; now only with snapshot words (cap 30 = not a known process)
rep('if (p == "backboardd" || p == "MobileSafari" || p == "splashboardd") return 120;   // v122',
    'if (p == "backboardd" || p == "splashboardd") return 120;   // v122 (v122h: MobileSafari only with snapshot words)')
# 3. at most two rows per message (v122g: 134 continuation rows)
_n = 'const unsigned need = length <= kRowText - 40 ? 1 : (length <= kRowText * 2 ? 2 : 3);'
assert s.count(_n) == 2
_i = s.rfind(_n)   # the stream's (the last); the OSLogStore pass keeps its own
s = s[:_i] + 'const unsigned need = length <= kRowText - 40 ? 1 : 2;   // v122h: at most two rows a message' + s[_i + len(_n):]

# 4. crash reports written in this boot
rep('// v122b: the app snapshot files (SplashBoard)', r'''// v122h: the crash reports of this boot (CrashReporter): name, size and the start of the header line
static void crashRows(Out &out) {
    static const char *const dirs[] = {"/private/var/mobile/Library/Logs/CrashReporter", "/private/var/mobile/Library/Logs/CrashReporter/Retired"};
    const time_t now = time(nullptr);
    unsigned n = 0, seen = 0;
    for (const char *dir : dirs) {
        DIR *d = opendir(dir); if (!d) continue;
        while (struct dirent *e = readdir(d)) {
            if (e->d_name[0] == '.') continue;
            const std::string path = std::string(dir) + "/" + e->d_name;
            struct stat st = {};
            if (lstat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) continue;
            ++seen;
            if (now - st.st_mtime > (time_t)uptime() || n >= 24) continue;   // this boot only
            ++n;
            char head[200] = {};
            int fd = open(path.c_str(), O_RDONLY | O_NOFOLLOW);
            if (fd >= 0) {ssize_t got = read(fd, head, sizeof head - 1); if (got > 0) head[got] = 0; close(fd);}
            for (char &c : head) if (c == '\n' || c == '\r') c = ' ';
            char row[260]; snprintf(row, sizeof row, "crash %lld B age %lld s %.60s | %.150s", (long long)st.st_size, (long long)(now - st.st_mtime), e->d_name, head);
            out.row(row);
        }
        closedir(d);
    }
    char row[96]; snprintf(row, sizeof row, "crash: %u of this boot, %u files", n, seen); out.row(row);
}

// v122b: the app snapshot files (SplashBoard)''')
rep('    snapRows(out);   // v122b', '    crashRows(out);   // v122h\n    snapRows(out);   // v122b')
open(p, 'wb').write(s.encode('latin-1'))
print('v122h applied')
s = open(p, 'rb').read().decode('latin-1')
rep('''    std::thread([] {while (uptime() < 60) sleep(1); unlink("/private/var/ngpu/debug/texture-log");}).detach();''',
    '''    std::thread([] {while (uptime() < 60) sleep(1); const int r = unlink("/private/var/ngpu/debug/texture-log"); struct stat st = {};
                    gUnlinkRow = std::string("texture-log switch removed at 60 s: ") + (r == 0 ? "ok" : strerror(errno)) +
                                 (lstat("/private/var/ngpu/debug/texture-log", &st) == 0 ? ", STILL THERE" : ", gone");}).detach();   // v122h: reported''')
rep('static std::vector<std::string> gProbe{"probe: not run"};', 'static std::vector<std::string> gProbe{"probe: not run"};\nstatic std::string gUnlinkRow = "texture-log switch: not removed yet";   // v122h')
rep('    crashRows(out);   // v122h', '    out.row(gUnlinkRow);   // v122h\n    crashRows(out);   // v122h')
open(p, 'wb').write(s.encode('latin-1'))
print('v122h part 2')
# (applied by hand after v122h part 2: forceKeep, so the SpringBoard / runningboardd rows with the words pass the keep condition)
