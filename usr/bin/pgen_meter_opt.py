#!/usr/bin/env python3
"""ArgyllCMS / i1D3 measurement-integrity optimization helpers (Stage 2C).

Provides three physically grounded, lossless measurement optimizations:
  1. Verified OLED true-black fast-path ('smart' | 'skip' | 'off'):
     - Strictly gated to OLED-class panels (never LCD / Mini-LED / projector).
     - 'smart' (default): measures the first 0% black patch once (confirming
       no elevated black floor / HDMI range mismatch), skips redundant 2..5x
       averaging if sample #1 confirms Y <= 0.005 cd/m2, and skips subsequent
       duplicate 0% black patches in the same run.
     - 'skip' (opt-in): skips all confirmed OLED 0% black reads immediately.
     - 'off': measures every black patch normally.
  2. Noise-convergent adaptive low-light averaging:
     - Never stops early in the shot-noise-dominated ultra-dark regime
       (< 0.1 cd/m2) unless confirming OLED 0% black (Y <= 0.005 cd/m2).
     - Deep shadow (0.1 .. 1.0 cd/m2): requires >= 3 samples agreeing within
       <= 0.8% Y spread and <= 0.0015 xy spread.
     - Moderate low-light (>= 1.0 cd/m2): requires >= 2 samples agreeing
       within <= 0.4% Y spread and <= 0.0010 xy spread.
  3. Sample-and-hold non-refresh fast mode ('non_refresh' -> -y l -Y n):
     - Lets i1D3 / non-SpyderX colorimeters bypass refresh-mode double
       integration and 35-45s startup refresh calibration on sample-and-hold
       OLEDs even with custom CCMX or legacy DISPLAY_TYPE_REFRESH="YES" CCSS.

Python 3.5 compatible (no f-strings, no variable type annotations).
"""
import math


OLED_TRUE_BLACK_THRESHOLD_Y = 0.005


def _finite_float(val):
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def normalize_oled_black_fast_mode(raw):
    m = str(raw or "smart").strip().lower()
    if m in ("smart", "skip", "off"):
        return m
    if m in ("0", "false", "no"):
        return "off"
    if m in ("1", "true", "yes"):
        return "smart"
    return "smart"


def is_non_refresh_override(refresh_rate):
    return str(refresh_rate or "").strip().lower() == "non_refresh"


def colorimeter_observer_args(observer):
    """spotread's -Q for a colorimeter: none for the default CIE 1931 2deg.

    spotread (ArgyllCMS 3.5.0, spectro/spotread.c) maps "-Q 1931_2" to
    icxOT_CIE_1931_2, not icxOT_default, and refuses any non-default observer
    on a meter with neither spectral nor CCSS capability (SpyderX, i1 Display
    1/2/LT, Huey, DTP94): "Non standard observer needs spectral information or
    CCSS capability". Without -Q the CCSS meters (i1d3, spyd2) use the same
    1931 2deg observer. Spectrophotometers keep their explicit -Q: on them it
    makes spotread compute XYZ from the spectrum instead of taking the
    instrument's XYZ (spotread.c 1526-1527, 2687), so that path stays as shipped.
    """
    if observer and observer != "1931_2":
        return ["-Q", observer]
    return []


def black_code_floor(input_max):
    m = _finite_float(input_max)
    if m is None or m <= 0.0:
        m = 255.0
    return int(16.0 * (m + 1.0) / 256.0 + 0.5)


def is_true_black_patch(r, g, b, ire, input_max, is_limited=False):
    """Return True iff the patch drives no light above the active range black floor.

    Uses floor=0 for Full Range (is_limited=False) and black_code_floor(input_max)
    for Limited Range (is_limited=True: 16/255, 64/1023, 256/4095). Does NOT gate
    on ire == 0 because ICC charts (ire=index) and 3D LUT lattices (ire>=2) assign
    non-zero sequential indices to true-black patches; neutral mid-grey anchors
    (e.g. HCFR Red 0% at 512/1023) are already excluded by the exact code floor.
    """
    rf = _finite_float(r)
    gf = _finite_float(g)
    bf = _finite_float(b)
    if rf is None or gf is None or bf is None:
        return False
    if rf < 0.0 or rf != gf or gf != bf:
        return False
    floor = black_code_floor(input_max) if is_limited else 0
    return rf <= floor


def reading_confirms_true_black(reading, threshold_y=OLED_TRUE_BLACK_THRESHOLD_Y):
    """Return True iff *reading* empirically confirms dark emissive black."""
    if not isinstance(reading, dict):
        return False
    if reading.get("error"):
        return False
    if reading.get("measured_zero") or reading.get("null_read") or reading.get("synthetic_black"):
        return True
    y_val = _finite_float(reading.get("luminance", reading.get("Y")))
    if y_val is None:
        return False
    return 0.0 <= y_val <= threshold_y


def should_skip_oled_black_read(
    is_oled,
    black_fast_mode,
    confirmed_true_black,
    r,
    g,
    b,
    ire,
    input_max,
    is_limited=False,
):
    """Return a non-empty skip reason string if safe to synthesize OLED 0% black, else None."""
    if not is_oled:
        return None
    mode = normalize_oled_black_fast_mode(black_fast_mode)
    if mode == "off":
        return None
    if not is_true_black_patch(r, g, b, ire, input_max, is_limited=is_limited):
        return None
    if mode == "skip":
        return "skip_oled_zero"
    if mode == "smart" and confirmed_true_black:
        return "confirmed_oled_zero"
    return None


def low_light_samples_converged(
    samples,
    is_oled=False,
    is_true_black=False,
    allow_oled_black_stop=True,
    allow_noise_converge=True,
):
    """Check whether low-light averaging samples have converged enough to stop early.

    Returns (converged: bool, reason: str).
    """
    if not samples:
        return False, ""

    # Tier 0: OLED true-black confirmed on sample #1 — no value in repeating
    # 2..5 dark integration timeouts (10-30s each) on 0.000 cd/m2.
    if allow_oled_black_stop and is_oled and is_true_black:
        if reading_confirms_true_black(samples[0]):
            return True, "oled_true_black"

    if not allow_noise_converge or len(samples) < 2:
        return False, ""

    ys = []
    xs = []
    ycs = []
    for s in samples:
        if not isinstance(s, dict):
            return False, ""
        yv = _finite_float(s.get("Y", s.get("luminance")))
        xv = _finite_float(s.get("x"))
        ycv = _finite_float(s.get("y"))
        if yv is None or xv is None or ycv is None or yv <= 0.0:
            return False, ""
        ys.append(yv)
        xs.append(xv)
        ycs.append(ycv)

    y_mean = sum(ys) / float(len(ys))
    # Tier 1: Ultra-dark (< 0.1 cd/m2) — photon shot noise dominates; never stop early.
    if y_mean < 0.1:
        return False, ""

    y_rel_spread = (max(ys) - min(ys)) / y_mean
    dxy = max(max(xs) - min(xs), max(ycs) - min(ycs))

    # Tier 2: Deep shadow (0.1 .. 1.0 cd/m2) — require >= 3 agreeing samples.
    if y_mean < 1.0:
        if len(samples) >= 3 and y_rel_spread <= 0.008 and dxy <= 0.0015:
            return True, "converged_deep_shadow"
        return False, ""

    # Tier 3: Moderate low-light (>= 1.0 cd/m2) — >= 2 tightly agreeing samples.
    if y_rel_spread <= 0.004 and dxy <= 0.0010:
        return True, "converged_low_light"
    return False, ""
