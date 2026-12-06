#!/usr/bin/env python3
r'''HakiOS v94 build-time patch (after v75..v81), off without boot-arg mpl bit 1024:
  bit 1024  the plug-in (loaded in every Metal client: WidgetRenderer_*, SpringBoard, backboardd, ...) installs libsystem_trace's os_log hook
            (os_log_set_hook, the private interface Xcode / XCTest use) in WidgetRenderer_* and SpringBoard and sends the process's own os_log
            messages that matter for widgets to the kernel console through the existing Mali log call: "ol: t<type> <message>" (continuation
            rows "ol+ "), at most 150 messages per process. WidgetRenderer: every error / fault and every message naming a widget, an extension,
            chrono, a plug-in, a descriptor, a timeline, a snapshot, a sandbox or an entitlement; SpringBoard: only messages naming widget, chrono
            or extension. The previous hook is called first. A thread-local guard keeps the hook from re-entering (the log call itself may log).
            Log only: nothing else changes.
Usage: v94-plugin-patches.py plugin <plug-in source dir>'''
import sys

mode, root = sys.argv[1], sys.argv[2]


def patch(path, edits):
    s = open(path).read()
    for a, b, n in edits:
        assert s.count(a) == n, (path, a[:90], s.count(a))
        s = s.replace(a, b)
    open(path, 'w').write(s)


HOOK = r'''
// HakiOS v94 (mpl bit 1024): this process's own os_log messages about widgets to the kernel console (see scripts/v94-plugin-patches.py).
extern "C" {
typedef struct os_log_message_s *hakios_os_log_message_t;
typedef void (^hakios_os_log_hook_t)(uint8_t type, hakios_os_log_message_t message);
hakios_os_log_hook_t os_log_set_hook(uint8_t level, hakios_os_log_hook_t hook);
char *os_log_copy_message_string(hakios_os_log_message_t message);
}
static hakios_os_log_hook_t gHakiosPreviousHook;
static std::atomic<unsigned> gHakiosOsLogLines;
static __thread bool gHakiosInHook;
static bool hakiosHasWord(const char *s, const char *word) {
    const size_t n = strlen(word);
    for (const char *p = s; *p; ++p) {
        size_t i = 0;
        while (i < n && p[i] && (p[i] | 0x20) == word[i]) ++i;
        if (i == n) return true;
    }
    return false;
}
static void hakiosInstallOsLogHook(bool springboard) {
    hakios_os_log_hook_t hook = ^(uint8_t type, hakios_os_log_message_t message) {
        if (gHakiosPreviousHook) gHakiosPreviousHook(type, message);
        if (gHakiosInHook || !message) return;
        gHakiosInHook = true;
        char *text = os_log_copy_message_string(message);
        if (text) {
            const bool topic = hakiosHasWord(text, "widget") || hakiosHasWord(text, "chrono") || hakiosHasWord(text, "extension");
            const bool wanted = springboard ? topic
                                            : (type >= 0x10 || topic || hakiosHasWord(text, "plugin") || hakiosHasWord(text, "descriptor") ||
                                               hakiosHasWord(text, "timeline") || hakiosHasWord(text, "snapshot") || hakiosHasWord(text, "sandbox") ||
                                               hakiosHasWord(text, "entitle"));
            if (wanted && gHakiosOsLogLines.fetch_add(1) < 150) {
                const size_t length = strlen(text);
                mlog("ol: t%u %.160s", (unsigned)type, text);
                for (size_t at = 160; at < length && at < 160 + 2 * 170; at += 170) mlog("ol+ %.170s", text + at);
            }
            free(text);
        }
        gHakiosInHook = false;
    };
    gHakiosPreviousHook = os_log_set_hook(0, hook);
    mlog("ol: hook installed in %s (pid %d)", getprogname(), getpid());
}

__attribute__((constructor)) void bundleLoaded() {'''

if mode == 'plugin':
    patch(root + '/NativeMaliMetalPlugin.mm', [
        ('\n__attribute__((constructor)) void bundleLoaded() {', HOOK, 1),
        ('    mlog("metal: bundle loaded in %s (pid %d)", getprogname(), getpid());\n',
         '    mlog("metal: bundle loaded in %s (pid %d)", getprogname(), getpid());\n'
         '    {   // v94: mpl bit 1024\n'
         '        char v[32] = {};\n'
         '        const int mpl = hakios_bootarg_val("mpl", v, sizeof v) ? atoi(v) : 0;\n'
         '        const char *name = getprogname();\n'
         '        if ((mpl & 1024) && name && (strncmp(name, "WidgetRenderer", 14) == 0 || strcmp(name, "SpringBoard") == 0))\n'
         '            hakiosInstallOsLogHook(strcmp(name, "SpringBoard") == 0);\n'
         '    }\n', 1)])
    s = open(root + '/NativeMaliMetalPlugin.mm').read()
    if '#include <atomic>' not in s:
        s = '#include <atomic>\n' + s
        open(root + '/NativeMaliMetalPlugin.mm', 'w').write(s)
    print('plugin: mpl bit 1024 (os_log hook in WidgetRenderer_* / SpringBoard)')
