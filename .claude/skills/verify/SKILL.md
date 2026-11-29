---
name: verify
description: Verify PGenerator+ changes on the real Pi 4 at the HDMI output - build the renderer in the pgen-build VM, deploy safely, drive patterns over the Calman port, port 85 and the WebUI API, and read back scanout pixels, CSC registers, the rgb quant range property and the AVI, DRM and Dolby Vision infoframes. Use after renderer, daemon, drm_override or vc4 changes.
---

# Verify PGenerator+ on the Pi

The surface is the HDMI signal of the Pi 4 at `192.168.1.235` (LG TV attached).
Evidence = what the Pi scans out and signals, not unit tests.
This proves the signal only. The local robustness pass (invalid input,
failing safeguards, repro against the old code; CLAUDE.md "Verify after a
change") is separate and still needed. Dolby Vision: read
`.claude/reference/dolby-vision.md` before you change or judge a DV line here.

## Ground rules (from the user)

All Pi access goes through the `pi` skill: `P=.claude/skills/pi/scripts/pgen-pi`
(busy check, ssh/scp, snapshot/restore, deploy, restart, reboot; the guard
hook refuses raw ssh). Read `.claude/skills/pi/SKILL.md` first.

- Before any probe, restart or reboot: `$P busy` as its own step (FREE counts
  10 min for the hook). BUSY: read the reason lines; a real session (Calman
  VM 192.168.1.6 on 2101, classic on 2100, ColourSpace/PiTPG on 85) -> stop
  and ask. Our own probes (127.0.0.1, the Mac) do not count.
- Reboot, push, release: only with the user's explicit OK (the hook asks).
- Never POST `{}` or dummy bodies. Partial `/api/config` bodies
  (`{"max_bpc":"10"}`) are fine; the handler only touches given keys.
- `$P snapshot` before the first change, `$P restore` at the end.
- TV tests use a dim window (20 IRE / 10 %), not full white.

## Handle

```sh
P=.claude/skills/pi/scripts/pgen-pi
$P status        # "renderer:" empty = no renderer (TV off, see below)
$P probes        # pgprobe.py, fbprobe, pitpgprobe.py -> /tmp ($P reboot copies them again)
```

### TV off: virtual output

`$P status` shows no renderer and `/sys/class/drm/card1-HDMI-A-1/status` says
`disconnected` while the LG is off. Drive the output without it (proves what
the Pi sends, not a picture; say so in reports). After `$P busy` and
`$P snapshot`:

```sh
$P scp "$(git rev-parse --path-format=absolute --git-common-dir)/../t/data/edid/lg-pi-tv-hdmi.bin" /tmp/   # the LG's EDID, md5 c3b85bc0; t/ is only in the main checkout
$P ssh 'dd if=/tmp/lg-pi-tv-hdmi.bin of=/sys/kernel/debug/dri/1/HDMI-A-1/edid_override bs=256 count=1; echo on > /sys/class/drm/card1-HDMI-A-1/status; sleep 25; md5sum < /sys/class/drm/card1-HDMI-A-1/edid; wc -l < /sys/class/drm/card1-HDMI-A-1/modes; pidof PGeneratord'
```

Expect md5 `c3b85bc0…`, 48 modes and a renderer pid. Write the EDID before
forcing the connector on (without one the renderer crashes on mode switches).
A daemon restart (`$P restart`, a deploy) resets the override: write it again.
Undo after `$P restore`: `echo detect > …/status; printf reset > …/edid_override`.
A snapshot taken with the TV off can hold a `mode_timing`/`mode_timing_idx`
older than its `mode_idx`; the first renderer start records the timing anew,
so `$P restore` then lists those two as other keys. When they now match
`mode_idx`, close with `$P snapshot --close REASON`. After the undo the
renderer of the virtual output keeps running on the disconnected connector
(daemon log: "the renderer restarts when one is plugged in").

### Build the renderer (PGeneratord, PGeneratord.dv, drm_override.so, pgen_bootscreen)

```sh
prlctl resume pgen-build    # when `prlctl list -a` shows it suspended
prlctl exec pgen-build 'sh /media/psf/Home/PGenerator-Plus/tools/renderer-build/build-in-vm.sh > /root/build.log 2>&1; echo rc=$?; md5sum /srv/bionic/work/out/*' | tr -cd '[:print:]\n'
prlctl exec pgen-build 'mkdir -p /media/psf/Home/PGenerator-Plus/build/renderer-out && cd /srv/bionic/work/out && cp PGeneratord PGeneratord.dv PGeneratord.debug drm_override.so pgen_bootscreen /media/psf/Home/PGenerator-Plus/build/renderer-out/'
```

It builds the main checkout's sources (`REPO`, default
`/media/psf/Home/PGenerator-Plus`): for a worktree, stage its sources under the
main checkout's `build/` and set `REPO=` to that copy. A build of unchanged sources reproduces the
committed md5s of `usr/sbin/PGeneratord` (= `PGeneratord.dv`),
`usr/lib/drm_override.so` and `usr/sbin/pgen_bootscreen`, plus
`PGeneratord.debug` (unstripped, rewritten only when the link changed). `out/`
is never emptied: other files there (`pgen_bootscreen.head`/`.new`) are left
from older runs, so copy and compare only these. Copy the new binaries over
those repo paths before deploying (deploy reads the checkout).
`grep error` on the log matches `-Werror`; trust `rc` and new md5s.
`tools/renderer-build/verify.sh` wants SSH key auth to the Pi and fails at that
step; the VM-side checks (qemu smoke test: "Only on Distro BiasiLinux ..."
means every lib and symbol resolved) can be run on their own.
`prlctl exec` output with non-ASCII characters fails with
"PrlJob_GetResult: Invalid argument": hence the `tr -cd '[:print:]\n'`.

### Deploy

```sh
$P deploy --check usr/sbin/PGeneratord usr/share/PGenerator/daemon.pm   # names the Pi's version, installs nothing
$P deploy usr/sbin/PGeneratord usr/sbin/PGeneratord.dv usr/lib/drm_override.so usr/share/PGenerator/daemon.pm
```

`--check` uploads a bundle to `/root/pgen-deploy/` and stops there. A real
deploy stops the daemon before installing (a running renderer is "Text file
busy"), backs up, checks md5, restarts and waits for ports 80/85/2100/2101.
By hand: the init script's stop runs `pkill -9 -f` on `/usr/sbin/PGeneratord`,
`/usr/sbin/PGeneratord.pl`, `/usr/bin/PGenerator_cmd.pl`,
`/usr/bin/PGenerator_serial.pl`; a command line that names one of them is
killed with it (the hook refuses that). The deploy's start log is
`/tmp/pgen-restart.log`; "Killed ... setsid sudo" there is the sudo wrapper.

## Drive and read back

Run `pgprobe.py` on the Pi with all commands of one scenario in ONE call
(explicit bpc and the Calman range are per connection; closing hands the range
back to the WebUI, which restarts the renderer when that changes the prop):

```sh
$P ssh 'python3 /tmp/pgprobe.py "CONF_LEVEL:Range Limited" "CONF_LEVEL:Bits 10" "RGB_S:0513,0513,0513,010" "CONF_LEVEL:Bits 8" "RGB_S:0068,0068,0068,010"'
```

The first command other than SN/CAP/GET_SETTINGS/STATUS/FIRMWARE opens a
Calman session, and from then on every WebUI POST that changes a signal
value is refused
(`{"status":"error","refused":true,"locked":true,...}`, webui.pm
webui_signal_owner). Put `post:` steps before the first pattern or `CONF_`
command, one WebUI state per pgprobe call:

```sh
$P ssh 'python3 /tmp/pgprobe.py "post:{\"max_bpc\":\"10\"}" "RGB_S:0513,0513,0513,010"'
```

State line per pattern:
`prop=` connector rgb quant range (0 Default, 1 Limited, 2 Full, 3 Limited
without CSC = patched vc4), `DEEP_COLOR_CONFIG_1` 0x204 = 8 bpc / 0x205 = 10 bpc
(4:2:2 reads 0x204 at every depth, LLDV's 12 bit too),
`CSC_12_11` 0x2000 = unity / 0x1b80 = 16-235 compression, `CSC_CTL` 0x7f = 4:2:2,
`AVI=` the last `AVI IF` line of dmesg cut to 9 bytes, HB0..HB2 PB0..PB5
(`82:02:0d:21:12:28:04:10:00`: PB1 0x12 RGB / 0x52 YCbCr444 / 0x32 YCbCr422,
PB2 colorimetry (0x28 = C=0 in RGB, by design: CTA-861 Table 14, renderer
AviColorimetryForFormat; 0xa8 = BT.709 in YCbCr), PB3 0x04 Limited / 0x08 Full,
PB4 = VIC, 0x10 = 1080p60, PB5 bits 7:6 = YQ, 0x00 Limited),
then the scanout pixel (`AR24` 8 bit, `AB30` 10 bit; in YCbCr444 R=Cb G=Cr B=Y,
in 4:2:2 R=Y) and conf keys.

The scanout is the wire whenever CSC is unity (YCbCr, RGB Full, RGB Limited with
prop 3). With prop 1 or 0 the kernel compresses after the framebuffer, so the
scanout does not prove wire codes. `fbprobe` reads the framebuffer, not the
cable.

Sweeps: build the code list in the Pi shell and evaluate on the Mac:

```sh
$P ssh 'L=""; for v in $(seq 0 255); do c=$(printf %04d $((v*4))); L="$L RGB_S:$c,$c,$c,010"; done; python3 /tmp/pgprobe.py $L' > $TMPDIR/sweep8.txt
python3 .claude/skills/verify/scripts/evalsweep.py $TMPDIR/sweep8.txt 8 limited  # "full" for RGB Full; add "ycc" for YCbCr 4:4:4 (B=Y)
```

`limited`/`full` adds the daemon's percent-grey rule: at 8 bpc a code off the
8-bit grid that is a whole Calman percent goes out as that percent's 8-bit code
(0082: 20, not 21; daemon.pm calman_codes_out). Pass the range Calman's levels
are computed for (daemon.pm calman_levels_limited): the session's
`CONF_LEVEL:Range`, else the range on the wire (Default: Limited on a CEA mode,
Full on VIC 0). Without it such codes show as "off" (13 in Limited, 40 in
Full); the `v*4` sweep above has none.
About 3 s per code (256 codes = ~13 min): run long sweeps with
`run_in_background`. One ssh call gives up after 600 s without output
(pi.exp idle timeout, `PI_TIMEOUT=` to change); pgprobe prints a line per code. The first line after a renderer restart can show the
previous frame (e.g. 30 for code 0064): re-probe it before calling it a bug.
Do not count `AVI IF` lines in dmesg (the ring buffer is full, the count stays
put): compare the timestamp of the last one before and after.

### Port 85 (PiTPG protocol 2, ColourSpace's "PiTPG" entry)

`pitpgprobe.py` drives one connection: `PTG2`, then length-prefixed JSON
requests (the id is added); after `patch` and `test_pattern` it prints the
state line. `fb:x,y[;x,y]` reads scanout pixels, `sleep:N` waits.

```sh
$P ssh 'python3 /tmp/pitpgprobe.py "{\"op\":\"hello\",\"protocol\":2,\"client\":\"verify-probe\"}" "{\"op\":\"get_state\"}" "{\"op\":\"patch\",\"rgb\":[60,60,60],\"background\":[16,16,16],\"bits\":8,\"rect\":[-1,-1,608,342]}" "fb:960,540;100,100" "{\"op\":\"bye\"}"'
```

`patch` codes are wire codes (60 = 20 IRE at 8 bit Limited); a `bits` other
than the link depth switches it (renderer restart). When the last entry of
`/var/lib/PGenerator/signal/hdmi-link-events` happened during a session (a
mode switch in a Calman session is one), the first patch that sees it, and
those of the next 2 s, get `link_interrupted` (pitpg.pm pitpg_refusal), also
minutes later in a new session: resend after 2 s.
`hello` opens a ColourSpace session; `bye` closes it.

## Flows worth driving

- RGB Limited 8 and 10 bpc: prop 3, unity CSC, AVI PB1..PB4 `12:28:04:10`, codes = (code+2)>>2 capped at 255 (8 bpc: the daemon rounds to the nearest code, daemon.pm calman_scale_value) / exact (10 bpc), incl. codes off the 8-bit grid, except whole Calman percents (0082 -> 20, see Sweeps).
- RGB Full (`CONF_LEVEL:Range Full`): prop 2, AVI PB3 0x08.
- YCbCr (`CONF_LEVEL:Format YCC444_10`, `YCC422_10`): prop 3 (since 2.13.23; 1 made vc4 signal Q/YQ Full on modes without a CEA VIC), CSC unchanged (the YCbCr CSC ignores the range), AVI PB3 0x04 and PB5 YQ 0x00 also on mode 20 (VIC 0). `CONF_LEVEL:Range Full` on YCbCr stays prop 3 / Limited; full-range codes come as SOURCE_RANGE=FULL and are compressed (10 bit 0/205 -> 64/240; 513 -> Y 503). LLDV YCbCr too (since renderer fca952ec; before, its prop 1 signalled YQ Full on mode 20).
- Dolby Vision (one pgprobe call each: `post:{"signal_mode":"dv","dv_transport":"lldv"}`, then `"standard"`, back with `{"signal_mode":"sdr"}`), VSIF in slot 1 by `python3 /usr/bin/pgen_hdmi_packet 1`:
  - LLDV: prop 3, 4:2:2 12 bit (CSC_CTL 0x7f), AVI PB1..PB5 `32:e8:64:10:00` (BT.2020 C=3 EC=6, YQ Limited, also on mode 20), VSIF `type=81 version=01 length=1b`, PB1.. `46:d0:00:03:00`.
  - Standard: prop 2 (RGB tunnel, Full), AVI PB1..PB4 `00:00:08:10` (C=0), VSIF `length=18`, PB1.. `03:0c:00:20:01` (HDMI 1.4b, HDMI_VIC 1); the scanout shows packed tunnel bytes, not the drawn code.
  - Back in SDR: the conf has the `pre_dv_*` format, depth and range again; slot 1 `enabled=0`.
  - pgprobe's patterns are themselves a Calman session: in DV the metadata packet and Standard DV's container are then the session's (dolby-vision.md, the decided exception to 1.6), not the WebUI's. The AVI and the VSIF do not depend on it (daemon.pm dv_session_values, by code path).
- HDR10 (`post:{"signal_mode":"hdr10"}`): AVI PB2/PB3 `e8:64` in RGB Limited (BT.2020; 0x68 in Full by the bit layout, not read back), the DRM infoframe in slot 7 (`python3 /usr/bin/pgen_hdmi_packet 7`, type 87, EOTF 2) carries the conf's primaries, max/min luma, MaxCLL and MaxFALL. Back in SDR slot 7 is `enabled=0`, but dmesg keeps the last `DRM IF` line: read the slot. HLG not driven here yet.
- `GET /api/signal` (`curl -s http://127.0.0.1/api/signal` on the Pi) compares the requested signal with the wire: `fields` "matches", `differences` empty, `check.ok` true.
- Range change from WebUI (`post:{"rgb_quant_range":"2"}` then `"1"`): the renderer rejects the in-place reload and restarts (new pid; `grep 'renderer rejected: rgb_quant_range' /tmp/pgenerator_debug.log`, written with `debug=file`); vc4 only reprograms CSC/infoframe on a modeset. `"0"` resolves to the VIC's default (prop 3 on a CEA mode, 2 on VIC 0) and applies in place when the prop stays. `"3"` is refused by the API (`Invalid value for rgb_quant_range: 3`).
- Calman `CONF_FORMAT:1920x1080p 60` / `59.94`: EDID modes 21 / 22 on the LG, not the userdef boot mode (VIC 0): a non-userdef mode wins as long as the EDID has the exact rate. It also writes `calman_mode_idx`, `calman_mode_timing` and `calman_mode_timing_idx` (daemon.pm calman_remember_mode), which the next Calman INIT starts in. `$P restore` does not write them back: it lists them as other keys and leaves the snapshot open. Read the user's values (`grep '^calman_mode' /root/pgen-backups/state-LABEL/PGenerator.conf`), send that timing as `CONF_FORMAT` (e.g. `1920x1080p 23.98`), then `$P restore` again.
- WebUI POSTs that change a signal value during an open Calman session: refused (`locked:true`), the codes and the conf stay; a posted value equal to the current one passes.
- Probes: two range POSTs back to back (`curl … &` twice: both answer ok; then conf, prop and the last AVI must agree), renderer restart (`curl -s -X POST http://127.0.0.1/api/restart`, no body: the handler reads none; renderer only, keeps an EDID override; new pid, prop back at its value; a reset to 0 on exit is too short to see by polling `modetest`).

## Failure paths worth driving

The device side of the robustness pass; each must leave the renderer
running and the conf unchanged (md5 of `/etc/PGenerator/PGenerator.conf`
before and after).

- Malformed pattern line (`BG=broken,0,0`, `RGB=1,2`, a line without `=`)
  written straight into `/var/lib/PGenerator/running/operations.txt` (copy
  it aside first, write via a temp file and `mv`), then `touch running/return`:
  while a pattern is drawn the renderer reloads and removes `return` (idle, it
  stays). The renderer keeps its pid and the scanout shows the valid lines
  drawn (window size changed, BG/RGB kept at the previous value);
  `/tmp/renderer-spawn.log` has `PGEN: pattern line RGB=1,2 ignored: 3 numbers
  needed`. The 2.13.23 renderer died on `BG=broken,0,0` and was not restarted
  until the next pattern request. Through the daemon (port 85,
  `RGB=RECTANGLE;…;broken,0,0;…`) the same BG is refused before it reaches the
  file (md5 unchanged), though port 85 still answers `OK`.
- `POST /api/config` with a truncated body and matching Content-Length:
  `400` (`The settings request is not a valid JSON object`), conf unchanged.
  A Content-Length longer than the body waits up to 60 s, then 400.
- Signal Self-Test while the packet RAM cannot be read: the DV check says
  "Not verified" and the mode is not counted as passed. Not reachable on the
  Pi without the maintainer: the self-test's `sudo PGenerator_cmd.pl` drops
  the `PGEN_*` path overrides and the guard refuses hand writes under `/usr`.
  Locally only `t/selftest_vsif.t` checks it, by code text.

## Where to look

- Daemon: `/tmp/pgenerator_debug.log`, its stderr `/tmp/pg_stderr.log`;
  renderer stdout/stderr: `/tmp/renderer-spawn.log` (rewritten at each
  renderer start, capped at 512 KB); Calman patterns:
  `/var/log/PGenerator/calman-patches.log` (`range=LIMITED`, empty in Full,
  `bg=`), other patterns `/var/log/PGenerator/patch-requests.log`; updater:
  `/var/log/PGenerator/update.log`; drm_override: `/tmp/drm_override.log`;
  deploy restarts: `/tmp/pgen-restart.log`.
- vc4 module: `/sys/module/vc4/srcversion` contains `RQ3V1` when a patched module is loaded; the renderer (ofxRPI4Window.cpp) and the WebUI (webui.pm rgbLimitedPassthroughSupported) test only for that; webui.pm webui_vc4_dv_vsif_forms tests for `HMVS`. Known builds (`tools/image-targets/pi4-biasi/kernel/`): `24E978B6C622711D53RQ3V1` (RQ3 range patch, still sends SPD, `vc4-rq3.ko`), `24E978B6C622711RQ3V1SPD` (+ no SPD infoframe, `vc4-rq3-nospd.ko`), `24E978B6C622RQ3V1SPDVIC` (+ D8: the real VIC in the Standard DV AVI, `vc4-rq3-nospd-dvvic.ko`), `24E978B6C6RQ3V1SPDVICHM` (+ a connector probe no longer drops a connected sink to DVI, `vc4-rq3-nospd-dvvic-hm.ko`), `24E978B6RQ3V1SPDVICHMVS` (+ can send the Dolby Vision VSIF in another form, `vc4-rq3-nospd-dvvic-hm-vs.ko`, the image's module). Since 2026-11-25 the daemon asks for no other form (PGEdidDolby dolby_vsif_form returns empty), so every build sends the kernel's VSIF. `$P status` prints it. SPD must never be on the wire: bit 3 of `HDMI_RAM_PACKET_CONFIG` stays 0 (`grep RAM_PACKET_CONFIG /sys/kernel/debug/dri/1/hdmi0_regs`).
- `/var/lib/PGenerator/running/info/GET_OUTPUT_RANGE.info`: the answer cache of
  the 1.6 command `GET_OUTPUT_RANGE` (e.g. `RGB limited`, from modetest); the
  WebUI does not read it.

`scripts/fbprobe` is prebuilt (armhf, libdrm, 64-bit off_t). It reads the
framebuffer of each plane on card0-2, decodes 8888 and 2101010 RGB formats
(anything else as XRGB8888). Per plane it prints the pixel at `x y` (both
given) or the centre, its right and lower neighbours and (2,2). Source
`scripts/fbprobe.c`; rebuild in the pgen-build bionic sysroot like
drm_override in `tools/renderer-build/build-in-vm.sh`, as a program instead of
`-shared -fPIC` (`arm-linux-gnueabihf-gcc-7 --sysroot=/work/sysroot
-B/work/obj/startfiles/ -L/work/obj/startfiles -march=armv6 -mfpu=vfp
-mfloat-abi=hard -marm -O2 -I/work/sysroot/usr/include/libdrm -o out/fbprobe
src/fbprobe.c -ldrm`; put together from build-in-vm.sh, not run as written).
