# Dolby Vision: decisions on what goes on the cable

CLAUDE.md's rule applies here: PGenerator 1.6 is the gold standard wherever
a standard leaves room, PiTPG is not a reference, and where 1.6 departs
from a standard, the maintainer decides. This file holds the Dolby Vision
decisions taken so far, with who decided and when where that is recorded,
and the tests named with them.

## Decided exception to 1.6 (maintainer, 2026-11-17)

- In a Calman session the DV packet is Calman's own (with
  `signal_color_space` 0).

## Vendor and AVI infoframes (maintainer, 2026-11-25)

Standard DV and LLDV send 1.6's vendor infoframe and 1.6's AVI
colorimetry, whatever the display's Dolby block says (commit cd472652,
which matched Murideo SIX-G and 1.6). This replaces the rule of
2026-11-17 that the Standard DV VSIF follows the display's Dolby block
(Amlogic's rule, with PiTPG's departures: a 12-byte version 1 block
always the Dolby form, no HDMI_VIC at 4K24/25/30 and 4096x2160p24).

- Standard DV: the kernel's HDMI 1.4b VSIF, `81 01 18 | 03 0C 00 | 20 01
  | 0...` (PB5 is HDMI_VIC 1, in every timing), and AVI colorimetry
  Default (C=0). 1.6 sends this layout when a client sets 1.6's
  dv_interface to 1, its kernel value for it; our conf's dv_interface 1
  is Low Latency. Which value Calman or ColourSpace set on 1.6 is not
  confirmed.
- The AVI VIC is not 1.6's: the patched vc4 keeps the timing's VIC
  (1080p24 → 32, 2160p24 → 93; `patch_vc4_dv_vic.py`, TASKS.md D8), where
  the vendor kernel writes 16. What 1.6's own vc4.ko writes there outside
  1080p60 is not read back.
- LLDV: the Dolby VSIF, `81 01 1B | 46 D0 00 | 03 | 00 | 0...`, and AVI
  BT.2020 (C=3, EC=6).
- LLDV codes: windows, backgrounds and pictures in YCbCr are the exactly
  rounded BT.2020 codes, not 1.6's float32 shader (maintainer, 2026-12-24;
  read back on the Pi 4 in 4:2:2: 6000 windows, 2 million picture pixels).
- No VSIF form override: `PGEdidDolby::dolby_vsif_form` returns empty,
  and the next DV start deletes a `dv_vsif_form` or `dv_ll_bt2020` that an
  older conf still holds.
- Read back on the Pi 4 at 1080p60 (audit-20261129, code 698e9f5a): slot 1
  `81 01 18 36 03 0C 00 20 01 00...` in Standard DV and `81 01 1B 4A 46
  D0 00 03 00 00...` in LLDV. No 4K timing has been read back since the
  change.
- Pi 5 renderer: `dv_vsif_h14b=1` (an opt-in conf key) sets the HDMI 1.4b
  OUI in the DV metadata blob for LLDV too (`ofxRPI4Window.cpp`, not read
  back on a Pi 5; the Pi 5 kernel's packer is not in the repo). The Self-
  Test's "Dolby Vision signalling" row fails that mode and names the
  override (maintainer, 2026-11-29).
- The Self-Test row "Dolby Vision VSIF override" checks the conf for a
  `dv_vsif_form` / `dv_ll_bt2020` value (expected: none, the kernel form).
  The row reads only the conf, not the display's EDID. It had been named
  "Dolby Vision VSIF form for the display" until 2026-11-29.

Tests named with these: `t/std_dv_murideo_wire.t`,
`t/selftest_vsif_form.t`, `t/pi5_selftest_vsif_and_diag_fixes.t`,
`t/review_3013_fixes.t`.

## Standard DV packet

The Standard DV packet had taken over PiTPG's L4 block and start sequence,
which neither 1.6 nor Calman send; outside Calman and PiTPG sessions it
now sends 1.6's packet, checked against 1.6's templates by
`t/renderer_dovi_metadata.t` (ChadB, 2026-11-17).

## Metadata id

- 0 as 1.6, not stepping as ETSI 6.3.1 (the maintainer decides where 1.6
  departs from a standard).
- The metadata id is 0 in all three packet forms, PiTPG's included
  (2026-11-18).

## Tunnel codes and metadata pixels

- Outside PiTPG sessions the tunnel codes and the metadata pixels are
  1.6's: its matrix, 8-bit grid and packing, but
  - rounded exactly (integer arithmetic on the GPU, not 1.6's float32,
    which a CPU model of its shader puts one Cb/Cr code off for ~0.03 % of
    the colours; 1.6 on the GPU is not read back),
  - without 1.6's picture-path faults (fp16 texels 240..254, odd pixels
    paired with the next pair),
  - with exactly 3072 metadata pixels (1.6's stray white one left out),
  - with the pattern's background around a picture (DRAW=IMAGE) smaller than
    the screen, the codes it has around a drawn window, in both tunnels
    (maintainer, 2026-12-24). 1.6 draws none (`setBackground@0x71c24`, read
    in the binary, not on the cable) and neither did rampecho up to 3.0.32:
    the buffer went out as it was, read back as tunnel bytes 0/0/0 and
    60/60/60. Now equal to the window's on the Pi 4, both tunnels, three
    backgrounds each (scanout, 2026-12-24); not read back on a Pi 5.
    `t/renderer_app_frames.t`.
- PiTPG sessions keep PiTPG's arithmetic and parity embedding, also for a
  first draw without an apply.
- The Pi 5 renderer flavour has the same pg16 shaders, byte for byte
  (`pg16_shaders` 1, maintainer 2026-11-23; not read back on a Pi 5; its
  PiTPG-session image shader is still its own).

## The WebUI's DV codes

The WebUI's DV series codes, and every patch it sends, lie on 1.6's 8-bit
grid whenever the cable carries that tunnel (`pg_dv_tunnel_pg16_grid`:
Standard in the running renderer's start record when it runs in Dolby
Vision, else the conf; no PiTPG packet, no full tunnel; the Patch
Companion gets the same codes), so a run records the code sent and a
grey's target follows it (maintainer, 2026-11-18). A colour's target stays
its reference colour, as at 8 bits in SDR, and a custom greyscale profile
keeps its targets.

Tests named with the tunnel and the WebUI's codes:
`t/renderer_pg16_tunnel.t`, `t/pitpg_backend.t`,
`t/webui_dv_tunnel_grid.t`, `t/meter_series_dv_tunnel_grid.t`,
`t/webui_dv_grid_chart_targets.t`, `t/meter_saturation_series_steps.t`.
