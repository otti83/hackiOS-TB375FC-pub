#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Make patches/xnu/hakios-gpu-exec.patch (HakiOS v27, plan notes/gpu/userland-test-port-plan.md S3).

Same method as Ken-u/UniXNU-evb10 8ae5c74 patches/tools/make-patches.py (BSD-2-Clause-Patent), whose anchors and hook texts are
reused with the names changed:
  bsd/kern/kern_exec.c  - in load_init_program_at_path after `assert(path);`: hakios_gpu_exec_prepare + hakios_gpu_init_override
                          (evb10-userland-mounts.patch hunk 1, without evb10_userland_prepare's mounts);
                        - before `load_return_to_errno`: tools/hakios-gpu-exec.c.inc (the ported evb10-exec code);
  bsd/kern/kern_mman.c  - after mac_file_check_mmap: hakios_gpu_mmap_grant (evb10-mmap-grant.patch, renamed).

  make-hakios-gpu-exec.py XNU_WORK

XNU_WORK is a .cache/xnu-work of a tb375fc build tree (all series applied, ours included or not: our insertions are taken out first by
reverse-applying the existing patch, as make-patches.py does). The patch comes after hakios-ramoops-console.patch in the series; its
kern_exec.c hunks do not touch that patch's context (load_init_program, the Data-mount lines).
"""
import difflib
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PATCH = HERE / 'xnu/hakios-gpu-exec.patch'

HOOK_ANCHOR = '\tassert(path);\n'
HOOK = '''\tassert(path);
#if DEVELOPMENT || DEBUG
\t{
\t\t/* HakiOS v27 (evb10-userland-mounts hook): hakios-gpu-exec=1 writes the owner's GPU test files to the Data volume, once. */
\t\textern int hakios_gpu_exec_prepare(proc_t, user_addr_t);
\t\t(void) hakios_gpu_exec_prepare(p, scratch_addr);
\t\t/* HakiOS v27: then the owner's test program is the first init program to try (launchd follows if it fails). */
\t\textern const char *hakios_gpu_init_override(const char *);
\t\tpath = hakios_gpu_init_override(path);
\t}
#endif
'''
FUNC_ANCHOR = '''
/*
 * load_return_to_errno
 *
'''
MMAN_ANCHOR = '''\t\t\terror = mac_file_check_mmap(vfs_context_ucred(ctx),
\t\t\t    fp->fp_glob, prot, flags, file_pos + pageoff,
\t\t\t    &maxprot);
'''
MMAN_HOOK = MMAN_ANCHOR + '''#if DEVELOPMENT || DEBUG
\t\t\tif (error != 0) {
\t\t\t\t/* HakiOS v27 (evb10-mmap-grant): the owner's directory of test programs and libraries (hakios-gpu-exec=1). */
\t\t\t\textern int hakios_gpu_mmap_grant(vnode_t);
\t\t\t\tif (hakios_gpu_mmap_grant(vp)) {
\t\t\t\t\terror = 0;
\t\t\t\t}
\t\t\t}
#endif
'''


FILES = ['bsd/kern/kern_exec.c', 'bsd/kern/kern_mman.c']


def pristine(tree):
    """The tree's files without our patch: reverse-apply the patch to copies if it is in, else the files as they are."""
    texts = {rel: (tree / rel).read_text() for rel in FILES}
    if not PATCH.exists():
        return texts
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for rel, text in texts.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
        probe = subprocess.run(['patch', '-R', '-p1', '--dry-run', '-s', '-d', str(work), '-i', str(PATCH)], capture_output=True, text=True)
        if probe.returncode != 0:
            return texts
        subprocess.run(['patch', '-R', '-p1', '-s', '-d', str(work), '-i', str(PATCH)], check=True, capture_output=True)
        return {rel: (work / rel).read_text() for rel in FILES}


def unified(relative, before, after):
    return ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='a/' + relative, tofile='b/' + relative, n=3))


def main():
    tree = Path(sys.argv[1])
    func = (HERE / 'tools/hakios-gpu-exec.c.inc').read_text()
    out = ''
    texts = pristine(tree)
    rel = 'bsd/kern/kern_exec.c'
    before = texts[rel]
    assert before.count(HOOK_ANCHOR) == 1, before.count(HOOK_ANCHOR)
    assert before.count(FUNC_ANCHOR) == 1, before.count(FUNC_ANCHOR)
    assert 'hakios_gpu' not in before
    after = before.replace(HOOK_ANCHOR, HOOK, 1).replace(FUNC_ANCHOR, '\n' + func + FUNC_ANCHOR, 1)
    out += unified(rel, before, after)
    rel = 'bsd/kern/kern_mman.c'
    before = texts[rel]
    assert before.count(MMAN_ANCHOR) == 1, before.count(MMAN_ANCHOR)
    assert 'hakios_gpu' not in before
    out += unified(rel, before, before.replace(MMAN_ANCHOR, MMAN_HOOK, 1))
    PATCH.write_text(out)
    print('wrote', PATCH)


if __name__ == '__main__':
    sys.exit(main())
