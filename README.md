<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="brand/rampecho-lockup-light.png"/>
    <img src="brand/rampecho-lockup-dark.png" alt="rampecho" width="560"/>
  </picture>
</p>

<h3 align="center">The Raspberry Pi 4 &amp; Pi 5 pattern generator that proves its codes on the HDMI cable: bit-exact, Dolby Vision aware, driven from your TV remote</h3>

<p align="center">
  <a href="https://github.com/BlackJoker90/rampecho/releases/latest"><img src="https://img.shields.io/github/v/release/BlackJoker90/rampecho?style=for-the-badge&color=5b7fff&label=release" alt="Latest release"/></a>
  <img src="https://img.shields.io/badge/Raspberry%20Pi-4%20%26%205-c51a4a?style=for-the-badge&logo=raspberrypi&logoColor=white" alt="Raspberry Pi 4 &amp; 5"/>
  <img src="https://img.shields.io/badge/SDR%20%C2%B7%20HDR10%20%C2%B7%20HLG%20%C2%B7%20Dolby%20Vision-1f2433?style=for-the-badge" alt="SDR, HDR10, HLG, Dolby Vision"/>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-3b4252?style=for-the-badge" alt="GPLv3"/></a>
</p>

<p align="center">
  <a href="#only-in-this-fork">Only here</a> ·
  <a href="#why-this-fork">Why this fork</a> ·
  <a href="#at-a-glance-fork-vs-original">Fork vs. original</a> ·
  <a href="#get-started">Get started</a> ·
  <a href="#calibration-software-compatibility">Calman &amp; co.</a> ·
  <a href="#reference">Reference</a> ·
  <a href="https://buymeacoffee.com/fabioelia9r">☕ Support</a>
</p>

<p align="center">
  <img src="screenshots/webui-patterns.png" alt="rampecho Web UI in the Glow theme: Patterns workspace with Calman G1 plates, test images and playlists" width="900"/>
</p>

---

<a id="only-in-this-fork"></a>

## 🏆 Only in this fork

What no other PGenerator build does today. The comparison basis is the latest upstream PGenerator+ (2.12.1); none of these exist there.

### 🔬 Codes proven on the cable

The Pi reads back its own scanout. The built-in **Signal Self-Test** draws known codes in thirteen signal modes and checks the pixels, the link depth, the AVI infoframe (format, range, colorimetry, VIC), the HDR metadata field by field and the Dolby Vision infoframe, in PGenerator 1.6's form with no override left in the configuration. Then it draws over the connections of calibration software (Calman, port 85, PiTPG, Resolve) and reads those patches back too. 10-bit codes stay 10-bit, and **RGB Limited goes out without the kernel's compression** (patched vc4). A full 0–1023 sweep comes back exact.

### 🕶️ A silent source: no SPD InfoFrame

A stock Pi labels itself in the SPD InfoFrame (*"Broadcom Videocore"*), and displays can change the picture for the source type it names. [Light Illusion](https://www.lightillusion.com/hdmi_infoframes.html) saw it on an ASUS ProArt PA32DC: Low Latency Dolby Vision from a Pi was **limited to Rec.709**, and with the Pi's SPD removed it showed the **full gamut**, matching a Murideo SIX-G. The fork's vc4 driver **never sends the SPD InfoFrame**, and the WebUI shows the packet register as proof.

### 🌈 Dolby Vision that reads your display

The DV card decodes the display's **EDID Dolby block**: peak and black luminance, primaries, Standard and Low Latency support. Choosing DV fills in the display's own peak and black, flags mismatches and marks patches above the peak. **LLDV runs at 12-bit** and really switches the TV into DV.

### 📺 Patterns from the TV remote

Press **OK or Menu on the TV remote** and every pattern appears as a menu on the TV. **Playlists** step with the arrow keys over HDMI-CEC. No phone or laptop needed at the screen.

### 🎛️ Calman connects as a G1

Calman can drive rampecho as a **Portrait Displays G1**: patches, signal modes and all **19 G1 specialty patterns**, rendered on the Pi. The UPGCI connection works too, now with replies Calman can parse.

### ⚡ Fast, and it does not fall over

A signal mode change takes **~3.5–4.5 s instead of ~10 s**. Rapid setting changes are serialized, so they can no longer start two renderers and crash the HDMI driver. Without a display the renderer waits instead of failing.

<a id="why-this-fork"></a>

## ✨ Why this fork

**rampecho** (formerly PGenerator+) is **BlackJoker90's fork** of [BigShoots/PGenerator-Plus](https://github.com/BigShoots/PGenerator-Plus). It branched from upstream 2.12.1 in September 2026 and has had **145+ commits and 100+ releases** since then (2.12.2 → 3.0.x). Upstream has nothing newer that the fork lacks.

Everything the original does is still here: patterns over TCP for Calman, ColourSpace, HCFR and Resolve; on-Pi meter workflows; LG AutoCal; profile building. The fork's focus is the **signal on the HDMI cable** and the **day-to-day experience**:

### 🎯 Bit-exact output

10-bit pattern codes reach the GPU **without 8-bit quantisation**. **RGB Limited is bit-exact**: a patched vc4 module skips the kernel's compression CSC.

<details>
<summary>More detail</summary>

- The set RGB range also reaches the cable when the Pi starts in the very mode the generator uses: the HDMI driver programs the range only on a mode switch, so the renderer switches the output off once before such a picture (one extra short blank at start).
- HDR10/HLG at 12-bit goes out as bit-exact 10-bit instead of crashing the renderer.
- **8-bit patterns with Limited codes on a 10-bit link** go out as exactly code × 4 (126 → 504), in SDR, HDR10 and LLDV.
- **YCbCr is exactly rounded** (BT.709, BT.2020, BT.601; Low Latency Dolby Vision too): windows, backgrounds and pictures get the code the standard's formula gives, computed in whole numbers. With the 32-bit float arithmetic of PGenerator 1.6's shader, used here up to 3.0.32, rare window colours and about one picture colour in six (10-bit link) came out one code off, read back on the Pi 4.
- **8-bit pictures on a 10-bit RGB Full link** get the same codes as windows (code × 1023 / 255, rounded). Up to 3.0.32 30 of the 256 values were one code off.
- **8-bit pictures with full-range codes on a 10-bit RGB Limited link** (test pictures of a port 85 client that names no range) get 64 + code × 876 / 255, rounded once (BT.2100 Table 9). Up to 3.0.34 they were rounded in 8 bits first, and 192 of the 256 values came out one or two codes off.
- **Windows and backgrounds with full-range codes on a Limited link** become the link's Limited codes in one rounding (BT.2100 Table 9). On YCbCr the matrix follows, computed from these codes (BT.709 item 3.5). Up to 3.0.35 a window with 8-bit full-range codes (a port 85 client that names no depth or range) came out one code off for 48 of the 256 values on a 10-bit RGB Limited link. On a 10-bit YCbCr link (Calman with Range Full, or ColourSpace and LightSpace over the Network Server) 192 values came out one or two codes off. 16-bit pictures with full-range codes on 10-bit RGB Limited were one code off for 78 of the 1024 values.
- The G1 Brightness and Contrast plates switch to **10-bit steps** (0–95, 928–1023) on a 10-bit link.
- Scanout readback on the Pi checks the codes; nobody has to eyeball them.
- At 4K: 60 Hz in 8-bit RGB or YCbCr 4:2:2, 24 / 30 Hz up to 10-bit RGB ([which signals](#bit-exact-4k)).

</details>

### ⚡ Faster signal switching

Changing signal mode takes **~3.5–4.5 s instead of ~10 s**. Format changes go into one atomic modeset, and signal settings are applied in place where possible. The link stays RGB until the renderer is up.

### 🎛️ Calman that just works

The UPGCI handshake now has proper ACKs and the settings format Calman actually parses. `GET_SETTINGS` works.

<details>
<summary>More detail</summary>

- Codes are rounded to the output depth, with a notice when a code is not exact.
- YCbCr 4:2:0 requests are refused cleanly with a NAK instead of breaking the link.
- Calman can also **connect to rampecho as a G1** and control it completely; the output follows what Calman shows (a G1 connection starts at RGB 8-bit Limited, like Calman's G1 source).
- All 19 **G1 specialty patterns** are rendered on the Pi; you start them from Calman or from the WebUI.

</details>

### 🌈 Dolby Vision, fixed

Low Latency DV renders at **12-bit** and really switches the TV into DV, with pattern codes sent at 10-bit. The display's EDID Dolby block sets the DV metadata defaults.

<details>
<summary>More detail</summary>

- Standard DV always uses the 8-bit tunnel the TV expects, on an **8-bit link** whatever bit depth is set: a 10-bit depth asked for by Calman or the API stays the setting for the signal after DV but is not put on the link (as PiTPG does), so it is no longer refused at 4K60.
- Tunnel codes: outside a PiTPG session the renderer computes PGenerator 1.6's tunnel (its matrix, its 8-bit grid, its packing), but exactly, in integer arithmetic on the GPU. A CPU model of 1.6's float32 shader puts one Cb or Cr code on the wrong side of .5 for 4601 of the 16.7 million 8-bit colours (BT.2020; 4151 in BT.709; 4525 and 4042 with fused multiply-add); rampecho sends the exactly rounded code for every colour. How 1.6 itself rounds on the Pi's GPU has not been read back. Code 0 gives Y 0, 255 gives Y 4080, and 10- or 12-bit patches land on 1.6's 8-bit grid (1.6 takes the integer part of code / max × 256), their top code (1023, 4095) on step 256 (a grey reads Y 4080). The WebUI's meter series, and every patch the WebUI sends, put their Standard Dolby Vision codes on that grid whenever the cable carries this tunnel (the Patch Companion gets the same codes), so a run or a read records the code the cable carries (a run recorded off the grid keeps its codes when it is shown again), and a grey's target follows that code, as in SDR (a colour's target stays its reference colour, as at 8 bits in SDR; a custom greyscale profile keeps its targets). The Pi 5 renderer shares the same tunnel shaders byte for byte (in a PiTPG session its picture shader is still its own); Standard DV and LLDV pixel codes have been verified on a Raspberry Pi 5 via the Signal Self-Test, Default AVI colorimetry (`C=0` in Standard DV) in the kernel's AVI state; the infoframe bytes a Pi 5 sends have not been read back yet. Two faults of 1.6's picture path (DRAW=IMAGE) are fixed: the GPU hands 8-bit texels over as 16-bit floats, which made 240–254 one code too high, and every odd pixel carried its right neighbour's luma. All of it read back at the Pi's HDMI output: every one of the 8752 colours that model rounds wrongly, in both containers. A PiTPG client gets PiTPG 2.0.3's arithmetic instead: exactly rounded, the patch depth kept, clamped to 16–4079 in a limited signal (0–4095 with a Full patch scale).
- Its AVI infoframe names the timing's own VIC instead of a fixed 1080p60 (CTA-861).
- Leaving DV signals "DV off" properly.
- A request that names only the new mode (the API) gets back the SDR colorimetry and, when DV was switched on in the WebUI or over the API, the format, range and depth from before it (a 12-bit depth comes back as 8-bit, and a format or depth the output does not carry at the mode it is in now is left out, which the reply says; after a Dolby Vision that Calman or a port 85 client switched on, the range alone); the page loads the new mode's recommended settings into the form, where you can change them before applying.
- Calman DV consistently runs as standard DV.
- Standard DV sends its metadata in PGenerator 1.6's metadata pixels over the top lines, exactly the packet's 3072 (1.6 and the original draw one more, white), with the metadata packet PGenerator 1.6 builds for the same container, mode and mastering values (1.6's template with only the L1 and run-mode blocks, metadata id 0, `signal_color_space` 0, no start sequence); in a Calman session it sends instead the packet Calman itself hands a Murideo or VideoForge Pro generator, byte for byte in Perceptual and Absolute in the default P3-D65 container with the default source PQ 62/3696 and diagonal 42, in Relative with `signal_color_space` 0 where Calman's packet carries the reserved 1 (the BT.2020 option or other PQ/diagonal values change those fields). Connected as PiTPG, ColourSpace gets the packet as PiTPG 2.0.3 builds it (with an L4 block and a short start without the run mode), with ETSI GS CCM 001's L1 average ((min + max) / 2 of the mastering PQ), PiTPG's mastering display from Max/Min Luma, its BT.2020 or P3-D65 container and limited or full range, and as PiTPG carries it: in one parity bit per pixel, so the patch keeps its codes.
- Standard DV sends the HDMI 1.4b vendor infoframe (OUI `00-0C-03`, PB4 `0x20`, PB5 `0x01`) and Default AVI colorimetry (`C=0`, no BT.2020 flag), matching Murideo SIX-G and PGenerator 1.6; the colour matrix is carried inside the embedded Dolby Vision metadata packet.
- Low Latency goes out in the Dolby VSIF form as PGenerator 1.6 sends it (OUI `00-D0-46`, PB4 `0x03`, PB5 `0x00`) with BT.2020 AVI colorimetry, also to a display whose version 2 block declares Low-Latency-HDMI.

</details>

### 🔌 Hotplug-safe

Without a display, the renderer waits instead of failing. The UI says so in a banner, and your saved mode is kept. After a hotplug the screen shows black instead of grey or a text console. Before a reboot or power-off, the HDMI link is handed back as plain RGB.

### 🖥️ A reworked Web UI

**16 themes**, twelve dark and four light, and workspace navigation. Every theme has the same look and differs in its colours (Nachhall, a port of a T3 Code theme, also keeps that theme's grey glass and red gradient button; Reticle, dark and light, is flat grey with its own typeface and one yellow button for the action): Output laid out as a dashboard, the settings as tiles with an icon, each with a line for what the generator actually sends, the HDR metadata on its ST 2084 curve, and the Signal Self-Test as a ring with one segment per mode and client connection.

<details>
<summary>More detail</summary>

- One accent colour is kept for the signal (the port in use, a value not applied yet, the action that sends it).
- The default, **Glow**, is warm near-black with an orange accent; the others (dark, light, OLED, Natrium, the lime Volt, the red Nachhall, the plain grey Reticle …) bring their own ground and accent.
- The typefaces are served by the Pi itself, so the page looks the same without internet.
- Only sending patterns (for example from Calman or HCFR)?
- Hide the Measure workspaces with one switch in Settings.
- The UI shows the measured HDMI link depth and clock.
- It is served compressed with an ETag, pauses polling in hidden tabs and uses its own dialogs instead of browser pop-ups.
- Toasts appear only for warnings and errors.

</details>

### 📦 Safer OTA updates

Updates come from **this fork's releases**. The dialog shows the release notes and download progress. You can **reinstall or roll back** to an earlier release. Packages are about **20 % smaller** (stripped binaries, no duplicate files, unused Python modules dropped). Update checks are cached (gentle on the GitHub API), and cross-site requests to the WebUI are refused. **Updates are signed:** the Pi installs a package only when its checksum carries a signature by the fork's release key (ECDSA P-256, checked with the Pi's own `openssl`) and names exactly the release asked for. An unsigned or altered package, or an older one passed off as a newer release, is refused before anything is touched.

### 🧹 Small things that add up

mDNS answers AAAA queries with an NSEC record, so clients do not wait for an IPv6 address that never comes. `/api/lg/status` answers in milliseconds instead of ~4 s.

<details>
<summary>More detail</summary>

- Start and restart show an **animated progress screen on the TV** that follows the real boot steps in the colours of the WebUI theme you picked, and the WebUI follows a restart in its own dialog and reloads once the Pi is back.
- A renderer restart in YCbCr no longer flashes the screen green.
- **Faster start and reboot**: the WebUI answers about 8.5 s after the kernel starts and the start picture is on the TV at about 11 s (3.0.1: about 21 s and 23 to 25 s). rampecho starts before Bluetooth and WiFi, udev no longer sleeps at start, USB network detection runs in the background, the WiFi driver is reloaded only when it failed, and the WebUI starts before the renderer; every step is logged with its uptime in `/var/log/PGenerator/boot-times.log`.
- **Boot without the initramfs** (from 3.0.2, on a Pi 4 with its system on the SD card): the kernel mounts the system partition itself, by its PARTUUID, which saves about 4 s in the kernel and 2.5 s in the firmware. The update changes `cmdline.txt` and `config.txt` on the boot partition and takes effect after the next reboot; it keeps the old files as `cmdline.txt.initramfs` and `config.txt.initramfs` and leaves `initramfs.gz` in place. To go back, copy the two `.initramfs` files over `cmdline.txt` and `config.txt` (from a computer, on the SD card's boot partition) and reboot.
- **Download Logs** replaces the old log upload. The report also carries the boot script's output, the settings the running renderer started with (or was last reconfigured to) and, on the Pi 5, the HDMI link depth and format the kernel set.

</details>

### 🧪 Signal self-test

One button in **Output** runs thirteen signal modes (SDR RGB Limited/Full and YCbCr 4:2:2/4:4:4, HDR10 RGB Limited and YCbCr 4:2:2/4:4:4, SDR RGB Limited 8-bit again straight after HDR10, HLG RGB Limited and YCbCr 4:4:4, Dolby Vision Standard and Low Latency), then draws over the connections of calibration software: Calman, port 85, PiTPG and Resolve.

<details>
<summary>More detail</summary>

- In each mode it draws known codes (greys, colours checked against the BT.709/BT.2020 Y'CbCr formulas, 8-bit and 12-bit source codes), **reads back what the Pi scans out** and checks the link depth and the AVI infoframe: format, range, colorimetry and the VIC of the running mode.
- It also reads the infoframes from the HDMI packet RAM: HDR metadata only in HDR (the SDR mode straight after HDR10 proves the HDR infoframe is switched off again; without an HDR infoframe read right before it, it is not run), field by field against your settings (ST 2084 primaries and luminances; HLG without mastering data), and in Dolby Vision the infoframe the display switches on (the Dolby VSIF with low latency for Low Latency; for Standard the HDMI 1.4b VSIF or the Dolby VSIF without low latency).
- The **client connections** follow the modes: the Pi connects to itself as Calman (port 2100), as a classic port 85 client, as ColourSpace over PiTPG and as Resolve (there the Pi connects to the client), draws in SDR RGB with 8-bit and 10-bit codes and reads back the patch, the background, the edges of the window and the link's depth and range. It also has Calman change depth and range, sends Resolve's patch again after the WebUI drew over it, asks PiTPG for an image that is not there and changes the resolution once under Resolve. Where the display takes no 10-bit RGB, the 8-bit steps run alone. Not covered: HDR, Dolby Vision and Y'CbCr over a client, Calman's other commands, port 2101, HCFR and LightSpace. Real calibration software that connects meanwhile ends the test.
- Your signal settings come back afterwards; a quick check covers five modes (SDR, HDR10 in 4:2:2 and 4:4:4, and back to SDR) in about 1½ minutes; at 4K50/60, where the 10-bit RGB and 4:4:4 modes do not fit the link, HDR10 4:2:2 and back to SDR still run.
- A mode it cannot read back is marked **Not provable** with the reason, not failed: the scanout or the HDMI registers could not be read, or the infoframe bytes could not be read. On Pi 4 and Pi 5 alike, the AVI, HDR and Dolby Vision infoframes are read from the HDMI packet RAM, the bytes the HDMI block sends. The HDR metadata fields and the Dolby Vision infoframe are marked `not verified` where the packet RAM cannot be read. Whether the HDR infoframe is on comes from the HDMI block's packet gate register, and from the kernel log on the BiasiLinux image where that register cannot be read, named as such in the report. When the AVI slot cannot be judged, the AVI infoframe is taken from the kernel's own copy, named as such in the report: its `debugfs` file when only the packet RAM cannot be read, else the kernel log (BiasiLinux image; the Bookworm kernel logs none). Without either it is marked `not verified`. A run in which no mode could be proven ends as **No mode could be fully verified** instead of a pass. What it reads but does not match, a framebuffer it cannot decode included, still fails.
- **Download Logs** includes the last self-test result, its output and a fresh scanout probe, so a failed or unverified run can be explained from the report.
- A self-test run from a root shell on the Pi leaves files the WebUI's run cannot replace. Instead of showing that old result for every new run, the self-test does not start and names the file and what to do (remove it on the Pi as root).

</details>

### 📺 Pattern menu and playlists on the TV remote

Press **OK or Menu on the TV remote** and a menu of every pattern appears on the TV: G1 plates, test images and playlists as thumbnails. Arrows move, OK shows the pattern, left/right step on, Back returns to the menu. No phone needed. The menu's top line shows the WiFi access point's name and password, which the WebUI no longer displays.

<details>
<summary>More detail</summary>

- It dims itself in HDR and Dolby Vision and closes after ten idle minutes (OLED).
- Playlists step the same way: right or down for next, left or up for back, a number key to jump, Exit to end.
- Playlists can be started from the WebUI and stepped or ended from the WebUI or TV remote while calibration software is connected, without changing the signal range on the cable.
- While a measurement series, AutoCal, a Dolby Vision profile, Auto-Delay or Create Meter Profile runs, the remote changes nothing on the screen. Single and Continuous reads leave it free.
- Three built-in playlists (Picture setup, Greyscale windows, Panel check), plus your own from G1 plates, test images, uploads and APL windows.
- A deck on the page shows where you are.

</details>

### 🚫 Refused settings, with the reason

A setting the Pi or the display cannot carry is **refused instead of quietly changed**: 10-bit RGB at 4K 60 Hz needs 742.5 MHz on the link and the Pi 4 sends at most 600 MHz; a YCbCr format, a bit depth or an HDR mode missing from the display's EDID; TV-led Dolby Vision at 4K 60 Hz or low-latency DV in RGB where the display's Dolby block does not list it. The output stays as it was, the WebUI says why and what works instead, and **patches are refused until working settings arrive** (Calman gets a NAK). Dolby Vision asked for on a display without Dolby Vision names the display from its EDID and the modes it takes, so an AV receiver in the chain shows up by name (ColourSpace shows it in its dialog): "The display (DENON-AVRHD) does not declare Dolby Vision in its EDID. It takes SDR, HDR10 and HLG: choose one of them."

<details>
<summary>More detail</summary>

- In Output, options that cannot go out stay visible but locked, with the reason next to them.
- While **Calman, ColourSpace or LightSpace is connected, it sets the signal**: the Output settings, presets and Apply are locked with the reason, and `/api/config` refuses signal changes, so the cable keeps what the software shows.
- Settings other than the signal still save; HCFR and Resolve only send patches and leave the signal to the WebUI.
- **Range with Calman** (below the Display Settings) is the exception for the range: *Always Full* or *Always Limited* holds for the whole Calman session, whatever range Calman asks for (also its Default), and can be changed while Calman is connected (it applies from Calman's next pattern; back to *Follow Calman*, the default, from Calman's next range command).
- When Calman's socket closes without a SHUTDOWN, *Always Full* or *Always Limited* gives the WebUI's range back as after one.
- YCbCr is Limited on the cable either way: *Always Full* then reads Calman's patterns as 0-255 codes.
- Dolby Vision keeps the range of its transport.
- Sessions are tracked per socket and port: Calman from its `INIT` on 2100 (UPGCI) or 2101 (G1), not from its discovery probe; port 85 clients from their first pattern.
- A session ends with Calman's `SHUTDOWN` or when its socket closes, and a client that vanishes without closing (VM paused, network gone) is dropped after about a minute by TCP keepalive instead of staying "connected".
- The header tooltip lists each session with port, protocol and when data last came.

</details>

### 🔗 What is on the cable, and when the link dropped

Signal Mode, Bit Depth, Color Format and Range each have a **Sent** line: what the Pi actually sends, read inside the Pi from the infoframes and the encoder (Resolution shows the link clock; Colorimetry is read, see Live Information, but not compared). A check means it matches the setting, a warning names what is sent instead, and below the fields every quiet adjustment is spelled out ("12-bit setting is sent as 10-bit.").

<details>
<summary>More detail</summary>

- In Dolby Vision the Signal Mode field compares the whole vendor infoframe with PGenerator 1.6's form, by the Signal Self-Test's rule, and names the form when another one goes out.
- A field that is not compared (the 12-bit container of 4:2:2, the range of YCbCr, a new output before its first picture) or was compared against other settings (Calman changed them) shows the value without a verdict.
- It proves what the Pi sends, not what the display receives.
- Hover over the signal or the calibration program in the header for the same.
- If the HDMI link drops while Calman is connected or a measurement runs (display reset, input change, power off), the time is recorded and a notice says the readings across it can't be combined.

</details>

<a id="at-a-glance-fork-vs-original"></a>

## ⚖️ At a glance: fork vs. original

**Original** is [BigShoots](https://github.com/BigShoots/PGenerator-Plus) 2.12.1, **rampecho** is this fork (3.0).

### 🎯 Signal on the cable

**10-bit pattern codes**<br/>
Original: quantised through 8 bit on the way to the GPU<br/>
rampecho: **sent at full 10-bit precision**

**RGB Limited output**<br/>
Original: kernel compression CSC after the framebuffer<br/>
rampecho: **bit-exact** (patched vc4, verified by scanout readback)

**HDR10 / HLG at 12-bit**<br/>
Original: renderer crashed<br/>
rampecho: bit-exact 10-bit

**Signal-mode switch**<br/>
Original: ~10 s<br/>
rampecho: **~3.5–4.5 s**

**Settings the Pi or display can't carry**<br/>
Original: applied anyway: vc4 quietly lowers the depth, or the display shows nothing<br/>
rampecho: **refused with the reason** (link bandwidth, EDID), output kept, patches refused until working settings arrive

**SPD InfoFrame**<br/>
Original: always sent ("Broadcom Videocore", media player); can limit a display's LLDV gamut to Rec.709 (ASUS PA32DC, Light Illusion)<br/>
rampecho: **never sent**: removed in the vc4 driver (Pi 4)

### 🔬 Proving and checking the signal

**What goes out on the cable**<br/>
New in rampecho: **shown in each setting field**, checked against the setting, quiet adjustments named (e.g. 12-bit sent as 10-bit); in Dolby Vision the vendor infoframe against PGenerator 1.6's form

**Self-test of the HDMI output**<br/>
New in rampecho: **built in**: scanout readback, link depth, AVI (colorimetry, VIC), HDR metadata fields and Dolby Vision infoframes per mode (form checked against PGenerator 1.6's, no leftover override), HLG included

**HDMI link readout**<br/>
New in rampecho: measured link depth and clock

**Range mismatch between Pi and display**<br/>
New in rampecho: **Range Check** test image: shows whether the display decodes Limited or Full, next to the range on the cable, plus an EDID check that predicts from the display's EDID (QS/QY) and the Pi's AVI infoframe (Q/YQ, VIC) whether the display on Auto matches

**Where an HDR10 display clips, and whether it follows the metadata**<br/>
New in rampecho: **HDR Steps**: grey bars at absolute luminances up to the applied Max Luma (MaxDML), each at its exact PQ code (ST 2084, quantised as BT.2100) for the depth and range on the cable, the luminance and the code named under every bar, drawn again when signal settings are applied. **HDR Metadata Cycle**: the same bars up to 10,000 cd/m², unchanged, while MaxDML and MaxCLL step through 600, 1000, 2000, 4000 and 10,000 every 6 s (MaxFALL never above the step's MaxCLL); your own values come back when it ends: another pattern, applied settings, calibration software connecting, or by itself after 30 minutes

**HDMI link drop during a measurement**<br/>
New in rampecho: **recorded with the time**, notice and banner: readings across it can't be combined

**Test EDID**<br/>
New in rampecho: **file on the boot partition** replaces the display's EDID (kernel `edid_override`), banner while in use

### 🌈 Dolby Vision

**Low Latency Dolby Vision**<br/>
Original: TV did not switch into DV<br/>
rampecho: 12-bit, TV switches into DV; for ColourSpace connected as PiTPG also RGB at the 10/12-bit depth the display's Dolby block lists

**Standard Dolby Vision metadata**<br/>
Original: fixed Dolby default mastering display, limited range only<br/>
rampecho: **PGenerator 1.6's packet**, in a Calman session Calman's own Murideo / VideoForge Pro packet, for a PiTPG client PiTPG 2.0.3's (with ETSI GS CCM 001's L1 average, the mastering display from Max/Min Luma, BT.2020 or P3-D65 container, limited or full range); metadata in 1.6's pixels, exactly the packet's 3072, for a PiTPG client in a parity bit

**Standard Dolby Vision tunnel codes**<br/>
Original: PGenerator 1.6's tunnel shaders, and one white pixel after the metadata<br/>
rampecho: **PGenerator 1.6's tunnel, exactly rounded**, read back at the Pi's HDMI output (code 0 → Y 0, 255 → Y 4080, 10/12-bit patches on 1.6's 8-bit grid; exact where a float32 model of 1.6's shader is one Cb/Cr code off, about 0.03 % of the colours; WebUI series codes on that grid), pictures without 1.6's texel and pixel-pair faults and with the pattern's background around one smaller than the screen (1.6 draws none), no stray pixel; for a PiTPG client PiTPG 2.0.3's exactly rounded codes at the patch depth

**Standard Dolby Vision AVI infoframe**<br/>
Original: VIC always 16 (1080p60), also at 24, 30 Hz or 4K<br/>
rampecho: **the VIC of the timing on the cable** (e.g. 1080p24 → 32, 2160p24 → 93; patched vc4)

**Dolby Vision vendor infoframe**<br/>
Original: Standard and Low Latency always in the HDMI 1.4b form with HDMI_VIC 1 (4K30), also in other timings (Low Latency did not switch the TV into DV)<br/>
rampecho: **Standard in the HDMI 1.4b form as PGenerator 1.6 and Murideo SIX-G** (PB4 0x20, PB5 0x01); Low Latency in the Dolby form (PB4 0x03, PB5 0) as PGenerator 1.6

**Display's Dolby Vision block**<br/>
Original: only "DV supported"<br/>
rampecho: peak, black, interfaces and primaries shown; mismatch warnings; patches above the peak flagged

### 🎛️ Calman and other calibration software

**Calman UPGCI**<br/>
Original: settings replies Calman could not parse<br/>
rampecho: ACK + parseable settings, `GET_SETTINGS`

**Calman YCbCr 4:2:0 request**<br/>
Original: no defined answer<br/>
rampecho: clean NAK, current format kept, WebUI notice

**WebUI signal change during a Calman / ColourSpace session**<br/>
Original: applied, so the cable no longer matched what the software showed<br/>
rampecho: **locked with the reason**: the software sets the signal while it is connected

**Range with Calman**<br/>
New in rampecho: **Follow Calman**, or **Always Full** / **Always Limited** for the whole Calman session

**Calman's Dolby Vision patches**<br/>
Original: signalled in the BT.2020 container<br/>
rampecho: **signalled in the P3-D65 container, as PGenerator 1.6 did, with Calman's own metadata packet** (in Relative with `signal_color_space` 0): Calman's patches are colours of its P3 target, and the packet is the one Calman sends a Murideo or VideoForge Pro; BT.2020 selectable (**Dolby Vision with Calman**)

**Calman's percent greys on an 8-bit output**<br/>
Original: 10-bit code with the low bits dropped<br/>
rampecho: **the 8-bit code of that percent, as Calman's own 8-bit formula gives it**; other 10-bit codes go to the nearest code with a notice

**Calman connection as G1**<br/>
New in rampecho: **full control** from Calman (patches, signal modes, G1 patterns)

**Calman G1 specialty patterns**<br/>
New in rampecho: all 19 rendered on the Pi, started from Calman or the WebUI

**ColourSpace Network Server**<br/>
Original and rampecho support Network Server. In rampecho 3.0.30, RGB windows and backgrounds work on a fresh install without a pattern template.

**ColourSpace's `PiTPG` hardware entry**<br/>
New in rampecho: **PiTPG protocol 2 on port 85**: patches with frame timing, signal settings, the 11 PiTPG test patterns, EDID / HDMI / InfoFrame texts. From 3.0.31, ColourSpace 2.0.0.2541 can connect on a standard installation without an optional image pack.

**HLG meter targets**<br/>
Original: power curve: 50 % HLG targeted 435 cd/m² on a 1000 cd/m² display<br/>
rampecho: **ITU-R BT.2100 HLG** (50 % → 51 cd/m², 75 % → 203 cd/m²); colour and saturation targets are the BT.2100 display of the codes sent

### 📺 Patterns and the TV remote

**Pattern playlists**<br/>
New in rampecho: **stepped with the TV remote** (HDMI-CEC), own playlists

**On-screen pattern menu**<br/>
New in rampecho: **every pattern on the TV**, picked with the remote

**Diagnostic video player**<br/>
New in rampecho: **8-bit SDR picture**, H.264 via V4L2 hardware decode and zero-copy DRM scanout when available; software fallback and other codecs (limits below). **Play at the clip's frame rate** switches the output to the configured resolution at the clip's rate (23.976 to 60 Hz) while it plays

### 🖥️ Web UI

**WebUI themes**<br/>
Original: dark / light / system<br/>
rampecho: **16 themes** (12 dark, 4 light) in one look with a dashboard layout for Output, each in its own colours: Glow (the default), Natrium dark & light, Volt, Scope, Ultraviolet, Nachhall, Reticle dark & light …

**WebUI look**<br/>
New in rampecho: signal settings as keys with their name inside, each with its read-back line, own typeface served by the Pi (works offline); a select's menu opens above or below its key, never over its name

**Measurement workspaces**<br/>
New in rampecho: **can be hidden** in Settings for pattern-only setups (Calman, HCFR)

**Popups**<br/>
Original: success and error toasts<br/>
rampecho: warnings and errors only

### 📦 System, start and updates

**No display connected**<br/>
Original: renderer started anyway<br/>
rampecho: waits for a display, banner in the UI, saved mode kept

**Rapid setting changes**<br/>
Original: could start two renderers at once (vc4 crash, reboot needed)<br/>
rampecho: **serialized**: one renderer, no crash

**Start and restart**<br/>
Original: static splash, WebUI just goes offline<br/>
rampecho: **animated progress on the TV** (real boot steps, in the WebUI theme), restart dialog in the WebUI that reconnects by itself; WebUI up about 8.5 s after the kernel starts (Pi 4 boots without the initramfs)

**CPU scaling governor**<br/>
Original: fixed in `/etc/default/rcPGenerator`<br/>
rampecho: **Scaling Type in the WebUI**, applies without a reboot

**OTA**<br/>
Original: latest release only<br/>
rampecho: **signed packages** (refused unless signed by the fork's release key), release notes, progress, **reinstall / rollback**, ~20 % smaller packages

**Device commands over the network**<br/>
Original: any client on port 85 could rewrite the boot configuration, network and WiFi, or reboot the Pi, and a web page could send them through a browser<br/>
rampecho: **off by default** (Settings → Network Access); patterns and signal settings work as before, and HTTP requests on the pattern ports are closed unread

> The *Original* lines describe upstream behaviour as stated in the fork commits that changed it. Run `git log origin/main..main` in a clone with both remotes for the full list.

## 📸 Screenshots

<p align="center">
  <img src="screenshots/webui-playlists.png" alt="Playlist deck with the current pattern, a filmstrip of all steps and the playlist library" width="900"/><br/>
  <sub>Playlists: the deck follows the TV remote; Start, duplicate or edit from the library</sub>
</p>

<p align="center">
  <img src="screenshots/webui-phone.png" alt="Playlists on a phone" width="300"/><br/>
  <sub>The same playlists on a phone, with a bottom tab bar</sub>
</p>

<p align="center">
  <img src="screenshots/webui-settings.png" alt="Settings workspace with the theme picker (Glow selected), the Measure switch and settings backup" width="900"/><br/>
  <sub>Settings: themes, layout and backup in one place</sub>
</p>

<p align="center">
  <img src="screenshots/webui-system.png" alt="System workspace: Device Info with CPU, memory and temperature meters and tiles for board, hostname, resolution, uptime, RAM and network, plus the GPU Memory and Scaling Type selects, and Software Update below; the badge on System in the navigation says an update is available" width="900"/><br/>
  <sub>System: CPU, memory and temperature at a glance, the device facts, GPU memory and CPU Scaling Type set right in their tiles, and the OTA update</sub>
</p>

<p align="center">
  <img src="screenshots/webui-live-info.png" alt="Output workspace with the Pi ports, signal presets and the signal settings as tiles, each with what is sent, and the Live Information drawer open: the output as measured, decoded AVI, DRM and SPD infoframes, and HDMI-CEC" width="900"/><br/>
  <sub>Output on Desktop: the signal settings as tiles, each with what the generator sends, and Live Information: the output as measured, the infoframes the Pi sends, decoded and updated as the signal changes, and HDMI-CEC with the TV remote</sub>
</p>

<p align="center">
  <img src="screenshots/webui-selftest.png" alt="Signal self-test in Output: all 13 modes bit-exact (SDR, HDR10, back to SDR, HLG, Dolby Vision) and the connections of Calman, port 85, PiTPG and Resolve, with link details and the drawn swatches per row" width="900"/><br/>
  <sub>Signal self-test, right below Display Settings: every mode and every client connection read back from the scanout on a real Pi 4, all of them bit-exact</sub>
</p>

<p align="center">
  <img src="screenshots/tv-restart.png" alt="Restart screen on the TV: rampecho logo, Restarting rampecho, a progress bar and the steps Shut down (done), Restart (current) and Start" width="900"/><br/>
  <sub>On the TV during a restart, in the Glow theme (rendered by the Pi's start screen program); at start-up the same screen follows System, Network, Services and rampecho</sub>
</p>

---

<a id="get-started"></a>

## 🚀 Get started

### 💾 New install: flash the image

Pi 4 and Pi 5 use separate images — do not flash a Pi 4 image onto a Pi 5 or vice versa.

1. Choose the image for your board. Existing Pi 4 installations on 3.0.x can use **System → Software Update**.
   - **Raspberry Pi 4 / Pi 400** — [Download the single 3.0.30 image](https://github.com/BlackJoker90/rampecho/releases/download/v3.0.30/PGenerator_Plus_v3.0.30_pi4.img.xz) and its [SHA-256 checksum](https://github.com/BlackJoker90/rampecho/releases/download/v3.0.30/PGenerator_Plus_v3.0.30_pi4.img.xz.sha256). No joining or extraction is needed.
   - **Raspberry Pi 5** — choose the Pi 5 `.img.xz` from [Releases](https://github.com/BlackJoker90/rampecho/releases) (`rampecho_vX.Y.Z_pi5_bookworm_armhf_EXPERIMENTAL.img.xz`).
2. Check the SHA-256 of the **compressed** `.img.xz` before flashing. In the download folder, run `Get-FileHash .\PGenerator_Plus_v3.0.30_pi4.img.xz -Algorithm SHA256` in Windows PowerShell, `shasum -a 256 -c PGenerator_Plus_v3.0.30_pi4.img.xz.sha256` on macOS, or `sha256sum -c PGenerator_Plus_v3.0.30_pi4.img.xz.sha256` on Linux. Compare the PowerShell result with the hash in the checksum file. If it differs, stop and download again. The extracted `.img` has a different hash.
   - Back up any files on the target first. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/) choose **Use custom**, select the `.img.xz` and an 8 GB or larger microSD card or USB stick, skip OS customisation and let verification finish. If verification fails, keep the error details and use a verified write before calibration. A successful boot alone cannot confirm the write.
3. Boot the Pi (connect HDMI to **HDMI0**, next to USB-C) and connect to it, using one of the methods below.
4. Open **`http://rampecho.local`** (or the Pi's IP address). `http://pgenerator.local` still works and forwards to `rampecho.local`.
5. Check **System → Software Update → Check for Updates** for newer releases for your board.

<details>
<summary>Already downloaded the two older Pi 4 v3.0.0 files?</summary>

Put just the two parts in the same folder. Join them in this order before checking the hash. On Windows, use Command Prompt (`cmd.exe`).

```bat
copy /b PGenerator_Plus_v3.0.0_pi4.img.xz.001+PGenerator_Plus_v3.0.0_pi4.img.xz.002 PGenerator_Plus_v3.0.0_pi4.img.xz
```

On macOS or Linux, run

```sh
cat PGenerator_Plus_v3.0.0_pi4.img.xz.001 PGenerator_Plus_v3.0.0_pi4.img.xz.002 > PGenerator_Plus_v3.0.0_pi4.img.xz
```

Only for [v3.0.0](https://github.com/BlackJoker90/rampecho/releases/tag/v3.0.0), the joined `.img.xz` is 2,456,989,840 bytes and its SHA-256 is `9f36184ef7329c46340b913c4d2dcae527000d3b43a47627383bf24a9e4df6de`. The uncompressed `.img` is 7,494,893,568 bytes with SHA-256 `2599eab2aaf8d2f9e34f5302b6d36eb3901b8b729a156efadae91ab665661ed7`.

</details>

<details>
<summary><b>Connection methods (Bluetooth PAN, Wi-Fi AP, Ethernet)</b></summary>

- **Bluetooth PAN:** pair with the Pi, then join its PAN in Windows settings.
  <p align="left">
    <img src="screenshots/add_bluetooth_device.png" alt="Add Bluetooth device" width="200"/>
    <img src="screenshots/add_device.png" alt="Confirm device addition" width="200"/>
    <img src="screenshots/select_bluetooth.png" alt="Select Bluetooth" width="200"/>
    <img src="screenshots/select_pgenerator.png" alt="Select PGenerator" width="200"/>
    <img src="screenshots/join_bt_pan.png" alt="Join Bluetooth PAN" width="200"/>
  </p>
- **Wired PAN:** Ethernet cable directly between your computer and the Pi.
- **Wired LAN:** Pi on your router or switch.
- **USB:** the Pi 4's USB-C port to your computer: a network as CDC-NCM (Linux, macOS, Windows 11 without a driver), rebuilt as RNDIS when the computer does not use NCM within 5 s (older Windows). The Pi is `10.10.12.1`; the boot partition also appears as a drive.
- **Wireless PAN:** join the Pi's access point (SSID `PGenerator`, password `PGenerator` until you change it; the on-screen pattern menu shows the current one).
  <p align="left"><img src="screenshots/join_wifi_pan.png" alt="Join WiFi PAN" width="200"/></p>
- **Wireless LAN:** join your own Wi-Fi from **Connectivity** in the Web UI, after connecting once by one of the methods above. Joining and getting an address can take up to a minute; the Web UI waits for it.
- **Wireless LAN over SSH** (`root` / `PGenerator!!$`): add the network to `/etc/wpa_supplicant/wpa_supplicant.conf` and restart the WiFi client; the Pi joins it on every boot from then on.

  ```bash
  wpa_passphrase "YourNetwork" "YourPassword" | grep -v '#psk' >> /etc/wpa_supplicant/wpa_supplicant.conf
  /etc/init.d/wpa_supplicant restart
  ```

</details>

### 🔀 Coming from the original project?

OTA updates stay within one `MAJOR.MINOR` family, with one bridge: 2.13 goes to 3.0. 2.13 needs a new kernel module, so a Pi on upstream 2.12.x cannot update to the fork over the air. To switch:

1. Export your settings with **Export System Settings** in the Web UI.
2. Flash the latest fork image (see above).
3. Import the backup, then use **Check for Updates** to reach the newest release. A Pi on 2.13.51 or older is offered 2.13.52 first; check again from there to get 3.0.

From then on the Pi follows this fork's releases. The update source is `usr/share/PGenerator/update-channel`, and an `update_repo=owner/repo` line in `PGenerator.conf` overrides it. That line is edited as root on the Pi only: the Web UI, port 85 and a backup import leave it as it is (an imported backup keeps the Pi's own `update_repo`, `ip_pattern` and `port_pattern`).

### ⬆️ Updating

- **Web UI:** **System → Software Update → Check for Updates → Install Update.** The page checks on its own after it opens; when a newer release is out, a badge on **System** in the navigation says so. The dialog shows the release notes and download progress, then restarts the service. The release dropdown also lets you reinstall the current release or roll back to an earlier one, as long as that release carries a signature (the updater refuses unsigned ones). Coming from 2.13.51 or older, install 2.13.52 first: only from there does the updater offer 3.0.
- **SSH** (`root` / `PGenerator!!$`):

  ```bash
  /usr/sbin/pgenerator-update check   # is there something newer?
  /usr/sbin/pgenerator-update apply   # install it
  ```

---

## 🎨 What rampecho does

rampecho is a free, open-source display calibration suite for the Raspberry Pi 4 and Raspberry Pi 5, built around a precision HDMI test pattern generator. It produces SDR, HDR10, HLG and Dolby Vision patterns. The calibration software on your laptop drives it over TCP/IP, or it runs closed-loop SDR and HDR workflows on the Pi itself with a USB colorimeter.

- **Precision HDMI patterns:** full-screen patches, windows, APL backgrounds, custom RGB triplets and patch sizes, drawn through DRM/KMS.
- **HDR and Dolby Vision:** HDR10 (ST.2084 PQ with mastering metadata), HLG, standard and Low Latency Dolby Vision. AVI, DRM and DOVI infoframes are set correctly, and capabilities are detected from the EDID.
- **Network control:** Calman (UPGCI, port 2100), ColourSpace / LightSpace Network Server (UDP 20123 and outbound TCP, usually 20002), PiTPG and HCFR (TCP 85), DeviceControl, and the Resolve XML protocol (port 20002, outbound). UDP discovery runs on port 1977. Names and values a port 85 client sends never reach a shell or a path outside their directory, and templates never run as Perl (`EVALPATTERN` templates are refused, as `EVAL=` lines always were), and one that draws nothing (no `END=` line before its first `FRAME=`) is refused instead of answered `OK`: template names (`GETCONF`, `SETCONF`, `TESTTEMPLATE`, `SAVEIMAGES`) are file names without `/` or control characters, `FUNCTIONS` names are plain words, and `VIDEO` plays only with `omxplayer` or `pg_diag_video_player`, a file under the video directory and a duration such as `30s`. A refused request is answered `ERR` (`ERR:Refused: …` where the command has a reply). Device commands (`SET_BOOT_CONFIG`, `SET_DTOVERLAY`, memory, network, WiFi, Bluetooth, host name, governor, `REBOOT`, `HALT`) are refused unless **System commands over the network** is on (Settings → Network Access); patterns and signal settings work either way. A connection that starts like an HTTP request (other than the image list's `GET`) is closed unread, so a web page cannot send commands to these ports through a browser.
- **Web dashboard:** signal settings, diagnostic patterns, a live infoframe decoder, HDMI-CEC, networking, OTA, and meter measurements. The measurement workspaces can be hidden for pattern-only setups.
- **LG AutoCal (SDR and HDR):** on-device closed-loop calibration of LG TVs: 26-point greyscale, RGB balance, 3D LUT and HDR tone mapping, with an optional Tone Mapping Shadow Fix.
- **Meter workflows:** ArgyllCMS `spotread` with persistent sessions, greyscale, colour and saturation sweeps, CCSS management, and live ΔE and chromaticity charts.
- **Display profiles:** measured Windows MHC2 and KDE HDR cLUT profiles (ICC v2.2 / v4.4 with CICP), built in the browser.
- **mDNS:** reachable at `rampecho.local` and, for installed apps and bookmarks, `pgenerator.local`. Opening the page at `pgenerator.local` forwards the browser to `rampecho.local` (307, not kept by the browser); API calls under the old name are answered as before. The first time, the browser's WebUI settings (theme, layout, Auto-Cal resume, custom series backup …) come along: until 3.0.0 they were stored under the Pi's IP address, and a short hand-over page passes them to `rampecho.local` once, without overwriting anything already set there.
- **Field networking:** Bluetooth PAN, Wi-Fi AP, Ethernet.

---

<a id="calibration-software-compatibility"></a>

## 🤝 Calibration software compatibility

### Calman (Portrait Displays)

- **Protocol:** SpectraCal Unified Pattern Generator Control Interface (port `2100`)
- **Connect:** **Find Source** → Manufacturer `SpectraCal` (or `Portrait Displays`) → Model `SpectraCal - Unified Pattern Generator Control Interface`. Enter the Pi's IP and connect.
- *Calman control:* rampecho applies Calman's commands for SDR / HDR10 / HLG, EOTF, colorimetry, format and mastering metadata in real time. In Calman 2026 the UPGCI source itself only has an HDR switch with EOTF and mastering metadata; colour format, bit depth, range, resolution and Dolby Vision are settings of the **Portrait Displays G1** source (*Connect as G1* below), or stay as set in Output. In HDR10, HLG and Dolby Vision the colorimetry stays BT.2020, the container these signals are defined in; a BT.709 gamut target is drawn inside it.
- *Dolby Vision needs the G1 source:* the UPGCI source does not send Calman's Dolby Vision command (`CONF_DV`). In a Calman 5.14 log, "Dolby Vision RGB Tunneling" sent the same commands as HDR10, so the output is HDR10. Connect as **Portrait Displays G1** instead, which sends it. Whether Calman Home offers the G1 source is not confirmed. Connecting the UPGCI source while Dolby Vision is on switches the output to SDR (its handshake sends `HDR_ENABLE:False`), in the range Output had before Dolby Vision, when that was switched on in the WebUI or over the API with 2.13.48 or later.

<details>
<summary><b>Calman in detail: bit depth, Dolby Vision container, modes, range, windows, refused settings</b></summary>

- *Bit depth:* the Calman thread follows the configured bit depth. 10-bit codes stay exact. Calman sends a grey it holds as a percent level in 10 bit whatever its bit depth setting says (20 % Limited is 239), and RGB triplets as 8-bit codes times 4. On an 8-bit output a whole-percent grey gets the 8-bit code of that percent (Calman's own 8-bit formula: 2 % Limited is 20, where rounding the 10-bit code 82 gives 21); any other code 8 bit cannot carry goes to the nearest code, with a notice for the patch. The `RGB_S`, `RGB_B` and `RGB_A` patches and their backgrounds are converted this way (a rounded background has no notice of its own); a `CommandRGB` flagged as 10 bit keeps the nearest code. In Full range a percent grey whose 10-bit code is a multiple of 4 cannot be told from a triplet and keeps code/4, which can be one code off.
- *Dolby Vision container:* in a Calman session, Standard Dolby Vision signals the **P3-D65** container (BT.709 YCC matrix and P3 `rgb_to_lms` in the metadata), as PGenerator 1.6 did: Calman's Dolby Vision patches are RGB of its P3 target (red is 504,64,64). **Dolby Vision with Calman** in Output switches to BT.2020, the container versions up to 2.13.45 signalled; there the same patches are BT.2020 colours and measure more saturated than Calman's targets, while greys are the same. The container applies from the first picture Calman shows (or from Calman switching Dolby Vision on itself) until Calman disconnects, to everything shown in Standard Dolby Vision in that time, the WebUI's own patterns and measurements included; a Calman that connects and shows nothing changes nothing. When the last Calman session ends, Dolby Vision that stays on goes back to BT.2020, which the WebUI's own patterns and measurements are computed for: the renderer restarts once for it and the last patch is no longer shown. Low Latency Dolby Vision has no container of its own and is not touched.
- *Dolby Vision metadata with Calman:* for the same time the Standard Dolby Vision packet is the one Calman's own Murideo 6G/7G and VideoForge Pro drivers hand their generator (found in Calman's `calmanv5.dll`; PGenerator 1.6 starts from Calman's Relative packet but sets the colour-space byte from its conf and always adds the run-mode block): Perceptual, Absolute or Relative by Calman's mode, only the L1 and run-mode blocks, metadata id 0, byte for byte in the default P3-D65 container with source PQ 62/3696 and diagonal 42, and no start sequence without the run mode. One byte differs from Calman's Relative packet: `signal_color_space` stays 0 (YCbCr), as ETSI GS CCM 001 defines it and PGenerator 1.6 sends it, where Calman's packet carries the reserved value 1. Absolute and Relative are then PGenerator 1.6's packets byte for byte. Without Calman Standard Dolby Vision sends PGenerator 1.6's packet (Perceptual with the run-mode block, run 0), a PiTPG client PiTPG 2.0.3's. All three packets keep metadata id 0 also when the mode or the metadata change, as Calman, PGenerator 1.6 and PiTPG send it; ETSI GS CCM 001 (6.3.1) asks for the id to step on each change.
- *Modes:* `CONF_FORMAT` requests resolve to the EDID copy of a mode rather than the userdef boot mode. G1 sessions start at Calman's RGB 8-bit default.
- *Range:* the output follows Calman's range commands. A G1 session starts at the range on the cable (the Range setting in Output), which the Pi reports to Calman; without that report Calman's G1 source forces Limited at every connect. **Range with Calman** in Output keeps the range Full or Limited for the whole session whatever Calman asks for; set Calman's patterns to the same range then. The UPGCI source has no range setting; in Calman 2026 its patches arrived as video levels (20 % grey is 240 of 1023) whatever range the Pi reported, so they fit a Limited output. On YCbCr the cable stays Limited and *Always Full* means Calman's patterns are read as 0-255.
- *Windows and APL:* fixed, custom and gray-surround APL windows (`RGB_S`, `RGB_A`, `CommandRGB`, `10_SIZE`, `11_APL`). With limited range, window backgrounds are drawn at black.
- *Unsupported formats:* a YCbCr 4:2:0 request gets a NAK, and the WebUI shows a notice. The current format stays.
- *Patches rampecho cannot draw:* YCbCr patches (`YCC_A`/`YCC_B`/`YCC_S`), uploaded pictures (`PUSH`) and `IMAGE` names without a G1 plate get a NAK, so Calman does not measure the previous pattern in their place. The capability list no longer offers `YCC_*` and `PUSH`; Calman 5.17 (`calmanv5.dll` 5.17.3.6) sends its patches as RGB only.
- *Refused settings:* settings the Pi or the display cannot carry (link bandwidth, missing EDID support for a format, depth or HDR mode) get a NAK. The output stays as it was, the WebUI shows the reason and what works, and patches get a NAK until Calman sends settings that work (or disconnects). The same applies to port 85 clients (`ERR:Refused: …`).
- *YCbCr is always Limited:* with Range Full on a YCbCr output (Calman, LightSpace), the full-range codes are converted to studio range (0–1023 → 64–940) and the AVI infoframe says Limited, also on modes without a CEA VIC.
- *Session safety:* pattern state is cleared on session start, shutdown and disconnect.

</details>

- *Connect as G1:* Calman can also connect through **Find Source → Portrait Displays G1** and controls rampecho completely that way: patches, signal modes and every G1 specialty pattern (Basic Alignment, Warm-Up, Granger Rainbow, Brightness, Contrast, Color Bars, SMPTE, ANSI checkerboards and the rest). The same 19 patterns are in the WebUI under Patterns.
- *Compatibility note:* rampecho is an independent community project, not affiliated with or endorsed by Portrait Displays. Make sure your Calman license and workflow comply with the vendor's terms.
- *License note:* Portrait Displays removed UPGCI from Calman **Home** licenses starting with 5.15.x (2024). Home users need 5.14.x or older, a professional tier, or other software (ColourSpace, HCFR).

### ColourSpace / LightSpace CMS

For **PiTPG** on a Pi 4, update to **3.0.31** or later via **System → Software Update**, including after flashing the 3.0.30 image. **Network Server** patch control works from **3.0.30**. Use one connection at a time in a ColourSpace Profiling window.

**Network Server** is the simplest way to check patches.

1. Before connecting, set the desired signal and output depth on the Pi. For a first check use SDR, RGB Full and 8 bit. In ColourSpace **Settings**, match **Patch Scale / Resolution** to Full and 8 bit.
2. Open **Hardware Options**, select **Network Server**, leave the default port at `20002` and click **Connect**. Wait for the Pi under **Connected Clients**. The dashboard can label this session **LightSpace**.
3. Set **Calibration Patches** to **Automatic**. In **Manual Measure**, change the RGB values and check that the window changes. For 10-bit testing, disconnect, select 10-bit output on the Pi and 10 bit in ColourSpace, then reconnect.

If the list stays empty, check that discovery is enabled and both devices are on the same LAN. ColourSpace announces the server over UDP `20123`. The Pi then connects back to the PC on the TCP port shown in ColourSpace. Allow ColourSpace on the PC's private network. If the Pi is listed but the patch stays black, check **Calibration Patches** and the installed rampecho version.

**PiTPG** also lets ColourSpace change the signal. ColourSpace 2.0.0.2541 can show **Error** during connection if an optional image folder is empty. From 3.0.31, rampecho offers its built-in **PiTPG Pixel Check** in those empty folders. Existing images and previews keep their usual entries.

In **Hardware Options**, select **PiTPG**, enter the Pi's numeric IP address in **Network Address** and click **Connect** (TCP `85`). Check the signal settings ColourSpace applies, then select **Calibration Patches → Automatic**. If connection fails, use Network Server for patches and include the exact ColourSpace build and error when reporting the problem.

<details>
<summary><b>PiTPG in detail: what it does, codes and depth, differences</b></summary>

- *What it does:* PiTPG protocol 2 as PiTPG 2.4.6 answers it (features `images`, `info`, `support_file`, `check_patterns`; reported edition `basic`): settings with PiTPG's value ranges, rolled back when one is refused, and after a refusal patches are refused until settings that work come or ColourSpace disconnects (HDR metadata sent in between waits until then); modes matched to the display's own list within 0.005 Hz, the EDID's timing preferred over the userdef boot mode; patches whose reply carries the DRM flip that showed them (sequence, time, frame period); the 11 test patterns (Contrast, Brightness, ANSI 1/2, Corner Box 1/2, Probe Alignment, Granger, horizontal and vertical ramps, FALD) drawn in the last patch's window; a peak note for HDR10 and Dolby Vision patches above the display's declared peak; the ColourSpace PiTPG image browser (`images_list`, `image_show`, `image_off`) with built-in Chroma Check, Pixel Check, 10-bit Bit Depth Check, HDR Steps and HDR Steps Metadata Cycle, rampecho's diagnostic charts (`Rampecho Range Check`, `White Clipping`, `Black Clipping`, `Overscan`, and the 19 `Rampecho G1` SDR plates), user images (`/var/lib/PGenerator/images`) and video clips (`/var/lib/PGenerator/video`), and multi-frame blinking templates; plus `info`, `support_file`, HDMI info, EDID, InfoFrames, log and kernel log as texts.
- *Codes and depth:* as in PiTPG, patch codes go out unchanged: the patch scale (Full, Legal, Extended) sets the RGB range in the AVI infoframe, not the codes (in TV-led Dolby Vision it sets the range of the Dolby signal instead: Full gives full-range tunnel codes and metadata, Legal and User limited ones, Extended is refused), and the link follows the patch, test-pattern and image bit depth (8-bit patches and test patterns on an 8-bit link; 10-bit patches, 10-bit test patterns and 10-bit images such as Bit Depth Check or HDR Steps raise the link to 10-bit where the mode and display carry it, and refuse with the reason where they do not; HDR10/HLG mode switches without an explicit `max_bpc` promote to 10-bit where supported and stay on or fall back to 8-bit otherwise; a 10-bit depth in the settings, sent or kept from before, is a ceiling as in PiTPG: where the mode, format or display cannot carry 10-bit, such as 4K 60 Hz RGB or YCbCr 4:4:4 on the Pi 4, the settings are applied at 8-bit with the reason in the output's depth note instead of being refused, 8-bit patches, test patterns and charts are shown, only 10-bit ones are refused, and 10-bit comes back with the next mode that carries it (a session that ends on such a mode leaves 8-bit set, as the earlier 10-bit would be refused there); TV-led Dolby Vision stays on its 8-bit tunnel link with either). Both end with the next settings change and when ColourSpace disconnects, and the output settings in effect before them come back.
- *Differences from a PiTPG:* Granger is not drawn in Dolby Vision, 10-bit images are refused while Dolby Vision is active (the renderer's image path in Dolby Vision is 8-bit), YCbCr with a Full scale is refused (YCbCr is always Limited), SDR YCbCr with BT.2020 constant luminance or opRGB is refused (the renderer has no matrix for them), HDR Steps is refused with a mastering peak outside 1 to 10,000 cd/m², the output's depth note stays until the next settings change, and refused settings are put back rather than kept, and their refusal ends when ColourSpace disconnects. Low Latency Dolby Vision keeps PB5 0 as PGenerator 1.6 sends it, also where PiTPG sets 0x10 for a display that declares Low-Latency-HDMI, so the mode text names the display's own colour container, not a BT.2020 one. Ted's Edition content is not part of it.

</details>

### HCFR

- **Protocol:** network pattern generator commands (port `85`)
- **Connect:** **Measures → Generator → Configure** → `Network`, then enter the Pi's IP.
- Generator behaviour has been cross-checked against the upstream [HCFR](https://github.com/hcfr/hcfr) source. HCFR itself is not bundled.

### Resolve protocol (Calman / HCFR / DisplayCAL)

- **Protocol:** XML calibration protocol (port `20002`). rampecho connects *outbound* to the calibration PC, which helps across subnets.
- **Connect:** in the Web UI's **Resolve Protocol** card, enter the PC's IP and port and click **Connect**.
- **Range:** the protocol carries no range. The codes are drawn as sent, in the range set in Output; Resolve neither changes the range nor gives one back when it disconnects. Set the client's levels to the display's input range: on RGB Limited (and on YCbCr) the client sends video levels (DisplayCAL: Output levels *Auto* detects it, or *TV RGB 16-235*; ColourSpace: Patch Scale *Legal*), on RGB Full it sends full range.
- **Bit depth:** the XML's `bits` is the precision of the patch codes, not an output setting. The output keeps the depth set in the WebUI: 8-bit codes on a 10-bit output take the same 8 → 10-bit step as the G1 patches, 10-bit codes on an 8-bit output are scaled to 8 bits by the renderer.
- **Windows redirect helper:** `tools/PGenerator-Resolve-Redirect.bat` forwards Calman's local port 20002 to the Pi.

### DeviceControl

- UDP discovery on port `1977` (`"Who is a PGenerator"` → `"I am a PGenerator <name>"`) plus TCP pattern control. With the stock hostname, the device advertises itself as `PGenerator+`.
- **Bit depth of the codes** (every classic port `85` client): the shape names it (`RECTANGLE10bit`, `CIRCLE8bit`), for a template its `BITS=` line or the ninth field of the request. Codes without one are 8-bit whatever depth the output has, as in PGenerator 1.6. The one exception, which 1.6 does not make, is a 16-bit picture alone on black (`0,0,0`): it keeps its 10-bit codes on a 10-bit output. With another background or a second draw, name its depth (`IMAGE10bit`). A code its depth does not have (722 without a depth, 1024 as 10-bit) is refused with the reason (`ERR:Refused: …`) and the pattern before stays; PGenerator 1.6 answers `OK` there and draws nothing, or white with a template.

---

## 🗺️ Web UI tour

Served on **port 80** at `http://rampecho.local`. It has a **Desktop** layout with a sidebar of workspaces and a **Tablet** layout for tablets and phones: a bottom tab bar opens one workspace at a time (Output first), with draggable, collapsible cards. The layout is chosen in Settings → UI Settings.

**Output**

- Signal mode (SDR / HDR10 / HLG / Dolby Vision), resolution from the EDID, bit depth, colour format, colorimetry, range, and HDR10 and DV metadata (with hints for measuring Dolby Vision); **Range with Calman** (follow Calman, or always Full / Limited) and **Dolby Vision with Calman** (P3-D65 or BT.2020 container for Calman's Dolby Vision patches).
- Options the Pi or the display cannot carry stay visible but locked, with the reason.
- A **Sent** line in each setting field shows what is actually sent, checked against the setting, and any quiet adjustment; banners show refused settings (with what works), HDMI link interruptions during a measurement and a test EDID in use.
- Shows a banner while no display is connected.
- Moving the cable to the other HDMI port keeps the resolution (the mode is followed by its timing, not its list position) and the output follows the cable.
- Below it the **Signal Self-Test**: draws known codes in every signal mode and over the connections of Calman, port 85, PiTPG and Resolve and reads the scanout back, next to link depth, range CSC, AVI infoframe, HDR metadata and the Dolby Vision infoframe

**Patterns**

- Calman G1 plates (favourites Basic Alignment, Warm-Up, Granger Rainbow, plus all others; Basic Alignment doubles as an overscan check: numbered rings 1 to 5 % in from each edge, so the outermost ring still visible shows how much the display crops)
- The test images Range Check (sub-black codes show whether the display decodes the signal as Limited or Full, next to the range on the cable; an EDID check from the display's EDID and the Pi's AVI infoframe says whether the display on Auto should match), White Clipping and Black Clipping (drawn for the signal on the cable, not the mode selected in Output; HDR10 bars carry the same codes as SDR's, the ones printed under them)
- In HDR10 **HDR Steps** (PQ bars up to the applied Max Luma: the last bar you can tell from its neighbour is where the display clips) and the **HDR Metadata Cycle** (the mastering peak and MaxCLL on the cable change every 6 s under an unchanged picture: a display that follows the metadata changes its tone mapping with each step; it ends by itself after 30 minutes)
- Your own uploaded images and videos — single files, multi-file and folder bulk uploads, drag and drop, or `.zip` archives, with a once-per-batch choice between direct Pi video player playback (8-bit SDR; see limits below) and browser-prepared renderer previews, plus a file manager with filter, search, quick playback, delete (the bin of a row asks in place: confirm or keep), bulk delete and SCP/SFTP directory support (`/var/lib/PGenerator/video`, `/var/lib/PGenerator/images`)
- **Playlists** you step through with the TV remote; "Show menu on TV" opens the on-screen pattern menu

**Calibration**

Meter detection, single and continuous reads, series runs (Greyscale 21/11, Colors 30, Saturation 24), charts, and session export

**Meter Profiler**

Meter correction (CCSS) editor and preview

**3D LUT · Display Profiler**

LUT handling, MHC2 / KDE HDR profile building

**Connectivity**

Wi-Fi client, access point and Bluetooth in one Network card, LG TV control (pairing, AutoCal: greyscale, 3D LUT, HDR tone map, Shadow Fix) and the Resolve client; on Tablet and Phone also HDMI-CEC

**System**

Device info: CPU, memory and temperature with meters, plus board, hostname, resolution, uptime, RAM and the network interfaces; GPU memory (asks before the required reboot) and CPU **Scaling Type** (Performance recommended, applies at once) are set in their tiles. Below the device info: Software Update (with notes, progress, rollback) and Download Logs

**Live Information** (right-hand drawer on Desktop)

Active signal, the infoframe decoder (AVI, DRM and SPD), the measured HDMI link depth and clock, and HDMI-CEC with the TV remote. Updated while open; a failed read says how old the frames on screen are. On Tablet and Phone the infoframe decoder is a card in **System**

**Settings**

Layout, zoom, **16 themes** in a Dark and a Light group (Glow is the default), Show/Hide for the Measure workspaces, settings backup and restore, and **Network Access** (whether software on ports 85 and 2100 may send device commands such as boot configuration, network or reboot; off by default)

**Don't need the meter tools?** Settings → UI Settings → **Measure Workspaces → Hide** removes Calibration, Meter Profiler, 3D LUT and Display Profiler from the navigation, along with the meter status in the header. Saved measurements, profiles and LUTs are kept, and **Show** brings everything back. The choice is stored per browser.

The header shows the connection, HDMI display, calibration software, meter and temperature at a glance. Restart and power-off are one tap away. The power-off dialog has a box, ticked every time, that sets SDR 1080p 60 Hz for the next start: the Pi writes it into its configuration as it halts, once the output has stopped, so the signal on the cable stays as it is until then and the next start begins in SDR 1920x1080 60 Hz instead of the last signal you set (for example HDR10 or Dolby Vision). Untick it to keep the signal as it is. Without a 1080p 60 Hz mode in the display's list, or without a display, only SDR is set and the mode stays; the page says so before the Pi goes down. Calibration software that is connected keeps its signal until the halt as well; the next start is SDR all the same.

<details>
<summary><b>Custom Diagnostic Video: Pi player limits</b></summary>

**Hardware decoding (H.264)**

- `pg_diag_video_player` uses the Pi 4's bcm2835 H.264 hardware decoder when `/dev/video10` identifies it and `pg_v4l2_player` is installed. ffmpeg only demuxes H.264 and inserts access-unit delimiters; decoded 8-bit YU12/NV12 DMA-BUFs go directly to a DRM overlay.
- The HVS scales the visible crop, preserves the display aspect ratio for unrotated input and converts YCbCr to RGB, with black borders.
- Clips with rotation tags or display-matrix side data use software ffmpeg autorotate before aspect fitting.
- On the hardware path, no decoded pixels are copied by the CPU.
- Constant frame rate is assumed.
- Measured on a Pi 4 (kernel 5.10): **1080p24 and 1080p60 H.264 test clips played in real time** (a 1080p60 clip at 3.65 Mbit/s: 60.0 fps; the player used about 2 % CPU at 24p, software decoding about 270 %).
- A clip far beyond H.264 Level 4.2 (frames of about 800 KB, about 380 Mbit/s) stalled for about 250 ms at times.
- At a lower output refresh, an older late frame is dropped only when a newer decoded replacement is already available.
- Decode-ahead continues during a pending flip.
- A lone late frame is shown and the pacing clock is re-anchored, so a slightly slow decoder keeps presenting instead of freezing while discarding every frame.
- Decoder-limited playback can still run below real time.
- Logs report completed flip FPS, `late_drops`, `error_drops` and `reanchors`.

**Other codecs and software decoding**

- Other codecs, including HEVC, keep software decoding.
- Expect about **1080p24–30 at H.264-class bitrates**, depending on the clip.
- **4K HEVC is not real time: 0.255× measured** on the Pi 4 (2026-11-12).
- **HDR10 clips are not played:** 1080p HEVC Main 10 at 10 Mbit/s decoded at 0.80× real time in software and at 0.48× with the conversion to 10-bit RGB (2026-11-13); this image's ffmpeg has no hardware HEVC decoder.
- Hardware admission requires known Baseline/Constrained Baseline/Main/High/Constrained High, progressive `yuv420p` or `yuvj420p` (8-bit 4:2:0).
- High 10, 4:2:2, 4:4:4, interlaced input and unknown profile/pixel-format/field-order metadata go directly to software; their hardware correctness is unconfirmed. ffprobe is required for source admission in both paths.
- A missing executable, nonzero probe exit, unreadable metadata or no selected video stream refuses playback before anything is stopped: a refused request leaves the current video or pattern on the output.
- The maintainer verified ffprobe 7.0.2-static on the Pi and support for the side-data query; deploy ffprobe with images where it is absent.
- Both probe and software output explicitly select the first video stream (`0:v:0`).
- Software applies `fps=min(source_fps, output_refresh)` before scaling when the configured output refresh is known; this drops excess frames without duplicating a slower clip.
- A direct invocation without refresh cannot apply this cap.
- CPU-limited software decoding may still run below real time.
- Browser-prepared previews remain a separate renderer path: up to three seconds at eight frames per second, not full-rate clip playback.

**Output timing**

- The daemon passes the **exact configured timing** (clock, syncs, totals and flags) to both DRM players.
- Active and advertised modes must match it, including the interlace flag (picture-aspect annotations are excluded from the timing comparison); modetest's 30 fps for 1080i is treated as 60 fields/s and cannot select 1080p30.
- Console restoration may have changed the active mode on renderer exit.
- Logs distinguish `active-exact` and `configured-exact`; unavailable/unrepresentable configured timings are refused.
- Direct CLI use without an exact timing retains its legacy selection rules.
- Port-85 VIDEO calls without dimensions use the configured renderer size.
- Interlaced output timing/presentation still needs verification on the Pi.

**Output at the clip's frame rate**

- **Play at the clip's frame rate** (the checkbox under the video picker, on by default; `"match_frame_rate":true` in a `/api/pattern` request, off by default there) replaces that timing for one clip: a progressive clip plays in the configured resolution at its own frame rate (23.976, 24, 25, 29.97, 30, 50, 59.94 or 60 Hz), or at the lowest whole multiple of it, when the display lists such a mode.
- The source check reports the clip's rate (`avg_frame_rate`); the daemon picks the mode from the display's list and hands its exact timing to the player, which refuses a timing the display does not advertise.
- The pixel clock never exceeds the configured mode's, so a 60 fps clip on a 30 Hz output keeps 30 Hz.
- An interlaced configured mode, an interlaced clip, a clip without a steady frame rate and a rate the display does not list keep the configured timing; the answer and the log say which mode plays.
- The configured mode comes back when the clip ends.

**Colour: what is accepted**

- Both paths produce an **8-bit SDR picture** and use tagged BT.601/709/2020 non-constant-luminance input matrices; only explicit bt709, bt470bg, smpte170m and bt2020nc matrix tags are accepted.
- Other matrices (including ycgco, ictcp and bt2020c) are refused in both paths.
- An explicit bt2020nc matrix additionally requires known, supported primaries and transfer tags for every codec; it never inherits the untagged SDR assumptions.
- Correctly tagged bt2020nc input with supported primaries/transfer can be converted, but BT.2020 primaries remain refused without gamut mapping.
- Untagged H.264 SD defaults to BT.601, HD (source height >576) to BT.709.
- If a successful probe supplies no source height, unknown-matrix software input uses BT.601 and logs that default.
- Probe failure never becomes an unknown-colour default.
- Explicit matrix tags still win when available.
- The software scale filter specifies the same input matrix before resizing.
- A matrix conversion does not convert source primaries.
- Both paths accept only **BT.709 or SD BT.470BG/SMPTE 170M/SMPTE 240M primaries**, plus unknown/empty tags under the SD/HD default rule.
- BT.470M (Illuminant C), BT.2020, Display P3, DCI-P3, XYZ and all other unsupported primaries are refused because no gamut mapping to Default RGB output is implemented.
- Transfer admission accepts BT.709, BT.470M/gamma22, BT.470BG/gamma28, SMPTE 170M/240M, sRGB (iec61966-2-1) and the SDR BT.2020-10/12 functions.
- PQ (smpte2084), HLG (arib-std-b67), linear/logarithmic, cinema/extended-gamut and other unsupported transfer tags are refused.
- Reported stream-level DOVI configuration records, mastering-display metadata, content-light-level metadata and other identified HDR/Dolby Vision side data are refused.
- **HEVC requires known, supported matrix, primaries and transfer tags**: unknown/empty HEVC colour metadata is refused because raw bitstream HDR SEI or DV without container signalling can escape a stream-only probe.
- A first-frame sample cannot establish that later frames are SDR, so the player does not use that as certification.
- Use a correctly tagged SDR source; there is no exhaustive bitstream HDR/DV check.
- Unknown/empty transfer tags for other codecs in a successful probe assume SDR; they cannot verify the actual source gamut/transfer.
- Unknown source height is logged and uses the documented BT.601 software default.
- The player does not tone-map HDR or add HDR metadata.
- Stopping the renderer normally requests an HDMI reset to **RGB, 8 bpc SDR**, Default colorimetry and Automatic RGB range.
- Both `pg_v4l2_player` and the rebuilt `drm_player` independently **check exposed connector properties before their first modeset**: nonzero HDR metadata, active/malformed/unreadable DOVI blobs, YCbCr output, deep colour, non-default colorimetry/range, or unreadable properties refuse playback.
- A zero DOVI property or a readable 12-byte renderer-layout DOVI blob with `dv_status=0` is accepted; the committed DV-off blob is retained.
- They do not blindly clear DOVI (zero alone can leave a VSIF latched on these kernels).
- A software fallback cannot bypass this check.
- These property checks are not HDMI packet readback; cable signalling and conversion remain Pi verification.
- The wrapper no longer selects unverified fb/OMX backends automatically.
- Deploy the rebuilt `drm_player` with this wrapper.
- This is not a bit-exact calibration pattern source; HDR playback remains open.

**Sessions, stop and restart**

- The daemon performs a bounded read-only source metadata preflight **before stopping the renderer**; the wrapper repeats admission at launch.
- If the launch returns a non-OK answer (including a connector/timing refusal), it stops any partial video child and restarts the renderer using the prepared default pattern.
- DRM-dependent checks still require the renderer to release DRM master.
- After the initial acknowledgement, the root helper's session record (/run/PGenerator_video/session, PID plus process start time, in a directory only root can write, so no other user can plant, swap or block it) is the only record of who owns the output; every path that acts on it re-reads it under the renderer lock, including forked WebUI apply workers, so none relies on a copy of daemon state.
- While that session is alive, renderer starts, hotplug starts and apply restarts are deferred (an apply reports the restart as deferred).
- When the session ends (playback failure or completion), the daemon stops any tagged orphan of that session, consumes the stale record once and brings the renderer back through the normal pattern start with its existing DRM-race retries; without a display it waits for hotplug, which then also draws the boot plate.
- If the renderer still does not start with a display connected, the daemon logs it and posts a WebUI notice (a renderer stuck in the HDMI driver needs a Pi restart); the notice is withdrawn once a renderer runs.
- Socket polling is capped at one second during active playback, and the socket loop and pattern requests with the renderer running take the renderer lock only when a record exists or a renderer start is due, so a WebUI apply restart does not hold up Calman.
- Stop and new pattern requests stop the recorded session under the renderer lock, even if the request arrived during video startup.
- A daemon restart runs clean_files, then asks the root helper to clean a recorded session before any renderer or WebUI worker starts; an empty, partial or unparsable record is discarded without signalling any process.
- Versions up to 2.13.51 kept a bare PID in /tmp/PGenerator_video.pid.
- Root takes that file over (at daemon start, or at the next Stop, pattern or video request) only if it is a plain file of root's with a single link, read without following links or blocking; another user's file, a link, a FIFO or a directory at that path is ignored, and so is a hard link while its other name exists (a hard link to the current record is taken over by the same request that removes the record).
- A PID-plus-start-time file there is taken over and anchored like a current record.
- Until root has taken such a root-owned file over, it counts as a record: renderer starts stay deferred and the poll retries.
- Such a legacy record stops the old repeat helper with its timeout wrappers and players while that PID is still the old helper (`PGenerator_cmd.pl PLAY_VIDEO`); with the PID gone, only known player programs in that session; a PID now owned by another process (a kernel thread included) stops nothing.
- The helper never signals itself or its callers; only PID-plus-start-time records can anchor cleanup.
- An unrecorded new session cannot be acknowledged.
- Stop cleanup is limited to the verified video session (including timeout process groups and tagged orphans), so it does not kill a parallel source preflight.
- If cleanup of an ended session cannot be verified, the record is kept, renderer startup stays deferred (a WebUI apply reports the restart as deferred), a WebUI notice says the output stays off, and the cleanup is retried every 30 seconds; a session still running after a failed startup cleanup is stopped by Stop or a new pattern.
- Detached WebUI apply, packet-reader and PiTPG Granger workers drop inherited renderer locks before doing work.

**Start-up failures and watchdogs**

- A real hardware startup exit 1/2 before the first frame permits software fallback.
- Stops, signals, watchdog termination and fatal mid-stream errors do not start replacement players.
- The five-second first-frame deadline includes setup; a fifteen-second outer watchdog leaves time for cleanup.
- Ten seconds without a new presented frame is a fatal final exit.
- `OUTPUT` buffers use the allocation returned by the driver (requested sizeimage 4 MiB); an oversized access unit after startup is currently a fatal final error, to be checked with large-I-frame clips on the Pi.

</details>

<details>
<summary><b>Meter &amp; measurements in detail</b></summary>

- **USB meter detection**, and reports whether `spotread` is available.
- **Persistent read sessions**, so repeated reads skip the meter init cost.
- **Read Once** and **Continuous** modes.
- **Series:** Greyscale 21pt / 11pt, Colors 30, Saturation Sweep 24.
- **Patch controls:** settle delay (with **Auto** settling-time probe and **Adaptive** transition-delta scaling), patch size, APL windows, refresh-rate override (including **Non-refresh (Fast / Sample-and-Hold)** via `-y l -Y n` for sample-and-hold displays), OLED pattern insertion, **OLED 0% Black** fast-path (`Smart` verify-once, `Skip`, or `Measure all`), display-aware patch ordering (`smooth` for LCD/Mini-LED/projector, `thermal` for OLED/Plasma), and i1D3 AIO disable.
- **Low Light Averaging:** in series, Read Once and AutoCal, a patch below a chosen target Y is read 2 to 5 times and the reads are averaged in linear XYZ, with an optional **Adaptive stop** that ends early once consecutive reads converge (never below 0.1 cd/m²). The greyscale chart tooltip shows the number of reads and their spread. Continuous and ICC profiling read once.
- **Charts:** luminance, CCT, chromaticity, RGB balance, luminance tracking, CIELUV and CIEDE2000 ΔE. The greyscale ΔE average and maximum leave out the 0% step, as HCFR does; its bar and report row stay.
- **Chart zoom:** drag a box inside a greyscale chart's plot, or scroll on a chart's Y axis; **Reset zoom** at the chart's top (or a double-click on the plot) shows the whole chart again.
- **Simulated Meter:** without a USB meter, choose **Simulated Meter** in the Meter field to try the workflow with synthetic readings. A note under the field says they are not a measurement of the display; choosing **No meter connected** switches it off.
- **Supported meters:** Calibrite/X-Rite i1Display Pro Plus, i1 Pro, i1 Display Pro / ColorMunki Display, Datacolor Spyder 5 / SpyderX, ColorVision Spyder, Sequel Chroma 5.
- **Runtime:** bundled ArgyllCMS `spotread` 3.5.0 (armhf) at `/usr/bin/spotread`, with `spotread_wrapper.sh`, `spotread_measure.py`, `meter_session.sh` and `meter_series.sh`. Plain Linux USB/HID plus bundled udev rules; no proprietary drivers.
- **CCSS:** a bundled library in `/usr/share/PGenerator/ccss/`, display-type presets, and `.ccss` or spectral `.csv` uploads (stored in `ccss/custom/`). Import and `/api/ccss/validate` check the ArgyllCMS 3.5.0 file structure and spectral data before use; refusals name the field and value. CCSS files are limited to 1 MiB and 633 format fields. PGenerator additionally requires at least three spectral bands and three distinct nonzero spectra as admission policies. Distinctness is not a rank or linear-independence check. NUL bytes are allowed only as trailing zero padding outside an unfinished comment. Negative spectral samples remain valid. Legacy profiles are validated before and after optional keyword normalization, which must preserve all parsed header values; if normalization or saving fails, the valid original remains usable. Format/data blocks remain byte-identical, including files using lone-CR logical lines. Concurrent repair preserves a newer successful upload and cannot recreate a successfully deleted profile. File checks do not compute or certify the meter's correction matrix; even finite input values can overflow its numerical computation.
- **Projector base mode:** all five projector display types use the selected meter's generic Refresh mode on i1Display Pro/ColorMunki Display and Spyder 3/4/5, including reads without a Meter Profile, reads with a CCMX, and CCMX creation. ColorHug keeps its native Projector mode. Meters with neither selector report an unsupported display type; SpyderX keeps its General fallback for reads and series, projectors included. A SpyderX projector CCMX target retains the unsupported display-type refusal.

</details>

<details>
<summary><b>LG AutoCal (SDR &amp; HDR) in detail</b></summary>

On-device closed-loop calibration of LG TVs through the webOS calibration API. LG only; it needs a paired TV.

- **`meter_lg_autocal.pl`:** 1D greyscale plus 2-point / 20-point white balance.
- **`meter_lg_3d_autocal.pl`:** 3D LUT autocal. It probes a colour cube, fits the residuals into the TV's LUT and re-measures.
- **SDR and HDR10:** `sdr26` and `hdr20` DDC layouts. The Pi switches the HDMI mode itself.
- **Full AutoCal pipeline:** display type, meter profile and use case → pre-cal reads → 26-pt greyscale → 3D LUT → HDR tone map → optional Shadow Fix → post-cal reads. These are asked once, first (Dolby Vision has no use case, its output format is fixed), so the pre-cal reads already use the output format, meter correction, patch size and pattern insertion the calibration runs with. The meter profile is saved when you pick it, as in the greyscale wizard; display type and use case are applied only when you start the run, so cancelling leaves them as they were. When the use case changes the output, nothing is measured until the Pi reports the renderer running with a display on the cable; if it does not, the run does not start and the dialog says why (the greyscale wizard on its own does the same at its use case step). The settings stay saved, so the next try checks the live HDMI output on the Pi without re-saving and goes on once the renderer and display are ready.
- **Full AutoCal reports** pair Pre-Cal and Post-Cal charts for each series. The overview lists the average ΔE, its formula and the signed change (Post-Cal minus Pre-Cal). Select a series to inspect the plots and individual readings. A change is shown only when both passes use the same patches, targets and error formula. If neutral patches use a separate formula, the report lists both. If the meter returned invalid zero readings during 3D LUT profiling, both the result and the report flag the remeasured patches. The HTML works offline and prints on a light background.
- **Tone Mapping Shadow Fix:** probes the panel's post-cal DPG zones and trims the 0–30 % PQ shadow band, with revert-if-worse.
- **Panel stabilisation**, display-type presets, manual target white and black, live per-stage status, HTML and JSON reports, and restart-safe runs.
- **webOS 11 and later (webOS 26):** new pairings use LG's signed test remote identity, listed on the TV as "Test Remote App". A TV paired with an earlier version keeps its pairing; to move it to the new identity, remove the old entry under LG Connect Apps on the TV and pair again from Display.
- **Display Control writes are read back:** a setting counts as changed only when the TV reports the new value. A change the TV acknowledges but does not apply is shown as an error, and one it does not report back is shown as unconfirmed.

</details>

---

<a id="reference"></a>

## 📚 Reference

### 📡 Signal modes

- **SDR**: Rec.709, 8- or 10-bit, RGB Full / Limited or YCbCr (always Limited)
- **HDR10**: PQ (ST.2084), full DRM InfoFrame metadata, 10-bit (12-bit requests go out as bit-exact 10-bit)
- **HLG**: Hybrid Log-Gamma, 10-bit
- **Dolby Vision**: Standard (TV-led, 8-bit RGB tunnel; used for Calman DV) or Low Latency (LLDV, 12-bit YCbCr 4:2:2); with ColourSpace connected as PiTPG also full-range Standard and LLDV as RGB at the 10/12-bit depth the display's Dolby block lists

<a id="bit-exact-4k"></a>

### 📐 What goes out bit-exact at 4K

The Pi 4 sends at most **600 MHz** on the HDMI link, and only on HDMI0 (HDMI1: 340 MHz, no 4K 60 Hz). The link clock is the pixel clock × bit depth / 8; YCbCr 4:2:2 always travels in a 12-bit container at the pixel clock. For 4K (3840 × 2160):

- **4K 60 Hz, RGB / YCbCr 4:4:4, 8-bit** (594 MHz): **bit-exact**
- **4K 60 Hz, YCbCr 4:2:2, 12-bit container** (594 MHz): **bit-exact** (10-bit codes; 12-bit codes in Low Latency DV)
- **4K 24 / 30 Hz, RGB / YCbCr 4:4:4, 10-bit** (371.25 MHz): **bit-exact**
- **4K 60 Hz, RGB / YCbCr 4:4:4, 10-bit** (742.5 MHz): **not possible**: needs HDMI 2.1
- **4K 60 Hz, RGB / YCbCr 4:4:4, 12-bit** (891 MHz): **not possible**: needs HDMI 2.1

HDMI 2.0 ends at 600 MHz; anything above needs the FRL link of HDMI 2.1, which the Pi 4 does not have. rampecho **refuses** these settings with the reason and suggests what works instead (8-bit, YCbCr 4:2:2 or 24 / 30 Hz). A 12-bit RGB setting outside Dolby Vision goes out as 10-bit, and the Bit Depth field's **Sent** line says so.

The Pi 4's KMS driver sets the HDMI InfoFrames directly:

- **AVI:** colour format (RGB / YCbCr 4:4:4 / 4:2:2), colorimetry (BT.709 / BT.2020), quantisation range, VIC
- **DRM:** EOTF, mastering primaries, max/min luminance, MaxCLL, MaxFALL
- **Dolby Vision:** a DOVI output metadata blob from `PGeneratord.dv`, with DV capability detected from the EDID VSVDB
- **SPD:** a stock Pi kernel names the Pi "Broadcom Videocore", source type media player, and some displays treat that source type differently (an ASUS PA32DC limited LLDV to Rec.709 until it was removed, see Light Illusion's [HDMI InfoFrames](https://www.lightillusion.com/hdmi_infoframes.html)). The vc4 driver shipped with rampecho (Pi 4) never sends it; the card shows the packet enable bit read back from the HDMI block as proof

The Dolby Vision card shows what the display declares in its EDID Dolby block: peak and black luminance, supported interfaces (Standard / Low Latency) and primaries. Choosing Dolby Vision fills in the declared peak and black while Max/Min Luma are still at the factory 1000 / 0.005; otherwise it warns when Max Luma or the transport does not match (a higher Max Luma is fine to test the display's tone mapping) and sets the declared values with one button, and the measurement strip flags DV patches above the declared peak, which the display clips. With the Standard transport the card also shows the mastering display the DV metadata carries (`source_min/max_PQ`): by default the Dolby 62 / 3696 = 0.005–4000 cd/m², as in PGenerator 1.6, or the values a port 85 client sent; while ColourSpace is connected as PiTPG, Max/Min Luma as 12-bit PQ, as PiTPG 2.0.3 sets it (0.005 / 1000 cd/m² → 62 / 3079). In HDR10 the strip flags greyscale patches above the peak the display's HDR static metadata block declares (Desired Content Max Luminance, 50 × 2^(CV/32) cd/m²); most TVs leave that value out, so nothing is flagged for them.

### 🏗️ Architecture

```
Boot: /etc/init.d/rcPGenerator → /etc/init.d/PGenerator
  ↓
Start screen: pgen_bootscreen, animated on /dev/fb0 until the renderer runs (static splash.fb if it cannot run)
  ↓
Hardware init: USB gadget, WiFi AP, Bluetooth, DHCP
  ↓
Daemon: PGeneratord.pl (Perl TCP server)
  ├─ TCP port 85   — LightSpace / pattern protocol
  ├─ TCP port 2100 — Calman protocol
  ├─ TCP port 2101 — RPC service
  ├─ TCP port 80   — Web UI (HTTP + JSON API, gzip + ETag)
  ├─ UDP port 5353 — mDNS responder
  ├─ UDP port 1977 — Device discovery
  ├─ UDP port 20123 — ColourSpace Network Server discovery (outbound TCP to advertised port)
  ├─ UDP port 3529 — RPC discovery
  ├─ Spawns PGeneratord (C/C++ renderer, reads operations.txt) once a display is connected
  │    └─ PGeneratord.dv variant for Dolby Vision
  └─ Threads: main loop, device info, UDP discovery (x3), Resolve client, HTTP, mDNS,
              LG startup scan, HDMI link watch
```

**IPC:** the Perl daemon writes pattern descriptions to `/var/lib/PGenerator/operations.txt`:

```
PATTERN_NAME=TestPattern
BITS=8
DRAW=RECTANGLE
DIM=1920,1080
RGB=255,128,0
BG=0,0,0
POSITION=0,0
END=1
FRAME=1
```

`PGeneratord` reads this file and renders it through OpenGL ES on DRM/KMS.

Standard Dolby Vision stays wire-compatible with PGenerator 1.6 on port `85`. Clients send the same 8-bit `RGB`, `TESTPATTERN` or `TESTTEMPLATE` requests they send to 1.6. rampecho converts them internally from 8-bit to 12-bit Dolby source values and keeps the 8-bit HDMI tunnel, with 1.6's codes, exactly rounded. Clients must not send the internal `SOURCE_MAX` field. `10bit` declarations are accepted; in Standard Dolby Vision their codes land on 1.6's 8-bit grid, as in 1.6.

A client can advertise its name without detecting the version by extending `GETSTATUS`:

```
GETSTATUS:CLIENTNAME=PerceptualPro
```

PGenerator 1.6 treats this as a normal `GETSTATUS`. rampecho also shows the sanitised name in its status bar while the socket is connected. `CLIENTNAME:<name>` works as a standalone command, and so do the aliases `CLIENT_NAME` and `SOFTWARE`. `=` may replace `:`. Names are limited to 64 safe characters, and commands end with `0x02 0x0d`.

**Privilege separation:** the daemon runs as `pgenerator`. Privileged operations (config writes, service control, updates) go through `PGenerator_cmd.pl` via `sudo`, with the arguments base64-encoded in `PG_CMD`. sudo resets the environment for it and keeps `PG_CMD` besides its own short default list; the helper sets `PATH` to the system directories itself, so nothing the caller puts in its environment decides which programs run as root. The WebUI refuses cross-site requests, and it answers only under the device's own names: an IP address, `rampecho.local`, `pgenerator.local`, `localhost` and its host name (as set, and its first part bare or with `.local`). Any other name, a router's DNS name such as `pgenerator.fritz.box` included, gets a page (for `/api/` paths a JSON error) naming the IP address and `rampecho.local`. This keeps a web page from reaching the WebUI under a name of its own (DNS rebinding). It also answers local networks only: loopback, the private ranges (`10.x`, `172.16–31.x`, `192.168.x`), link-local (`169.254.x`) and `100.64–127.x` (carrier NAT, Tailscale and other VPNs). A request from any other address, such as a port forwarded from the internet, gets a JSON error. A proxy or tunnel on the LAN or on the device itself counts as local: what it forwards is served. The device's own networks (access point, Bluetooth, USB) can only be set to private ranges.

### ⚙️ Configuration

`/etc/PGenerator/PGenerator.conf`: flat `key=value`, no sections.

- `port_pattern` (`85`): TCP port for the pattern protocol (read-only)
- `color_format` (`0`=RGB, `1`=YCbCr444, `2`=YCbCr422): HDMI output colour format
- `colorimetry` (`2`=BT.709, `9`=BT.2020, `0`=Default): AVI InfoFrame colorimetry, in the numbering of the DRM `Colorimetry` property. HDR10, HLG and Low Latency Dolby Vision always use `9`, Standard Dolby Vision `0`
- `rgb_quant_range` (`0`=Auto, `1`=Limited, `2`=Full): RGB quantisation range (YCbCr always goes out Limited)
- `calman_range` (empty or `0`=follow Calman, `1`=Limited, `2`=Full): Range with Calman: replaces the range Calman asks for while it is connected, its Default included (not in Dolby Vision; on YCbCr the cable stays Limited and `2` reads Calman's codes as Full)
- `calman_dv_container` (empty or `2`=P3-D65, `1`=BT.2020): Dolby Vision with Calman: the container Standard Dolby Vision signals in a Calman session, from the first picture Calman shows (`dv_profile` follows it, and `dv_packet` is `calman` for Calman's metadata packet; BT.2020 and PGenerator 1.6's packet for every other session without a PiTPG client, a PiTPG client keeps its own container and gets PiTPG's packet)
- `max_bpc` (`8`, `10`, `12`): Bits per channel. In Dolby Vision Standard the link is 8-bit whatever is set here (a POST naming 10 or 12 is told so in `adjusted`); Low Latency YCbCr 4:2:2 is always 12
- `eotf` (`0`=SDR, `2`=PQ, `3`=HLG): Transfer function
- `primaries` (`0`=Rec.709, `1`=Rec.2020, `2`=P3/D65, `3`=P3/DCI, `4`=P3/D60, `5`=red 0.6703,0.3297, green 0.2606,0.6732, blue 0.1442,0.0512 with D65 white): Mastering display primaries
- `max_luma` / `min_luma` (nits, e.g. `1000` / `0.005`): Mastering display luminance. The port 85 command `SET_PGENERATOR_CONF_MIN_LUMA` counts in steps of 0.0001 nits, as in PGenerator 1.6
- `max_cll` / `max_fall` (nits): Content light level metadata
- `dv_status` (`0`=off, `1`=on): Use the Dolby Vision renderer
- `is_hdr` / `is_sdr` (`0` / `1`): Signal mode flags
- `is_ll_dovi` / `is_std_dovi` (`0` / `1`): Dolby Vision mode flags
- `dv_transport` (`standard`, `lldv`=Low Latency): Dolby Vision transport; `is_ll_dovi`, `is_std_dovi` and `dv_interface` follow it
- `dv_interface` (`0`=Standard, `1`=Low Latency): DV interface type
- `dv_map_mode` (`0`=Perceptual, `1`=Absolute, `2`=Relative): DV source-mapping mode of the `.dv` renderer
- `dv_metadata` (`2`=Perceptual, `3`=Absolute, `4`=Relative): Calman metadata-mode bookkeeping
- `dv_color_space` (`0`): Kept for clients that send it; no effect on the signal: the Standard DV packet signals YCbCr (`signal_color_space` 0, ETSI GS CCM 001 table 6) in every mode, also where Calman's own Relative packet carries the reserved 1
- `dv_packet` (empty, `calman` or `pitpg`): the form of the Standard Dolby Vision metadata packet, set by the daemon: `calman` while a Calman session holds the Dolby Vision container (Calman's own packet), `pitpg` in Standard Dolby Vision while a PiTPG client is connected (PiTPG 2.0.3's), empty for PGenerator 1.6's (a posted value is ignored)
- `dv_signal_range` (`1`=Limited, `2`=Full): Standard DV tunnel range (a PiTPG client's patch scale sets it)
- `dv_ll_rgb` (`1`=RGB, empty=YCbCr 4:2:2): Low Latency DV as RGB (a PiTPG client's colour format sets it)
- `dv_pq_source` (`luma`, empty): Standard DV mastering PQ from Max/Min Luma (set for a PiTPG client); empty: 62 / 3696 unless `dv_minpq`/`dv_maxpq` are set
- `dv_tunnel_grid` (`1` or `0`, in `GET /api/config` only): whether Standard Dolby Vision goes out in PGenerator 1.6's tunnel, on its 8-bit grid (Standard transport, no PiTPG client, no full-range PiTPG tunnel, a Pi 4); the WebUI's meter series follow it, the Patch Companion's included. Not a setting: a posted value is ignored
- `dv_vsif_form` (`1`=HDMI 1.4b PB4/PB5 0, `2`=Dolby form, empty): Standard DV infoframe form; the daemon leaves it empty so the kernel's own HDMI 1.4b VSIF (PB4 0x20, PB5 0x01, matching Murideo SIX-G and PGenerator 1.6) goes out (a posted value is ignored) and deletes a `1` or `2` from an older version at the next Dolby Vision renderer start
- `dv_ll_bt2020` (`1`, empty): Low Latency DV with PB5 0x10; the daemon leaves it empty (PB5 0, as PGenerator 1.6; a posted value is ignored) and deletes a `1` from an older version at the next Dolby Vision renderer start
- `update_repo` (`owner/repo`): Optional: override the OTA source (default from `update-channel`). Read-only like `ip_pattern`/`port_pattern`: set it as root in the file; `POST /api/config`, port 85 and a backup import leave it as it is
- `port85_system_commands` (`1`, empty or `0`): lets network clients on ports 85 and 2100 send device commands (boot config, memory split, network, WiFi, Bluetooth visibility, host name, CPU governor, reboot, power off). Off by default; Settings → Network Access in the Web UI

**LUT correction:** `/etc/PGenerator/lut.txt` holds per-channel deltas (`R,G,B=R_delta,G_delta,B_delta`, plus an `ALL` wildcard). The daemon applies them before writing pattern files.

**Test EDID:** a file `PGenerator-test-EDID.bin` in the root of the boot partition (the FAT partition a PC sees on the SD card) replaces the connected display's EDID from the next start of rampecho: modes, formats, HDR and Dolby Vision support then come from the file (for example to try a Dolby Vision block the display does not have). It must be a complete EDID (version 1, 128 bytes per block, as many blocks as the base block declares, valid checksums); anything else is ignored with the reason. Copied through the Pi's USB drive, eject the drive on the computer before restarting. A display must still be connected. The HDMI-CEC physical address is taken from the file too, so with a file from another display the TV remote may not reach the Pi. Output shows a banner while it is in use; remove the file and restart for the display's own EDID. The last result is in `/var/log/PGenerator/test-edid.txt` (what the banner shows) and `test-edid.log` (the whole run).

### 🍓 Hardware

- **Raspberry Pi 4** (or Pi 400) and **Raspberry Pi 5** (each with its own image under [Releases](https://github.com/BlackJoker90/rampecho/releases)). Required for HDR10/Dolby Vision and the KMS driver; older Pi models are not supported.
- HDMI connection to the display (use **HDMI0**, next to USB-C)
- Network: Ethernet, Wi-Fi, Bluetooth or the Wi-Fi AP

<details>
<summary><b>API reference</b></summary>

All endpoints are on port 80 and return JSON.

- **GET** `/api/ping`: Health check; `boot` is the kernel boot id, new after every reboot; `ui` names the WebUI build the Pi serves, so an open page asks for a reload after an update or deploy
- **GET** `/api/info`: Device info (hostname, temp, IPs, Wi-Fi, resolution, calibration status with `sessions`: software, protocol, port, peer, start and last data per session, and `dialed`: the program the Pi itself is connected to, Resolve or LightSpace)
- **GET** `/api/config`: Current configuration
- **POST** `/api/config`: Apply configuration changes (only the keys you send). Signal settings the Pi or display cannot carry are refused (`"refused":true` with the reason, nothing written); so are signal changes while Calman, ColourSpace or LightSpace is connected (`"locked":true`; `/api/info` reports it as `calibration.owns_signal`), and colorimetry 7 (opRGB) or 8 (BT.2020 constant luminance) with YCbCr, which the renderer cannot encode. In HDR10, HLG and Low Latency Dolby Vision the colorimetry is always BT.2020 (9); Standard Dolby Vision sends Default AVI colorimetry (0). Quiet adjustments come back in `adjusted`
- **GET** `/api/modes`: HDMI modes from the display EDID
- **POST** `/api/restart`: Restart the pattern generator
- **POST** `/api/reboot`: Reboot the device
- **POST** `/api/power`: Power off the device. Body `{"safe_mode":true|false}`, default `true` (also for a POST without a body): the next start begins in SDR at the display's 1920x1080 60 Hz mode, with the colour format, bit depth and range you had (from before Dolby Vision when it was on). Nothing changes while the Pi runs: the settings are written as it halts, once the output has stopped. The reply carries `safe_mode` with `planned` (the settings were handed to the halt; the Boot Times log then says `shutdown: settings for the next start written`, or why not), `signal_mode` and `mode_idx` (what they set), `mode` (`1920x1080 60 Hz` when the mode is part of them) and `reason` (why SDR only: no such mode in the display's list, where a userdef copy of the boot mode does not count, no display, or a mode the signal check did not accept; or why nothing is planned)
- **GET / POST** `/api/ui/move`: One-time hand-over of the browser's WebUI settings from the old address to `rampecho.local`: POST `{"items":{…}}` returns a token, GET `?token=` within ten minutes returns the items, POST `{"ack":"<token>"}` confirms they are stored, GET `?check=<token>` tells whether that happened (used by the page at `/rampecho-move`; at most four kept)
- **GET / POST** `/api/ui/bootscreen-theme`: Read / store the theme colours for the TV's start and restart screen (`theme`, `colors`: nine `#rrggbb` values); the WebUI sends the latest theme choice in order, reports save failures with Retry, and retries an unsaved choice after a page reload
- **GET** `/api/wifi/scan`: Scan for Wi-Fi networks
- **GET** `/api/wifi/status`: Wi-Fi connection status
- **POST** `/api/wifi/connect`: Connect to Wi-Fi (`ssid`, `psk`)
- **GET / POST** `/api/wifi/ap`: Read the AP SSID and whether a password is set (`password_set`; the password itself is never sent, the TV menu shows it); set SSID and password (an empty password keeps the current one)
- **GET** `/api/infoframes`: AVI, DRM and SPD InfoFrame hex data, whether SPD is on the wire
- **GET** `/api/signal`: What the settings ask for (`requested`), what is on the cable (`sending`, `wire`: format, range, EOTF, depth, TMDS clock, and per setting field whether it `matches` or `differs` (`fields`), the sentence for each difference, `differences`, and the settings that comparison used, `compared`), the check against board and display (`check`), quiet `adjustments`, the current refusal (`refused`), the last HDMI link interruption during a measurement (`link_event`) and a test EDID in use or not applied (`test_edid`)
- **GET** `/api/cec/status`: HDMI-CEC TV power status
- **POST** `/api/cec/{cmd}`: Send a CEC command (`on`/`wake`, `off`, `active`/`as`, `inactive`, `input`, `volup`, `voldown`, `mute`); a GET is answered with 405
- **GET** `/api/cec/scan`: List the devices on the CEC bus
- **POST** `/api/pattern`: Display a test pattern (refused with the reason while signal settings are refused). `hdr_steps` and `hdr_metadata_cycle` are drawn for the signal on the cable and only in HDR10; `hdr_steps` needs a Max Luma from 1 to 10000; the cycle is refused while calibration software that sets the signal is connected and ends when such software connects (its timer posts the steps to `/api/hdr-cycle/step`, loopback only). `uploaded_diag_video` with `"match_frame_rate":true` plays the clip at its own frame rate and names the mode in `video_mode`
- **GET** `/api/diagnostic/videos` · `/api/diagnostic/images`: List custom diagnostic clips or images (`files`, per-item `items` metadata including size, sequence frames and Pi-player filename compatibility, `dir` and `disk_free_bytes`)
- **POST** `/api/diagnostic/upload-chunk` · `/api/diagnostic/upload-abort`: Stream binary chunks for custom diagnostic videos, images (`kind=auto|video|image`) or `.zip` archives (`kind=zip`) with conflict policies (`overwrite`, `skip`, `rename`) and disk-space checks; `upload-abort` cleans up cancelled partial uploads
- **POST** `/api/diagnostic/delete` · `/api/diagnostic/delete-bulk`: Delete one or multiple custom diagnostic clips and images (and any cached renderer preview frames)
- **POST** `/api/resolve/connect` · `/disconnect`: Resolve client mode
- **GET** `/api/resolve/status`: Resolve connection status
- **GET** `/api/update/check`: Check this fork's releases for an OTA package
- **POST** `/api/update/apply`: Start the OTA download and install
- **GET** `/api/update/status`: OTA progress
- **GET / POST** `/api/boot/memory`: Read / set the GPU memory split (POST reboots)
- **GET / POST** `/api/system/governor`: Read / set the CPU scaling governor (`{"governor":"performance"}`), no reboot

**Meter & CCSS**

- **GET** `/api/meter/status`: Detect the meter and `spotread`
- **POST** `/api/meter/read`: Start a manual read; the reply names its `request_id` (the one sent, or a new one)
- **GET** `/api/meter/read/result`: Poll the latest read. A read that was still running finishes first and shows up here too: take the result with your `request_id`
- **POST** `/api/meter/series`: Start a greyscale, colour or saturation series. An optional `start_token` (8–32 lowercase ASCII letters or digits) becomes the final underscore-delimited part of `series_id`. If the reply is lost, check that suffix in the status response before assuming the start succeeded.
- **POST** `/api/meter/series/preview`: The steps that series would send, with nothing started or stopped
- **GET** `/api/meter/series/status`: Series progress and readings
- **POST** `/api/meter/stop` · `/clear` · `/reset`: Stop, clear results, force a meter reset
- **GET / POST** `/api/meter/settings`: Load / save meter settings (POST changes the keys it carries and keeps the others; a body that is not a JSON object is refused)
- **GET** `/api/ccss/list` · `/api/ccss/all`: Custom / all CCSS profiles
- **POST** `/api/ccss/upload`: Validate and import a meter profile; invalid CCSS returns the field and value without replacing a saved profile
- **POST** `/api/ccss/validate`: Check an existing profile without changing it; returns `ok` or the field and value in `error`
- **POST** `/api/ccss/delete/{filename}`: Delete a custom profile

</details>

<details>
<summary><b>Project structure</b></summary>

```
src/
  pattern_generator/             # PGeneratord renderer source (C++/openFrameworks)
  ofxRPI4Window/                 # DRM/KMS window addon with HDR/DV support
  PGeneratorDisplayMirror.c      # Display mirror utility
etc/
  init.d/PGenerator              # Init script (service start/stop)
  PGenerator/PGenerator.conf     # Configuration (key=value)
  PGenerator/lut.txt             # LUT colour correction table
  udev/rules.d/99-colorimeter.rules
  sudo/sudoers.d/PGenerator
usr/
  sbin/
    PGeneratord.pl               # Main daemon (Perl, forks + threads)
    PGeneratord, PGeneratord.dv  # Prebuilt renderers
    pgenerator-update            # OTA updater (GitHub Releases)
  bin/
    PGenerator_cmd.pl            # Privileged command handler (root)
    meter_*.sh, spotread_*       # Meter automation
  share/PGenerator/
    daemon.pm                    # TCP server, request routing, threads
    pattern.pm                   # Pattern files, LUT, scaling
    client.pm                    # LightSpace / Calman protocols
    resolve.pm                   # Resolve XML protocol (client mode)
    discovery.pm                 # UDP discovery
    webui.pm                     # HTTP server + JSON API
    webui-*.html/css/js          # Web UI fragments
    update-channel               # OTA source repository
    version.pm                   # Version info
    ccss/                        # Bundled CCSS profiles
tools/                           # Local to the maintainer, not in the public repository
  build_pgenerator_plus_ota.sh   # OTA package builder
  build_pgenerator_plus_image.sh # Overlay image builder
  renderer-build/                # Cross-build of the renderer in a VM
```

Target overlays (`tools/image-targets/*/rootfs`) own the renderer binaries and hardware backend files (`command.pm`, `conf.pm`, `variables.pm`, CEC helpers, DRM override). They come from a reviewed external release input and are not part of a clean public checkout. The calibration maths are documented in [Calibration maths architecture](docs/calibration-math-architecture.md).

</details>

<details>
<summary><b>Build your own image or OTA package</b></summary>

The scripts under `tools/` are kept locally by the maintainer and are not part of the public repository, so the commands below do not run in a plain clone.

**Overlay image** (bring your own BiasiLinux / PGenerator base):

```bash
sudo ./tools/build_pgenerator_plus_image.sh \
  --base-image /path/to/compatible-biasilinux-pgenerator.img \
  --output ./build/PGenerator_Plus_custom.img
```

The script copies the base image and overlays the repository's `etc/`, `usr/`, `var/` and `lib/` trees onto its root partition. It is an overlay build, not a from-scratch distro build: the base must already contain the BiasiLinux dependencies, the `pgenerator` account and the sudoers setup. The renderer binaries are taken from the repo as they are. Clear runtime state before publishing an image, and make sure `PGenerator.conf` is back on the SDR 1080p RGB 8-bit default. The script does not shrink or compress the image.

The ArgyllCMS 3.5.0 armhf runtime is bundled. Its `colprof` comes from the PGenerator+ ICC v4.4/CICP fork. For on-device TI3 → CCSS conversion, import `ccxxmake` and its helpers with `tools/import_argyll_runtime.sh`, or pass `--argyll-runtime-dir` to the image builder.

**OTA package:**

```bash
./tools/build_pgenerator_plus_ota.sh
```

The updater downloads only the newest tarball, so every OTA package is a **cumulative overlay** of `etc`, `usr`, `var` and `lib`, not a delta. Use versioned scripts in `usr/share/PGenerator/update-migrations.d` for one-time migrations and file removals. During `apply`, the updater runs every script newer than the installed version and no newer than the target.

**VC4 kernel module:** the `5.10.89+-7l` build tree lives in `build/vc4-kernel-build-env/` (gitignored). The build notes are kept locally and are not part of the public tree.

</details>

<details>
<summary><b>Build the renderer from source</b></summary>

`PGeneratord` is a C++ application on [openFrameworks](https://openframeworks.cc/) 0.11.2, with a custom DRM/KMS window addon for HDR and Dolby Vision output.

```
src/
  pattern_generator/src/
    main.cpp        # Config parsing, Pi/distro checks, window setup
    ofApp.cpp       # Render loop: operations.txt, patterns, DV metadata
    rgb2ycbcr.h     # RGB ↔ YCbCr conversion
  ofxRPI4Window/src/
    ofxRPI4Window.cpp  # Atomic modesetting, EGL/GBM, HDR/DV infoframes
    igt_edid.h         # EDID parsing helpers
  ofxRPI4Window/patchOF.sh, ofx.patch, drm_vc4.patch, mesa_hdr.patch
```

**On a Pi 4** with BiasiLinux, openFrameworks 0.11.2 in `/opt/openFrameworks`, and `libdrm`, `gbm`, `gles2`, `egl`, `gstreamer`, `boost-filesystem`, `freeimage`, `cairo`, `curl`, `fontconfig` and `uriparser` dev packages installed:

```bash
cp -r src/ofxRPI4Window /opt/openFrameworks/addons/
cd /opt/openFrameworks/addons/ofxRPI4Window && ./patchOF.sh   # option 1
cd /path/to/rampecho/src/pattern_generator && make
sudo cp bin/PGeneratord /usr/sbin/PGeneratord
sudo cp bin/PGeneratord /usr/sbin/PGeneratord.dv
```

**Cross-build:** `tools/renderer-build/` builds `PGeneratord`, `PGeneratord.dv` and `drm_override.so` in a bionic sysroot VM. The shipped binaries in `usr/sbin/` are the authoritative runtime artifacts.

Sources: [BigShoots/PGenerator_Source](https://github.com/BigShoots/PGenerator_Source) (`pgen_dovi_latest`) by Riccardo Biasiotto, GPLv3. The DRM/KMS addon is [docdude/ofxRPI4WindowHDR](https://github.com/docdude/ofxRPI4WindowHDR), forked from [jvcleave/ofxRPI4Window](https://github.com/jvcleave/ofxRPI4Window).

</details>

---

## 🙏 Credits

This fork stands on the shoulders of:

- **[PGenerator](https://github.com/Biasiolo/PGenerator)** by Riccardo Biasiotto: the pattern engine, TCP protocols and renderer (GPLv3).
- **[BigShoots/PGenerator-Plus](https://github.com/BigShoots/PGenerator-Plus)**: the original PGenerator+, with the Web UI, HDR/DV configuration, meter workflows, LG AutoCal, profile building and OTA. This fork continues from its 2.12.1.
- **[docdude/ofxRPI4WindowHDR](https://github.com/docdude/ofxRPI4WindowHDR)**, **[ArgyllCMS](https://www.argyllcms.com/)** and **[HCFR](https://github.com/hcfr/hcfr)**.
- The Web UI's typefaces, each under the SIL Open Font License 1.1, with its licence next to the font in [`usr/share/PGenerator/fonts/`](usr/share/PGenerator/fonts/) and served at `/assets/fonts/<name>-OFL.txt`: **[Gabarito](https://github.com/naipefoundry/gabarito)** by The Gabarito Project Authors (`meso`), and for the Glow look of every theme **[Plus Jakarta Sans](https://github.com/tokotype/PlusJakartaSans)** by The Plus Jakarta Sans Project Authors (`glow`) and **[Sora](https://github.com/sora-xor/sora-font)** by The Sora Project Authors (`glow-display`), and for the letters of the Reticle themes **[DM Sans](https://github.com/googlefonts/dm-fonts)** by The DM Sans Project Authors (`reticle`).

## ☕ Support the project

If this fork saves you time on your calibration bench, a coffee keeps the work going:

<p>
  <a href="https://buymeacoffee.com/fabioelia9r"><img src="https://img.shields.io/badge/Buy%20me%20a%20coffee-fabioelia9r-ffdd00?style=for-the-badge&logo=buymeacoffee&logoColor=black" alt="Buy me a coffee"/></a>
</p>

## 📜 License

GNU General Public License v3.0. See [LICENSE](LICENSE).
