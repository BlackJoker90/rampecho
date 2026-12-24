# Web UI fragments

The `webui.html`, `webui-*.html`, `webui-*.css`, and `webui-*.js` files in this directory are
the byte-sensitive inputs to the server-side Web UI assembler in `webui.pm`.
They are deliberately stored as separate files so front-end changes have
normal editor and diff boundaries while the server continues to emit one
HTML response.

Do not run Prettier, ESLint `--fix`, a formatter-on-save rule, or a tabs-to-
spaces conversion over these files: changing whitespace, line endings, or
placeholder lines changes the rendered response. `icc_profile.html` is
spliced into the same page, so it is exactly as byte-sensitive as the ten fragments;
`icc_profile.css`, `icc_profile.js`, and `hcfr_chc.js` are served verbatim
from `/assets/` and must not be reformatted either.

`webui-colour-math.js` opens with `'use strict';` and is concatenated into
the SAME inline `<script>` block as `webui-app.js` and `webui-workspace.js`,
so the directive governs all three fragments. Any new code in those files
must be strict-mode clean: no undeclared assignments, no `with`, no
block-scoped function declarations relied on across blocks.

`webui-layout.css` ends with two sections, each a layer over
`webui-theme.css`, `icc_profile.css` and the rest of `webui-layout.css`, so
new layout rules go above them. "Mesopic look" is the base: Dark and Light
take its colour tokens; the colour themes (`data-palette`) keep their own
and take the type and structure. "Glow look" follows it and is the look of
every theme: the page carries `data-skin="glow"` on `<html>` whatever the
theme (`webui.html`'s inline script, `webui-app.js`), and the section draws
the theme's own colours in Glow's faces and shapes.

The Glow theme (`glow`) is the default: `data-theme="dark"`, no
`data-palette`, with the values the look was drawn with. The theme ids and
the default are listed twice, in the inline script of `webui.html` (which
runs before the stylesheet, against a flash) and in `PG_THEMES` and
`PG_THEME_DEFAULT` in `webui-app.js`; `t/webui_glow_theme.t` holds the two
together with the buttons in Settings. What the Glow look draws
beyond the page's markup (the ST 2084 curve in HDR Metadata, the Self-Test
ring, the playlists as cards, the port in use as a line of text) is built by
the script at the end of `webui-workspace.js`, from what the page already
holds. A piece added there must show real state or start a real action: no
sample controls.

The typefaces live in `fonts/`: `glow.woff2` (Plus Jakarta Sans,
`glow-OFL.txt`) and `glow-display.woff2` (Sora, `glow-display-OFL.txt`) for
the Glow look, and `meso.woff2` (Gabarito, `meso-OFL.txt`), the Mesopic
layer's face, which the Glow look replaces in every theme (`--meso`).
`reticle.woff2` (DM Sans, `reticle-OFL.txt`) draws the letters of the two
Reticle themes. They are served by `webui.pm` at `/assets/fonts/<name>`, the
address the stylesheet's relative `url("fonts/meso.woff2")` resolves to,
because the stylesheet itself is served from `/assets/`. The names in
`%_webui_font_assets` are the whole allowlist. A font is cached by the
browser for a week without a validator: a changed face ships under a new
file name. A font that is missing, empty or cut short (its WOFF2 header
names the file's length) is answered with 404: the page falls back to the
system face, and the daemon logs a missing font at start
(`t/webui_font_asset.t`).

The loader reads every fragment with Perl's `<:raw>` layer. Keep UTF-8 source
bytes and LF endings intact, and do not add banner comments inside fragments.
Migration notes and explanations belong here instead.

Every OTA build checks that the cumulative overlay contains all ten exact
fragment paths with content, plus the four page assets the served UI also
reads from disk (`icc_profile.html`, `icc_profile.css`, `icc_profile.js`,
`hcfr_chc.js`), with `tools/check_webui_package.pl` (maintainer's checkout):

```bash
perl tools/check_webui_package.pl <release>.tar.gz
```
