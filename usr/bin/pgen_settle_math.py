#!/usr/bin/env python3
"""Measured Auto-Delay & Transition-Delta-Aware Settle Math for rampecho.

Pure-function settle calculation shared by pgen_meter_series.py (and mirrored in
meter_lg_3d_autocal.pl) plus a CLI worker that measures real display settling
latency (rise, fall into deep shadow, and small cube step) via /api/meter/read.

Python 3.5 compatible (no f-strings, no variable type annotations).
"""
import http.client
import json
import math
import os
import pwd
import sys
import tempfile
import time

# Default Auto-Delay probe ladder (ms). Covers fast 120Hz OLEDs through slow
# LCDs and iris-equipped projectors.
AUTO_DELAY_CANDIDATES_MS = (100, 150, 200, 300, 450, 650, 900, 1200, 1600, 2000, 2500)
AUTO_DELAY_REF_SETTLE_MS = 3000

_PGEN_UID = None
_PGEN_GID = None
try:
    _pw = pwd.getpwnam("pgenerator")
    _PGEN_UID = _pw.pw_uid
    _PGEN_GID = _pw.pw_gid
except Exception:
    pass


def _norm_rgb(rgb, input_max, is_limited=False):
    m = float(input_max) if input_max and float(input_max) > 0.0 else 255.0
    if is_limited:
        scale = (m + 1.0) / 256.0
        lo = 16.0 * scale
        span = 219.0 * scale
        r = max(0.0, min(1.0, (float(rgb[0]) - lo) / span))
        g = max(0.0, min(1.0, (float(rgb[1]) - lo) / span))
        b = max(0.0, min(1.0, (float(rgb[2]) - lo) / span))
        return (r, g, b)
    r = max(0.0, min(1.0, float(rgb[0]) / m))
    g = max(0.0, min(1.0, float(rgb[1]) / m))
    b = max(0.0, min(1.0, float(rgb[2]) / m))
    return (r, g, b)


def compute_adaptive_settle_ms(
    prev_rgb,
    curr_rgb,
    input_max,
    full_delay_ms,
    min_delay_ms=None,
    curr_ire=None,
    after_insert=False,
    is_first_step=False,
    adaptive_enabled=True,
    dark_delay_ms=None,
    is_limited=False,
):
    """Return a physically safe settle delay (ms) for transitioning prev_rgb -> curr_rgb.

    Hard measurement-integrity guards:
      - deep shadow target (curr_ire <= 10% or max(norm_curr_rgb) <= 12%)
        -> max(full_delay_ms, dark_delay_ms) EVEN when adaptive_enabled is False
        so Auto-Delay's measured dark protection is never silently dropped
      - adaptive_enabled is False, or full_delay_ms <= 0 -> full_delay_ms
      - first step of a series, after pattern insertion, unknown prev_rgb, or
        transition out of black (max(norm_prev_rgb) <= 2%) -> full_delay_ms
    For all remaining mid/high transitions, scales smoothly and conservatively
    with sqrt(delta / 0.65) between floor_ms and full_delay_ms, reaching 100%
    full_delay_ms for any jump >= 65% of full scale.
    """
    full = int(round(float(full_delay_ms))) if full_delay_ms else 0
    if full <= 0:
        return 0

    dark_full = full
    if dark_delay_ms is not None and int(dark_delay_ms) > dark_full:
        dark_full = int(dark_delay_ms)

    is_dark_target = False
    if curr_ire is not None:
        try:
            if float(curr_ire) <= 10.0:
                is_dark_target = True
        except Exception:
            pass
    if curr_rgb is not None:
        p1 = _norm_rgb(curr_rgb, input_max, is_limited=is_limited)
        if max(p1) <= 0.12:
            is_dark_target = True
    else:
        p1 = None

    if is_dark_target:
        return dark_full
    if not adaptive_enabled:
        return full
    if is_first_step or after_insert or prev_rgb is None or p1 is None:
        return full

    p0 = _norm_rgb(prev_rgb, input_max, is_limited=is_limited)
    # Protect black-to-lit transitions (works identically in limited & full range)
    if max(p0) <= 0.02:
        return full

    if min_delay_ms is not None and int(min_delay_ms) > 0:
        floor_ms = max(100, int(min_delay_ms))
    else:
        floor_ms = max(150, int(round(full * 0.30)))
    if floor_ms >= full:
        return full

    dr = abs(p1[0] - p0[0])
    dg = abs(p1[1] - p0[1])
    db = abs(p1[2] - p0[2])
    delta_ch = max(dr, dg, db)
    delta_y = abs(0.2126 * (p1[0] - p0[0]) + 0.7152 * (p1[1] - p0[1]) + 0.0722 * (p1[2] - p0[2]))
    delta = max(delta_ch, delta_y)
    if delta <= 0.0:
        return floor_ms

    w = min(1.0, math.sqrt(delta / 0.65))
    return int(round(floor_ms + w * (full - floor_ms)))


def _round_up_50(ms):
    v = int(math.ceil(float(ms) / 50.0) * 50)
    return v


def _code_for_pct(pct, input_max, is_limited):
    m = float(input_max) if input_max and float(input_max) > 0 else 255.0
    p = max(0.0, min(100.0, float(pct))) / 100.0
    if is_limited:
        scale = (m + 1.0) / 256.0
        lo = 16.0 * scale
        hi = 235.0 * scale
        return int(round(lo + p * (hi - lo)))
    return int(round(p * m))


def _reading_y(rd):
    if not isinstance(rd, dict):
        return None
    v = rd.get("luminance")
    if v is None:
        v = rd.get("Y")
    try:
        vf = float(v)
        return vf if math.isfinite(vf) else None
    except Exception:
        return None


def _reading_xy(rd):
    if not isinstance(rd, dict):
        return (None, None)
    try:
        x = float(rd.get("x"))
        y = float(rd.get("y"))
        if math.isfinite(x) and math.isfinite(y):
            return (x, y)
    except Exception:
        pass
    return (None, None)


def _within_settle_tolerance(rd, ref_y, ref_x, ref_y_chr, rel_tol, abs_y_tol, xy_tol=0.0015):
    y = _reading_y(rd)
    if y is None or ref_y is None:
        return False
    dy = abs(y - ref_y)
    if dy > max(abs_y_tol, rel_tol * max(abs(ref_y), 0.1)):
        return False
    x_c, y_c = _reading_xy(rd)
    if ref_x is not None and ref_y_chr is not None and x_c is not None and y_c is not None:
        # Only gate chromaticity when luminance is high enough that xy isn't dark-noise dominated
        if ref_y >= 1.0:
            if abs(x_c - ref_x) > xy_tol or abs(y_c - ref_y_chr) > xy_tol:
                return False
    return True


def measure_auto_delay_from_probe(
    probe_fn,
    input_max=255,
    is_limited=False,
    progress_cb=None,
    candidates_ms=AUTO_DELAY_CANDIDATES_MS,
):
    """Measure real display settling time using a probe callback.

    probe_fn(prev_rgb, curr_rgb, wait_ms) -> reading dict with Y/luminance, x, y.
    Measures three distinct physical settling regimes:
      1. Full mid/bright swing (0% -> 80% rise & 80% -> 20% fall) -> recommended_delay_ms
      2. Deep-shadow fall (80% -> 5%, catches slow dark tau & iris/ABL) -> recommended_dark_delay_ms
      3. Small cube step (45% -> 55%) -> recommended_min_delay_ms
    Separating deep-shadow settling from mid/bright settling prevents penalizing
    95% of midtone patches with dark-tail decay while simultaneously protecting
    slow projectors/LCDs from deep-shadow settling errors.
    """
    c0 = _code_for_pct(0.0, input_max, is_limited)
    c5 = _code_for_pct(5.0, input_max, is_limited)
    c20 = _code_for_pct(20.0, input_max, is_limited)
    c45 = _code_for_pct(45.0, input_max, is_limited)
    c55 = _code_for_pct(55.0, input_max, is_limited)
    c80 = _code_for_pct(80.0, input_max, is_limited)

    rgb0 = (c0, c0, c0)
    rgb5 = (c5, c5, c5)
    rgb20 = (c20, c20, c20)
    rgb45 = (c45, c45, c45)
    rgb55 = (c55, c55, c55)
    rgb80 = (c80, c80, c80)

    def notify(stage, pct, msg):
        if progress_cb is not None:
            try:
                progress_cb(stage, pct, msg)
            except Exception:
                pass

    # 1. Ground-truth settled references (and probe noise floor estimate)
    notify("reference", 8, "Measuring settled white reference (80%)...")
    ref80_a = probe_fn(rgb0, rgb80, AUTO_DELAY_REF_SETTLE_MS)
    ref80_b = probe_fn(rgb80, rgb80, 300)
    y80_a = _reading_y(ref80_a)
    y80_b = _reading_y(ref80_b)
    if y80_a is None or y80_b is None or max(y80_a, y80_b) <= 0.01:
        raise RuntimeError("Auto-Delay white reference returned no measurable luminance")
    ref80_y = 0.5 * (y80_a + y80_b)
    ref80_x, ref80_yc = _reading_xy(ref80_b)
    noise_rel = abs(y80_a - y80_b) / max(ref80_y, 0.1)

    notify("reference", 16, "Measuring settled lower-mid reference (20%)...")
    ref20_a = probe_fn(rgb80, rgb20, AUTO_DELAY_REF_SETTLE_MS)
    ref20_b = probe_fn(rgb20, rgb20, 300)
    y20_a = _reading_y(ref20_a)
    y20_b = _reading_y(ref20_b)
    ref20_y = 0.5 * (y20_a + y20_b) if (y20_a is not None and y20_b is not None) else (y20_a or 0.0)
    ref20_x, ref20_yc = _reading_xy(ref20_b)

    notify("reference", 24, "Measuring settled deep-shadow reference (5%)...")
    ref5_a = probe_fn(rgb80, rgb5, AUTO_DELAY_REF_SETTLE_MS)
    ref5_b = probe_fn(rgb5, rgb5, 300)
    y5_a = _reading_y(ref5_a)
    y5_b = _reading_y(ref5_b)
    ref5_y = 0.5 * (y5_a + y5_b) if (y5_a is not None and y5_b is not None) else (y5_a or 0.0)
    ref5_x, ref5_yc = _reading_xy(ref5_b)

    notify("reference", 30, "Measuring settled mid-grey reference (55%)...")
    ref55_a = probe_fn(rgb45, rgb55, AUTO_DELAY_REF_SETTLE_MS)
    ref55_b = probe_fn(rgb55, rgb55, 300)
    y55_a = _reading_y(ref55_a)
    y55_b = _reading_y(ref55_b)
    ref55_y = 0.5 * (y55_a + y55_b) if (y55_a is not None and y55_b is not None) else (y55_a or 0.0)
    ref55_x, ref55_yc = _reading_xy(ref55_b)

    # Perceptually grounded tolerances (~< 0.04 dE2000):
    # At mid/bright tones, 0.3% Y ~ 0.03 dE; at 5% deep shadow, 1.5% Y ~ 0.03 dE.
    tol_bright = max(0.003, 3.0 * noise_rel)
    tol_dark = max(0.015, 4.0 * noise_rel)

    def sweep_transition(name, pct_lo, pct_hi, prev_rgb, curr_rgb, ref_y, ref_x, ref_yc, rel_tol, abs_tol, cands=None):
        seq = cands if cands else candidates_ms
        passed_ms = None
        for idx, cand_ms in enumerate(seq):
            pct = int(pct_lo + (pct_hi - pct_lo) * (float(idx) / max(1, len(seq))))
            notify(name, pct, "Testing %s transition at %d ms..." % (name, cand_ms))
            rd1 = probe_fn(prev_rgb, curr_rgb, cand_ms)
            if _within_settle_tolerance(rd1, ref_y, ref_x, ref_yc, rel_tol, abs_tol):
                rd2 = probe_fn(prev_rgb, curr_rgb, cand_ms)
                if _within_settle_tolerance(rd2, ref_y, ref_x, ref_yc, rel_tol, abs_tol):
                    passed_ms = int(cand_ms)
                    break
        if passed_ms is None:
            passed_ms = int(seq[-1])
        return passed_ms

    # 2. Rise sweep: 0% -> 80%
    rise_ms = sweep_transition(
        "rise", 32, 48, rgb0, rgb80, ref80_y, ref80_x, ref80_yc, tol_bright, 0.05
    )

    # 3. Mid-tone fall sweep: 80% -> 20%
    mid_fall_ms = sweep_transition(
        "mid_fall", 48, 64, rgb80, rgb20, ref20_y, ref20_x, ref20_yc, tol_bright, 0.03
    )

    # 4. Deep-shadow fall sweep: 80% -> 5% (protects <= 10% IRE patches separately)
    if ref5_y >= 0.005:
        dark_fall_ms = sweep_transition(
            "dark_fall", 64, 82, rgb80, rgb5, ref5_y, ref5_x, ref5_yc, tol_dark, 0.005
        )
    else:
        dark_fall_ms = max(rise_ms, mid_fall_ms)

    # 5. Small cube step sweep: 45% -> 55%
    raw_full_ms = max(rise_ms, mid_fall_ms)
    small_cands = [c for c in candidates_ms if c <= raw_full_ms] or [candidates_ms[0]]
    small_ms = sweep_transition(
        "small_step", 82, 98, rgb45, rgb55, ref55_y, ref55_x, ref55_yc, tol_bright, 0.05, cands=small_cands
    )

    # Conservative safety margins so real-world thermal/ABL variance never clips accuracy
    rec_full_ms = _round_up_50(max(raw_full_ms + 100, int(math.ceil(raw_full_ms * 1.25))))
    rec_full_ms = max(200, min(3000, rec_full_ms))

    rec_dark_ms = _round_up_50(max(dark_fall_ms + 100, int(math.ceil(dark_fall_ms * 1.20))))
    rec_dark_ms = max(rec_full_ms, min(3500, rec_dark_ms))

    rec_min_ms = _round_up_50(max(small_ms + 50, int(math.ceil(small_ms * 1.20))))
    rec_min_ms = max(150, min(rec_full_ms, rec_min_ms))

    notify(
        "complete", 100,
        "Auto-Delay complete: %d ms (min %d ms, dark %d ms)" % (rec_full_ms, rec_min_ms, rec_dark_ms),
    )
    return {
        "recommended_delay_ms": int(rec_full_ms),
        "recommended_min_delay_ms": int(rec_min_ms),
        "recommended_dark_delay_ms": int(rec_dark_ms),
        "raw_full_ms": int(raw_full_ms),
        "rise_ms": int(rise_ms),
        "mid_fall_ms": int(mid_fall_ms),
        "fall_ms": int(dark_fall_ms),
        "small_step_ms": int(small_ms),
        "white_ref_y": round(ref80_y, 4),
        "shadow_ref_y": round(ref5_y, 5),
        "noise_rel": round(noise_rel, 6),
    }


def _atomic_write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path)) or "/tmp"
    base = os.path.basename(path)
    fd, tmp = tempfile.mkstemp(prefix="." + base + ".", suffix=".tmp", dir=parent)
    try:
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
        os.write(fd, data)
        os.close(fd)
        fd = -1
        try:
            os.chmod(tmp, 0o666)
        except OSError:
            pass
        if _PGEN_UID is not None:
            try:
                os.chown(tmp, _PGEN_UID, _PGEN_GID)
            except OSError:
                pass
        os.replace(tmp, path)
        return True
    except Exception as exc:
        sys.stderr.write("auto-delay atomic write failed for %s: %s\n" % (path, exc))
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def _api_request(host, port, method, path, payload=None, timeout=30.0):
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        headers = {"Accept": "application/json", "Connection": "close"}
        body = None
        if payload is not None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = None
        if resp.status >= 400:
            msg = (parsed.get("message") if isinstance(parsed, dict) else None) or ("HTTP %d from %s" % (resp.status, path))
            return {"status": "error", "http_status": resp.status, "message": msg}
        if isinstance(parsed, dict):
            return parsed
        return {"status": "error", "message": "Invalid JSON response from %s" % path}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _read_file_sig(path):
    try:
        st = os.stat(path)
        return (st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def run_auto_delay_cli(config_path, state_path):
    with open(config_path, "r", encoding="utf-8", errors="replace") as fh:
        cfg = json.load(fh)
    api_host = str(cfg.get("api_host") or "127.0.0.1")
    api_port = int(cfg.get("api_port") or 80)
    read_file = os.environ.get("PGEN_METER_READ_FILE", "/tmp/meter_read.json")
    stop_file = str(cfg.get("stop_file") or "/tmp/meter_auto_delay.stop")
    input_max = int(cfg.get("input_max") or 255)
    sig_range = str(cfg.get("signal_range") or "1")
    is_limited = (sig_range == "1")
    signal_mode = str(cfg.get("signal_mode") or "sdr")
    max_luma = int(cfg.get("max_luma") or 1000)
    patch_size = int(cfg.get("patch_size") or 10)
    display_type = str(cfg.get("display_type") or "lcd")
    ccss_override = str(cfg.get("ccss_override") or "")
    refresh_rate = str(cfg.get("refresh_rate") or "")
    meter_port = str(cfg.get("measurement_meter_port") or "")
    meter_usb_id = str(cfg.get("measurement_meter_usb_id") or "")
    observer = str(cfg.get("observer") or "1931_2")
    pattern_provider = str(cfg.get("pattern_provider") or "local")

    def cancelled():
        return os.path.exists(stop_file)

    def publish(status, stage, pct, message, extra=None):
        st = {
            "status": status,
            "stage": stage,
            "progress_pct": int(pct),
            "message": message,
            "updated_at": int(time.time() * 1000),
        }
        if isinstance(extra, dict):
            st.update(extra)
        _atomic_write_json(state_path, st)

    if meter_port == "99" and not cfg.get("allow_simulated"):
        publish(
            "complete", "complete", 100,
            "Simulated meter has no physical panel settling; connect a real meter to measure Auto-Delay",
            {
                "recommended_delay_ms": 200,
                "recommended_min_delay_ms": 150,
                "recommended_dark_delay_ms": 200,
                "raw_full_ms": 100,
                "rise_ms": 100,
                "mid_fall_ms": 100,
                "fall_ms": 100,
                "small_step_ms": 100,
                "simulated": True,
            },
        )
        return 0

    publish("running", "starting", 5, "Starting Auto-Delay calibration...")
    req_seq = [0]
    last_read_post_t = [0.0]

    def display_patch(rgb):
        p = {
            "name": "patch",
            "r": int(rgb[0]), "g": int(rgb[1]), "b": int(rgb[2]),
            "size": patch_size, "input_max": input_max,
            "signal_mode": signal_mode, "max_luma": max_luma,
            "signal_range": sig_range,
            "transport_signal_range": str(cfg.get("transport_signal_range") or sig_range),
        }
        if pattern_provider == "companion":
            resp = _api_request(api_host, api_port, "POST", "/api/icc/companion/pattern", p, timeout=15.0)
        else:
            resp = _api_request(api_host, api_port, "POST", "/api/pattern", p, timeout=15.0)
        if resp.get("status") == "error":
            raise RuntimeError(resp.get("message") or "Unable to display Auto-Delay test patch")
        if pattern_provider == "companion":
            # Wait briefly for Companion to acknowledge the predecessor patch
            seq_val = resp.get("sequence")
            ack_path = os.environ.get("PGEN_COMPANION_ACK_FILE", "/tmp/pgen_icc_companion.ack.json")
            if seq_val is not None:
                ack_dl = time.monotonic() + 15.0
                while time.monotonic() < ack_dl:
                    if cancelled():
                        raise KeyboardInterrupt("cancelled")
                    try:
                        with open(ack_path, "r", encoding="utf-8", errors="replace") as af:
                            ack = json.loads(af.read())
                        if isinstance(ack, dict) and int(ack.get("sequence", -1)) == int(seq_val):
                            if ack.get("status") != "ok":
                                raise RuntimeError(ack.get("message") or "Patch Companion failed to render Auto-Delay patch")
                            break
                    except RuntimeError:
                        raise
                    except Exception:
                        pass
                    time.sleep(0.005)

    def clear_display_pattern():
        try:
            if pattern_provider == "companion":
                _api_request(api_host, api_port, "POST", "/api/icc/companion/pattern", {"name": "align"}, timeout=5.0)
            else:
                _api_request(api_host, api_port, "POST", "/api/pattern", {"name": "stop"}, timeout=5.0)
        except Exception:
            pass

    def probe_transition(prev_rgb, curr_rgb, wait_ms):
        if cancelled():
            raise KeyboardInterrupt("cancelled")
        # Show the predecessor patch and let it settle cleanly so the measured
        # transition starts from a deterministic panel state.
        if prev_rgb != curr_rgb:
            display_patch(prev_rgb)
            # Pre-settle predecessor briefly (600ms is enough to establish opposite drive)
            t_end = time.monotonic() + 0.6
            while time.monotonic() < t_end:
                if cancelled():
                    raise KeyboardInterrupt("cancelled")
                time.sleep(0.02)
        else:
            # Avoid webui.pm's 0.25s /api/meter/read debounce on back-to-back identical reads
            since_last = time.monotonic() - last_read_post_t[0]
            if since_last < 0.30:
                time.sleep(0.30 - since_last)
        req_seq[0] += 1
        req_id = "autodelay_%d_%d" % (os.getpid(), req_seq[0])
        ire_est = round(
            (0.2126 * curr_rgb[0] + 0.7152 * curr_rgb[1] + 0.0722 * curr_rgb[2]) / float(input_max) * 100.0,
            2,
        )
        payload = {
            "display_type": display_type,
            "ccss_override": ccss_override,
            "refresh_rate": refresh_rate,
            "measurement_meter_port": meter_port,
            "measurement_meter_usb_id": meter_usb_id,
            "observer": observer,
            "pattern_provider": pattern_provider,
            "patch_r": int(curr_rgb[0]),
            "patch_g": int(curr_rgb[1]),
            "patch_b": int(curr_rgb[2]),
            "ire": ire_est,
            "name": "AutoDelay_%dms" % int(wait_ms),
            "patch_size": patch_size,
            "input_max": input_max,
            "delay_ms": int(wait_ms),
            "signal_mode": signal_mode,
            "max_luma": max_luma,
            "signal_range": sig_range,
            "transport_signal_range": str(cfg.get("transport_signal_range") or sig_range),
            "request_id": req_id,
            "read_timeout": 30,
        }
        last_read_post_t[0] = time.monotonic()
        start_resp = _api_request(api_host, api_port, "POST", "/api/meter/read", payload, timeout=55.0)
        if start_resp.get("status") != "measuring":
            raise RuntimeError(start_resp.get("message") or ("Meter read was not started (status=%s)" % start_resp.get("status")))
        deadline = time.monotonic() + 45.0
        poll_errors = 0
        while time.monotonic() < deadline:
            if cancelled():
                raise KeyboardInterrupt("cancelled")
            pre_sig = _read_file_sig(read_file)
            try:
                res = _api_request(api_host, api_port, "GET", "/api/meter/read/result", None, timeout=10.0)
                poll_errors = 0
            except Exception as exc:
                poll_errors += 1
                if poll_errors > 3:
                    raise RuntimeError("Meter result poll failed: %s" % exc)
                time.sleep(0.25)
                continue
            st = res.get("status", "")
            if st == "ok" and isinstance(res.get("readings"), list) and res["readings"]:
                rd = res["readings"][0]
                res_rid = str(res.get("request_id") or "")
                rd_rid = str((rd.get("request_id") if isinstance(rd, dict) else "") or "")
                # Require exact request_id match so stale manual reads (request_id=="") are never accepted
                if res_rid == req_id and (rd_rid == "" or rd_rid == req_id):
                    return rd
            if st == "error":
                raise RuntimeError(res.get("message") or "Meter read failed during Auto-Delay")
            # Wait for meter_read.json change (5 ms tick, 1 s heartbeat)
            cap = min(deadline, time.monotonic() + 1.0)
            while time.monotonic() < cap:
                if cancelled():
                    raise KeyboardInterrupt("cancelled")
                if pre_sig is not None and _read_file_sig(read_file) != pre_sig:
                    break
                time.sleep(0.005)
        raise RuntimeError("Meter read timed out during Auto-Delay")

    try:
        result = measure_auto_delay_from_probe(
            probe_transition,
            input_max=input_max,
            is_limited=is_limited,
            progress_cb=lambda stage, pct, msg: publish("running", stage, pct, msg),
        )
        publish(
            "complete",
            "complete",
            100,
            "Auto-Delay measured: %d ms (adaptive min %d ms)"
            % (result["recommended_delay_ms"], result["recommended_min_delay_ms"]),
            result,
        )
        return 0
    except KeyboardInterrupt:
        publish("cancelled", "cancelled", 0, "Auto-Delay cancelled")
        return 0
    except Exception as exc:
        publish("error", "error", 0, str(exc) or "Auto-Delay failed")
        return 1
    finally:
        clear_display_pattern()
        try:
            os.unlink(stop_file)
        except OSError:
            pass


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "auto-delay":
        sys.exit(run_auto_delay_cli(sys.argv[2], sys.argv[3]))
    sys.stderr.write("Usage: pgen_settle_math.py auto-delay <config.json> <state.json>\n")
    sys.exit(2)


if __name__ == "__main__":
    main()
