#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""HakiOS v19: the late display archive the kernel force-loads for CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y
(build-xnu-4k-baseline.sh: build/native-legacy-display/libNativeLegacyDisplay.late.a + build-report.json).

Reused, with provenance (docs/DRIVER_PROVENANCE.md):
  - UniXNU-sheng 9a69dc2 scripts/build-gop-legacy-display.py:24-104 (BSD-2-Clause-Patent): the generated
    OriginalLegacyFramebufferABI.h for GopFramebuffer e47c1b8. UniXNU-sirius ac0c900 scripts/build-native-legacy-display.py: the original-binding list for iPadOS 17.7.11 21H461 and the report format, unchanged in
    content. Its HID (ShengHidInput / SiriusHidProbe) part is left out: no touch driver on this board yet.
  - UniXNU-sirius ac0c900 scripts/data/mobile-graphics-legacy-abi.json (the audited 21H461 ABI), copied unchanged.
  - UniXNU GopFramebuffer e47c1b8 NativeLegacyDisplay.cpp + NativeGOPPresenter.cpp, AppleKeyStoreState 58e5461
    NativeKeyStoreEvents.cpp (components, unchanged).
  - kits/tb375fc/AksIdentity.cpp: native_aks_device_id copied from UniXNU-sheng 9a69dc2 package/KeyStoreProbe.cpp:67-80.
  - kits/tb375fc: LegacyDisplayProbe.cpp + KeyStoreProbe.cpp (sirius ac0c900, see their headers), BootWatchdogPolicy.c (sirius
    ac0c900, MIT, unchanged), LegacyDisplayStubs.c (own: hands the framebuffer from the HakiOS screen log to iOS).
Own: the late-initializer step is done on the assembly, as scripts/build-mt6897-ufs.py does (Ubuntu's llvm-objcopy 18 refuses
--globalize-symbol for Mach-O); compile commands come from the framework's build-sheng-source-drivers.py compile_command.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / 'kits/tb375fc'
OUT = ROOT / 'build/native-legacy-display'
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / 'kits/XnuPrelink'))
from native_prelink import macho  # noqa: E402


def helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = helper('tb375fc_compile', ROOT / 'scripts/build-sheng-source-drivers.py')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


abi_path = next(p for p in [ROOT / 'scripts/data/mobile-graphics-legacy-abi.json', KIT / 'scripts/data/mobile-graphics-legacy-abi.json',
                            ROOT / 'device/scripts/data/mobile-graphics-legacy-abi.json'] if p.exists())
abi = json.loads(abi_path.read_text())
methods = abi['methods']
pure_slots = abi.get('abstract_slots', [211, 213, 245, 246, 306, 307, 337, 338, 345])

# 1. OriginalLegacyFramebufferABI.h exactly as UniXNU-sheng 9a69dc2 scripts/build-gop-legacy-display.py:24-104 generates it
#    (the header GopFramebuffer e47c1b8 expects: OriginalLegacyStateRequest, kRequest*, NATIVE_LEGACY_LEAVES, slot 354).
header='''// SPDX-License-Identifier: BSD-2-Clause-Patent
// Opaque ABI storage for the exact original class, not source-level access
// to its private fields. The actual original metadata supplies its full
// Framebuffer/Service/IOService ancestry. Only qualified base prototypes may
// be called from source; opaque entries are original dispatch targets only.
#pragma once
#include <IOKit/IOService.h>
#include <libkern/libkern.h>
struct OriginalLegacySwapRequest;
// Original state request (skip/requested and skip/powered word pairs, then the changed flag) taken by the state setter.
struct OriginalLegacyStateRequest {uint32_t skipRequested,requested,skipPowered,powered;uint8_t changed;uint8_t pad[11];};
// Original field offsets: vsync client queue in the display; rectangles, layer masks (updated, disabled, background),
// options, dimensions and surfaces in a swap request.
static constexpr unsigned kLegacyVsyncClients=5592;
static constexpr unsigned kRequestRect0=17,kRequestRect1=81,kRequestMasks=792,kRequestOptions=804,kRequestDims=816,kRequestSurfaces=2624;
// Backend leaves: pure original slots the owned backend implements only as guards.
#define NATIVE_LEGACY_LEAVES(LEAF) LEAF(211) LEAF(245) LEAF(246) LEAF(306) LEAF(307) LEAF(338) LEAF(345)
class IOMobileFramebufferLegacy : public IOService {
 OSDeclareAbstractStructors(IOMobileFramebufferLegacy)
 unsigned char originalPrivate[0x18a0-sizeof(IOService)];
public:
 // Both fields are qualified by the complete original slot-249 getter.
 // This modifies this object's own mode state, never a vtable or executable.
 void installBootDimensions(uint32_t width,uint32_t height) {
  *reinterpret_cast<uint32_t *>(reinterpret_cast<unsigned char *>(this)+5808)=width;
  *reinterpret_cast<uint32_t *>(reinterpret_cast<unsigned char *>(this)+5812)=height;
 }
 const OriginalLegacySwapRequest *pendingSwapRequest() const {
  const OriginalLegacySwapRequest *request=nullptr;
  memcpy(&request,reinterpret_cast<const unsigned char *>(this)+5480,sizeof(request));return request;
 }
 // The real normal scanout backend removes its pending head before calling
 // slot 295. Slot 312 is a discard path (terminal state 8), not presentation.
 // The queue is a tail queue (head at +5480, tail pointer at +5488, each request's next at +2960 and previous-link at +2968): taking the head
 // moves the next request, if a client already queued one behind it (int-132: swap 3 arrived during swap 2's GPU copy and the old
 // single-entry form refused to retire swap 2, so every wait on it stayed busy), up to the head. The original queue's reference
 // moves to the current-swap slot for the original completion body.
 bool activateOnlyPendingSwap(const OriginalLegacySwapRequest *request) {
  auto self=reinterpret_cast<unsigned char *>(this);
  auto bytes=reinterpret_cast<const unsigned char *>(request);
  const void *current=nullptr,*head=nullptr,*tail=nullptr,*next=nullptr,*previous=nullptr;
  memcpy(&current,self+5472,8);memcpy(&head,self+5480,8);memcpy(&tail,self+5488,8);
  if(!request || current || head!=request)return false;
  memcpy(&next,bytes+2960,8);memcpy(&previous,bytes+2968,8);
  if(previous!=self+5480)return false;
  if(next) {
   const void *link=self+5480;
   memcpy(const_cast<unsigned char *>(reinterpret_cast<const unsigned char *>(next))+2968,&link,8);
  } else if(tail!=bytes+2960)return false;
  memcpy(self+5472,&request,8);
  if(next) {memcpy(self+5480,&next,8);}
  else {const void *empty=nullptr,*emptyTail=self+5480;memcpy(self+5480,&empty,8);memcpy(self+5488,&emptyTail,8);}
  return true;
 }
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 IOReturn setProperties(OSObject *) override;
 void systemWillShutdown(IOOptionBits) override;
 IOService *probe(IOService *,SInt32 *) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 IOWorkLoop *getWorkLoop() const override;
 IOReturn newUserClient(task_t,void *,UInt32,IOUserClient **) override;
 IOReturn setPowerState(unsigned long,IOService *) override;
'''
pure = pure_slots
for i in range(168,358):
    if i==184:header+=' virtual bool isMainDisplay();\n'
    elif i==188:header+=' virtual IOReturn getDotPitch(uint32_t *);\n'
    elif i==213:header+=' virtual IOReturn supportedFrameInfo(uint32_t,uint32_t *,char *,uint32_t *)=0;\n'
    elif i==249:header+=' virtual void getDisplayDimensions(uint32_t *,uint32_t *);\n'
    elif i==290:header+=' virtual void kickSwapQueue();\n'
    elif i==296:header+=' virtual bool validateSwap(const OriginalLegacySwapRequest *);\n'
    elif i==295:header+=' virtual void completeCurrentSwap();\n'
    elif i==337:header+=' virtual IOReturn collectCompletionReports(uint32_t,void *,uint32_t *,uint32_t)=0;\n'
    elif i==288:header+=' virtual bool startHardware();\n'
    elif i==354:header+=' virtual int applyStateRequest(OriginalLegacyStateRequest *,bool);\n'
    elif i==301:header+=' virtual bool getRefreshAttributes(uint64_t *,bool);\n'
    elif i in pure:header+=f' virtual __attribute__((noreturn)) void opaque{i}()=0;\n'
    else:header+=f' virtual __attribute__((deprecated("Unclassified ABI: never call from source"))) void opaque{i}();\n'
header+='};\nstatic_assert(sizeof(IOMobileFramebufferLegacy)==0x18a0,"Actual original instance extent");\n'
abi_header = OUT / 'OriginalLegacyFramebufferABI.h'
abi_header.write_text(header)


# 2. Compile records of the kernel just built (C++ IOKit, C BSD).
def record(rel):
    return json.loads((ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837' / rel).read_text().strip().rstrip(','))


cxx = record('iokit/DEVELOPMENT/IOPlatformExpert.cpo.json')
cc = record('bsd/DEVELOPMENT/bsd_init.o.json')
quiet = ['-Wno-unused-function', '-Wno-unused-variable', '-Wno-unused-const-variable', '-Wno-unknown-warning-option',
         '-Wno-missing-designated-field-initializers', '-Wno-overloaded-virtual', '-Wno-unused-command-line-argument',
         '-Wno-deprecated-declarations',
         '-Wno-unused-but-set-global']   # clang 24: the reused sirius probe keeps diagnostic globals it only writes
includes = ['-I', str(OUT), '-I', str(KIT), '-I', str(ROOT / 'drivers/GopFramebuffer'), '-I', str(ROOT / 'drivers/AppleKeyStoreState'),
            '-I', str(ROOT / '.cache/xnu-work/osfmk')]


def run(command, label, rec):
    result = subprocess.run(command, cwd=rec['directory'], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (OUT / (label + '.log')).write_text(result.stdout)
    if result.returncode:
        raise SystemExit(f'{label}:\n' + result.stdout[-6000:])


def make_late(asm, name):
    """scripts/build-mt6897-ufs.py make_late: drop the __mod_init_func entry (moved to a never-run section) and globalize
    __GLOBAL__sub_I_<file>, which the probe then calls itself between preModLoad and postModLoad."""
    text = asm.read_text()
    init = f'__GLOBAL__sub_I_{name}'
    out, moved = [], 0
    for line in text.splitlines():
        if line.strip().startswith('.section') and '__mod_init_func' in line:
            line = '\t.section\t__DATA,__tb375fc_late'
            moved += 1
        out.append(line)
    if moved != 1 or f'{init}:' not in text:
        raise SystemExit(f'{asm.name}: expected exactly one __mod_init_func entry and {init}')
    asm.write_text(f'\t.globl\t{init}\n' + '\n'.join(out) + '\n')


def compile_object(src, rec, late=False, extra=()):
    obj = OUT / (src.stem + ('.late.o' if late else '.o'))
    flags = quiet + list(extra)
    if not late:
        cmd = build.compile_command(rec, src, obj, includes, flags)
        (OUT / (src.stem + '.command.json')).write_text(json.dumps(cmd, indent=2))
        run(cmd, src.stem, rec)
        return obj
    asm = OUT / (src.stem + '.s')
    cmd = build.compile_command(rec, src, asm, includes, flags) + ['-S']
    (OUT / (src.stem + '.command.json')).write_text(json.dumps(cmd, indent=2))
    run(cmd, src.stem, rec)
    make_late(asm, src.name)
    assemble = build.compile_command(rec, src, obj, includes, flags)
    assemble = [a for i, a in enumerate(assemble) if a != '-x' and not (i and assemble[i - 1] == '-x')]
    assemble = [x for a in assemble for x in (['-x', 'assembler', str(asm)] if a == str(src) else [a])]
    run(assemble, src.stem + '.as', rec)
    return obj


disp_src = ROOT / 'drivers/GopFramebuffer/NativeLegacyDisplay.cpp'
pres_src = ROOT / 'drivers/GopFramebuffer/NativeGOPPresenter.cpp'
keyevents_src = ROOT / 'drivers/AppleKeyStoreState/NativeKeyStoreEvents.cpp'
probe_src = KIT / 'LegacyDisplayProbe.cpp'
keystore_src = KIT / 'KeyStoreProbe.cpp'
stubs_src = KIT / 'LegacyDisplayStubs.c'
policy_src = KIT / 'BootWatchdogPolicy.c'
aks_src = KIT / 'AksIdentity.cpp'
touch_src = KIT / 'Tb375fcTouchDiag.cpp'   # v23t: touch stage 0+1 diagnostics (own glue; NvtProtocol read sequence of ShengNovatekTouch 3b44b1b7)
gpu_src = KIT / 'Mt6897GpuPower.cpp'   # v24: GPU power-on through GPUEB (own MT6897 glue, notes/gpu/gpueb-ipi-wire.md)
backlight_src = KIT / 'Tb375fcBacklight.cpp'   # backlight branch: disp_pwm0 duty, AppleARMBacklight service (UniXNU-sheng AppleARMBacklight.cpp shape)
btprobe_src = KIT / 'Mt6897BtProbe.cpp'   # v111: BT bring-up probe (hbt=<mask>)
btdrv_src = KIT / 'Mt6897BtDrv.cpp'       # btk: persistent BT controller + Broadcom-VSC filter (hbtd=<bits>), from the v111b probe
btsk_src = KIT / 'HakiosBtTransport.c'    # btk: UART.SK kern_control + kpipe (QcaBluetooth qbt_transport.c, APSL-2.0)
btsvc_src = KIT / 'HakiosBluetooth.cpp'   # btk: IOService "bluetooth" (xnu-kernel-mtk-helio HakiosBluetooth.cpp, MIT), late
wififw_src = KIT / 'Mt6897WifiFw.cpp'   # v108: Wi-Fi firmware start (hwf=<mask>)
connsys_src = KIT / 'Mt6897ConnsysProbe.cpp'   # v107: CONNSYS power-on probe (hcs=<mask>)
wlandrv_src = KIT / 'Mt6897WifiDrv.cpp'     # a80211: persistent Wi-Fi station behind hakios_sta (hwlan=<bits>)
sta_src = KIT / 'HakiosSta.c'               # a80211: station boundary (xnu-kernel-mtk-helio fa0e15f hakios_sta.c, MIT)
net_src = KIT / 'HakiosNet.c'               # a80211: en0 (xnu-kernel-mtk-helio fa0e15f hakios_net.c, MIT)
a80211_src = KIT / 'HakiosApple80211.c'     # a80211: SIOCGA80211/SIOCSA80211 for 21H461
wlan_src = KIT / 'HakiosWLAN.cpp'           # a80211: IO80211Controller / IO80211Interface / IONetworkStack, /chosen MAC
basics_src = KIT / 'Tb375fcBasicsDiag.cpp'   # v104: read-only basics diagnostics (hbd=<mask>)
battery_src = KIT / 'Tb375fcBattery.cpp'   # v22: the fixed power source (UniXNU-sheng 9a69dc2 ShengBattery.cpp + BatteryProbe.cpp)

disp_late = compile_object(disp_src, cxx, late=True)
pres_late = compile_object(pres_src, cxx, late=True)
keyevents_late = compile_object(keyevents_src, cxx, late=True)
probe_obj = compile_object(probe_src, cxx)
keystore_obj = compile_object(keystore_src, cxx)
stubs_obj = compile_object(stubs_src, cc)
policy_obj = compile_object(policy_src, cc)
aks_obj = compile_object(aks_src, cxx)
battery_late = compile_object(battery_src, cxx, late=True)
basics_obj = compile_object(basics_src, cxx)
connsys_obj = compile_object(connsys_src, cxx)
wififw_obj = None
wlandrv_obj = compile_object(wlandrv_src, cxx)
sta_obj = compile_object(sta_src, cc)
net_obj = compile_object(net_src, cc)
a80211_obj = compile_object(a80211_src, cc)
wlan_late = compile_object(wlan_src, cxx, late=True)
btprobe_obj = None   # v114b: the probes are not built or linked (stubs: HakiosProbeStubs.c)
stubs114_src = KIT / 'HakiosProbeStubs.c'
stubs114_obj = compile_object(stubs114_src, cc)
btdrv_obj = compile_object(btdrv_src, cxx)
btsk_obj = compile_object(btsk_src, cc)                  # BSD record: skywalk / kern_control / sysctl headers
btsvc_late = compile_object(btsvc_src, cxx, late=True)   # metaclass registered by HakiosBluetoothNode()
# btk: optional private BD address (6 raw bytes MSB first, or text 'AA:BB:CC:DD:EE:FF') from a local file outside Git;
# without it the object is empty and Mt6897BtDrv.cpp uses the Wi-Fi MAC + 1. Its bytes are never printed or recorded.
_bta_path = Path('/root/stage2/private/bt-addr.bin')
_bta = _bta_path.read_bytes() if _bta_path.is_file() else b''
if len(_bta) >= 17 and _bta[2:3] == b':':
    _bta = bytes(int(x, 16) for x in _bta[:17].decode().split(':'))
if len(_bta) != 6:
    _bta = b''
_bta_src = OUT / 'HakiosBtAddr.c'
_bta_src.write_text('#include <stdint.h>\nconst uint8_t hakios_bt_addr[6] = {%s};\nconst uint32_t hakios_bt_addr_len = %d;\n' %
                    (','.join(str(b) for b in _bta) or '0', len(_bta)))
btaddr_obj = compile_object(_bta_src, cc)
print('bt address: %s' % ('private file linked' if _bta else 'absent (Wi-Fi MAC + 1 at run time)'))
# v108: the device's Wi-Fi calibration data (nvdata /APCFG/APRDEB/WIFI, holds the MAC) is linked from a private local file outside Git;
# without it the object is empty and the firmware stage refuses the PHY action. Its bytes and hash are never printed or recorded.
_nv_path = Path('/root/stage2/private/wifi-nvram.bin')
_nv = _nv_path.read_bytes() if _nv_path.is_file() else b''
_nv_src = OUT / 'HakiosWifiNvram.c'
_nv_src.write_text('#include <stdint.h>\nconst uint8_t hakios_wifi_nvram[%d] = {%s};\nconst uint32_t hakios_wifi_nvram_len = %d;\n' %
                   (max(len(_nv), 1), ','.join(str(b) for b in _nv) or '0', len(_nv)))
nvram_obj = compile_object(_nv_src, cc)
# v110: the Wi-Fi test credentials (SSID, PMK, country) from a private local file outside Git (scripts/gen-wifi-cred.py; the
# passphrase is not linked); the WPA2 handshake arithmetic hakios_wpa (MIT, xnu-kernel-mtk-helio).
_cred_src = OUT / 'HakiosWifiCred.c'
import subprocess as _sp
_gen = next(p for p in (ROOT / 'scripts' / 'gen-wifi-cred.py', Path('/root/stage2/device-tb375fc-17/scripts/gen-wifi-cred.py')) if p.exists())
_sp.run([sys.executable, str(_gen), '/root/stage2/private/wifi-test.conf', str(_cred_src)], check=True)
cred_obj = compile_object(_cred_src, cc)
wpa_src = KIT / 'HakiosWpa.c'
wpa_obj = compile_object(wpa_src, cc)
print('wifi nvram: %s' % ('linked (%d bytes)' % len(_nv) if _nv else 'absent'))
backlight_late = compile_object(backlight_src, cxx, late=True)
touch_obj = compile_object(touch_src, cxx)
gpu_obj = compile_object(gpu_src, cxx)

# v26: the GPU driver. Ken-u/Mali 7167b67 Mali.cpp + mali_uapi.h (BSD-2-Clause-Patent) are kept unchanged in package/Mali/;
# package/Mali/patch_mali_mt6897.py (HakiOS patch 1: GPU base, power through Mt6897GpuPower, no RK3588 NoC reads, 64 MiB pool)
# writes the patched copy into OUT/mali/ next to the generated firmware include (gen-mali-firmware.py: the device's
# /vendor/firmware/mali_csffw.bin, sha256-pinned, outside Git, never committed).
mali_dir = OUT / 'mali'
mali_dir.mkdir(exist_ok=True)
for step in (['python3', str(KIT / 'Mali/patch_mali_mt6897.py'), str(KIT / 'Mali/Mali.cpp'), str(mali_dir / 'Mali.cpp')],
             ['python3', str(Path(__file__).resolve().parent / 'gen-mali-firmware.py'), str(mali_dir / 'mali_csffw.inc')]):
    r = subprocess.run(step, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(r.stdout, end='')
    if r.returncode:
        raise SystemExit('mali step failed: ' + ' '.join(step))
shutil.copyfile(KIT / 'Mali/mali_uapi.h', mali_dir / 'mali_uapi.h')
# v27: the owner's GPU test files (scripts/build-gpu-test.sh -> /root/stage2/gpu-test-out/gpu_files.inc, outside Git: our own signed
# Mach-Os as byte arrays). Mali.cpp picks it up with __has_include("gpu_files.inc") (Ken-u/Mali 7167b67 kTestFiles / mali_test_file);
# the kernel writes them to the Data volume only with hakios-gpu-exec=1 (patches/xnu/hakios-gpu-exec.patch). Without the file the
# copy is removed, so the kernel carries no test files (as v26). Its sha256 joins the report's source list (absolute path), so the
# kernel link refuses an archive built from another gpu_files.inc.
GPU_FILES_INC = Path('/root/stage2/gpu-test-out/gpu_files.inc')
(mali_dir / 'gpu_files.inc').unlink(missing_ok=True)
if GPU_FILES_INC.exists():
    shutil.copyfile(GPU_FILES_INC, mali_dir / 'gpu_files.inc')
    print(f'mali test files: {GPU_FILES_INC} sha256 {sha(GPU_FILES_INC)}')
else:
    print('mali test files: none (no gpu_files.inc)')
mali_obj = compile_object(mali_dir / 'Mali.cpp', cxx, extra=('-Wno-unused-function', '-Wno-unused-variable', '-Wno-unused-const-variable'))

# v23w: the NT36532 host download. UniXNU ShengNovatekTouch 3b44b1b NvtProtocol.c/.h (Apache-2.0) copied unchanged into the kit,
# and the firmware object generated from a file outside Git (gen-touch-firmware.py next to this script: pinned sha256; the
# generated NvtFirmware.c holds vendor bytes and stays in OUT, never committed).
nvt_src = KIT / 'NvtProtocol.c'
nvt_obj = compile_object(nvt_src, cc)
fw_gen = subprocess.run(['python3', str(Path(__file__).resolve().parent / 'gen-touch-firmware.py'), str(OUT)], text=True,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
print(fw_gen.stdout, end='')
if fw_gen.returncode:
    raise SystemExit('gen-touch-firmware.py failed')
fw_obj = compile_object(OUT / 'NvtFirmware.c', cc)
fw_sha = next((l.split()[-1] for l in fw_gen.stdout.splitlines() if l.startswith('touch firmware object')), '-')

# v23u: the touch screen for iOS. ShengHidInput 71a40e76 NativeHidInput.cpp (copied unchanged into the kit) compiled late, with its
# original IOHIDDevice bindings, as UniXNU-sirius ac0c900 scripts/build-sheng-hid-input.py does (same generated header, same owned-slot
# and binding checks; the recorded ABI scripts/data/hid-device-abi.json is sirius's, checked against THIS kernel by
# tests/hid_abi_check.py), with this script's assembly-level late step instead of llvm-objcopy and the clang assembler instead of
# xcrun. SiriusHidProbe.cpp (sirius ac0c900, one local gate change) publishes the device.
hid_abi_path = next(p for p in [ROOT / 'scripts/data/hid-device-abi.json', KIT / 'scripts/data/hid-device-abi.json',
                                ROOT / 'device/scripts/data/hid-device-abi.json'] if p.exists())
hid_abi = json.loads(hid_abi_path.read_text())
hid_methods = [int(value, 16) for value in hid_abi['methods']]
if len(hid_methods) != 207 or hid_abi['instance_bytes'] != 208:
    raise SystemExit('unexpected recorded IOHIDDevice ABI')
hid_vptr = int(hid_abi['vptr'], 16)
hid_header = """// Generated from the recorded original IOHIDDevice ABI (scripts/data/hid-device-abi.json); opaque private storage only.
#pragma once
#include <IOKit/IOService.h>
#include <IOKit/IOMemoryDescriptor.h>
class IOHIDDevice : public IOService {
 OSDeclareAbstractStructors(IOHIDDevice)
 unsigned char originalPrivate[0xd0-sizeof(IOService)];
public:
 using IOService::setProperty;
 IOReturn Dispatch(IORPC) override;
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 bool setProperty(const OSSymbol *,OSObject *) override;
 bool willTerminate(IOService *,IOOptionBits) override;
 IOReturn configureReport(IOReportChannelList *,IOReportConfigureAction,void *,void *) override;
 IOReturn updateReport(IOReportChannelList *,IOReportUpdateAction,void *,void *) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 bool handleOpen(IOService *,IOOptionBits,void *) override;
 void handleClose(IOService *,IOOptionBits) override;
 bool handleIsOpen(const IOService *) const override;
 bool matchPropertyTable(OSDictionary *,SInt32 *) override;
 IOReturn message(UInt32,IOService *,void *) override;
 IOReturn newUserClient(task_t,void *,UInt32,OSDictionary *,IOUserClient **) override;
"""
for i in range(168, 207):
    if i == 171:
        hid_header += ' virtual OSString *newTransportString() const;\n'
    elif i == 173:
        hid_header += ' virtual OSString *newProductString() const;\n'
    elif i == 180:
        hid_header += ' virtual IOReturn newReportDescriptor(IOMemoryDescriptor **) const=0;\n'
    elif i == 181:
        hid_header += ' virtual IOReturn handleReport(IOMemoryDescriptor *,unsigned,IOOptionBits);\n'
    else:
        hid_header += f' virtual __attribute__((deprecated("Unqualified prototype: never call from source"))) void opaque{i}();\n'
hid_header += '};\nstatic_assert(sizeof(IOHIDDevice)==0xd0,"Original device instance size");\n'
(OUT / 'OriginalHidDeviceABI.h').write_text(hid_header)
hid_src = KIT / 'NativeHidInput.cpp'
hid_probe_src = KIT / 'SiriusHidProbe.cpp'
hid_late = compile_object(hid_src, cxx, late=True, extra=['-Wno-unused-parameter', '-Wno-c99-designator', '-Wno-reorder-init-list',
                                                          '-Wno-deprecated-enum-enum-conversion', '-Wno-unnecessary-virtual-specifier'])
hid_probe_obj = compile_object(hid_probe_src, cxx)
hraw = hid_late.read_bytes()
himage = macho(hraw)
hst = next(p for c, p, _ in himage['commands'] if c == 2)
hsy, hcount, hstrings, _ = struct.unpack_from('<4I', hraw, hst + 8)
hsymbols = []
for i in range(hcount):
    ix, kind, section, _, va = struct.unpack_from('<IBBHQ', hraw, hsy + i * 16)
    hsymbols.append((hraw[hstrings + ix:hraw.index(b'\0', hstrings + ix)].decode(), va, kind))
hvt = next(va for name, va, _ in hsymbols if name == '__ZTV14NativeHidInput')
hrel = {}
for segment in himage['segments']:
    for sec in segment['sections']:
        if sec['va'] <= hvt < sec['va'] + sec['size']:
            ro, rc = struct.unpack_from('<2I', hraw, sec['command_offset'] + 56)
            for i in range(rc):
                offset, bits = struct.unpack_from('<2I', hraw, ro + i * 8)
                if bits >> 27 & 1 and bits >> 28 == 0 and bits >> 25 & 3 == 3:
                    hrel[sec['va'] + offset] = hsymbols[bits & 0xffffff][0]
hcompiled = [hrel.get(hvt + 16 + i * 8) for i in range(207)]
if not all(hcompiled) or hvt + 16 + 207 * 8 in hrel:
    raise SystemExit('NativeHidInput: the compiled vtable is not exactly 207 slots')
hid_bindings = {
    '__ZN11IOHIDDeviceC2EPK11OSMetaClass': int(hid_abi['constructor'], 16),
    '__ZN11IOHIDDeviceD2Ev': int(hid_abi['destructor'], 16),
    '__ZN11IOHIDDevice10gMetaClassE': int(hid_abi['metaclass'], 16),
    '__ZTV11IOHIDDevice': hid_vptr - 16,
}
hid_owned = []
for i, name in enumerate(hcompiled):
    if name.startswith(('__ZN14NativeHidInput', '__ZNK14NativeHidInput')):
        hid_owned.append(i)
    elif '11IOHIDDevice' in name:
        hid_bindings[name] = hid_methods[i]
if hid_owned != [0, 1, 7, 14, 86, 87, 111, 171, 173, 180]:
    raise SystemExit(f'NativeHidInput: unexpected overrides {hid_owned}')
hid_undefined = {name for name, _, kind in hsymbols if kind == 1 and '11IOHIDDevice' in name}
if not hid_undefined <= set(hid_bindings):
    raise SystemExit(f'NativeHidInput: unbound IOHIDDevice imports {sorted(hid_undefined - set(hid_bindings))}')
hid_asm = OUT / 'hid-original-bindings.S'
hid_asm.write_text(''.join(f'.globl {name}\n.set {name}, {address:#x}\n' for name, address in sorted(hid_bindings.items())))
hid_bindings_obj = OUT / 'hid-original-bindings.o'
subprocess.run([cxx['arguments'][0], '-target', 'arm64-apple-ios17.0', '-c', str(hid_asm), '-o', str(hid_bindings_obj)], check=True)
(OUT / 'hid-abi-audit.json').write_text(json.dumps({'owned_slots': hid_owned, 'bindings': {k: hex(v) for k, v in hid_bindings.items()}},
                                                   indent=2) + '\n')

# 3. The original bindings (sirius list), from the compiled NativeLegacyDisplay vtable relocations.
raw = disp_late.read_bytes()
image = macho(raw)
st = next(p for c, p, _ in image['commands'] if c == 2)
sy, count, strings, _ = struct.unpack_from('<4I', raw, st + 8)
symbols = []
for i in range(count):
    ix, kind, section, _, va = struct.unpack_from('<IBBHQ', raw, sy + i * 16)
    symbols.append((raw[strings + ix:raw.index(b'\0', strings + ix)].decode(), va, kind))
vtable = next(va for name, va, _ in symbols if name == '__ZTV19NativeLegacyDisplay')
relocations = {}
for segment in image['segments']:
    for sec in segment['sections']:
        if sec['va'] <= vtable < sec['va'] + sec['size']:
            ro, rc = struct.unpack_from('<2I', raw, sec['command_offset'] + 56)
            for i in range(rc):
                offset, bits = struct.unpack_from('<2I', raw, ro + i * 8)
                if bits >> 27 & 1 and bits >> 28 == 0 and bits >> 25 & 3 == 3:
                    relocations[sec['va'] + offset] = symbols[bits & 0xffffff][0]
compiled = [relocations.get(vtable + 16 + i * 8) for i in range(358)]
bindings = {
    '__ZN25IOMobileFramebufferLegacy10gMetaClassE': 0xfffffff006b35940,
    '__ZN25IOMobileFramebufferLegacyC2EPK11OSMetaClass': 0xfffffff0057865cc,
    '__ZN25IOMobileFramebufferLegacyD2Ev': 0xfffffff005786618,
    '__ZTV25IOMobileFramebufferLegacy': int(abi['legacy_vptr'], 16) - 16,
    '_native_legacy_set_refresh_properties': 0xfffffff00579ebb8,
    '_native_legacy_surface_allocation': 0xfffffff004b9ebfc,
    '_native_legacy_surface_descriptor': 0xfffffff004b9ead0,
    '_native_legacy_surface_format': 0xfffffff004b9ebac,
    '_native_legacy_surface_height': 0xfffffff004b9ebc4,
    '_native_legacy_surface_planes': 0xfffffff004b9ebf4,
    '_native_legacy_surface_stride': 0xfffffff004b9ebd4,
    '_native_legacy_surface_width': 0xfffffff004b9ebbc,
    '_native_legacy_vsync_notify': 0xfffffff005796720,
}
for i, name in enumerate(compiled):
    if name and ('25IOMobileFramebufferLegacy' in name or name.startswith('__ZN25IOMFB')):
        bindings[name] = int(methods[i]['address'], 16)
undefined = sorted(n for n, _, k in symbols if k == 1 and 'IOMobileFramebufferLegacy' in n)
missing = [n for n in undefined if n not in bindings]
if missing:
    raise SystemExit('unbound original-class imports: ' + ', '.join(missing))
asm_file = OUT / 'original-bindings.S'
asm_file.write_text(''.join(f'.globl {name}\n.set {name}, {addr:#x}\n' for name, addr in sorted(bindings.items())))
bindings_obj = OUT / 'original-bindings.o'
compiler = cxx['arguments'][0]
subprocess.run([compiler, '-target', 'arm64-apple-ios17.0', '-c', str(asm_file), '-o', str(bindings_obj)], check=True)

# 4. Archive.
ar = ['xcrun', 'ar'] if shutil.which('xcrun') else [shutil.which('llvm-ar') or 'ar']
archive = OUT / 'libNativeLegacyDisplay.late.a'
archive.unlink(missing_ok=True)
objects = [disp_late, pres_late, bindings_obj, probe_obj, stubs_obj, keystore_obj, keyevents_late, policy_obj, aks_obj, battery_late, basics_obj, connsys_obj, stubs114_obj, nvram_obj, cred_obj, wpa_obj, backlight_late, touch_obj, gpu_obj, mali_obj, nvt_obj, fw_obj, hid_late, hid_bindings_obj, hid_probe_obj,
           wlandrv_obj, sta_obj, net_obj, a80211_obj, wlan_late, btdrv_obj, btsk_obj, btsvc_late, btaddr_obj]
subprocess.run([*ar, 'rcs', str(archive), *map(str, objects)], check=True)

# 5. Report, checked by build-xnu-4k-baseline.sh before linking (archive and every source hash).
sources = [disp_src, ROOT / 'drivers/GopFramebuffer/NativeLegacyRequest.h', pres_src, ROOT / 'drivers/GopFramebuffer/NativeGOPWire.h',
           probe_src, stubs_src, keystore_src, keyevents_src, policy_src, aks_src, battery_src, basics_src, connsys_src, stubs114_src, wpa_src, KIT / 'hakios_wpa.h', backlight_src, touch_src, gpu_src, KIT / 'Mali/Mali.cpp', KIT / 'Mali/patch_mali_mt6897.py', nvt_src, KIT / 'NvtProtocol.h', hid_src, hid_probe_src, hid_abi_path,
           wlandrv_src, sta_src, net_src, a80211_src, wlan_src, KIT / 'hakios_sta.h', KIT / 'hakios_net.h', KIT / 'hakios_wlan.h',
           btdrv_src, btsk_src, btsvc_src, KIT / 'hakios_bt.h']
report = {
    'source_sha256': {**{str(p.relative_to(ROOT)): sha(p) for p in sources},
                      **({str(GPU_FILES_INC): sha(GPU_FILES_INC)} if (mali_dir / 'gpu_files.inc').exists() else {})},
    'abi_json_sha256': sha(abi_path),
    'touch_firmware_sha256_prefix': fw_sha,
    'generated_abi_sha256': sha(abi_header),
    'late_object_sha256': sha(disp_late),
    'archive_sha256': sha(archive),
    'bindings': {name: hex(addr) for name, addr in bindings.items()},
    'virtual_entries': 358,
    'original_instructions_modified': False,
    'reused': {'UniXNU-sirius': 'ac0c900 (scripts/build-native-legacy-display.py, scripts/data/mobile-graphics-legacy-abi.json, '
               'package/LegacyDisplayProbe.cpp, KeyStoreProbe.cpp, BootWatchdogPolicy.c)', 'GopFramebuffer': 'e47c1b8',
               'AppleKeyStoreState': '58e5461'},
}
(OUT / 'build-report.json').write_text(json.dumps(report, indent=2) + '\n')
print(f'PASS: {archive} ({archive.stat().st_size} bytes, {len(bindings)} bindings)')
