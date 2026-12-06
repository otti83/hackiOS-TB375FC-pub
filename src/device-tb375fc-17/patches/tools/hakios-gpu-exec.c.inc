#if DEVELOPMENT || DEBUG
/*
 * HakiOS v27: hakios-gpu-exec=1 -- the owner's GPU test program replaces launchd as the init process (test entry `g` only).
 *
 * Ported from Ken-u/UniXNU-evb10 8ae5c74 patches/tools/evb10-userland-mounts.c.inc (BSD-2-Clause-Patent), the evb10-exec=1 part only,
 * with the code unchanged except names and the Data check:
 *   evb10_zalloc/zfree/inflate (inc:1696-1746), evb10_copy_setattrs/mkdir/ensure_dir (inc:229-275), evb10_write_bytes (inc:521-550),
 *   evb10_exec_prepare (inc:2092-2144), the exec-directory part of evb10_mmap_grant (inc:2146-2183), evb10_init_override (inc:2185-2197).
 * Changes: evb10_ -> hakios_gpu_; struct evb10_copy keeps only the three fields these functions use; "the Data volume is mounted" is
 * native_owner_data_status == 0 (UniXNU's owner Data mount on /private/var, which load_init_program runs before any init exec; on this
 * board it panics when it fails, so 0 is the only state seen here); the boot-arg is hakios-gpu-exec (evb10-exec); the log lines say
 * "hakios-gpu:"; prepare runs at most once (as evb10_userland_prepare). Not ported: the SystemOS union, the Data mount, the Data copy,
 * the preference files, the GPU addon and the ps table of evb10 (this kernel's UniXNU owner path does those, or they are not wanted).
 *
 * The files are the ones package/Mali carries (Mali.cpp kTestFiles from gpu_files.inc, scripts/build-gpu-test.sh: Mach-Os signed ad
 * hoc, whose cdhashes are in the OWNER module of the trust bundle); the first one is the init program. They are written to
 * /private/var/evb10 (the path the programs were built for: libtiny's install name, vk_test.c:112) of the Data volume on every boot with hakios-gpu-exec=1, inflated first when carried as a zlib stream, and the first exec attempt
 * of the init program is for the first file. When it is not there, cannot be written, or is not accepted by the exec, the usual list
 * of init programs follows and launchd starts as before. Without the boot-arg nothing here runs and mmap() is unchanged.
 *
 * HakiOS v28 (own glue, not from evb10): (1) a zlib-carried file is inflated straight into the file in pieces of 1 MiB
 * (hakios_gpu_write_inflated) instead of into one buffer of its whole size (evb10_inflate + evb10_write_bytes): the third file is now the
 * PanVK ICD, 18.8 MB raw, and a kalloc of that size is avoidable. evb10_inflate is gone (no caller). (2) reviewer review of v27,
 * recommendation 7: when the init exec of the test program failed and load_init_program moves to the next candidate, the second call of
 * hakios_gpu_init_override clears hakios_gpu_exec_ready, so the mmap grant is closed for launchd and everything after it.
 *
 * HakiOS v31 (plan notes/gpu/metal-stage-plan.md): the Metal plug-in of Ken-u/MaliMetal (NativeMaliMetal.bundle, PanVK beside it) arrives
 * as the payload's GPU addon and is put in place by UniXNU's own zzy-native-gpu-addon-mount.patch (boot-arg sheng-gpu-addon=1: the files to
 * /private/var/ngpu/addons/..., a read-only bindfs union of that directory over /System/Library/Extensions, during the owner Data mount).
 * The same MAC refusal as for /private/var/evb10 is expected for an executable mapping of its files, so, as UniXNU-evb10 8ae5c74
 * evb10_mmap_grant does for EVB10_ADDON_BUNDLE (evb10-userland-mounts.c.inc:2146-2183, "addon: mmap granted"), the grant below also covers
 * the bundle directory, only when that mount reached stage 3 (mounted) in this boot with every addon file in place (no failures). The
 * lower path /private/var/ngpu/addons/NativeMaliMetal.bundle/ is accepted as well, in case vn_getpath reports the bindfs vnode's backing
 * path (own addition). Code signing is unchanged: the plug-in's and the ICD's cdhashes are in the owner module of the trust bundle. Unlike
 * the exec directory this grant is not closed when the init program falls back to launchd (the render server is a child of launchd).
 * The state and the counters of the addon mount are printed once ("hakios-gpu: addon: ..."), with sheng-gpu-addon=1 only.
 *
 * HakiOS v33 (entry m: launchd's render server on the Metal plug-in): the render server's preferences of UniXNU-evb10 8ae5c74
 * evb10_gpu_prefs_write (evb10-userland-mounts.c.inc:1973-2059, BSD-2-Clause-Patent, default on there as evb10-gpu-prefs): backboardd.plist
 * with CAEnableDeepFramebuffer / CAEnableFramebufferCompression / CAEnableIOSurfaceCompression false for mobile and root, and the same keys
 * in .GlobalPreferences.plist when that file does not carry CAEnableDeepFramebuffer yet. Without them backboardd picks the deep 'b3a8'
 * framebuffer (two planes) once a Metal device renders, and GopFramebuffer's validateSwap takes plain BGRA only (evb10 gpu24). Ported with
 * evb10_file_has_text (inc:1980-2009) unchanged except names; evb10_copy_ensure_dir / evb10_seed_write become hakios_gpu_ensure_dir /
 * hakios_gpu_write_bytes (the same evb10 functions ported in v27). Gate (own): sheng-gpu-addon=1 and mali-metal=1 and launchd is the init
 * program (no hakios-gpu-exec), and the Data volume mounted; hakios-gpu-prefs=0 turns it off. The files persist on the Data volume.
 */
extern int mali_test_file(unsigned index, const char **name, const uint8_t **data, size_t *size, size_t *raw_size);
#include <libkern/zlib.h>

struct hakios_gpu_copy {
	proc_t p;
	user_addr_t scratch;
	vfs_context_t ctx;
};

struct hakios_gpu_attrs {
	mode_t mode;
	uid_t uid;
	gid_t gid;
};

/* The kernel's zlib is built without default allocators (NO_ZCFUNCS): a stream that has none calls a null pointer. */
static void *
hakios_gpu_zalloc(void *opaque, unsigned items, unsigned size)
{
	size_t n = (size_t)items * size + 16;
	uint64_t *p = kalloc_data(n, Z_WAITOK | Z_ZERO);

	(void)opaque;
	if (p == NULL) {
		return NULL;
	}
	p[0] = n;
	return p + 2;
}

static void
hakios_gpu_zfree(void *opaque, void *ptr)
{
	(void)opaque;
	if (ptr != NULL) {
		uint64_t *p = (uint64_t *)ptr - 2;

		kfree_data(p, (vm_size_t)p[0]);
	}
}

static int
hakios_gpu_setattrs(vnode_t vp, vfs_context_t ctx, const struct hakios_gpu_attrs *attrs, bool link)
{
	struct vnode_attr va;
	VATTR_INIT(&va);
	VATTR_SET(&va, va_uid, attrs->uid);
	VATTR_SET(&va, va_gid, attrs->gid);
	if (!link) {
		VATTR_SET(&va, va_mode, attrs->mode);
	}
	return vnode_setattr(vp, &va, ctx);
}

/* The scratch page of process 1: the path of mkdir(2) goes at 0xa00 (evb10's layout; the init exec writes its argv at 0 afterwards). */
static int
hakios_gpu_mkdir(struct hakios_gpu_copy *copy, const char *path, const struct hakios_gpu_attrs *attrs)
{
	struct mkdir_args request = {.path = copy->scratch + 0xa00, .mode = 0755};
	int32_t result = 0;
	int error = copyout(path, request.path, strlen(path) + 1);
	if (!error) {
		error = mkdir(copy->p, &request, &result);
	}
	if (error && error != EEXIST) {
		return error;
	}
	vnode_t vp = NULLVP;
	error = vnode_lookup(path, VNODE_LOOKUP_NOFOLLOW, &vp, copy->ctx);
	if (!error) {
		error = hakios_gpu_setattrs(vp, copy->ctx, attrs, false);
		vnode_put(vp);
	}
	return error;
}

static int
hakios_gpu_ensure_dir(struct hakios_gpu_copy *copy, const char *path, mode_t mode, uid_t uid, gid_t gid)
{
	vnode_t vp = NULLVP;
	if (!vnode_lookup(path, VNODE_LOOKUP_NOFOLLOW, &vp, copy->ctx)) {
		vnode_put(vp);
		return 0;
	}
	struct hakios_gpu_attrs attrs = {.mode = mode, .uid = uid, .gid = gid};
	return hakios_gpu_mkdir(copy, path, &attrs);
}

/* A file of exactly these bytes (O_TRUNC), written in pieces of at most 1 MiB, with this owner and mode, and on the disk before it returns. */
static int
hakios_gpu_write_bytes(struct hakios_gpu_copy *copy, const char *path, const void *data, size_t size, mode_t mode, uid_t uid, gid_t gid)
{
	vfs_context_t ctx = copy->ctx;
	vnode_t vp = NULLVP;
	int error = vnode_open(path, O_CREAT | O_TRUNC | FWRITE | O_NOFOLLOW, mode, 0, &vp, ctx);
	if (error) {
		return error;
	}
	for (size_t done = 0; !error && done < size;) {
		size_t piece = MIN(size - done, (size_t)(1024 * 1024));
		int resid = 0;
		error = vn_rdwr(UIO_WRITE, vp, (caddr_t)((uintptr_t)data + done), (int)piece, (off_t)done, UIO_SYSSPACE, IO_NOAUTH | IO_UNIT,
		    vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx));
		if (!error && resid) {
			error = EIO;
		}
		done += piece;
	}
	if (!error) {
		struct hakios_gpu_attrs attrs = {.mode = mode, .uid = uid, .gid = gid};
		error = hakios_gpu_setattrs(vp, ctx, &attrs, false);
	}
	if (!error) {
		error = VNOP_FSYNC(vp, MNT_WAIT, ctx);
	}
	int close_error = vnode_close(vp, FWRITE, ctx);
	return error ? error : close_error;
}

/*
 * HakiOS v28 (own glue): a file of exactly `raw` bytes inflated from a whole zlib stream, written as hakios_gpu_write_bytes writes (O_TRUNC,
 * pieces of at most 1 MiB, owner and mode, fsync), but through one 1 MiB buffer: the kernel never holds the whole inflated file. On a bad
 * stream (*zerr = zlib's code; Z_BUF_ERROR = it ended early, Z_DATA_ERROR = longer or shorter than raw) the result is EINVAL and the file
 * is left short (the caller then gives up on the whole set, as for any write error).
 */
#define HAKIOS_GPU_INFLATE_PIECE ((size_t)(1024 * 1024))
static int
hakios_gpu_write_inflated(struct hakios_gpu_copy *copy, const char *path, const unsigned char *source, size_t source_len, size_t raw,
    mode_t mode, uid_t uid, gid_t gid, int *zerr)
{
	vfs_context_t ctx = copy->ctx;
	vnode_t vp = NULLVP;
	unsigned char *piece;
	z_stream zs;
	size_t done = 0;
	int error, close_error;

	*zerr = Z_OK;
	if (source_len > UINT32_MAX) {   /* uInt avail_in: the stream goes in whole */
		*zerr = Z_DATA_ERROR;
		return EFBIG;
	}
	piece = kalloc_data(HAKIOS_GPU_INFLATE_PIECE, Z_WAITOK);
	if (piece == NULL) {
		*zerr = Z_MEM_ERROR;
		return ENOMEM;
	}
	bzero(&zs, sizeof(zs));
	zs.next_in = (Bytef *)(uintptr_t)source;
	zs.avail_in = (uInt)source_len;
	zs.zalloc = hakios_gpu_zalloc;
	zs.zfree = hakios_gpu_zfree;
	*zerr = inflateInit(&zs);
	if (*zerr != Z_OK) {
		kfree_data(piece, HAKIOS_GPU_INFLATE_PIECE);
		return EINVAL;
	}
	error = vnode_open(path, O_CREAT | O_TRUNC | FWRITE | O_NOFOLLOW, mode, 0, &vp, ctx);
	if (error) {
		(void)inflateEnd(&zs);
		kfree_data(piece, HAKIOS_GPU_INFLATE_PIECE);
		return error;
	}
	for (;;) {
		zs.next_out = piece;
		zs.avail_out = (uInt)HAKIOS_GPU_INFLATE_PIECE;
		/* avail_out is never 0 here, so anything but Z_OK / Z_STREAM_END (Z_BUF_ERROR included: the input ended early) is a bad stream. */
		*zerr = inflate(&zs, Z_NO_FLUSH);
		if (*zerr != Z_OK && *zerr != Z_STREAM_END) {
			error = EINVAL;
			break;
		}
		size_t have = HAKIOS_GPU_INFLATE_PIECE - zs.avail_out;
		if (have > raw - done) {
			*zerr = Z_DATA_ERROR;
			error = EINVAL;
			break;
		}
		if (have) {
			int resid = 0;
			error = vn_rdwr(UIO_WRITE, vp, (caddr_t)piece, (int)have, (off_t)done, UIO_SYSSPACE, IO_NOAUTH | IO_UNIT,
			    vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx));
			if (!error && resid) {
				error = EIO;
			}
			if (error) {
				break;
			}
			done += have;
		}
		if (*zerr == Z_STREAM_END) {
			*zerr = done == raw ? Z_OK : Z_DATA_ERROR;
			error = done == raw ? 0 : EINVAL;
			break;
		}
	}
	(void)inflateEnd(&zs);
	kfree_data(piece, HAKIOS_GPU_INFLATE_PIECE);
	if (!error) {
		struct hakios_gpu_attrs attrs = {.mode = mode, .uid = uid, .gid = gid};
		error = hakios_gpu_setattrs(vp, ctx, &attrs, false);
	}
	if (!error) {
		error = VNOP_FSYNC(vp, MNT_WAIT, ctx);
	}
	close_error = vnode_close(vp, FWRITE, ctx);
	return error ? error : close_error;
}

#define HAKIOS_GPU_EXEC_DIR "/private/var/evb10"
#define HAKIOS_GPU_EXEC_FILES 8
static char hakios_gpu_exec_init[96];
static volatile int hakios_gpu_exec_ready;
static volatile int hakios_gpu_exec_used;

static void
hakios_gpu_exec_files(proc_t p, user_addr_t scratch)
{
	struct hakios_gpu_copy copy = {.p = p, .scratch = scratch, .ctx = vfs_context_current()};
	int data_status = -1;

#if defined(XNU_OWNER_DATA_MOUNT) && XNU_OWNER_DATA_MOUNT
	data_status = native_owner_data_status;
#endif
	if (data_status != 0) {
		printf("hakios-gpu: exec: the Data volume is not mounted (status %d): launchd starts as usual\n", data_status);
		return;
	}
	int error = hakios_gpu_ensure_dir(&copy, HAKIOS_GPU_EXEC_DIR, 0755, 0, 0);
	for (unsigned i = 0; i < HAKIOS_GPU_EXEC_FILES && !error; i++) {
		const char *name = NULL;
		const uint8_t *data = NULL;
		size_t size = 0, raw = 0;
		char path[96];

		if (mali_test_file(i, &name, &data, &size, &raw) != 0 || !name || !data || !size) {
			if (i == 0) {
				printf("hakios-gpu: exec: the kernel carries no test program: launchd starts as usual\n");
				return;
			}
			break;
		}
		snprintf(path, sizeof(path), HAKIOS_GPU_EXEC_DIR "/%s", name);
		if (raw) {
			int zerr = Z_OK;

			error = hakios_gpu_write_inflated(&copy, path, data, size, raw, 0755, 0, 0, &zerr);
			if (zerr != Z_OK) {
				printf("hakios-gpu: exec: %s: inflate failed (zlib %d)\n", path, zerr);
			}
		} else {
			error = hakios_gpu_write_bytes(&copy, path, data, size, 0755, 0, 0);
		}
		printf("hakios-gpu: exec: %s written (%lu bytes%s): %d\n", path, (unsigned long)(raw ? raw : size), raw ? ", inflated" : "", error);
		if (i == 0) {
			strlcpy(hakios_gpu_exec_init, path, sizeof(hakios_gpu_exec_init));
		}
	}
	if (error) {
		printf("hakios-gpu: exec: directory or file error %d: launchd starts as usual\n", error);
	}
	hakios_gpu_exec_ready = error == 0;
}

/*
 * The platform side of the sandbox (or AMFI) refuses an executable mapping of any file of the Data volume, even one the owner's trust
 * module vouches for and exec accepts (evb10 xnu-probe/runs/gpu6: mmap(PROT_EXEC) of /private/var/evb10/gpu-test -> EPERM), so dyld
 * cannot load a library from there. The owner's directory is the exception, and only when hakios-gpu-exec=1 has filled it in this boot:
 * its files are the ones the kernel itself wrote from its own image, their cdhashes are in the owner module, and mmap()
 * (bsd/kern/kern_mman.c, the second hunk of this patch) calls this where the MAC policies said no.
 */
int hakios_gpu_mmap_grant(vnode_t vp);

/* v31: the Metal plug-in bundle of the GPU addon (see the header). Set once by hakios_gpu_exec_prepare, never cleared. */
#define HAKIOS_GPU_ADDON_BUNDLE "/System/Library/Extensions/NativeMaliMetal.bundle"
#define HAKIOS_GPU_ADDON_LOWER "/private/var/ngpu/addons/NativeMaliMetal.bundle"
extern volatile int native_gpu_addon_stage, native_gpu_addon_status, native_gpu_addon_files, native_gpu_addon_written;
extern volatile int native_gpu_addon_same, native_gpu_addon_failed, native_gpu_addon_error;
static volatile int hakios_gpu_addon_ready;

int
hakios_gpu_mmap_grant(vnode_t vp)
{
	int ok = 0;
	int length = MAXPATHLEN;
	char *path;

	if (!hakios_gpu_exec_ready && !hakios_gpu_addon_ready) {
		return 0;
	}
	path = kalloc_data(MAXPATHLEN, Z_WAITOK);
	if (path == NULL) {
		return 0;
	}
	if (vn_getpath(vp, path, &length) == 0) {
		if (hakios_gpu_exec_ready && strncmp(path, HAKIOS_GPU_EXEC_DIR "/", sizeof(HAKIOS_GPU_EXEC_DIR)) == 0) {
			ok = 1;
			printf("hakios-gpu: exec: mmap granted for %s\n", path);
		} else if (hakios_gpu_addon_ready && (strncmp(path, HAKIOS_GPU_ADDON_BUNDLE "/", sizeof(HAKIOS_GPU_ADDON_BUNDLE)) == 0 ||
		    strncmp(path, HAKIOS_GPU_ADDON_LOWER "/", sizeof(HAKIOS_GPU_ADDON_LOWER)) == 0)) {
			ok = 1;
			printf("hakios-gpu: addon: mmap granted for %s\n", path);
		}
	}
	kfree_data(path, MAXPATHLEN);
	return ok;
}

/* The path the first exec attempt really uses (called from load_init_program_at_path after hakios_gpu_exec_prepare). */
const char *hakios_gpu_init_override(const char *path);

const char *
hakios_gpu_init_override(const char *path)
{
	if (hakios_gpu_exec_ready && !hakios_gpu_exec_used) {
		hakios_gpu_exec_used = 1;
		printf("hakios-gpu: exec: the init program is %s (instead of %s)\n", hakios_gpu_exec_init, path);
		return hakios_gpu_exec_init;
	}
	if (hakios_gpu_exec_used && hakios_gpu_exec_ready) {
		/* HakiOS v28 (reviewer review of v27, recommendation 7): a second call means the exec of the test program failed and the usual
		 * list goes on (launchd): the mmap grant of the owner's directory closes for it and everything after it. */
		hakios_gpu_exec_ready = 0;
		printf("hakios-gpu: exec: %s was not run: mmap grant closed, init is %s\n", hakios_gpu_exec_init, path);
	}
	return path;
}

/*
 * v33: the render server's framebuffer preferences (see the header; UniXNU-evb10 8ae5c74 evb10-userland-mounts.c.inc:1973-2059).
 * The render server (backboardd) picks a wide-gamut "deep" framebuffer ('b3a8': a 10-bit colour plane plus an 8-bit alpha plane) and
 * compressed surfaces unless told not to, and the display path (GopFramebuffer's validateSwap) takes plain 8-bit BGRA only. The preferences
 * are read when the process starts, before any plugin code can run, so they are in the Data volume before launchd.
 */
#define HAKIOS_PL_HEAD "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" \
	"<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n" \
	"<plist version=\"1.0\">\n<dict>\n"
#define HAKIOS_PL_TAIL "</dict>\n</plist>\n"
#define HAKIOS_PL_FALSE(k) "\t<key>" k "</key>\n\t<false/>\n"

/* Whether the file (up to its first 64 KiB) holds this text: the keys of a property list, in either form, appear in it as they are. */
static int
hakios_gpu_file_has_text(vfs_context_t ctx, const char *path, const char *needle)
{
	vnode_t vp = NULLVP;
	struct vnode_attr va;
	int found = 0;

	if (vnode_open(path, FREAD | O_NOFOLLOW, 0, 0, &vp, ctx)) {
		return 0;
	}
	VATTR_INIT(&va);
	VATTR_WANTED(&va, va_data_size);
	if (!vnode_getattr(vp, &va, ctx) && va.va_data_size > 0) {
		size_t length = (size_t)MIN(va.va_data_size, (uint64_t)65536), needle_length = strlen(needle);
		uint8_t *buffer = kalloc_data(length, Z_WAITOK);
		int resid = 0;

		if (buffer) {
			if (!vn_rdwr(UIO_READ, vp, (caddr_t)buffer, (int)length, 0, UIO_SYSSPACE, IO_NOAUTH, vfs_context_ucred(ctx), &resid, vfs_context_proc(ctx))) {
				for (size_t at = 0; at + needle_length <= length - (size_t)resid && !found; ++at) {
					found = !memcmp(buffer + at, needle, needle_length);
				}
			}
			kfree_data(buffer, length);
		}
	}
	vnode_close(vp, FREAD, ctx);
	return found;
}

static void
hakios_gpu_prefs_write(proc_t p, user_addr_t scratch)
{
	static const struct {
		const char *dir;
		const char *library;
		uid_t uid;
		gid_t gid;
	} homes[] = {
		{"/private/var/mobile/Library/Preferences", "/private/var/mobile/Library", 501, 501},
		{"/private/var/root/Library/Preferences", "/private/var/root/Library", 0, 0},
	};
	static const char body[] = HAKIOS_PL_HEAD HAKIOS_PL_FALSE("CAEnableDeepFramebuffer") HAKIOS_PL_FALSE("CAEnableFramebufferCompression")
	    HAKIOS_PL_FALSE("CAEnableIOSurfaceCompression") HAKIOS_PL_TAIL;
	/* The global domain (the lookup of a process's own domain falls back to it; the sandbox may allow only that one): the OS image's file holds
	 * these two keys, so they are kept, and a file that already carries the key is left alone (cfprefsd may have rewritten it in binary form). */
	static const char global_body[] = HAKIOS_PL_HEAD "\t<key>AppleLanguages</key>\n\t<array>\n\t\t<string>en</string>\n\t</array>\n"
	    "\t<key>AppleLocale</key>\n\t<string>en_US</string>\n" HAKIOS_PL_FALSE("CAEnableDeepFramebuffer")
	    HAKIOS_PL_FALSE("CAEnableFramebufferCompression") HAKIOS_PL_FALSE("CAEnableIOSurfaceCompression") HAKIOS_PL_TAIL;
	struct hakios_gpu_copy copy = {.p = p, .scratch = scratch, .ctx = vfs_context_current()};
	int failures = 0, kept = 0, data_status = -1;

#if defined(XNU_OWNER_DATA_MOUNT) && XNU_OWNER_DATA_MOUNT
	data_status = native_owner_data_status;
#endif
	if (data_status != 0) {
		printf("hakios-gpu: prefs: the Data volume is not mounted (status %d): none written\n", data_status);
		return;
	}
	for (size_t i = 0; i < sizeof(homes) / sizeof(homes[0]); ++i) {
		char path[96];
		int error = hakios_gpu_ensure_dir(&copy, homes[i].library, 0755, homes[i].uid, homes[i].gid);

		if (!error) {
			error = hakios_gpu_ensure_dir(&copy, homes[i].dir, 0755, homes[i].uid, homes[i].gid);
		}
		if (!error) {
			snprintf(path, sizeof(path), "%s/backboardd.plist", homes[i].dir);
			error = hakios_gpu_write_bytes(&copy, path, body, strlen(body), 0600, homes[i].uid, homes[i].gid);
		}
		if (!error) {
			snprintf(path, sizeof(path), "%s/.GlobalPreferences.plist", homes[i].dir);
			if (!hakios_gpu_file_has_text(copy.ctx, path, "CAEnableDeepFramebuffer")) {
				error = hakios_gpu_write_bytes(&copy, path, global_body, strlen(global_body), 0644, homes[i].uid, homes[i].gid);
			} else {
				kept++;
			}
		}
		if (error) {
			printf("hakios-gpu: prefs: %s: %d\n", homes[i].dir, error);
			failures++;
		}
	}
	printf("hakios-gpu: prefs: backboardd.plist (deep framebuffer and compression off) for mobile and root: %d failure(s), "
	    "%d global file(s) already had the key\n", failures, kept);
}

int hakios_gpu_exec_prepare(proc_t p, user_addr_t scratch);

int
hakios_gpu_exec_prepare(proc_t p, user_addr_t scratch)
{
	static volatile int done = 0;
	int exec_arg = 0;

	/* The first exec attempt of the init program runs this; later attempts (the fallback list) do not. */
	if (done) {
		return 0;
	}
	done = 1;
	int addon_arg = 0;
	if (PE_parse_boot_argn("sheng-gpu-addon", &addon_arg, sizeof(addon_arg)) && addon_arg == 1) {
		/* v31: what UniXNU's native_gpu_addon_prepare did during the Data mount (it runs before this; it prints nothing itself).
		 * Mount stages: 1 source there, 2 arguments in place, 3 mounted, 4 a sealed entry (AGXMetalA10.bundle) visible through the
		 * union; its stage 5 looks for NativeAdrenoMetal.bundle/Info.plist, so stage 4 with status 2 (ENOENT) is the expected end here. */
		hakios_gpu_addon_ready = native_gpu_addon_stage >= 3 && native_gpu_addon_files > 0 && native_gpu_addon_failed == 0;
		printf("hakios-gpu: addon: %d files (written %d, unchanged %d, failed %d, last error %d), /System/Library/Extensions union stage %d "
		    "status %d: mmap grant for " HAKIOS_GPU_ADDON_BUNDLE " %s\n", native_gpu_addon_files, native_gpu_addon_written,
		    native_gpu_addon_same, native_gpu_addon_failed, native_gpu_addon_error, native_gpu_addon_stage, native_gpu_addon_status,
		    hakios_gpu_addon_ready ? "open" : "NOT open");
	}
	if (PE_parse_boot_argn("hakios-gpu-exec", &exec_arg, sizeof(exec_arg)) && exec_arg) {
		hakios_gpu_exec_files(p, scratch);
	} else if (addon_arg == 1) {
		/* v33: launchd is the init program and the Metal plug-in may serve its render server: its framebuffer preferences. */
		int metal_arg = 0, prefs_arg = 1;
		PE_parse_boot_argn("hakios-gpu-prefs", &prefs_arg, sizeof(prefs_arg));
		if (PE_parse_boot_argn("mali-metal", &metal_arg, sizeof(metal_arg)) && metal_arg && prefs_arg) {
			hakios_gpu_prefs_write(p, scratch);
		}
	}
	return 0;
}
#endif /* DEVELOPMENT || DEBUG */
