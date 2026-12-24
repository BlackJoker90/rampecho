---
name: rampecho WebUI
description: The control surface of a Raspberry Pi 4 HDMI pattern generator, built for the calibration dark room.
colors:
  pale-aqua: "#8fe0d1"
  pale-aqua-soft: "#b4eee3"
  aqua-fill: "#6fcfbd"
  aqua-fill-hover: "#8adfce"
  on-aqua: "#05241f"
  focus-frost: "#e9fffa"
  night-hover: "rgba(255,255,255,.06)"
  night-selected: "#2b2b31"
  night-divider: "#25252a"
  night-field-edge: "#5d5d65"
  night-page: "#0a0a0c"
  night-panel: "#141416"
  night-drawer: "#111113"
  night-modal: "#19191c"
  night-popover: "#232327"
  night-well: "#0d0d0f"
  night-key: "#1f1f23"
  night-key-lit: "#38383f"
  night-hairline: "#2b2b30"
  text-lit: "#e4e4e8"
  text-body: "#d2d2d6"
  text-secondary: "#a2a2a8"
  text-muted: "#8f8f96"
  text-disabled: "#62626a"
  amber-warning: "#e8a55b"
  coral-error: "#ee7570"
  green-success: "#5fb878"
  bits-8: "#3aa99f"
  bits-10: "#4f8ff0"
  bits-12: "#d062b8"
  day-page: "#dcdddd"
  day-panel: "#e9eaea"
  day-key: "#d9dada"
  day-key-lit: "#c3c5c5"
  day-teal: "#0b5c53"
  day-teal-fill: "#0f6f64"
  day-text: "#151617"
  day-text-secondary: "#484a4c"
  day-text-muted: "#56585a"
  day-text-lit: "#000000"
  day-well: "#d3d4d4"
  day-focus: "#062e29"
  day-hover: "rgba(0,0,0,.06)"
  day-warning: "#8f4700"
  day-error: "#c62828"
  day-success: "#217a36"
  report-ground: "#0b0a09"
  report-surface: "#191817"
  report-ink: "#f6f5f3"
  report-secondary: "#b8b4af"
  report-signal: "#ff9a5c"
  report-focus: "#ff8b45"
typography:
  report-title:
    fontFamily: "PGen Glow Display, Sora, PGen Glow, Plus Jakarta Sans, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 650
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  report-body:
    fontFamily: "PGen Glow, Plus Jakarta Sans, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  reticle-title:
    fontFamily: "PGen Reticle, PGen Glow, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontWeight: 650
    letterSpacing: "-0.02em"
  display:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.02em"
  display-tablet:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  headline-phone:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  title:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    fontFeature: "tnum"
  readout:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 700
    fontFeature: "tnum"
  body:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
  label:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.3
  hex:
    fontFamily: "Courier New, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
  caption:
    fontFamily: "PGen Mesopic, Avenir Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
rounded:
  xs: "6px"
  inner: "8px"
  sm: "12px"
  nav: "14px"
  md: "16px"
  capsule: "18px"
  dock-key: "21px"
  lg: "22px"
  dock: "26px"
  pill: "999px"
spacing:
  scale: "4 8 12 16 20 24 32 40 48 64 96 128 192"
  tile-gap: "12px"
  card-gap: "16px"
  card-pad-desktop: "24px"
  card-pad-tablet: "16px"
  label-to-field: "8px"
  field-to-help: "4px"
  field-to-field: "20px 12px"
  key-module: "168px"
  key-module-wide: "344px"
  key-gap: "8px"
  control-h: "36px"
  text-edge: "24px"
components:
  report:
    backgroundColor: "{colors.report-ground}"
    textColor: "{colors.report-ink}"
    typography: "{typography.report-body}"
  report-heading:
    backgroundColor: "{colors.report-ground}"
    textColor: "{colors.report-ink}"
    typography: "{typography.report-title}"
  report-note:
    backgroundColor: "{colors.report-surface}"
    textColor: "{colors.report-secondary}"
    rounded: "{rounded.inner}"
  report-link:
    backgroundColor: "{colors.report-ground}"
    textColor: "{colors.report-signal}"
  report-focus:
    backgroundColor: "{colors.report-ground}"
    textColor: "{colors.report-focus}"
  card:
    backgroundColor: "{colors.night-panel}"
    rounded: "{rounded.lg}"
    padding: "24px"
  setting-key:
    backgroundColor: "{colors.night-key}"
    textColor: "{colors.text-lit}"
    typography: "{typography.title}"
    rounded: "{rounded.md}"
    padding: "16px 8px 8px 16px"
  setting-key-open:
    backgroundColor: "{colors.night-key-lit}"
    textColor: "{colors.text-lit}"
    rounded: "{rounded.md}"
  button-primary:
    backgroundColor: "{colors.aqua-fill}"
    textColor: "{colors.on-aqua}"
    rounded: "{rounded.pill}"
    height: "36px"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.pill}"
  nav-item:
    textColor: "{colors.text-secondary}"
    rounded: "14px"
    padding: "8px 16px"
    height: "42px"
  nav-item-current:
    backgroundColor: "{colors.night-panel}"
    textColor: "{colors.text-lit}"
    rounded: "14px"
  status-readout:
    backgroundColor: "{colors.night-panel}"
    textColor: "{colors.text-secondary}"
    typography: "{typography.label}"
    rounded: "18px"
    padding: "4px 20px"
  note-well:
    backgroundColor: "{colors.night-well}"
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.md}"
---

# Design System: rampecho WebUI

<!-- Recorded 2026-11-12 from the Mesopic layer in
     usr/share/PGenerator/webui-layout.css ("Mesopic look"), which the
     maintainer chose and signed off on 2026-11-10. The tokens there are the
     source of truth; update this file when they change.
     2026-11-13: the maintainer chose "Glow" as the default theme.
     2026-11-14: the maintainer asked that every theme look like Glow, only
     in its own colours. The Glow look (section "Glow look" below and in the
     same stylesheet) is now the look of every theme; a theme gives only
     its colours. The Mesopic sections below still hold the tokens and
     rules the Glow look builds on.
     2026-11-29: the maintainer allowed a ported theme (Nachhall, from T3
     Code) to keep its original's gradients; see "Ported themes" below.
     2026-12-23: Reticle and Reticle Light, flat grey with one yellow action,
     added as a second ported theme. -->

## Overview

**Creative North Star: "Mesopic"**

Mesopic vision is what the eye does between daylight and darkness, and that is
where a calibrator works: in a dimmed room, the display under test the
brightest thing in it, the phone or laptop held at arm's length. The interface
lives in that light. It is dark by default, low in chrome contrast, and lets
the picture on the TV be the only bright object. Hierarchy comes from tone
steps, not outlines: a well for what is read, a key for what is pressed, a lit
key for what is chosen.

The face is round and geometric (Gabarito, served by the Pi itself as
"PGen Mesopic", OFL 1.1), set bold for what the calibrator reads and medium
for labels, with tabular figures everywhere so codes and clocks never jitter.
Controls are soft keys and pills with their name inside. One pale aqua accent
marks what is current, chosen or about to be applied; amber, coral and green
are reserved for state.

The look is modern and bold, not technical. The rejected first redesign
("Service Manual") showed what this system is not: no monospace or typewriter
faces for UI text, no stencil or lettering faces, nothing retro or
manual-like.

**Key Characteristics:**
- Dark default that does not light the room; a working light theme in the same grammar.
- Tone steps instead of 1 px frames: well, key, lit key.
- One accent, used for current, chosen and pending; hue never carries state alone.
- Bold round type with tabular figures; nothing under 12 px.
- Calibration colour is data: nothing tints, blends or lies over it.

## Colors

A near-black neutral ladder with one pale aqua voice, and three state hues that appear only when something needs attention.

### Primary
- **Pale Aqua** (#8fe0d1): the accent. Current workspace icon, the ring of an open key, the pending dot after a changed setting's label, caret and links. Day theme: **Deep Teal** (#0b5c53).
- **Aqua Fill** (#6fcfbd): filled primary buttons and the switch's on state, with **On Aqua** (#05241f) text. Day theme: **Teal Fill** (#0f6f64).
- **Focus Frost** (#e9fffa): the 2 px keyboard focus ring, brighter than any surface so it never hides.

### Neutral
- **Night Page** (#0a0a0c): page, header and sidebar are one plane.
- **Night Panel** (#141416): a card, the status readout, the current nav item.
- **Night Well** (#0d0d0f): what is read, not pressed: notes, the self-test verdict, live diagnostics.
- **Night Key** (#1f1f23): a setting key, a field.
- **Night Key Lit** (#38383f): a key whose menu or tip is open, a chosen segment.
- **Night Modal / Popover** (#19191c / #232327): dialogs and tips, one step above the card.
- **Night Hairline** (#2b2b30): the one hairline left, between the signal and the rest of the readout.
- **Text Lit / Body / Secondary / Muted / Disabled** (#e4e4e8 / #d2d2d6 / #a2a2a8 / #8f8f96 / #62626a): values, body, supporting text, labels, disabled.
- Day theme: page #dcdddd, panel #e9eaea, key #d9dada, lit key #c3c5c5, text #151617, secondary #484a4c, lit text pure black.

### State and data
- **Amber Warning** (#e8a55b, day #8f4700): a value on the cable that differs from the setting, a reset on hover, a reboot on hover.
- **Coral Error** (#ee7570, day #c62828) and **Green Success** (#5fb878, day #217a36): failures and passes, always next to a word or a mark.
- **Bit-depth chips** (8 #3aa99f, 10 #4f8ff0, 12 #d062b8): the link depth, a data colour, not decoration.

### Named Rules
**The One Voice Rule.** Aqua is the only accent. It marks current, chosen or pending, never decoration. (Mesopic layer: the Glow look, which every theme has, replaces it with The Signal Orange Rule under "Glow look".)

**The Data Colour Rule.** A calibration colour (swatch, preview, chart patch) is shown exactly: no tint, filter, blend, opacity, gradient or translucent layer over it. A pattern thumbnail's or Self-Test swatch's edge is a 1 px line outside it in the tiles' line colour (`--glow-line2`), never a ring over its pixels.

**The Palette Override Rule.** The Mesopic tokens apply only without `data-palette`. The other themes (Volt, Natrium, OLED …) set their own colours; every theme, Glow included, draws them in the Glow look (section "Glow look").

## Typography

**Display Font:** PGen Mesopic (Gabarito; with Avenir Next, Segoe UI, system-ui)
**Body Font:** the same family
**Label/Mono Font:** none; figures are tabular in the one family

**Character:** One round geometric family in three weights: bold for what is read, semibold for values, medium for labels. Synthesis is off, so no faux bold or italic appears.

### Hierarchy
- **Display** (700, 1.75rem desktop / 1.5rem tablet, 1.15, -0.02em): the workspace title.
- **Headline** (700, 1.1875rem / 1.0625rem under 600 px, 1.2, -0.01em): a card title, the self-test title.
- **Readout** (700, 0.9375rem, tabular): the signal in the header.
- **Title** (600, 1rem / 0.9375rem under 600 px, tabular): the value inside a setting key.
- **Body** (400, 0.875rem): running text in cards and dialogs.
- **Label** (500, 0.8125rem, 1.3): field labels, the readback line, nav group labels in muted grey.
- **Caption** (500, 0.75rem): the smallest size; nothing goes under 12 px.
- **Hex** (Courier New, 0.8125rem): raw infoframe bytes and pairing codes only.

### Named Rules
**The No-Mono Rule.** No monospace, typewriter, stencil or lettering face for UI text. Hex dumps in the infoframe decoder are the one place a monospace stack remains.

**The Tabular Rule.** Every number uses tabular figures, so a changing code or clock never shifts its neighbours.

## Layout

Two layouts, chosen in Settings: **Desktop** (a 240 px rail of workspaces, cards in a column beside it, Live Information as a right-hand drawer) and **Tablet** for tablets and phones (a bottom dock of workspaces, one workspace at a time, Output first; the default at 800 px and below). Cards stack with a 16 px gap on Desktop and Tablet.

Everything that starts a line starts on one edge: the logo glyph, the readout's text, the workspace title and the card text sit 24 px in. Setting keys sit in a grid with a 12 px gap; on a phone two keys to a row, 8 px apart (one under 360 px; Resolution and Range take a full row from 360 to 411 px). The header is one row on Desktop; on Tablet the readout takes its own row under logo and power, and stays one line from 700 px.

Spacing lies on one 4 px scale (4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 96, 128, 192): tight inside a group, more between groups (maintainer, 2026-11-29: tiles 12 px apart, cards 16 px, the roomier of the two densities shown). Forms follow a proximity ladder: a label 8 px above its field, help or a status line 4 px under it, field to field 20 px down and 12 px across (12 px both ways in the compact form of Meter Profiler's Import column; the Calibration card's settings share one grid with its header selects, 20 px down and 16 px across, every row on the same column edges), set with flex or grid `gap` rather than a margin on each element. The edge holds on Tablet as an 8 px page inset plus the card's 16 px padding. Off the scale stay only 1-3 px optical nudges, negative offsets, lengths that mirror another one in `calc()`, and three listed lengths (`t/webui_spacing_scale.t`: the help tip's room beside its label, a mirror of the live rail, the Output title's line-up with the tiles). A select keeps 24 px on the right for its caret.

Buttons that stand in rows inside a card share one module (maintainer, 2026-12-04: no row of buttons with a width each). A key is 168 px wide (`--meter-key`); a key whose label needs more, and the Series select, take two modules and the gap, 344 px (`--meter-key-2`). Keys stand 8 px apart, across and down, and every row starts on the card's left edge, the primary action first and the one that deletes last. On a phone (600 px and below) the module is half the row, under 360 px the whole row. A label that does not fit takes the wide module instead of wrapping or stretching its key: on a narrow phone Read Selection at 411 px and below and the tone-map Measure & Upload at 383 px and below. One key takes it although its label fits: Read Series stands on the row with Read Selection, so neither is left beside a gap. A block of the card starts 24 px under the rule that ends the one above, its heading 8 px above its keys. The Calibration card is built this way (`t/webui_meter_key_grid.t`, `t/webui_series_field.t`).

On Desktop a control does not grow with the window: a wider card shows more to a row, and what stands alone keeps its module. A select or field that stands alone is at most two key modules wide (344 px: the preset select and the name field of its save form, the plate select and the file selects in Patterns); a tile is at most 416 px wide and its select stays inside it. System shows three tiles to a row and six where the card has 1272 px inside for them (nine tiles then stand six and three), the step Output's settings take; Software Update keeps its 3 x 2 shape on those columns, and readouts, tiles and Software Update end at 2556 px; a readout stands over one tile, from the six-column step on over two. Patterns' pictures (200 px or a third of their column, never under 100 px) and Output's playlist cards (304 px or a third of the row) add a column as soon as one more fits; the theme swatches and the sections of UI Settings share 150 px columns the same way. A narrow card stacks instead of squeezing (Desktop Zoom 125 % in a narrow window, Live Information open): "Your files" (a third of the Patterns card, 280 to 384 px) goes under the pictures where they would have less than 316 px beside it; in a Display Settings card with 520 px or less inside, the preset select and the name field take a row each and their keys the next; a UI Settings card with room for one swatch column gives each section and the Zoom field that column. A Self-Test key is one key module at most. Left as wide as their surroundings: the four HDR values under their curve, the two selects of an HDR card with 575 px or less inside, which take a row each as wide as that curve, the Profile Viewer's filter and list over its chart (the editor ends at 1180 px), Output's settings, which have the six-column step and no cap above it, and the Calibration card's setting columns, two up to a card of 1232 px, then four, on a grid that ends at 1536 px (`t/webui_desktop_control_widths.t`, `t/webui_settings_zoom_field.t`).

Touch targets are 44 px on touch and at least 24 px under a fine pointer, grown away from the control below so neither steals the other's taps. A box or a radio in a dialog is no target of its own: the row with its label is (`pg-choice-row`, `t/webui_choice_dialog_rows.t`).

A confirm dialog taller than the screen scrolls in itself, keeps 20 px to the screen's edges and opens at its title, with the focus on its key but not scrolled to it.

## Elevation & Depth

Flat by default. Depth is tonal: page, panel, key and lit key are four steps of the same neutral, and a dialog or tip is one step above the card. Shadows are kept for what floats above scrolling content: the Apply bar dock and dialogs. The Tablet dock has no drop shadow; a solid field in the page colour closes the gap under it, because nothing translucent may pass over a swatch.

### Named Rules
**The Tone-Step Rule.** A boundary is a change of tone, not a 1 px line. What is live or chosen among peers carries a 1.5 px inset ring (aqua, or amber when the cable differs).

## Shapes

Soft and round. Cards 22 px, keys and notes 16 px, desktop nav items 14 px, menus and inputs 12 px, a select inside a key 8 px, small marks 6 px. Everything pressed (buttons, segment switches, nav items on Tablet at 21 px) is a pill or a near-pill; the status readout is an 18 px capsule and the Tablet dock a 26 px one. Pressing scales to 0.97; reduced motion turns that and every transition off.

## Components

### Buttons
- **Shape:** full pill (999px), bold label.
- **Primary:** Aqua Fill with On Aqua text, 36 px tall.
- **Quiet:** transparent with secondary text (card resets); on hover a neutral fill and amber text, because a reset undoes work. Disabled stays transparent at half opacity.
- **Hover / Focus:** a 2 px Focus Frost ring for the keyboard; press scales to 0.97.
- **Marks:** a mark before a button's words (start, stop, single read, loop) is a drawn icon, the inline `<svg class="btn-ico">`: 16 px, the label's colour, 8 px before the words, hidden from the accessible name. Never a text character, which takes the device font's shape and is read out (maintainer, 2026-12-04; `t/webui_button_icons.t`). A label written without its mark has none.
- **Icon tiles:** in a list row, an action known by its picture alone (play, delete) is a square tile, not a pill: as tall as the row's controls (38 px on Desktop, 44 px on Tablet), its corner a third of its side, a neutral fill, a 20 px line icon in the secondary text colour, its name with the file's in `title` and `aria-label`. Press scales to 0.94 (maintainer, 2026-12-07, the Manage list of Custom Patterns & Clips).
- **Delete in a row:** the bin tile asks in place, with no dialog. A press lifts the lid, shortens the walls and widens the tile to the left by a recessed panel holding two round keys, confirm (a check in the error colour) and keep (a cross); where the bin stood, keep comes to stand and reaches a few pixels past it, so a second press at the same place deletes nothing; the two keys stand where they stay from the first frame (what slides in is drawn inside them; the bin slides over them to its place, and a press on it keeps), and confirm takes a pointer's press only if it began on confirm at least half a second after the opening, however long it is held; a finger that lay on confirm's place before the bin was opened by the keyboard or a mouse did not begin on confirm either, whatever else is pressed or let go beside the tile in the moment it is lifted (where the browser names the pointer in its click, that pointer's own press decides; a second mouse button pressed meanwhile is the mouse's own); once a finger or pen was lifted since the opening (one the browser took over for a scroll was not), a press that comes as a mousedown alone and names no second button, or a click that comes with no press at all (as a script or an assistive tool may send them), deletes nothing in that opening and counts again in the next one. Known cases in which a click with no press is still taken after a lift, each for a late press on confirm that is on record: a mouse's press that is still held, was let go without a click, or was dragged off and let go beside confirm; a mousedown alone made before the lift; a pen that pressed confirm late and is still down, or slid off and was lifted beside the tile. Known cases in which the first try in the next opening is refused once more: a mousedown alone while a finger or pen lifted earlier has had no mousedown of its own (it may be that one's), and a click with no press while a mouse's press or a mousedown alone on confirm from before that opening is on record as still held. Only time in which the page answered counts toward that half second (a stretch in which it did not answer counts for 50 ms at most, however long it was), so a press handed over late by a busy page is judged by the time the page had answered, not by the time it was handed over: before the half second is full it deletes nothing and has to be made again; the keyboard's confirm is taken at once, and so is every click that carries no click count, as the keyboard's does (a script's `click()` among them). No key may come to stand where another button was: the bin has no button on its left, so in a row it stands before Play, which keeps its place and its use while the bin asks (maintainer, 2026-12-07, after two reviews found confirm on Play's place). Escape or the bin itself keeps too; a bin that goes out of sight (another tab, the dialog closed, its row scrolled out of the list or of the dialog) closes without a word. One delete at a time: while the Pi answers, the row is disabled, no other bin opens and "Delete selected" waits, and while "Delete selected" runs no bin opens; only its "ok" draws the check in the bin's place, a refusal brings the bin back with an error toast. A row is as high open as closed, and while the tile closes again: tags that no longer fit beside the wide tile are cut, not wrapped, and on a phone the name has the first line to itself, the tags and the tiles share the next, and the open tile reaches over the tags, which step out of sight meanwhile. Reduced motion shows the same states without movement; forced colours draw the check in the button text colour and a line around each tile (`t/webui_delete_button.t`; with real touch, mouse and pen input `t/webui_delete_button_touch.t`).

### Setting keys (signature component)
- **Style:** a Night Key tile with its label inside on top (muted, 0.8125rem) and its value below (lit, 1rem semibold), 16 px corners, no border.
- **Open:** the tile lights to Night Key Lit with a 1.5 px aqua inset ring while its menu or info tip is open.
- **Readback:** a line under the value says what is on the cable: a check (matches), a ring (read, not compared), an amber triangle and amber text with an amber ring around the key (differs), plain text while pending. The marks are explained once in a legend under the fields.
- **Pending:** an aqua dot after the label until the Apply bar applies the change.

### Cards / Containers
- **Corner Style:** 22px.
- **Background:** Night Panel on Night Page.
- **Shadow Strategy:** none (see Elevation).
- **Border:** none.
- **Internal Padding:** 24 px on Desktop, 16 px on Tablet and phone.

### Inputs / Fields
- **Style:** Night Key fill, transparent border, 12 px corners.
- **Focus:** the key or field carries the focus ring, never the inner select.
- **Disabled:** a flatter fill and muted text, no border. A checkbox is the exception: it keeps the line of an unticked box at 58 % (dimmed by its row where the row dims itself), because a box without a line cannot be told from the card and leaves its label indented beside nothing (maintainer, 2026-12-07; `t/webui_calibration_option_columns.t`).
- **Checkbox groups:** boxes that stand under each other start on one edge. The options of the Calibration card do so on Tablet below 720 px: a list on a phone (up to 600 px), two equal columns above it, instead of lines wrapped by the width of their words. Wider windows and Desktop keep the wrapping row, where a lone last option starts on the edge. Where Desktop Zoom leaves that row under 560 px (125 % in windows up to 1119 px with the rail open; three options with their gears take up to 546 px), they stand in two equal columns; the row's own width decides it, not a query, because WebKit compares a container query with the zoomed width.

### Navigation
- **Desktop rail:** 42 px items with 14 px corners, secondary text in medium weight; the current item takes the panel fill, lit bold text and an aqua icon.
- **Tablet dock:** 50 px pill keys; the current one takes Night Key Lit, lit bold text and an aqua icon.

### Status readout
One capsule in the header: the signal leads in bold lit text, set off by the only hairline, then Pi, temperature, pattern, meter and warnings, each a dot, a label and a value. What the cable carries instead of the setting follows after "→ sent" in amber.

### Help marks
A drawn "i" in a ring at 15 px (20 px on touch) that opens a tip on click or hover; long Calman explanations live there, not in the card.

## Glow look

The look of every theme (`data-skin="glow"` on all of them). It sets aside
three Mesopic rules on purpose and keeps the rest: it draws a 1 px line round
cards, tiles and keys, it puts a soft glow of the theme's accent in two corners of
the page ground, and the accent is the signal.

A theme gives only the colours. The Glow theme, the default
(`data-theme-id="glow"` over the Dark base, no `data-palette`), is warm
near-black with an orange accent and carries the values the look was drawn
with (below). Every other theme's lines, tile grounds, keys, corner glow and
Apply fill are derived from its own tokens (`--text-primary`, `--card`,
`--bg`, `--accent`, `--accent-fill`; the `:root[data-skin="glow"]` block of
webui-layout.css). A light theme draws in its darkest text what Glow draws
white, with dark icons. Settings lists the themes in two groups, Dark and
Light. High Contrast was removed on 2026-11-14; a browser that still has it
stored gets Glow, and the TV start screen it left is replaced on the next
page load. The values below are Glow's.

**Ported themes (maintainer, 2026-11-29).** A theme ported from another app
keeps that app's look on top of the Glow look, scoped to its
`data-theme-id`, and only there. Nachhall (T3 Code): T3's red gradient on the
primary button (white label at 4.5:1 on every stop under it, a deeper
gradient on hover), grey glass gradients for the current workspace and the
chosen option (lit, not red, as in every theme), a red track on a switch
that is on, a sheen on menus, a soft shadow under cards, and T3's halftone
ground: grey dots lighting up toward the bottom right corner, no corner
glow. The TV start screen draws the same ground. Calibration colours stay
out of it: the ground lies behind opaque cards, as in every theme.

Reticle and Reticle Light are neutral greys with one yellow, #fbd21f, on flat
surfaces: no corner glow, no dot grid, no sheen on a card, no shadow under a
button, a 1 px line round a surface, tighter radii (8 px on keys, 16 px on
cards). Yellow with a dark label fills the button that acts (Apply & Restart,
Run Full Test, Read Series), in both themes; what is current or chosen is lit,
as everywhere. On white the yellow has 1.46:1, so in Reticle Light it is never
text, an icon or a line of the interface: the accent there is a dark gold,
#8c5e00. A warning is orange, not amber: amber is too near the yellow, which
says "not applied yet". Letters are DM Sans ("PGen Reticle"); DM Sans has no
tabular figures, so the digits stay Plus Jakarta Sans, at 93 % to match the
capitals. The TV start screen still draws the dots and the corner glow, in the
theme's accent.

The Glow look in parts, with Glow's own values:

- **Ground:** warm near-black #0b0a09 with a dot grid and the corner glow, as a fixed layer behind the page. The glow lies on the ground only; cards are opaque, so no calibration colour is ever under it.
- **Cards and tiles:** card #191817 with a faint sheen and a line of white at 7 %; a tile is white at 2.5 % with a line at 14 %, radius 16 px, an icon tile top left, the name, then the value.
- **Fields:** a select or input is a box with its own fill #232120 and a 1 px line #34312e on the card. Other themes mix the fill from their text and card in the same proportion (6 % text). Their line stays at 3:1 on the card, as before the Glow look: in the light themes it is what marks a field, and Dark and Light, which drew none, take the base themes' 3:1 line. Glow's 1.37:1 line is its own. A placeholder is drawn in the secondary text colour, at least 4.5:1 on the fill. A setting tile's value has no box: the tile carries the fill.
- **Keys and segments:** a secondary button is a key: its own fill (#272523) and a line of white at 7 %. The series tabs of the Calibration card are such keys, so every choice in the row reads as something to press. The chosen one among peers (a series tab, an Auto Cal series, the Custom Series of the 3D LUT tab, the layout, a theme) is lit: a lighter ground (#3a3633, 18 % text on the card in other themes) and a 1.5 px line in the text colour, never the accent.
- **Type:** Plus Jakarta Sans for text ("PGen Glow"), Sora for titles and values ("PGen Glow Display"), both served by the Pi, OFL 1.1. Tabular figures; nothing under 12 px.
- **Output is a dashboard on the desktop:** the settings stand on the page as tiles, with ports, presets and the Calman settings above them; the HDR metadata on its ST 2084 curve; Signal Self-Test as a ring with one segment per mode; the playlists as cards.

### Named Rules
**The Signal Orange Rule.** The accent (in Glow orange, #ff6b1a) is the signal: the port in use, the pattern or playlist on screen, a value not applied yet, the action that sends or tests it, the curve of what is sent. An open menu, a usage bar, "Update available" and a chosen option (a theme, a layout, a ticked box) are not orange; they are lit (white line, lighter ground) or green.

**The Shape Before Hue Rule.** A result is never told by colour alone: on the ring a mode not run is a thin line, bit-exact a full segment, a mismatch hatched, not provable dotted, and the legend counts them in words. A result of another output resolution is drawn thin again and says "old result".

**The Real Pieces Rule.** Everything the dashboard adds shows state the page holds or starts an action the page has. No sample control that draws nothing.

**The Card Width Rule.** A layout step asks the card for its width (container queries on the settings, HDR, Self-Test and playlists cards), not the window: the Desktop content is narrower than the window by the rail, the Live Information drawer and Desktop Zoom. Every value is read whole in its field at every such width.

**The Order Rule.** What the dashboard moves on screen it moves in the markup too, so the tab order is the order seen.

### Offline measurement reports

The standalone export in `usr/share/PGenerator/webui-workspace.js` uses Glow on a solid ground. Use the local Glow faces when available and system fallbacks elsewhere. The report must work without the Pi, a network connection or JavaScript. Keep the echo mark inline.

- Put the recorded targets and any meter warning above the comparison. The patch strips show the target sequence. Their job is to help identify the series. Only the numbers describe the error.
- Align tabular averages by pass, label each ΔE formula and show a signed difference only for comparable measurements. Pair the same plot across passes. On a phone, stack the pair and repeat the pass label. Keep the patch name in view as a wide table scrolls.
- Mark Post-Cal labels in green (#5fb878 on screen, #217a36 in print), including when Pre-Cal was skipped. Keep measurement values neutral regardless of the direction of change.
- Use 13 px for table text, 15–16 px for labels and 20–32 px for key figures and headings. Separate rows with a #393634 rule. Use amber for a meter note, a 2 px orange focus outline and #272523 for a pressed link.
- Render plots at twice their logical resolution. Print on white, keep related plots together and start each pass’s readings on a fresh page.

## Do's and Don'ts

### Do:
- **Do** build boundaries from the four tone steps (well, key, lit key, panel) before reaching for a line.
- **Do** keep the accent for what The Signal Orange Rule names (aqua for current, chosen and pending in the Mesopic layer); use amber only for a cable difference or a destructive hover.
- **Do** pair every state hue with a word or a mark, and keep forced-colours rules for new marks.
- **Do** start new lines on the 24 px edge and keep text at 12 px or more.
- **Do** give the buttons in a card's rows the one key module (168 px, 344 px for a wide one, 8 px apart) and start every row on the left edge.
- **Do** draw the mark before a button's words as an icon in the label's colour; never type it as a character.
- **Do** put long explanations behind a help mark, and show what the cable carries in the field it concerns.

### Don't:
- **Don't** let a select, field or button take a share of the window on Desktop (`width:100%` in a fixed number of `1fr` columns): give it its module, or let the grid add columns.
- **Don't** use monospace, typewriter, stencil or lettering faces for UI text, or anything retro or manual-like (the rejected "Service Manual" direction).
- **Don't** draw 1 px frames around tiles, tabs or panels, beyond the lines the Glow look names for cards, tiles and keys, and the edge line of a calibration colour (The Data Colour Rule).
- **Don't** add a second accent colour or a gradient to the chrome (a ported theme keeps its original's, scoped to it; see "Ported themes").
- **Don't** tint, blend, filter or overlay a calibration colour, and don't put a translucent layer or drop shadow where swatches scroll under it.
- **Don't** load fonts or scripts from the internet; the Pi serves everything itself.
