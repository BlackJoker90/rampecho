# rampecho (BlackJoker90's fork of PGenerator+)

Raspberry Pi 4 HDMI pattern generator for display calibration. Perl daemon
(`usr/sbin/PGeneratord` → `usr/share/PGenerator/*.pm`), C++ openFrameworks
renderer (`src/`, prebuilt as `usr/sbin/PGeneratord` / `.dv`), WebUI
(`usr/share/PGenerator/webui-*.{html,css,js}`, served by `webui.pm`), helper
scripts in `usr/bin/`. The Pi runs Perl 5 and Python 3.5: no f-strings,
no stdlib API newer than 3.5 in anything under `usr/` (the checks catch
f-strings and missing modules, not newer functions or arguments).

The fork's promise is the **signal on the cable**: codes must be bit-exact,
and that is proven by reading back the scanout, never assumed. This is the
top priority, above any feature, in SDR, HDR10, HLG and Dolby Vision alike:
- Bit-exact: codes, ranges, matrices, bit depths.
- Standards-compliant: BT.709, BT.2020 and BT.2100 for colour; ST 2084 and
  ST 2086 for HDR10, ARIB STD-B67 for HLG; CTA-861 for the AVI and DRM
  infoframes; ETSI GS CCM 001 for the Dolby Vision metadata.
- PGenerator 1.6 is the gold standard (reference implementation) for what
  goes on the cable, wherever a standard leaves room. PiTPG (pitpgd) is not
  a reference: compare anything PiTPG-derived against 1.6 (binary,
  templates, a readback), the standard and, where Calman drives a hardware
  generator, Calman's own packet; where they differ, 1.6 wins unless a
  standard or a readback proves otherwise, and name the difference. Where
  1.6 departs from a standard, the maintainer decides.
- Dolby Vision: read `.claude/reference/dolby-vision.md` before you
  change, review or describe (release notes, posts, answers) anything DV
  puts on the cable or into a measurement: the packet and infoframe
  (HDMI_VIC, dv_interface), the metadata id, the tunnel codes and metadata
  pixels on the Pi 4 or Pi 5, Calman and PiTPG sessions in DV, and the DV
  codes and targets of the WebUI, its meter series and the Patch
  Companion.

## Research, don't guess

- Never state a spec value, packet field, device or client behaviour, or
  code path from memory or plausibility. Look it up: the code, the Pi's
  logs, a readback at the cable, or a primary source (standard, vendor
  document, reference implementation). Name the source of each statement;
  mark what could not be confirmed and say where you searched.
- A test only proves what it actually varied: confirm the setting under
  test took effect (log, conf, readback) before drawing a conclusion. In
  DV, for example, Calman's `CONF_LEVEL:Range` is ignored by design.

## Local-only material

`t/`, `tools/`, `TASKS.md` and most of `docs/` are ignored. They exist in
the maintainer's main checkout, not in a clone or a worktree.

## TASKS.md stays current

Tick an item as soon as the test that proves it passes, in the same step:
`- [x] … (evidence: t/x.t, commit, readback)`, duplicates included. An item
only implemented, or tested locally but not on the Pi, stays open with the
level it reached. Before ending a session, check every open box against
git log and the code. In a worktree, TASKS.md is the main checkout's copy.

## Open work lives in OpenBoard, and in step everywhere

The maintainer tracks work in OpenBoard, project `RAM` (MCP server
`openboard`; without it, the CLI
`/Applications/OpenBoard.app/Contents/Helpers/openboard`). OpenBoard,
TASKS.md and GitHub issues describe the same work: a change at one place is
made at the others in the same step.

| Event | OpenBoard | TASKS.md | GitHub issue |
|---|---|---|---|
| New open work (finding, follow-up, step for the maintainer) | `search_tasks` first, then `create_task`: short title, evidence and source in the notes, type, priority, existing labels | the section names the card id (`RAM-12`) | – |
| New issue | a card with the issue URL in its notes | – | – |
| Work starts | `doing` | – | – |
| A sub-step is proven | `append_notes` with evidence | tick the line by the rule above | – |
| Done (ticked by the rule above) | `append_notes` with evidence, then `done`; the card stays in Done | every line of the card ticked, with evidence and card id | comment the evidence, close |
| Dropped or duplicate | reason via `append_notes`, then `archive_task` | tick the line with the reason | comment the reason, close as not planned |

- Priority: `urgent` = broken now for users of a release with serious effect
  (device unusable, data loss, reachable security hole); `high` = a bug users
  of a release hit, a security finding with a realistic path, a release
  blocker, or blocks other cards; `medium` = limited impact, acceptance of
  shipped fixes; `low` = optional, parked, cosmetic, internal.
- Labels: `Braucht Hardware` for Pi/TV/meter work, `Entscheidung` for
  maintainer decisions. Only the maintainer creates labels. Never delete.
- Before ending a session, reconcile: every card, TASKS.md line and issue the
  session touched shows the same state at all three places. The proof is
  `~/Scripts/openboard-sync-check RAM` (outside the Bash sandbox, read-only)
  ending with exit 0; exit 2 means "could not check", not "clean". Look at
  each of its hints. Without the script, reconcile by hand and say so.

## Verify after a change

- `bash <main checkout>/tools/run-tests.sh`, run from the checkout under
  test, outside the Bash sandbox (~2 min; one suite at a time, a second
  one says `Waiting:` and queues, so do not start `prove -r t` beside it):
  the release gate's syntax check and full `t/` suite; in a worktree on a
  copy with main's `t/`. It fails on any test part that printed `sandbox:`
  or `skipped:`; `pending:` lines (code that is not merged yet) are only
  listed. For a fix, `tools/repro_old_new.sh t/x.t …` must also say
  REPRODUCED (fails on the old code, passes on the new); never stash in
  the shared checkout. `t/pg_v4l2_runtime.t` and
  `t/pg_drm_player_runtime.t` run only in the pgen-build VM (`image-build`
  skill).
- WebUI changes: look at the rendered page at phone (~390 px), tablet and
  desktop widths; the impeccable detector on changed UI files.
- Signal, renderer or pattern changes: on the Pi at the HDMI output
  (`/verify` skill, the Signal Self-Test in Output, or `pgen_scanout`).
  Deploy scripts are not verification.
- Robustness, as its own pass next to the HDMI check (a scanout does not
  find a lost conf write, a unit test does not prove a code on the cable): invalid input,
  concurrent access, and the safeguard itself failing (restore fails,
  packet unreadable, body complete but not valid JSON). Ask it of every
  function the change touches and every place sharing the pattern: each
  return value, each step of a multi-step write. Test behaviour, not code
  text: send the request, read the response and the state.
- Earlier claims are hypotheses (a ticked box, a "checked" in a commit or
  report). Build on one only once a test in `t/` proves it; turn a check
  you rely on into such a test.
- Removing code: prove that no caller is left, indirect ones included
  (HTML `on…=""` handlers, string-built names, `&{"main::$name"}`, sudo
  actions, port-85 templates), and name the proof in the commit. Do not
  leave a test behind that only checks the old name stays away: it can
  fail for no bug.
- Tests in `t/` run in every checkout, and all of them at once on a busy
  machine. Tests for code that is not on main yet wait for the merge with
  `needs_tree` (the branch brings a new file) or `pending_change` (it
  changes one that is there), both in `t/lib/PGTestSandbox.pm`, or they
  are red in every other session. A new test file waits as a whole; in a
  file that is there only the new checks do, never those of released code.
  Wait for the event, not for a fixed time; a time limit lies just under
  the time of the failure it is there to tell apart, and work is limited
  by CPU time, not wall time.
- Independent review before a code change is reported done: the
  `pgen-reviewer` agent gets the diff, the code it touches, this file and
  the reference for that area, and none of the reasoning behind the change.
  Verify each finding, fix or answer it, and report what the review found.

Report each change at its level, and name the levels still missing:
implemented / tested locally / repro fails on the old code / independently
reviewed / confirmed on the Pi.

Run the full suite once per change, on the tree that gets committed, and
again only after that tree changed. Until then run the tests that touch the
change (`grep -l` the function or file in `t/`): `prove t/x.t` in the main
checkout, `tools/repro_old_new.sh t/x.t` in a worktree. One full suite at a
time: a second one beside it makes both take a third longer.

## Rules that bite

- **TV remote**: `pgen_cec_remote.py` only forwards keys to
  `POST /api/remote/key`; all menu/playlist logic is in webui.pm and
  `PGTVMenu.pm`. Patterns drawn by the menu run under
  `local $_tvmenu_drawing=1`; any other `webui_pattern` call marks the menu
  closed. Never kill the listener from a key handler (it is the caller).
- **Bit exactness**: prove codes with `/usr/bin/pgen_scanout x y w h`
  (4:2:2 reads R=Y; 4:4:4 reads R=Cb G=Cr B=Y; standard DV reads packed
  tunnel bytes).
- `clean_files` deletes every file directly in `/var/lib/PGenerator/` on
  each daemon start; persistent data goes in a subdirectory.
- Never POST `{}` or dummy bodies to settings endpoints; read the handler
  first. Partial `/api/config` bodies are fine.
- Leaving Dolby Vision restores the pre-DV range/depth/format
  (`pre_dv_*`); the self-test marks its switches with `selftest:1` so they
  do not overwrite those.

## Working on the Pi

Everything goes through `.claude/skills/pi/scripts/pgen-pi` (the `pi`
skill); `pi_guard.py` refuses the other ways.

- Before probes or restarts: `pgen-pi busy`, as its own step, and read the
  log line behind each reason before telling the user the Pi is in use. If
  a real session is found, do not touch the device; ask. If it is still
  unclear, ask and say what you found.
- A deploy that stops on another branch's version on the Pi: diff the
  Pi's file against the branch before `--force`.
- OLED: test on screen with dim windows (20 IRE, 10 %), not full white.
- Give the user's signal settings back at the end of a test: `pgen-pi
  snapshot` before, `pgen-pi restore` after.
- Without a display the renderer waits; forcing the connector on without
  an EDID crashes the renderer on mode switches.

## Git and releases

- Nothing goes to a repo other than BlackJoker90/rampecho. Push only with
  `git push fork main`. Commits, pushes, releases, reboots and deploys
  need the maintainer's OK. Never create a repository named
  BlackJoker90/PGenerator-Plus (the old name): GitHub redirects it to
  rampecho, and devices on 2.13.x update through that redirect.
- A new clone needs `gh repo set-default BlackJoker90/rampecho` and `git
  remote set-url --push origin PUSH-DISABLED-only-BlackJoker90-fork`
  (also in `vendor/ArgyllCMS_ICC4.4` when checked out): T3's PR button
  posts to the API itself and otherwise picks `origin`, upstream BigShoots
  (`t/git_remote_guard.t` checks the main checkout).
- Releases are OTA packages (`tools/release-ota.sh`); a flashable image
  only for boot/base-system changes or when the maintainer asks (the
  `image-build` skill).
- Release notes (`build/release-<ver>/notes.md`, GitHub releases): in
  English, starting with the target/upgrade notice (e.g. Pi 4 OTA, a
  version that must be installed first while one is needed), then 2–4
  **Highlights** for larger releases; user-visible changes under **What's
  New** / **Improvements** / **Bug Fixes** (empty ones omitted), one topic
  per bullet as `**Short title:** 1–2 sentences of user impact (#issue)`,
  no internal file or function names; implementation details and **How
  this was tested** in `<details><summary>…</summary>…</details>` at the
  bottom.
- README follows the product without being asked: when something a user
  would notice is added or changed (a setting, workspace, card, endpoint,
  signal mode, behaviour), update `README.md` in the same piece of work:
  the fork-vs-original table, the workspace table, the API list, and
  screenshots (`screenshots/`, Glow theme, 1280x800, Desktop layout,
  GET-only, no real reboots or setting POSTs). It ships with the release,
  so the README never describes something users cannot install yet.
- Code comments, commit messages and repo docs are in English.
