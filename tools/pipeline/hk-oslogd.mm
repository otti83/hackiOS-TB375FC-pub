// HakiOS v95 (log only): hk-oslogd. Reads the unified log since boot once (OSLogStore, system scope, as UniXNU
// drivers/AdrenoMetal/NativeOsLogExport.mm does with the same logging entitlements) and writes the lines that matter for widget extensions
// to /private/var/hk-ulog/oslog.log, where the kernel's ulog dump (Tb375fcTouchDiag.cpp ulogDump, hulog s) prints them to the console.
// Every row starts with "ox<g>|" (g = 0..4, 200 rows per group) so the dump can print one group per second.
// Launched by launchd under one existing job name (com.apple.iomfb_fdr_loader); one instance runs (flock), it waits until 190 s after boot, makes one
// pass and exits. It writes nothing but its lock file and its own output file (through a temporary name in the same root-owned directory).
#import <Foundation/Foundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <dirent.h>
#include <ImageIO/ImageIO.h>
#include <IOSurface/IOSurfaceRef.h>
#include <spawn.h>
#include <mach-o/dyld.h>
#include <CoreGraphics/CoreGraphics.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/attr.h>
#include <sys/mount.h>
#include <stdlib.h>
#include <signal.h>
#include <sys/wait.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <mach/mach.h>
extern "C" int proc_name(int pid, void *buffer, uint32_t buffersize);   // libproc (no iOS SDK header)
#include <map>
#include <set>
#include <thread>
#include <mutex>
#include <string>
#include <vector>

namespace {

constexpr const char *kDirectory = "/private/var/hk-ulog";
constexpr const char *kTemporary = "/private/var/hk-ulog/.oslog.tmp";
constexpr const char *kFinal = "/private/var/hk-ulog/oslog.log";
constexpr const char *kLock = "/private/var/hk-ulog/.oslogd.lock";   // in the root-owned 0755 directory (checked first)
constexpr double kStartUptime = 284;   // v122: app snapshots (Safari opened at 185 s, sent home by the 270 s swipe)   // v113e: Bluetooth (the user switches it on late in the run)
constexpr unsigned kRowLimit = 1000, kGroupRows = 200, kRowText = 188;
constexpr unsigned kStreamRowLimit = 840;   // v96u: 880 -> 840 (three lsdiagnose runs)   // v96t: 960 -> 880 for the lsdiagnose rows   // v96s: the stream leaves room in the last group (the kernel dumps 210 rows per group) for the probe rows
constexpr unsigned long long kEntryLimit = 800000;
std::vector<std::string> lsRows;   // v96u: lsdiagnose rows, emitted after the stream
void lsdiagnoseAll();

double uptime() {
    struct timespec t = {};
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

bool hasWord(const char *s, const char *word) {
    const size_t n = strlen(word);
    for (const char *p = s; *p; ++p) {
        size_t i = 0;
        while (i < n && p[i] && (p[i] | 0x20) == word[i]) ++i;
        if (i == n) return true;
    }
    return false;
}

bool topic(const char *m) {
    static const char *const words[] = {"widget", "appex", "extension", "plugin", "chrono", "pkd", "exkit", "descriptor", "timeline",
                                        "snapshot", "splash", "ktx", "iosurface", "imageio", "launch image", "xbapp", "switcher",
                                        "cgimage", "png", "finalize", "launchscreen", "launch screen", "storyboard"};   // v122c   // v122
    for (const char *w : words)
        if (hasWord(m, w)) return true;
    return false;
}

// Rows each process may use (continuations included): the widget daemons first.
unsigned processCap(const std::string &p) {
    // v113e: Bluetooth first; the widget daemons get small caps so the stream has room for bluetoothd
    if (p == "bluetoothd") return 60;   // v122 (560 for v113e)
    if (p == "SpringBoard") return 300;   // v122h   // v122f   // v122
    if (p == "runningboardd") return 60;   // v122h
    if (p == "chronod" || p == "diagnosticextensionsd" || p == "pkd") return 8;   // v122b
    if (p == "backboardd") return 80;   // v122h
    if (p == "splashboardd") return 40;   // v122h   // v122 (v122h: MobileSafari only with snapshot words)
    if (p == "BlueTool" || p == "bluetoothuserd") return 60;
    if (p == "chronod") return 20;
    if (p == "pkd") return 10;
    if (p == "extensionkitservice") return 10;
    if (p.compare(0, 14, "WidgetRenderer") == 0) return 5;
    if (p.find("Widget") != std::string::npos || p.find("Extension") != std::string::npos) return 3;   // v97f: widget extensions
    if (p == "lsd") return 40;   // v97f (300 before: its registration rows filled the stream by 59 s)
    if (p == "lsdiagnose") return 40;   // v96u   // v96j: without its per-plug-in registration rows (see lsdNoise)
    if (p == "SpringBoard" || p == "runningboardd" || p == "kernel") return 60;
    if (p == "containermanagerd" || p == "installd" || p == "amfid") return 40;   // v96f: formatted by name (see streamPass)
    return 30;
}

// v122d: a row of a process outside the known set is kept only with a snapshot word
bool snapWord(const char *m) {
    static const char *const w[] = {"snapshot", "splash", "png", "imageio", "cgimage", "finalize", "launch image", "launchscreen", "storyboard", "iosurface"};
    for (const char *x : w) if (hasWord(m, x)) return true;
    return false;
}

// v122: the processes of an app snapshot, with a failure word
bool snapFail(const std::string &p, const char *m) {
    if (p != "SpringBoard" && p != "backboardd" && p != "MobileSafari" && p != "splashboardd") return false;
    if (strstr(m, "bootstrap look-up") || strstr(m, "invalidated after a failed init") || strstr(m, "CTServerConnection")) return false;   // v122b
    static const char *const w[] = {"fail", "error", "unable", "invalid", "could not", "couldn't", "timed out", "timeout", "refused"};
    for (const char *x : w) if (hasWord(m, x)) return true;
    return false;
}

bool btWanted(const char *m) {   // v114h
    static const char *const w[] = {"fail", "error", "exit", "abort", "fatal", "timeout", "timed out", "hci", "stack", "chip", "power",
                                    "transport", "vsc", "unsupported", "restart", "crash", "assert", "unable", "invalid", "giving up",
                                    "reset", "controller", "firmware", "init"};
    for (const char *x : w) if (hasWord(m, x)) return true;
    return false;
}
bool core(const std::string &p) {   // v113e: the Bluetooth daemons are core
    return p == "bluetoothd" || p == "BlueTool" || p == "bluetoothuserd" || p == "chronod" || p == "pkd" || p == "extensionkitservice";
}

char levelLetter(NSInteger level) {
    switch (level) {
    case 1: return 'D';
    case 2: return 'I';
    case 3: return 'N';
    case 4: return 'E';
    case 5: return 'F';
    default: return '-';
    }
}

struct Out {
    std::string text;
    unsigned rows = 0;
    void row(const std::string &body) {
        if (rows >= kRowLimit) return;
        char head[8];
        snprintf(head, sizeof head, "ox%u|", rows / kGroupRows);
        text += head;
        text += body;
        text += '\n';
        ++rows;
    }
};

std::string clean(const char *s, size_t n) {
    std::string r;
    for (size_t i = 0; i < n && s[i]; ++i) {
        const unsigned char c = (unsigned char)s[i];
        r += (c >= 0x20 && c < 0x7f) ? (char)c : (c == '\n' || c == '\t' ? ' ' : '.');
    }
    return r;
}

void pass(Out &out) {
    @autoreleasepool {
        // v96c: OSLogStore lives in OSLog.framework, which nothing here links (v96: "OSLogStore missing")
        void *oslog = dlopen("/System/Library/Frameworks/OSLog.framework/OSLog", RTLD_NOW);
        if (!oslog) {
            const char *why = dlerror();
            out.row(std::string("dlopen OSLog: ") + clean(why ? why : "?", 160));
        }
        Class storeClass = NSClassFromString(@"OSLogStore");
        NSError *error = nil;
        id store = nil;
        // v96d: v96c said "no store" without telling a missing class from a refused store; try every way of opening the whole log,
        // one row per attempt
        {
            char row[96];
            snprintf(row, sizeof row, "dlopen %s class %s", oslog ? "ok" : "failed", storeClass ? "ok" : "missing");
            out.row(row);
        }
        auto attempt = [&](const char *what, id (^open)(NSError **)) {
            if (store || !storeClass) return;
            NSError *e = nil;
            id s = nil;
            @try {
                s = open(&e);
            } @catch (NSException *x) {
                out.row(std::string(what) + ": exception " + clean(x.description.UTF8String ?: "?", 150));
                return;
            }
            out.row(std::string(what) + ": " + (s ? "store" : "nil") + (e ? " " + clean(e.description.UTF8String ?: "?", 150) : ""));
            if (s) store = s;
            if (e) error = e;
        };
        attempt("scope system", ^id(NSError **e) {
            return ((id (*)(Class, SEL, NSInteger, NSError **))objc_msgSend)(storeClass, @selector(storeWithScope:error:), 0, e);
        });
        if ([storeClass respondsToSelector:@selector(localStoreAndReturnError:)])
            attempt("local store", ^id(NSError **e) {
                return ((id (*)(Class, SEL, NSError **))objc_msgSend)(storeClass, @selector(localStoreAndReturnError:), e);
            });
        else
            out.row("local store: no selector");
        attempt("url diagnostics", ^id(NSError **e) {
            NSURL *url = [NSURL fileURLWithPath:@"/private/var/db/diagnostics" isDirectory:YES];
            return ((id (*)(Class, SEL, NSURL *, NSError **))objc_msgSend)(storeClass, @selector(storeWithURL:error:), url, e);
        });
        if (!store) {
            out.row("no store: " + clean((error ? error.description : @"nil").UTF8String ?: "?", 170));
            return;
        }
        id position = ((id (*)(id, SEL, NSTimeInterval))objc_msgSend)(store, @selector(positionWithTimeIntervalSinceLatestBoot:), 0);
        id entries = ((id (*)(id, SEL, NSUInteger, id, id, NSError **))objc_msgSend)(
            store, @selector(entriesEnumeratorWithOptions:position:predicate:error:), 0, position, nil, &error);
        if (!entries) {
            out.row("no entries: " + clean((error ? error.description : @"nil").UTF8String ?: "?", 170));
            return;
        }
        std::map<std::string, unsigned> used, seen;
        unsigned long long total = 0, kept = 0, capped = 0, repeats = 0;
        NSDate *start = nil;
        for (id entry in entries) {
            @autoreleasepool {
                if (++total > kEntryLimit) {
                    out.row("entry limit");
                    break;
                }
                NSDate *date = [entry valueForKey:@"date"];
                if (!start) start = date;
                if (![entry respondsToSelector:@selector(level)] || ![entry respondsToSelector:@selector(process)]) continue;
                const NSInteger level = [[entry valueForKey:@"level"] integerValue];
                if (level <= 1) continue;   // debug
                NSString *processName = [entry valueForKey:@"process"];
                const std::string process = processName.UTF8String ?: "?";
                NSString *message = [entry valueForKey:@"composedMessage"];
                const char *m = message.UTF8String ?: "";
                if (!(core(process) || topic(m))) continue;
                // the same message (digits ignored, first 80 characters) at most twice per process
                std::string key = process + "|";
                for (const char *c = m; *c && key.size() < process.size() + 81; ++c)
                    if (*c < '0' || *c > '9') key += *c;
                if (out.rows >= kRowLimit - 2) {   // output full: stop scanning (reviewer v95 round 2: no further map growth)
                    out.row("rows full");
                    break;
                }
                if (seen.size() >= 50000 && !seen.count(key)) {
                    ++repeats;
                    continue;
                }
                if (++seen[key] > 2) {
                    ++repeats;
                    continue;
                }
                const size_t length = strlen(m);
                const unsigned need = length <= kRowText - 40 ? 1 : (length <= kRowText * 2 ? 2 : 3);
                unsigned &u = used[process];
                if (u + need > processCap(process) || out.rows + need > kRowLimit - 2) {
                    ++capped;
                    continue;
                }
                u += need;
                ++kept;
                NSString *subsystem = [entry respondsToSelector:@selector(subsystem)] ? [entry valueForKey:@"subsystem"] : @"";
                NSString *category = [entry respondsToSelector:@selector(category)] ? [entry valueForKey:@"category"] : @"";
                const int pid = [entry respondsToSelector:@selector(processIdentifier)] ? [[entry valueForKey:@"processIdentifier"] intValue] : 0;
                char head[96];
                snprintf(head, sizeof head, "%7.2f %.24s[%d] %c %.20s:%.12s ", [date timeIntervalSinceDate:start], process.c_str(), pid,
                         levelLetter(level), subsystem.UTF8String ?: "", category.UTF8String ?: "");
                const size_t first = kRowText > strlen(head) ? kRowText - strlen(head) : 40;
                out.row(head + clean(m, first));
                for (size_t at = first, k = 1; at < length && k < need; at += kRowText - 2, ++k) out.row("+ " + clean(m + at, kRowText - 2));
            }
        }
        char tail[160];
        snprintf(tail, sizeof tail, "entries %llu kept %llu capped %llu repeats %llu rows %u", total, kept, capped, repeats, out.rows);
        out.text += "ox4|";   // the summary always goes into the last group
        out.text += tail;
        out.text += '\n';
    }
}

// v96e: the live activity stream of LoggingSupport, as LLDB's debugserver DarwinLog used it (types from its ActivityStreamSPI.h,
// llvm-project llvmorg-12.0.0, Apache-2.0 WITH LLVM-exception). On iOS 17 OSLogStore gives no system store (v96d: storeWithScope: nil,
// storeWithURL: of /private/var/db/diagnostics refused), so the messages are taken live from launch (this job starts as pid ~79,
// before chronod / pkd / extensionkitservice) until kStartUptime.
#define HK_STREAM_COMMON()                                                                                                             \
    uint64_t trace_id;                                                                                                                 \
    uint64_t timestamp;                                                                                                                \
    uint64_t thread;                                                                                                                   \
    const uint8_t *image_uuid;                                                                                                         \
    const char *image_path;                                                                                                            \
    struct timeval tv_gmt;                                                                                                             \
    struct timezone tz;                                                                                                                \
    uint32_t offset
struct hk_stream_common_s {
    HK_STREAM_COMMON();
};
struct hk_log_message_s {
    HK_STREAM_COMMON();
    const char *format;
    const uint8_t *buffer;
    size_t buffer_sz;
    const uint8_t *privdata;
    size_t privdata_sz;
    const char *subsystem;
    const char *category;
    uint32_t oversize_id;
    uint8_t ttl;
    bool persisted;
};
struct hk_stream_entry_s {
    uint32_t type;
    pid_t pid;
    uint64_t proc_id;
    const uint8_t *proc_imageuuid;
    const char *proc_imagepath;
    uint64_t activity_id;
    uint64_t parent_id;
    union {
        struct hk_stream_common_s common;
        struct hk_log_message_s log_message;
        char room[1200];   // the other members (signpost: 32-entry call stack, statedump: PATH_MAX buffer) are larger; never read here
    };
};
typedef struct hk_stream_s *hk_stream_t;
typedef bool (^hk_stream_block_t)(struct hk_stream_entry_s *entry, int error);
typedef hk_stream_t (*hk_stream_for_pid_t)(pid_t pid, uint32_t flags, hk_stream_block_t block);
typedef void (*hk_stream_resume_t)(hk_stream_t stream);
typedef void (*hk_stream_cancel_t)(hk_stream_t stream);
typedef char *(*hk_copy_formatted_t)(struct hk_log_message_s *message);
constexpr uint32_t kStreamHistorical = 0x8;                              // OS_ACTIVITY_STREAM_HISTORICAL (v96n)
constexpr uint32_t kStreamInfo = 0x100;                                   // OS_ACTIVITY_STREAM_INFO (debug level stays off)
constexpr uint32_t kTypeLog = 0x0400, kTypeLegacyLog = 0x0480;           // OS_ACTIVITY_STREAM_TYPE_(LEGACY_)LOG_MESSAGE

// The output file through a temporary name in the same root-owned directory (O_EXCL, O_NOFOLLOW, 0600), then rename.
bool writeOut(const std::string &text) {
    unlink(kTemporary);
    const int fd = open(kTemporary, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, 0600);
    if (fd < 0) return false;
    const char *p = text.data();
    size_t left = text.size();
    while (left) {
        const ssize_t n = write(fd, p, left);
        if (n <= 0) break;
        p += n;
        left -= (size_t)n;
    }
    close(fd);
    if (left || rename(kTemporary, kFinal) != 0) {
        unlink(kTemporary);
        return false;
    }
    return true;
}

struct StreamState {
    std::mutex lock;
    Out *out = nullptr;
    std::map<std::string, unsigned> used, seen;
    unsigned long long total = 0, kept = 0, capped = 0, repeats = 0;
    bool stopped = false;
    unsigned long long callbacks = 0, errors = 0, logs = 0;
    int samples = 0;
    unsigned long long texLogs = 0, texRefused = 0; unsigned texRows = 0; std::set<std::string> texKeys;   // v122g
    unsigned long long epRegistered = 0, epNoUnit = 0, epMissing = 0;   // v96o: lsd extension-point rows, counted not kept
    double epFirst = 0, epLast = 0, missFirst = 0, missLast = 0;
    bool epWidget = false;
    bool formatOn = true;   // v96n: on from the start (the layout is known; the historical replay arrives first)
};

// Feeds every log message of every process through the same filter, caps and row format as pass() until kStartUptime.
void streamPass(Out &out) {
    void *support = dlopen("/System/Library/PrivateFrameworks/LoggingSupport.framework/LoggingSupport", RTLD_NOW);
    auto forPid = (hk_stream_for_pid_t)dlsym(RTLD_DEFAULT, "os_activity_stream_for_pid");
    auto resume = (hk_stream_resume_t)dlsym(RTLD_DEFAULT, "os_activity_stream_resume");
    auto cancel = (hk_stream_cancel_t)dlsym(RTLD_DEFAULT, "os_activity_stream_cancel");
    auto format = (hk_copy_formatted_t)dlsym(RTLD_DEFAULT, "os_log_copy_formatted_message");
    {
        char row[128];
        snprintf(row, sizeof row, "stream: LoggingSupport %s for_pid %s resume %s cancel %s format %s at %.1f s", support ? "ok" : "failed",
                 forPid ? "ok" : "-", resume ? "ok" : "-", cancel ? "ok" : "-", format ? "ok" : "-", uptime());
        out.row(row);
    }
    if (!forPid || !resume || !cancel || !format) return;
    static StreamState state;
    state.out = &out;
    hk_stream_block_t block = ^bool(struct hk_stream_entry_s *entry, int error) {
        {   // v96g: what arrives at all (v96f: nothing matched): every callback counted, the first 12 entries described
            std::lock_guard<std::mutex> guard(state.lock);
            ++state.callbacks;
            if (error) ++state.errors;
            if (entry && entry->type == kTypeLog) ++state.logs;
            if (state.samples < 0 && !state.stopped && entry) {   // v96i: off (the layout is known)
                // v96h: the layout as the OS has it: the first 24 words of the entry, and for each word that points to readable memory
                // starting with a printable character, its first 24 characters (read with vm_read_overwrite: a bad pointer only fails)
                ++state.samples;
                const uint64_t *q = (const uint64_t *)entry;
                std::string words;
                for (unsigned k = 0; k < 24; ++k) {
                    char w[24];
                    snprintf(w, sizeof w, "%llx ", (unsigned long long)q[k]);
                    words += w;
                }
                char row[200];
                snprintf(row, sizeof row, "sample type 0x%x pid %d words:", entry->type, entry->pid);
                state.out->row(row);
                for (size_t at = 0; at < words.size(); at += 180) state.out->row("+ " + words.substr(at, 180));
                for (unsigned k = 0; k < 24; ++k) {
                    if (q[k] < 0x100000000ull || q[k] > 0x0000800000000000ull) continue;
                    char text[25] = {};
                    vm_size_t got = 0;
                    if (vm_read_overwrite(mach_task_self(), (vm_address_t)q[k], 24, (vm_address_t)text, &got) != KERN_SUCCESS) continue;
                    if (text[0] < 0x20 || text[0] >= 0x7f) continue;
                    snprintf(row, sizeof row, "+ word %u -> \"%s\"", k, clean(text, 24).c_str());
                    state.out->row(row);
                }
            }
        }
        if (error || !entry || (entry->type != kTypeLog && entry->type != kTypeLegacyLog)) return true;
        // v96h: the process name from the pid (v96g: the header's proc_imagepath word held the image UUID on iOS 17)
        char name[64] = {};
        if (proc_name(entry->pid, name, sizeof name) <= 0) return true;
        const std::string process = name;
        {   // the formatter runs only after the first snapshot is on disk (if the OS's message layout makes it fault, the samples stay)
            std::lock_guard<std::mutex> guard(state.lock);
            if (!state.formatOn) return true;
        }
        // formatting every message of the whole system costs CPU during boot: only the named processes and those whose name names the
        // topic (widget / appex / extension / chrono) are formatted. v96f: the message's own fields (format, subsystem, category) are
        // not read: on iOS 17 the layout differs from LLDB's header (v96e: format was 0x201c -> EL0 abort); the formatter takes the
        // entry's message as the OS lays it out
        const bool known = core(process) || processCap(process) > 30 || hasWord(process.c_str(), "widget") || hasWord(process.c_str(), "appex") ||
                           hasWord(process.c_str(), "extension") || hasWord(process.c_str(), "chrono");   // v122d
        if (!((uptime() > 60 && uptime() < 140) || core(process) || processCap(process) > 30 ||   // v122c: every process 60..140 s
               hasWord(process.c_str(), "widget") || hasWord(process.c_str(), "appex") ||
              hasWord(process.c_str(), "extension") || hasWord(process.c_str(), "chrono")))
            return true;
        // v96i: on iOS 17 the entry header has one more word (v96h layout dump: type|pid, proc_id, uid, image uuid, image path, activity,
        // parent), so the message starts at 0x38, not at LLDB's 0x30 (v96h: "<compose failure [corrupt log]>")
        char *text = format((struct hk_log_message_s *)((char *)entry + 0x38));
        const char *m = text ? text : "";
        bool keepGoing = true;
        // v96j: lsd's per-plug-in registration rows (thousands) would fill its share; its other rows (frameworks, extension points,
        // database) are the ones wanted
        // v96o: lsd's per-extension-point rows (hundreds at 25 s; v96n used up lsd's share) are counted; the widgetkit ones stay
        bool epRow = false;
        if (process == "lsd") {
            const bool registering = strstr(m, "Registering extension point:"), noUnit = strstr(m, "Failed to fetch app bundle unit"),
                       missing = strstr(m, "haven't yet registered extension point"), widget = strstr(m, "com.apple.widgetkit-extension");
            if (registering || noUnit || missing || strstr(m, "does not specify NSExtensionPointName") || strstr(m, "` not match.")) {
                std::lock_guard<std::mutex> guard(state.lock);
                const double now = uptime();
                if (registering) {
                    if (!state.epRegistered++) state.epFirst = now;
                    state.epLast = now;
                    if (widget) state.epWidget = true;
                }
                if (noUnit) ++state.epNoUnit;
                if (missing) {
                    if (!state.epMissing++) state.missFirst = now;
                    state.missLast = now;
                }
                epRow = !(registering && widget) && !(missing && state.epMissing <= 2);
            }
        }
        const bool lsdNoise = process == "lsd" && (epRow || strstr(m, "inspect PluginKitPlugin") || strstr(m, "registering app extension") ||
                                                    strstr(m, "registered app extension") ||
                                                    strstr(m, "not in the binding map"));
        // v96l: lsd only with the words of its framework / extension-point / database phases and of failures (v96k: its 200 rows
        // were used up by 34 s with connection and container chatter)
        static const char *const lsdWords[] = {"point", "framework", "sdk", "seed", "database", "rebuild", "fail", "error", "unable",
                                               "could not", "not found", "denied", "invalid", "plugin", "widget", "chrono",
                                               "amfi", "trust", "clean", "signature", "cdhash", "coretypes", "reset", "seeding",
                                               "extension point"};   // v96n
        bool lsdWanted = false;
        if (process == "bluetoothd" && !btWanted(m)) {free(text); return true;}   // v114h
        if (process == "lsd" && !lsdNoise && !strstr(m, "SysCfgDict") && !strstr(m, "activation record") && !strstr(m, "MobileActivation"))
            for (const char *w : lsdWords) lsdWanted = lsdWanted || hasWord(m, w);
        const bool widgetProcess = process.find("Widget") != std::string::npos || process.find("Extension") != std::string::npos ||
                                   process.find("Renderer") != std::string::npos;   // v97f
        if (strstr(m, "TabSnapshotCacheEntry") || strstr(m, "fs_snapshot") || strstr(m, "file system snapshots") || strstr(m, "energy snapshot") ||
            strstr(m, "Re-initialization successful") || strstr(m, "after the last release of the connection") ||
            strstr(m, "idleTimerDescriptor") || strstr(m, "idle timer descriptor") || strstr(m, "Fetching temporary intent") ||
            strstr(m, "fetched config data for key") || strstr(m, "Archived widget intent data") || strstr(m, "Acquiring assertion") ||
            strstr(m, "Resolved Stack") || strstr(m, "CLIoHidInterface") || strstr(m, "TDPS server") || strstr(m, "new deferring rules")) {free(text); return true;}   // v122e/f: noise
        if (strstr(m, "native-metal: texture-log")) {   // v122g: the render server's texture log (snapshot surfaces)
            const char *kind = strstr(m, " surface ") ? "surface" : "memory";
            const bool refused = strstr(m, "REFUSED") != nullptr;
            const char *fmt = strstr(m, " fmt ");
            const char *sfmt = fmt ? strstr(fmt + 5, " fmt ") : nullptr;   // the surface's own format (second " fmt ")
            std::lock_guard<std::mutex> guard(state.lock);
            ++state.texLogs; if (refused) ++state.texRefused;
            if (refused || (sfmt && !strcmp(kind, "surface"))) {   // v122h: v122g kept plain textures, which used the share by 100 s
                std::string key(m);   // the shape: drop the running number after "texture-log "
                const size_t at = key.find("texture-log ");
                if (at != std::string::npos) {size_t e = key.find(' ', at + 12); if (e != std::string::npos) key.erase(at + 12, e - at - 12);}
                const size_t id = key.find("surface id ");
                if (id != std::string::npos) {size_t e = key.find(' ', id + 11); if (e != std::string::npos) key.erase(id + 11, e - id - 11);}
                if (state.texKeys.insert(key).second && state.texRows < 80 &&   /* v122h: 150 -> 80 (two rows each at most) */ state.out->rows + 2 <= kStreamRowLimit) {
                    ++state.texRows;
                    char head[64]; snprintf(head, sizeof head, "%7.2f tex ", uptime());
                    const char *body = strstr(m, "texture-log") ? strstr(m, "texture-log") + 12 : m;
                    state.out->row(head + clean(body, kRowText - 20));
                    if (strlen(body) > kRowText - 20) state.out->row("+ " + clean(body + kRowText - 20, kRowText - 2));
                }
            }
            free(text); return true;
        }
        bool forceKeep = false;   // v122h: a SpringBoard / runningboardd row with one of the words below is kept as is
        if (process == "SpringBoard" || process == "runningboardd") {   // v122h
            static const char *const sbWords[] = {"snapshot", "splash", "xbapp", "png", "ktx", "iosurface", "fail", "error", "invalid",
                                                   "unable", "terminat", "kill", "exit", "crash", "gesture", "toenvironmentmode", "jetsam",
                                                   "watchdog", "died", "removing process"};
            bool wanted = process == "SpringBoard" && uptime() < 60;
            for (const char *w : sbWords) wanted = wanted || hasWord(m, w);
            if (!wanted) {free(text); return true;}
            forceKeep = true;
        }
        const bool early = uptime() < 60;   // v122b: nothing before 60 s (v122a: boot rows used the caps by 150 s)   // v97f: before 50 s only the widget processes
        if (!lsdNoise && !early && (known ? (forceKeep || core(process) || widgetProcess || lsdWanted || (process != "lsd" && topic(m)) || snapFail(process, m)) : snapWord(m))) {
            std::lock_guard<std::mutex> guard(state.lock);
            ++state.total;
            if (state.stopped) {
                keepGoing = false;
            } else if (state.out->rows >= kStreamRowLimit) {
                state.out->row("rows full");
                state.stopped = true;
                keepGoing = false;
            } else {
                std::string key = process + "|";
                for (const char *c = m; *c && key.size() < process.size() + 81; ++c)
                    if (*c < '0' || *c > '9') key += *c;
                if ((state.seen.size() >= 50000 && !state.seen.count(key)) || ++state.seen[key] > 2) {
                    ++state.repeats;
                } else {
                    const size_t length = strlen(m);
                    const unsigned need = length <= kRowText - 40 ? 1 : 2;   // v122h: at most two rows a message
                    unsigned &u = state.used[process];
                    if (u + need > processCap(process) || state.out->rows + need > kStreamRowLimit) {
                        ++state.capped;
                    } else {
                        u += need;
                        ++state.kept;
                        char head[96];
                        snprintf(head, sizeof head, "%7.2f %.24s[%d] %c ", uptime(), process.c_str(), entry->pid,
                                 entry->type == kTypeLog ? 'L' : 'l');
                        const size_t first = kRowText > strlen(head) ? kRowText - strlen(head) : 40;
                        state.out->row(head + clean(m, first));
                        for (size_t at = first, k = 1; at < length && k < need; at += kRowText - 2, ++k)
                            state.out->row("+ " + clean(m + at, kRowText - 2));
                    }
                }
            }
        }
        free(text);
        return keepGoing;
    };
    hk_stream_t stream = forPid(-1, kStreamInfo | kStreamHistorical, block);   // v96n: replays the buffered messages from before 19 s
    if (!stream) {
        out.row("stream: os_activity_stream_for_pid returned nothing");
        return;
    }
    resume(stream);
    // v96f: a snapshot every 10 s, so a crash or a kill still leaves what was collected
    bool lsDone = false;
    for (double next = uptime() + 10; uptime() < kStartUptime; sleep(2)) {
        if (!lsDone && uptime() >= 120) {   // v96u: lsdiagnose while the stream still records its and lsd's messages
            lsDone = true;
            (void)lsdiagnoseAll;   // v97f: the database and FSNode answers are known (v96v..v97e)
        }
        if (uptime() < next) continue;
        next = uptime() + 10;
        std::string snapshot;
        char row[96];
        {
            std::lock_guard<std::mutex> guard(state.lock);
            snapshot = out.text;
            snprintf(row, sizeof row, "ox4|snapshot at %.0f s callbacks %llu logs %llu\n", uptime(), state.callbacks, state.logs);
        }
        writeOut(snapshot + row);
        std::lock_guard<std::mutex> guard(state.lock);
        state.formatOn = true;
    }
    {
        std::lock_guard<std::mutex> guard(state.lock);
        state.stopped = true;
    }
    cancel(stream);
    sleep(1);   // a block already running finishes under the lock; later ones see stopped
    std::lock_guard<std::mutex> guard(state.lock);
    char tail[260];
    snprintf(tail, sizeof tail, "stream: callbacks %llu errors %llu logs %llu matched %llu kept %llu capped %llu repeats %llu rows %u; texture-log %llu refused %llu shapes %zu",
             state.callbacks, state.errors, state.logs, state.total, state.kept, state.capped, state.repeats, out.rows,
             state.texLogs, state.texRefused, state.texKeys.size());
    char points[260];
    snprintf(points, sizeof points,
             "lsd extension points: registering %llu (%.2f..%.2f s) widgetkit %s, no app unit %llu, not yet registered %llu (%.2f..%.2f s)",
             state.epRegistered, state.epFirst, state.epLast, state.epWidget ? "yes" : "no", state.epNoUnit, state.epMissing,
             state.missFirst, state.missLast);
    out.text += "ox4|";
    out.text += points;
    out.text += '\n';
    for (const std::string &r : lsRows) {   // v96u
        out.text += "ox4|";
        out.text += r;
        out.text += '\n';
    }
    out.text += "ox4|";   // the summary always goes into the last group
    out.text += tail;
    out.text += '\n';
}

bool directoryOk() {
    struct stat st = {};
    if (lstat(kDirectory, &st) != 0 && errno == ENOENT) mkdir(kDirectory, 0755);
    return lstat(kDirectory, &st) == 0 && S_ISDIR(st.st_mode) && st.st_uid == 0 && !(st.st_mode & 022);
}

// v96k: MobileGestalt's answers that LaunchServices checks before it takes a framework's extension points (all 90 frameworks with
// NSExtensionSDK require UIRequiredDeviceCapabilities arm64). Asked after the stream, one key at a time, the file rewritten before and
// after each query (v96j: the process aborted during these queries, SIGABRT, before its first snapshot).
void gestaltRows(Out &out) {
    void *mg = dlopen("/usr/lib/libMobileGestalt.dylib", RTLD_NOW);
    typedef CFTypeRef (*copy_answer_t)(CFStringRef);
    typedef bool (*bool_answer_t)(CFStringRef);
    auto copyAnswer = mg ? (copy_answer_t)dlsym(mg, "MGCopyAnswer") : nullptr;
    auto boolAnswer = mg ? (bool_answer_t)dlsym(mg, "MGGetBoolAnswer") : nullptr;
    static const char *const keys[] = {"arm64"};   // v96l: ProductType aborted the process in v96k
    for (const char *key : keys) {
        char row[200];
        snprintf(row, sizeof row, "MG trying %s (bool)", key);
        writeOut(out.text + "ox4|" + row + "\n");
        CFStringRef k = CFStringCreateWithCString(nullptr, key, kCFStringEncodingUTF8);
        const int b = boolAnswer ? (int)boolAnswer(k) : -1;
        snprintf(row, sizeof row, "MG trying %s (copy) bool %d", key, b);
        writeOut(out.text + "ox4|" + row + "\n");
        std::string value = "-";
        if (copyAnswer) {
            CFTypeRef v = copyAnswer(k);
            if (v) {
                NSString *d = [(__bridge id)v description];
                value = clean(d.UTF8String ?: "?", 80);
                CFRelease(v);
            } else {
                value = "nil";
            }
        }
        CFRelease(k);
        snprintf(row, sizeof row, "MG %s: bool %d copy %s", key, b, value.c_str());
        out.text += "ox4|";
        out.text += row;
        out.text += '\n';
        writeOut(out.text);
    }
}

// v96m: why LaunchServices registers no extension point. _LSDatabaseClean takes them from ExtensionFoundation's
// +[EXEnumerator extensionPointDefinitionEnumerator], which reads /System/Library/xpc/extensions.plist through
// +[NSDictionary _EX_dictionaryWithSignedURL:error:] (detached .sig, cdhash checked against AMFI's trust cache) when
// -[_EXDefaults enforceXPCCacheCodeSigning] is on. The same calls here, after the stream, one step at a time (file rewritten first).
void exProbe(Out &out) {
    auto put = [&](const std::string &row) {
        out.text += "ox4|";
        out.text += row;
        out.text += '\n';
        writeOut(out.text);
    };
    auto step = [&](const std::string &what) { writeOut(out.text + "ox4|EX trying " + what + "\n"); };
    void *iokit = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW);
    typedef CFMutableDictionaryRef (*matching_t)(const char *);
    typedef mach_port_t (*get_service_t)(mach_port_t, CFDictionaryRef);
    auto matching = iokit ? (matching_t)dlsym(iokit, "IOServiceMatching") : nullptr;
    auto getService = iokit ? (get_service_t)dlsym(iokit, "IOServiceGetMatchingService") : nullptr;
    step("AMFI service");
    const mach_port_t amfi = matching && getService ? getService(0, matching("AppleMobileFileIntegrity")) : 0;
    put("EX AMFI service " + std::to_string(amfi));
    void *ef = dlopen("/System/Library/Frameworks/ExtensionFoundation.framework/ExtensionFoundation", RTLD_NOW);
    put(std::string("EX ExtensionFoundation ") + (ef ? "loaded" : "not loaded"));
    if (!ef) return;
    step("enforce");
    Class defaults = NSClassFromString(@"_EXDefaults");
    id shared = defaults ? ((id(*)(id, SEL))objc_msgSend)(defaults, NSSelectorFromString(@"sharedInstance")) : nil;
    SEL enforceSel = NSSelectorFromString(@"enforceXPCCacheCodeSigning");
    const int enforce = shared && [shared respondsToSelector:enforceSel] ? (int)((BOOL(*)(id, SEL))objc_msgSend)(shared, enforceSel) : -1;
    put("EX enforceXPCCacheCodeSigning " + std::to_string(enforce));
    static const char *const caches[] = {"/System/Library/xpc/extensions.plist", "/System/Library/xpc/launchd.plist"};
    SEL signedSel = NSSelectorFromString(@"_EX_dictionaryWithSignedURL:error:");
    for (const char *path : caches) {
        step(path);
        NSError *error = nil;
        NSDictionary *d = nil;
        if ([NSDictionary respondsToSelector:signedSel])
            d = ((id(*)(id, SEL, id, NSError *__autoreleasing *))objc_msgSend)([NSDictionary class], signedSel,
                                                                                 [NSURL fileURLWithPath:@(path)], &error);
        char row[200];
        snprintf(row, sizeof row, "EX signed %s: %s count %lu", path, d ? "dictionary" : "nil", (unsigned long)d.count);
        put(std::string(row) + (error ? " error " + clean(error.description.UTF8String ?: "?", 400) : ""));
    }
    step("definition enumerator");
    Class enumeratorClass = NSClassFromString(@"EXEnumerator");
    SEL definitionsSel = NSSelectorFromString(@"extensionPointDefinitionEnumerator");
    id definitions = enumeratorClass && [enumeratorClass respondsToSelector:definitionsSel]
                         ? ((id(*)(id, SEL))objc_msgSend)(enumeratorClass, definitionsSel)
                         : nil;
    unsigned long count = 0;
    bool widget = false;
    std::string first;
    if ([definitions conformsToProtocol:@protocol(NSFastEnumeration)]) {
        for (id definition in (id<NSFastEnumeration>)definitions) {
            ++count;
            NSString *identifier = [definition respondsToSelector:@selector(identifier)]
                                       ? [((id(*)(id, SEL))objc_msgSend)(definition, @selector(identifier)) description]
                                       : @"?";
            if ([identifier isEqualToString:@"com.apple.widgetkit-extension"]) widget = true;
            if (count <= 5) first += clean(identifier.UTF8String ?: "?", 60) + " ";
        }
    }
    put("EX definitions " + std::string(definitions ? "enumerator" : "nil") + " count " + std::to_string(count) + " widgetkit " +
        (widget ? "yes" : "no") + " first " + first);
    // v96p: lsd registers the extension points at 24.6 s (v96o: 192, widgetkit among them, platform 2), but from 29.7 s the app
    // extensions find none and chronod neither. Ask LaunchServices now, by identifier and platform (0..7), for three points.
    // v96q: init consumes the receiver and returns +1 (v96p: the plain objc_msgSend cast let ARC release the receiver again after a
    // failed init: EL0 abort)
    typedef id (*init_t)(__attribute__((ns_consumed)) id, SEL, id, unsigned, NSError *__autoreleasing *) __attribute__((ns_returns_retained));
    typedef id (*init2_t)(__attribute__((ns_consumed)) id, SEL, id, NSError *__autoreleasing *) __attribute__((ns_returns_retained));
    Class recordClass = NSClassFromString(@"LSExtensionPointRecord");
    SEL initSel = NSSelectorFromString(@"initWithIdentifier:platform:error:");
    static NSString *const points[] = {@"com.apple.widgetkit-extension", @"com.apple.share-services", @"com.apple.fileprovider-nonui"};
    for (NSString *point : points) {
        step(std::string("record ") + point.UTF8String);
        std::string row = std::string("LS record ") + point.UTF8String + ":";
        for (unsigned platform = 0; platform < 8; ++platform) {
            NSError *error = nil;
            id record = nil;
            if (recordClass && [recordClass instancesRespondToSelector:initSel])
                record = ((init_t)objc_msgSend)([recordClass alloc], initSel, point, platform, &error);
            row += " p" + std::to_string(platform) + (record ? "=yes" : "=no");
            if (!record && error && platform == 2) row += "(" + std::to_string((long)error.code) + ")";
        }
        put(row);
    }
    // v96r: (v96q: the LaunchServices XPC queries from this root process fail with 4099 and the appex query never returned)
    // 1. the platform LaunchServices reads from an appex executable (LC_BUILD_VERSION), read here the same way (open + read)
    static const char *const executables[] = {"/Applications/Batteries.app/PlugIns/BatteriesWidgetExtension.appex/BatteriesWidgetExtension",
                                              "/Applications/MobileSlideShow.app/PlugIns/PhotosReliveWidget.appex/PhotosReliveWidget"};
    for (const char *path : executables) {
        step(std::string("macho ") + path);
        std::string row = std::string("MachO ") + path + ":";
        const int fd = open(path, O_RDONLY);
        if (fd < 0) {
            row += " open errno " + std::to_string(errno);
        } else {
            std::vector<uint8_t> b(16384);
            const ssize_t got = read(fd, b.data(), b.size());
            row += " read " + std::to_string((long)got) + (got < 0 ? " errno " + std::to_string(errno) : "");
            if (got >= 32) {
                uint32_t magic, ncmds;
                memcpy(&magic, b.data(), 4);
                memcpy(&ncmds, b.data() + 16, 4);
                char m[32];
                snprintf(m, sizeof m, " magic %x ncmds %u", magic, ncmds);
                row += m;
                size_t at = 32;
                for (uint32_t i = 0; magic == 0xfeedfacf && i < ncmds && at + 8 <= (size_t)got; ++i) {
                    uint32_t cmd, size;
                    memcpy(&cmd, b.data() + at, 4);
                    memcpy(&size, b.data() + at + 4, 4);
                    if (cmd == 0x32 && at + 20 <= (size_t)got) {
                        uint32_t v[3];
                        memcpy(v, b.data() + at + 8, 12);
                        snprintf(m, sizeof m, " platform %u minos %x", v[0], v[1]);
                        row += m;
                    }
                    if (size < 8) break;
                    at += size;
                }
            }
            close(fd);
        }
        put(row);
    }
    // 2. lsd's saved database: how often the extension point identifiers occur in it
    step("csstore");
    const char *store = "/private/var/mobile/Containers/Data/InternalDaemon/C81DF34B-4D48-44A4-ABFF-67945FE863A7/Library/Caches/"
                        "com.apple.LaunchServices-5028-v2.csstore";
    std::string row = "csstore:";
    const int fd = open(store, O_RDONLY);
    if (fd < 0) {
        row += " open errno " + std::to_string(errno);
    } else {
        std::string data;
        char chunk[65536];
        ssize_t got;
        while ((got = read(fd, chunk, sizeof chunk)) > 0 && data.size() < (64u << 20)) data.append(chunk, (size_t)got);
        close(fd);
        row += " bytes " + std::to_string(data.size());
        static const char *const needles[] = {"com.apple.widgetkit-extension", "com.apple.share-services", "com.apple.fileprovider-nonui",
                                              "BatteriesWidgetExtension", "WidgetKit.framework"};
        for (const char *needle : needles) {
            size_t count = 0;
            for (size_t at = data.find(needle); at != std::string::npos; at = data.find(needle, at + 1)) ++count;
            row += std::string(" ") + needle + "=" + std::to_string(count);
        }
    }
    put(row);
}

// v96t: Apple's /usr/bin/lsdiagnose (no entitlements; it only calls _LSDisplayData) prints lsd's database: its header (seeded,
// path, CacheGUID), the unit counts per table and every record. Run once as mobile (501) and once as root, after the stream; the
// header, the table counts and the records around com.apple.widgetkit-extension are kept, everything else is only counted.
void lsdiagnoseRun(std::vector<std::string> &rows, uid_t uid, unsigned headLines, unsigned contexts, const char *path) {
    auto put = [&](const std::string &row) { rows.push_back(row.substr(0, kRowText)); };
    const std::string tag = std::string(path ? "LSF" : "LSD") + std::to_string(uid) + " ";
    put(tag + "start at " + std::to_string((int)uptime()) + " s");
    // v96v: a pseudo-terminal, not a pipe: lsdiagnose writes the machine-readable (binary) form when stdout is no tty (v96u)
    int fds[2] = {posix_openpt(O_RDWR | O_NOCTTY), -1};
    const char *slaveName = fds[0] >= 0 && grantpt(fds[0]) == 0 && unlockpt(fds[0]) == 0 ? ptsname(fds[0]) : nullptr;
    if (slaveName) fds[1] = open(slaveName, O_RDWR | O_NOCTTY);
    if (fds[1] < 0) {
        put(tag + "pty errno " + std::to_string(errno));
        if (fds[0] >= 0) close(fds[0]);
        return;
    }
    const pid_t child = fork();
    if (child == 0) {   // only async-signal-safe calls until exec
        dup2(fds[1], 1);
        dup2(fds[1], 2);
        close(fds[0]);
        close(fds[1]);
        if (uid != 0 && (setgid(uid) != 0 || setuid(uid) != 0)) _exit(120);
        const char *argv[] = {"lsdiagnose", path, nullptr};
        execv("/usr/bin/lsdiagnose", (char *const *)argv);
        _exit(121);
    }
    close(fds[1]);
    if (child < 0) {
        close(fds[0]);
        put(tag + "fork errno " + std::to_string(errno));
        return;
    }
    fcntl(fds[0], F_SETFL, O_NONBLOCK);
    const double start = uptime();
    std::string pending;
    std::vector<std::string> recent;   // the 6 lines before a widgetkit line
    unsigned long long lines = 0, bytes = 0, widgetLines = 0, pointLines = 0, pluginLines = 0;
    unsigned kept = 0, after = 0, contextsUsed = 0;
    bool timedOut = false;
    // v96w: the header, the table sizes (extension-point / plug-in / binding tables), the widgetkit lines that are not a plug-in's
    // own (raw extension point ID / NSExtensionPointIdentifier: v96v showed only those), and a histogram of the "platform:" values
    std::map<std::string, unsigned> platforms;
    std::string otherAt;
    unsigned otherCount = 0, tableRows = 0;
    bool inTables = false;
    auto line = [&](const std::string &l) {
        ++lines;
        const bool widget = l.find("com.apple.widgetkit-extension") != std::string::npos;
        const bool pluginOwn = l.find("raw extension point ID") != std::string::npos || l.find("NSExtensionPointIdentifier") != std::string::npos;
        if (widget) ++widgetLines;
        if (hasWord(l.c_str(), "extensionpoint") || hasWord(l.c_str(), "extension point")) ++pointLines;
        if (hasWord(l.c_str(), "plugin")) ++pluginLines;
        const size_t first = l.find_first_not_of(' ');
        if (first != std::string::npos && l.compare(first, 9, "platform:") == 0) {
            std::string v = l.substr(first + 9);
            const size_t b = v.find_first_not_of(' ');
            v = b == std::string::npos ? "" : v.substr(b, 24);
            char hex[8];
            snprintf(hex, sizeof hex, "/%02x", v.empty() ? 0 : (unsigned char)v[0]);
            v = clean(v.c_str(), 24) + hex;
            if (platforms.size() < 12 || platforms.count(v)) ++platforms[v];
        }
        if (l.find("Memory by Table") != std::string::npos) {
            inTables = true;
        } else if (inTables && l.compare(0, 3, "+++") == 0) {
            inTables = false;
        } else if (inTables && tableRows < 30 &&
                   (l.find("xtension") != std::string::npos || l.find("lugin") != std::string::npos || l.find("Binding") != std::string::npos)) {
            ++tableRows;
            put(tag + "T " + clean(l.c_str(), kRowText - 14));
        }
        if (lines <= headLines) {
            put(tag + clean(l.c_str(), kRowText - 12));
            ++kept;
        } else if (after) {
            put(tag + "+" + clean(l.c_str(), kRowText - 12));
            --after;
        } else if (widget && !pluginOwn) {
            if (otherCount++ < 12) otherAt += " " + std::to_string(lines);
            if (contextsUsed < contexts) {
                ++contextsUsed;
                put(tag + "-- widgetkit record at line " + std::to_string(lines));
                for (const std::string &r : recent) put(tag + "<" + clean(r.c_str(), kRowText - 12));
                put(tag + "*" + clean(l.c_str(), kRowText - 12));
                after = 16;
            }
        }
        recent.push_back(l);
        if (recent.size() > 8) recent.erase(recent.begin());
    };
    for (;;) {
        if (uptime() - start > 25) {   // both runs end before the kernel dumps the rows at 251 s
            timedOut = true;
            break;
        }
        struct pollfd pfd = {fds[0], POLLIN, 0};
        if (poll(&pfd, 1, 1000) <= 0) continue;
        char chunk[65536];
        const ssize_t got = read(fds[0], chunk, sizeof chunk);
        if (got == 0) break;
        if (got < 0) {
            if (errno == EAGAIN || errno == EINTR) continue;
            break;   // EIO: the pty's last writer (lsdiagnose) has exited
        }
        bytes += (unsigned long long)got;
        pending.append(chunk, (size_t)got);
        size_t at;
        while ((at = pending.find('\n')) != std::string::npos) {
            line(pending.substr(0, at && pending[at - 1] == '\r' ? at - 1 : at));
            pending.erase(0, at + 1);
        }
    }
    if (!pending.empty()) line(pending);
    close(fds[0]);
    if (timedOut) kill(child, SIGKILL);
    int status = 0;
    pid_t waited = 0;
    for (int i = 0; i < 50 && (waited = waitpid(child, &status, WNOHANG)) == 0; ++i) usleep(100000);
    char row[220];
    snprintf(row, sizeof row, "%sdone %.1f s%s: bytes %llu lines %llu widgetkit %llu extension-point %llu plugin %llu exit %s %d", tag.c_str(),
             uptime() - start, timedOut ? " TIMEOUT" : "", bytes, lines, widgetLines, pointLines, pluginLines,
             waited == child ? (WIFEXITED(status) ? "code" : "signal") : "unknown",
             waited == child ? (WIFEXITED(status) ? WEXITSTATUS(status) : WTERMSIG(status)) : -1);
    put(row);
    (void)kept;
    std::string hist = tag + "platform values:";
    for (auto &kv : platforms) hist += " [" + kv.first + "]=" + std::to_string(kv.second);
    put(hist);
    put(tag + "other widgetkit lines at:" + otherAt);
}

// v96u: lsd's database file (lsdiagnose takes a store path and then maps the file itself instead of asking lsd); the entitlement
// com.apple.private.security.storage-exempt.heritable lets this daemon and its children into lsd's InternalDaemon container
// v96x: why LaunchServices records no platform ("#") for the plug-ins of the apps in the bindfs union over /Applications (v96w).
// _LSAddBundlePlugins parses an executable only if -[FSNode getLength:error:] gives a length above 0; then open + F_NOCACHE +
// _LSParseLoadCommands. The same calls here, for a union plug-in (Health) and a root-volume one (Screen Time).
void fsProbe(std::vector<std::string> &rows, const char *path) {
    const std::string tag = std::string("FS ") + (strstr(path, "Health") ? "health" : "screentime") + " ";
    std::string row = tag;
    struct stat st = {};
    row += stat(path, &st) == 0 ? "stat size " + std::to_string((long long)st.st_size) + " dev " + std::to_string((long)st.st_dev)
                                : "stat errno " + std::to_string(errno);
    struct statfs sf = {};
    if (statfs(path, &sf) == 0)
        row += std::string(" fs ") + sf.f_fstypename + " on " + sf.f_mntonname + " from " + clean(sf.f_mntfromname, 40);
    else
        row += " statfs errno " + std::to_string(errno);
    rows.push_back(row.substr(0, kRowText));
    struct attrlist al = {};
    al.bitmapcount = ATTR_BIT_MAP_COUNT;
    al.commonattr = ATTR_CMN_OBJTYPE;
    al.fileattr = ATTR_FILE_TOTALSIZE | ATTR_FILE_DATALENGTH;
    struct __attribute__((packed)) {
        uint32_t length;
        fsobj_type_t type;
        off_t total, data;
    } ab = {};
    row = tag + "getattrlist";
    if (getattrlist(path, &al, &ab, sizeof ab, 0) == 0)
        row += " len " + std::to_string(ab.length) + " type " + std::to_string(ab.type) + " total " + std::to_string((long long)ab.total) +
               " data " + std::to_string((long long)ab.data);
    else
        row += " errno " + std::to_string(errno);
    const int fd = open(path, O_RDONLY);
    if (fd < 0) {
        row += " open errno " + std::to_string(errno);
    } else {
        row += " nocache " + std::to_string(fcntl(fd, F_NOCACHE, 1));
        uint32_t head[8] = {};
        const ssize_t got = pread(fd, head, sizeof head, 0);
        char m[64];
        snprintf(m, sizeof m, " pread %ld magic %x", (long)got, head[0]);
        row += m;
        close(fd);
    }
    rows.push_back(row.substr(0, kRowText));
    @autoreleasepool {
        dlopen("/System/Library/Frameworks/CoreServices.framework/CoreServices", RTLD_NOW);
        Class cls = NSClassFromString(@"FSNode");
        row = tag + "FSNode";
        if (!cls) {
            row += " class missing";
        } else {
            typedef id (*fsinit_t)(__attribute__((ns_consumed)) id, SEL, NSURL *, NSUInteger, NSError *__autoreleasing *)
                __attribute__((ns_returns_retained));
            typedef BOOL (*getlen_t)(id, SEL, unsigned long long *, NSError *__autoreleasing *);
            NSError *error = nil;
            NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path] isDirectory:NO];
            // v97b: every key FSNode asks itself for while it initialises, with what came back (the -10813 is a nil value for one of
            // them; NSURLVolumeUUIDStringKey is no longer nil with the v97 kernel)
            static std::vector<std::string> *keyLog = new std::vector<std::string>;
            static IMP original = nullptr;
            static SEL grv = sel_registerName("getResourceValue:forKey:options:error:");
            typedef BOOL (*grv_t)(id, SEL, id __autoreleasing *, NSString *, NSUInteger, NSError *__autoreleasing *);
            if (!original) {
                Method m = class_getInstanceMethod(cls, grv);
                if (m) {
                    original = method_getImplementation(m);
                    IMP wrapper = imp_implementationWithBlock(^BOOL(id me, id __autoreleasing *value, NSString *key, NSUInteger options,
                                                                    NSError *__autoreleasing *err) {
                        const BOOL ok = ((grv_t)original)(me, grv, value, key, options, err);
                        std::string r = clean(key.UTF8String ?: "?", 60) + "/" + std::to_string((unsigned long)options) + "=";
                        r += !ok ? "fail" : (value && *value ? "ok" : "nil");
                        if (keyLog->size() < 60) keyLog->push_back(r);
                        return ok;
                    });
                    method_setImplementation(m, wrapper);
                }
            }
            // v97c: why _NSURLFileIDKey fails on bindfs (v97b): the key's own error, and the getattrlist answers it may use
            {
                NSURL *fresh = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path] isDirectory:NO];
                id value = nil;
                NSError *e = nil;
                const BOOL got = [fresh getResourceValue:&value forKey:@"_NSURLFileIDKey" error:&e];
                std::string r = tag + "fileID " + (got ? (value ? "ok " + clean([value description].UTF8String ?: "?", 30) : std::string("nil")) : "failed " + clean(e.description.UTF8String ?: "?", 400));
                for (size_t at = 0; at < r.size(); at += kRowText - 2) rows.push_back(r.substr(at, kRowText - 2));
                struct attrlist cl = {};
                cl.bitmapcount = ATTR_BIT_MAP_COUNT;
                cl.commonattr = ATTR_CMN_FSID | ATTR_CMN_FILEID | ATTR_CMN_OBJPERMANENTID;
                struct __attribute__((packed)) {
                    uint32_t length;
                    fsid_t fsid;
                    uint64_t fileid;
                    fsobj_id_t perm;
                } cb = {};
                char m[200];
                if (getattrlist(path, &cl, &cb, sizeof cb, 0) == 0)
                    snprintf(m, sizeof m, "%sgetattrlist fsid %x:%x fileid %llu permid %u/%u", tag.c_str(), cb.fsid.val[0], cb.fsid.val[1],
                             (unsigned long long)cb.fileid, cb.perm.fid_objno, cb.perm.fid_generation);
                else
                    snprintf(m, sizeof m, "%sgetattrlist fsid/fileid/permid errno %d", tag.c_str(), errno);
                rows.push_back(m);
                struct attrlist vl = {};
                vl.bitmapcount = ATTR_BIT_MAP_COUNT;
                vl.volattr = ATTR_VOL_INFO | ATTR_VOL_CAPABILITIES;
                struct __attribute__((packed)) {
                    uint32_t length;
                    vol_capabilities_attr_t caps;
                } vb = {};
                if (getattrlist(path, &vl, &vb, sizeof vb, 0) == 0)
                    snprintf(m, sizeof m, "%svolcaps format %x/%x interfaces %x/%x", tag.c_str(), vb.caps.capabilities[0], vb.caps.valid[0],
                             vb.caps.capabilities[1], vb.caps.valid[1]);
                else
                    snprintf(m, sizeof m, "%svolcaps errno %d", tag.c_str(), errno);
                rows.push_back(m);
            }
            keyLog->clear();
            id node = ((fsinit_t)objc_msgSend)([cls alloc], sel_registerName("initWithURL:flags:error:"), url, 1, &error);
            {
                std::string k = tag + (original ? "FSNode keys:" : "FSNode keys: method missing");
                for (const std::string &e : *keyLog) k += " " + e;
                for (size_t at = 0; at < k.size(); at += kRowText - 2) rows.push_back(k.substr(at, kRowText - 2));
            }
            if (!node) {
                row += " init failed " + clean(error.description.UTF8String ?: "?", 120);
            } else {
                unsigned long long length = 0;
                NSError *e2 = nil;
                const BOOL ok = ((getlen_t)objc_msgSend)(node, sel_registerName("getLength:error:"), &length, &e2);
                row += std::string(" getLength ") + (ok ? "ok " : "failed ") + std::to_string(length);
                if (!ok) row += " " + clean(e2.description.UTF8String ?: "?", 120);
            }
        }
        rows.push_back(row.substr(0, kRowText));
        // v96y: the whole FSNode error (v96x cut it at 120 characters) and every NSURL resource value one at a time, to find the
        // attribute bindfs does not give
        if (cls) {
            typedef id (*fsinit_t)(__attribute__((ns_consumed)) id, SEL, NSURL *, NSUInteger, NSError *__autoreleasing *)
                __attribute__((ns_returns_retained));
            NSError *error = nil;
            NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path] isDirectory:NO];
            id node = ((fsinit_t)objc_msgSend)([cls alloc], sel_registerName("initWithURL:flags:error:"), url, 1, &error);
            if (!node) {
                const std::string whole = clean(error.description.UTF8String ?: "?", 700);
                for (size_t at = 0; at < whole.size() && at < 700; at += kRowText - 20)
                    rows.push_back(tag + "E " + whole.substr(at, kRowText - 20));
            }
            NSArray<NSURLResourceKey> *keys = @[
                NSURLFileResourceIdentifierKey, NSURLVolumeIdentifierKey, NSURLVolumeURLKey, NSURLFileResourceTypeKey, NSURLIsDirectoryKey,
                NSURLIsRegularFileKey, NSURLIsSymbolicLinkKey, NSURLIsPackageKey, NSURLFileSizeKey, NSURLContentModificationDateKey,
                NSURLCreationDateKey, NSURLParentDirectoryURLKey, NSURLCanonicalPathKey, NSURLGenerationIdentifierKey,
                NSURLDocumentIdentifierKey, NSURLVolumeIsRootFileSystemKey, NSURLVolumeIsReadOnlyKey, NSURLVolumeNameKey,
                NSURLVolumeSupportsPersistentIDsKey, NSURLIsVolumeKey, NSURLIsExecutableKey, NSURLLinkCountKey, NSURLFileProtectionKey,
                NSURLPathKey, NSURLVolumeUUIDStringKey, NSURLVolumeLocalizedFormatDescriptionKey
            ];
            std::string ok = tag + "keys ok:", bad = tag + "keys failed:";
            for (NSURLResourceKey key in keys) {
                NSURL *fresh = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path] isDirectory:NO];
                id value = nil;
                NSError *e = nil;
                const BOOL got = [fresh getResourceValue:&value forKey:key error:&e];
                std::string name = clean(key.UTF8String ?: "?", 60);
                if (name.compare(0, 5, "NSURL") == 0) name = name.substr(5);
                if (got && value)
                    ok += " " + name;
                else
                    bad += " " + name + (got ? "(nil)" : "(" + std::to_string((long)e.code) + ")");
            }
            for (const std::string *r : {&ok, &bad})
                for (size_t at = 0; at < r->size(); at += kRowText - 2) rows.push_back(r->substr(at, kRowText - 2));
        }
    }
}

void lsdiagnoseAll() {
    fsProbe(lsRows, "/Applications/Health.app/PlugIns/HealthMedicationsWidgetExtension.appex/HealthMedicationsWidgetExtension");
    fsProbe(lsRows, "/Applications/Screen Time.app/PlugIns/ScreenTimeWidgetExtension.appex/ScreenTimeWidgetExtension");
    const char *store = "/private/var/mobile/Containers/Data/InternalDaemon/C81DF34B-4D48-44A4-ABFF-67945FE863A7/Library/Caches/"
                        "com.apple.LaunchServices-5028-v2.csstore";
    const char *copy = "/private/var/hk-ulog/ls.csstore";
    struct stat st = {};
    std::string row = "LSF store stat";
    if (stat(store, &st) != 0) {
        row += " errno " + std::to_string(errno);
    } else {
        row += " size " + std::to_string((long long)st.st_size) + " mode " + std::to_string(st.st_mode & 07777) + " uid " +
               std::to_string(st.st_uid) + " mtime-age " + std::to_string((long)(time(nullptr) - st.st_mtime)) + " s";
        const int in = open(store, O_RDONLY);
        if (in < 0) {
            row += " open errno " + std::to_string(errno);
        } else {
            unlink(copy);
            const int outFd = open(copy, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, 0644);
            long long copied = 0;
            char chunk[65536];
            ssize_t got;
            while (outFd >= 0 && (got = read(in, chunk, sizeof chunk)) > 0 && write(outFd, chunk, (size_t)got) == got) copied += got;
            row += " copied " + std::to_string(copied) + (outFd < 0 ? " create errno " + std::to_string(errno) : "");
            if (outFd >= 0) close(outFd);
            close(in);
        }
    }
    lsRows.push_back(row);
    (void)lsdiagnoseRun;   // v96y: not run (v96w/v96x: the database answers are known)
}

}  // namespace

// v116 demo (hk-safari=<s> boot-arg not used: fixed): at 185 s uptime, after the synthetic home-screen swipes (htsyn=150 htpg=20),
// open Safari on https://www.google.com/ with FrontBoard (FBSSystemService openApplication:options:withResult:, payload URL, unlock),
// falling back to LSApplicationWorkspace openSensitiveURL:withOptions:. The outcome goes into the dumped rows.
static std::string gDemo = "demo: not run";
static void demoSafari() {
    while (uptime() < 185) sleep(1);
    @autoreleasepool {
        NSURL *url = [NSURL URLWithString:@"https://www.google.com/"];
        std::string r = "demo: ";
        void *fbs = dlopen("/System/Library/PrivateFrameworks/FrontBoardServices.framework/FrontBoardServices", RTLD_NOW);
        Class svcClass = objc_getClass("FBSSystemService");
        NSString *const *keyUrl = fbs ? (NSString *const *)dlsym(fbs, "FBSOpenApplicationOptionKeyPayloadURL") : nullptr;
        NSString *const *keyUnlock = fbs ? (NSString *const *)dlsym(fbs, "FBSOpenApplicationOptionKeyUnlockDevice") : nullptr;
        __block int fbsResult = -2;
        if (svcClass && keyUrl && keyUnlock) {
            id svc = ((id (*)(Class, SEL))objc_msgSend)(svcClass, sel_registerName("sharedService"));
            NSDictionary *opts = @{*keyUrl: url, *keyUnlock: @YES};
            dispatch_semaphore_t done = dispatch_semaphore_create(0);
            void (^result)(NSError *) = ^(NSError *e) {fbsResult = e ? (int)e.code : 0; dispatch_semaphore_signal(done);};
            ((void (*)(id, SEL, id, id, id))objc_msgSend)(svc, sel_registerName("openApplication:options:withResult:"),
                                                          @"com.apple.mobilesafari", opts, result);
            dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC));
            r += "FBS openApplication result " + std::to_string(fbsResult);
        } else {
            r += "FBS unavailable";
        }
        if (fbsResult != 0) {
            Class wsClass = objc_getClass("LSApplicationWorkspace");
            id ws = wsClass ? ((id (*)(Class, SEL))objc_msgSend)(wsClass, sel_registerName("defaultWorkspace")) : nil;
            BOOL ok = ws ? ((BOOL (*)(id, SEL, id, id))objc_msgSend)(ws, sel_registerName("openSensitiveURL:withOptions:"), url, nil) : NO;
            r += std::string("; LS openSensitiveURL ") + (ok ? "ok" : "failed");
        }
        char t[48]; snprintf(t, sizeof t, " at %.0f s", uptime());
        gDemo = r + t;
    }
}

// v122e: does the render server draw into a CPU-readable IOSurface (the path of an app snapshot), and does ImageIO write a PNG?
// Run in a child (this binary with "probe"), so a crash or a hang costs only the probe rows.
static std::vector<std::string> gProbe{"probe: not run"};
static std::string gUnlinkRow = "texture-log switch: not removed yet";   // v122h
static void pixelRow(const char *what, IOSurfaceRef s) {
    IOSurfaceLock(s, kIOSurfaceLockReadOnly, nullptr);
    const uint8_t *b = (const uint8_t *)IOSurfaceGetBaseAddress(s);
    const size_t w = IOSurfaceGetWidth(s), h = IOSurfaceGetHeight(s), r = IOSurfaceGetBytesPerRow(s);
    unsigned magenta = 0, n = 0, lo = 255, hi = 0; unsigned long long sum[4] = {};
    for (size_t y = h / 80; y < h; y += h / 40) for (size_t x = w / 128; x < w; x += w / 64) {
        const uint8_t *q = b + y * r + x * 4; ++n;
        if (q[0] == 255 && q[1] == 0 && q[2] == 255) ++magenta;
        for (int k = 0; k < 4; ++k) sum[k] += q[k];
        const unsigned l = (q[0] + q[1] + q[2]) / 3; if (l < lo) lo = l; if (l > hi) hi = l;
    }
    IOSurfaceUnlock(s, kIOSurfaceLockReadOnly, nullptr);
    printf("probe: %s: %u samples, untouched(magenta) %u, avg bgra %llu,%llu,%llu,%llu luma %u..%u\n", what, n, magenta,
           sum[0] / n, sum[1] / n, sum[2] / n, sum[3] / n, lo, hi);
}
static int probeMain() {
    setvbuf(stdout, nullptr, _IONBF, 0);
    @autoreleasepool {
        void *qc = dlopen("/System/Library/Frameworks/QuartzCore.framework/QuartzCore", RTLD_NOW);
        typedef void (*RenderDisplay)(mach_port_t, CFStringRef, IOSurfaceRef, int32_t, int32_t);
        typedef mach_port_t (*ServerPort)(void);
        RenderDisplay rd = qc ? (RenderDisplay)dlsym(qc, "CARenderServerRenderDisplay") : nullptr;
        ServerPort sp = qc ? (ServerPort)dlsym(qc, "CARenderServerGetServerPort") : nullptr;
        const mach_port_t port = sp ? sp() : 0;
        printf("probe: CARenderServerRenderDisplay %s, server port %#x\n", rd ? "found" : "missing", port);
        {   // v122f: why IOSurfaceCreate fails: the sandbox, the IOSurfaceRoot user client, and smaller surfaces
            typedef int (*SandboxCheck)(pid_t, const char *, int);
            SandboxCheck sc = (SandboxCheck)dlsym(RTLD_DEFAULT, "sandbox_check");
            printf("probe: sandboxed %d\n", sc ? sc(getpid(), nullptr, 0) : -9);
            void *iokit = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW);
            typedef CFMutableDictionaryRef (*Matching)(const char *);
            typedef mach_port_t (*GetService)(mach_port_t, CFDictionaryRef);
            typedef kern_return_t (*Open)(mach_port_t, task_port_t, uint32_t, mach_port_t *);
            Matching mt = iokit ? (Matching)dlsym(iokit, "IOServiceMatching") : nullptr;
            GetService gs = iokit ? (GetService)dlsym(iokit, "IOServiceGetMatchingService") : nullptr;
            Open op = iokit ? (Open)dlsym(iokit, "IOServiceOpen") : nullptr;
            if (mt && gs && op) {
                const mach_port_t svc = gs(0, mt("IOSurfaceRoot"));
                mach_port_t conn = 0;
                const kern_return_t kr = svc ? op(svc, mach_task_self(), 0, &conn) : -1;
                printf("probe: IOSurfaceRoot service %#x, IOServiceOpen type 0 -> %#x conn %#x\n", svc, kr, conn);
            } else printf("probe: IOKit symbols missing\n");
        }
        int W = 0, H = 0;
        IOSurfaceRef s = nullptr;
        static const int sizes[][2] = {{64, 64}, {1024, 640}, {2944, 1840}};
        for (const auto &sz : sizes) {
            for (int global = 0; global < 2; ++global) {
                NSMutableDictionary *props = [@{(id)kIOSurfaceWidth: @(sz[0]), (id)kIOSurfaceHeight: @(sz[1]), (id)kIOSurfaceBytesPerElement: @4,
                                                (id)kIOSurfaceBytesPerRow: @(sz[0] * 4), (id)kIOSurfaceAllocSize: @(sz[0] * sz[1] * 4),
                                                (id)kIOSurfacePixelFormat: @((uint32_t)'BGRA')} mutableCopy];
                if (global) props[@"IOSurfaceIsGlobal"] = @YES;
                IOSurfaceRef t = IOSurfaceCreate((__bridge CFDictionaryRef)props);
                printf("probe: IOSurfaceCreate %dx%d%s -> %s\n", sz[0], sz[1], global ? " global" : "", t ? "ok" : "FAILED");
                if (t && sz[0] * sz[1] > W * H) {if (s) CFRelease(s); s = t; W = sz[0]; H = sz[1];} else if (t) CFRelease(t);
            }
        }
        if (!s) {printf("probe: no surface\n"); return 1;}
        static const char *const names[] = {"LCD", ""};
        for (const char *name : names) {
            IOSurfaceLock(s, 0, nullptr);
            uint32_t *px = (uint32_t *)IOSurfaceGetBaseAddress(s);
            for (size_t i = 0; i < IOSurfaceGetAllocSize(s) / 4; ++i) px[i] = 0xFFFF00FFu;
            IOSurfaceUnlock(s, 0, nullptr);
            if (!rd) break;
            const double t0 = uptime();
            rd(port, (__bridge CFStringRef)[NSString stringWithUTF8String:name], s, 0, 0);
            char what[64]; snprintf(what, sizeof what, "render display \"%s\" (%.0f ms)", name, (uptime() - t0) * 1000);
            pixelRow(what, s);
        }
        // ImageIO: the surface (whatever it holds) as a PNG file, the way a snapshot file is written
        IOSurfaceLock(s, kIOSurfaceLockReadOnly, nullptr);
        CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
        CGDataProviderRef dp = CGDataProviderCreateWithData(nullptr, IOSurfaceGetBaseAddress(s), IOSurfaceGetBytesPerRow(s) * H, nullptr);
        CGImageRef img = CGImageCreate(W, H, 8, 32, IOSurfaceGetBytesPerRow(s), cs, kCGBitmapByteOrder32Little | kCGImageAlphaPremultipliedFirst, dp, nullptr, false,
                                       kCGRenderingIntentDefault);
        NSURL *url = [NSURL fileURLWithPath:@"/private/var/hk-ulog/probe.png"];
        CGImageDestinationRef dst = CGImageDestinationCreateWithURL((__bridge CFURLRef)url, CFSTR("public.png"), 1, nullptr);
        bool fin = false;
        if (dst && img) {CGImageDestinationAddImage(dst, img, nullptr); fin = CGImageDestinationFinalize(dst);}
        struct stat st = {}; stat("/private/var/hk-ulog/probe.png", &st);
        printf("probe: PNG write: image %s, destination %s, finalize %s, file %lld B\n", img ? "ok" : "none", dst ? "ok" : "none", fin ? "true" : "FALSE",
               (long long)st.st_size);
        if (dst) CFRelease(dst);
        if (img) CGImageRelease(img);
        CGDataProviderRelease(dp); CGColorSpaceRelease(cs);
        IOSurfaceUnlock(s, kIOSurfaceLockReadOnly, nullptr);
        unlink("/private/var/hk-ulog/probe.png");
        CFRelease(s);
    }
    return 0;
}
static void probeRun() {
    while (uptime() < 200) sleep(1);
    std::vector<std::string> rows;
    char self[1024]; uint32_t size = sizeof self;
    const char *out = "/private/var/hk-ulog/probe.txt";
    unlink(out);
    posix_spawn_file_actions_t fa; posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 1, out, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    posix_spawn_file_actions_adddup2(&fa, 1, 2);
    char arg0[] = "hk-probe", arg1[] = "probe"; char *argv[] = {arg0, arg1, nullptr};
    pid_t pid = 0;
    int e = _NSGetExecutablePath(self, &size) == 0 ? posix_spawn(&pid, self, &fa, nullptr, argv, nullptr) : -1;
    posix_spawn_file_actions_destroy(&fa);
    int status = 0; bool done = false;
    if (e == 0) for (int i = 0; i < 150 && !done; ++i) {if (waitpid(pid, &status, WNOHANG) == pid) done = true; else usleep(100000);}
    if (e == 0 && !done) {kill(pid, SIGKILL); waitpid(pid, &status, 0);}
    char r[160]; snprintf(r, sizeof r, "probe: spawn %d, %s, status %#x (signal %d)", e, done ? "exited" : "KILLED after 15 s", status, WIFSIGNALED(status) ? WTERMSIG(status) : 0);
    rows.push_back(r);
    if (FILE *f = fopen(out, "r")) {char line[300]; while (rows.size() < 12 && fgets(line, sizeof line, f)) {line[strcspn(line, "\n")] = 0; rows.push_back(line);} fclose(f);}
    gProbe = rows;
}

// v122h: the crash reports of this boot (CrashReporter): name, size and the start of the header line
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

// v122b: the app snapshot files (SplashBoard) on Data: size, age, magic, and for KTX its format, size and the bytes in the middle of its image.
static void snapRows(Out &out) {
    unsigned rows = 0, files = 0;
    std::vector<std::string> roots;
    if (DIR *apps = opendir("/private/var/mobile/Containers/Data/Application")) {
        while (struct dirent *e = readdir(apps)) if (e->d_name[0] != '.') {
            const std::string c = std::string("/private/var/mobile/Containers/Data/Application/") + e->d_name;
            struct stat sd = {};
            if (stat((c + "/Library/SplashBoard/Snapshots").c_str(), &sd) != 0) continue;
            roots.push_back(c + "/Library/SplashBoard/Snapshots");
            NSDictionary *meta = [NSDictionary dictionaryWithContentsOfFile:[NSString stringWithUTF8String:(c + "/.com.apple.mobile_container_manager.metadata.plist").c_str()]];
            NSString *ident = [meta[@"MCMMetadataIdentifier"] isKindOfClass:[NSString class]] ? meta[@"MCMMetadataIdentifier"] : @"?";
            char row[200]; snprintf(row, sizeof row, "snapapp %.8s = %s", e->d_name, ident.UTF8String); out.row(row);
        }
        closedir(apps);
    }
    roots.push_back("/private/var/mobile/Library/SplashBoard/Snapshots");
    std::vector<std::string> dirs = roots;
    const time_t now = time(nullptr);
    while (!dirs.empty() && rows < 130) {
        const std::string dir = dirs.back(); dirs.pop_back();
        DIR *d = opendir(dir.c_str()); if (!d) continue;
        while (struct dirent *e = readdir(d)) {
            if (e->d_name[0] == '.') continue;
            const std::string path = dir + "/" + e->d_name;
            struct stat st = {};
            if (lstat(path.c_str(), &st) != 0) continue;
            if (S_ISDIR(st.st_mode)) {dirs.push_back(path); continue;}
            if (!S_ISREG(st.st_mode)) continue;
            ++files;
            unsigned char head[80] = {}, mid[16] = {};
            int fd = open(path.c_str(), O_RDONLY | O_NOFOLLOW);
            ssize_t got = fd >= 0 ? read(fd, head, sizeof head) : -1;
            std::string extra;
            if (fd >= 0 && got >= 64 && !memcmp(head, "«KTX 11»", 8)) {
                uint32_t w[13]; memcpy(w, head + 12, sizeof w);   // endianness, glType, glTypeSize, glFormat, glInternalFormat, glBaseInternalFormat, width, height, depth, elements, faces, mips, kv bytes
                char t[96]; snprintf(t, sizeof t, " ktx type %x fmt %x ifmt %x %ux%u mips %u kv %u", w[1], w[3], w[4], w[6], w[7], w[11], w[12]); extra = t;
                const off_t data = 64 + w[12] + 4;
                if (pread(fd, mid, sizeof mid, data + (st.st_size - data) / 2) == (ssize_t)sizeof mid) {
                    extra += " mid";
                    for (unsigned char c : mid) {char h[4]; snprintf(h, sizeof h, "%02x", c); extra += h;}
                }
            }
            if (fd >= 0) close(fd);
            static unsigned decoded;
            if (st.st_size > 0 && decoded < 10 && head[0] == 0x89 && head[1] == 'P') {
                ++decoded;
                CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:[NSString stringWithUTF8String:path.c_str()]], nullptr);
                CGImageRef image = src ? CGImageSourceCreateThumbnailAtIndex(src, 0, (__bridge CFDictionaryRef)@{(__bridge id)kCGImageSourceCreateThumbnailFromImageAlways: @YES,
                                          (__bridge id)kCGImageSourceThumbnailMaxPixelSize: @64}) : nullptr;   // v122d: small and fast
                if (image) {
                    uint8_t px[32 * 32 * 4] = {};
                    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
                    CGContextRef ctx = CGBitmapContextCreate(px, 32, 32, 8, 128, cs, kCGImageAlphaPremultipliedLast);
                    if (ctx) {CGContextDrawImage(ctx, CGRectMake(0, 0, 32, 32), image); CGContextRelease(ctx);}
                    CGColorSpaceRelease(cs);
                    unsigned long long sum[4] = {}; unsigned lo = 255, hi = 0;
                    for (unsigned i = 0; i < 32 * 32; ++i) {
                        for (unsigned k = 0; k < 4; ++k) sum[k] += px[i * 4 + k];
                        const unsigned y = (px[i * 4] + px[i * 4 + 1] + px[i * 4 + 2]) / 3; if (y < lo) lo = y; if (y > hi) hi = y;
                    }
                    char t[120]; snprintf(t, sizeof t, " png64 %zux%zu avg %llu,%llu,%llu a%llu luma %u..%u", CGImageGetWidth(image), CGImageGetHeight(image),
                                          sum[0] / 1024, sum[1] / 1024, sum[2] / 1024, sum[3] / 1024, lo, hi);
                    extra += t;
                    CGImageRelease(image);
                } else extra += " png undecodable";
                if (src) CFRelease(src);
            }
            std::string magic;
            for (int i = 0; i < 8 && i < got; ++i) {char h[4]; snprintf(h, sizeof h, "%02x", head[i]); magic += h;}
            std::string tail = path;   // v122c: <container 8>:<the path below Snapshots/>
            {const std::string pre = "/private/var/mobile/Containers/Data/Application/"; const size_t at = path.find("/Snapshots/");
             std::string below = at != std::string::npos ? path.substr(at + 11) : path;
             if (below.size() > 64) below = below.substr(0, 24) + ".." + below.substr(below.size() - 38);
             tail = (path.compare(0, pre.size(), pre) == 0 ? path.substr(pre.size(), 8) : std::string("system")) + ":" + below;}
            char row[260];
            snprintf(row, sizeof row, "snap %lld B age %lld s %s%s %s", (long long)st.st_size, (long long)(now - st.st_mtime), magic.c_str(), extra.c_str(), tail.c_str());
            out.row(row);
            if (++rows >= 130) break;
        }
        closedir(d);
    }
    char row[96]; snprintf(row, sizeof row, "snap: %u files listed (%zu roots)", files, roots.size()); out.row(row);
}

int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "probe")) return probeMain();   // v122e
    std::thread(probeRun).detach();   // v122e
    std::thread([] {while (uptime() < 60) sleep(1); const int r = unlink("/private/var/ngpu/debug/texture-log"); struct stat st = {};
                    gUnlinkRow = std::string("texture-log switch removed at 60 s: ") + (r == 0 ? "ok" : strerror(errno)) +
                                 (lstat("/private/var/ngpu/debug/texture-log", &st) == 0 ? ", STILL THERE" : ", gone");}).detach();   // v122h: reported   // v122g: the switch is read at start; later boots go without it
    std::thread(demoSafari).detach();   // v116 demo
    // launchd has read the jobs by now: take this boot's job override out of the addon's persistent upper layer first (whatever happens
    // later), so a later boot with another addon (the everyday image) gets the OS's own iomfb_fdr_loader job again (the addon never
    // deletes files)
    static const char *const overrides[] = {"/private/var/ngpu/daemons/com.apple.iomfb_fdr_loader.plist"};
    for (const char *path : overrides) {
        struct stat st = {};
        if (lstat(path, &st) == 0 && S_ISREG(st.st_mode)) unlink(path);
    }
    if (!directoryOk()) return 1;
    unlink(kFinal);   // the previous boot's rows must not be dumped as this boot's (reviewer v95 round 2)
    const int lock = open(kLock, O_CREAT | O_RDWR | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB) != 0) return 0;   // another instance runs
    Out out;
    char head[96];
    snprintf(head, sizeof head, "hk-oslogd v97f stream from %.0f s (pid %d uid %d)", uptime(), getpid(), getuid());
    out.row(head);
    streamPass(out);
    out.row(gDemo);   // v116 demo
    for (const std::string &r : gProbe) out.row(r);   // v122e
    out.row(gUnlinkRow);   // v122h
    crashRows(out);   // v122h
    snapRows(out);   // v122b   // v96e: live, until kStartUptime (pass() with OSLogStore stays for a later OS that has the system store)
    const bool ok = writeOut(out.text);
    return ok ? 0 : 1;
}
