#!/usr/bin/env python3
"""Fast, O(1)-state, event-driven measurement series worker for rampecho.

Invoked by /usr/bin/meter_series.sh with the exact same 39 positional
arguments. Owns a single persistent spotread/spotread_sim child over a PTY
with select()-based incremental reading, in-process parsing/validation,
O(1) progress + NDJSON sidecars during the run, and post-read pipelining.

Must remain valid Python 3.5 syntax (Raspberry Pi OS compatibility).
"""

from __future__ import print_function

import errno
import fcntl
import glob
import http.client
import json
import math
import os
import pty
import re
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
try:
    import pwd
except ImportError:
    pwd = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
for _candidate in (SCRIPT_DIR, "/usr/bin"):
    if _candidate and _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from pgen_colour_math import dv_tunnel_grid_code, pq_decode_nits, pq_encode_nits
from pgen_meter_result import (ANSI_RE, RESULT_RE, average_record,
                               parse_spotread_result, show_patch)
from pgen_series_steps import (READING_FIELDS, effective_low_light_mode,
                               finite, number, validate_step)
from pgen_settle_math import compute_adaptive_settle_ms
from pgen_meter_opt import (
    colorimeter_observer_args,
    is_non_refresh_override,
    is_true_black_patch,
    low_light_samples_converged,
    normalize_oled_black_fast_mode,
    reading_confirms_true_black,
    should_skip_oled_black_read,
)


OLED_WORD_RE = re.compile(r"(?:^|[^a-z])(?:am|j|w|qd|rgb|wrgb)?oled(?:[^a-z]|$)", re.I)
REFRESH_CAL_RE = re.compile(
    r"calibrate\s+refresh|refresh\s+frequency|80%\s*(?:or\s+greater\s+)?white\s+test\s+patch",
    re.I,
)
REFRESH_CAL_SUPPRESS_RE = re.compile(
    r"calibrate\s+refresh|refresh\s+(?:rate|frequency)|80%\s+or\s+greater",
    re.I,
)
COLORIMETER_DARK_CAL_RE = re.compile(
    r"place cap on the instrument|place on a dark surface",
    re.I,
)
MANUAL_CAL_SETUP_RE = re.compile(
    r"white[\s-]+reference|calibration[\s-]+tile|place cap|dark surface|"
    r"needs\s+a\s+calibration|spot read needs a calibration|"
    r"calibration retry with correct setup",
    re.I,
)
COMM_INIT_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|"
    r"No device found|instrument is not connected",
    re.I,
)
UNSUPPORTED_MODE_RE = re.compile(
    r"doesn't have|does not support|instrument doesn't support|"
    r"Display/calibration type ignored|no suitable|not supported|"
    r"Colorimeter Calibration Spectral Sample|usage:|Reading CCMX/CCSS File|"
    r"Setting Colorimeter Correction Matrix|Setting CCSS? Observer",
    re.I,
)
REFUSAL_LINE_RE = re.compile(
    r"Failed to locate display type matching|"
    r"Reading CCMX/CCSS File .* failed|"
    r"Setting (?:Colorimeter (?:Calibration Spectral Samples|Correction Matrix)|CCSS? Observer) failed|"
    r"Instrument doesn't have Colorimeter (?:Calibration Spectral Sample|Correction Matrix) capability|"
    r"Non standard observer needs spectral information or CCSS capability"
)
DARK_CAL_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found|"
    r"instrument is not connected|calibration failed",
    re.I,
)
TILE_CAL_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found|"
    r"instrument is not connected|calibration failed|reading is too low",
    re.I,
)


def strip_ansi(text):
    return ANSI_RE.sub("", text.replace("\r", ""))


def sanitize_ms(raw, fallback=0, maximum=120000):
    text = str(raw or "").strip()
    if not text.isdigit():
        value = fallback
    else:
        value = int(text)
    if value < 0:
        value = 0
    if value > maximum:
        value = maximum
    return value


def sanitize_count(raw, fallback=1, maximum=999):
    text = str(raw or "").strip()
    if not text.isdigit():
        value = fallback
    else:
        value = int(text)
    if value < 1:
        value = 1
    if value > maximum:
        value = maximum
    return value


def sanitize_level(raw, fallback=25.0):
    val = number(raw)
    if val is None:
        val = float(fallback)
    if val < 0.0:
        val = 0.0
    if val > 100.0:
        val = 100.0
    return round(val, 3)


def clamp01(val):
    if val < 0.0:
        return 0.0
    if val > 1.0:
        return 1.0
    return val


def patch_codes_above_black(r, g, b, input_max):
    m = float(input_max) if input_max and input_max > 0 else 255.0
    black_floor = int(16.0 * (m + 1.0) / 256.0 + 0.5)
    hi = max(float(r), float(g), float(b))
    return hi > black_floor


def nonblack_zero_reading(reading, ire, r, g, b, input_max):
    ire_num = number(ire)
    if ire_num is not None and ire_num <= 0.0 and not patch_codes_above_black(r, g, b, input_max):
        return False
    if r == 0 and g == 0 and b == 0:
        return False
    if not isinstance(reading, dict):
        return False
    for key in ("X", "Y", "Z", "luminance"):
        val = number(reading.get(key))
        if val is None:
            return False
        if abs(val) >= 1e-12:
            return False
    return True


def mark_measured_zero_reading(reading, retries):
    rd = dict(reading)
    for key in ("X", "Y", "Z", "luminance"):
        rd[key] = 0.0
    rd.pop("x", None)
    rd.pop("y", None)
    rd["measured_zero"] = 1
    rd["zero_read_retries"] = int(retries)
    rd.pop("error", None)
    rd.pop("reason", None)
    return rd


def spotread_refusal_message(text, ccss_file):
    name = os.path.basename(ccss_file) if ccss_file else ""
    for raw_line in text.splitlines():
        if not REFUSAL_LINE_RE.search(raw_line):
            continue
        line = "".join(ch for ch in raw_line if 32 <= ord(ch) < 127 and ch not in ('"', "\\"))
        if "Failed to locate display type matching" in line:
            value = line.split("matching ", 1)[1] if "matching " in line else ""
            return "This meter has no display type %s. Choose another Display Type or Meter Profile." % value
        if "Reading CCMX/CCSS File" in line:
            value = line.split("failed with error ", 1)[1] if "failed with error " in line else ""
            if ":'" in value:
                value = value.split(":'", 1)[1]
            if value.endswith("'"):
                value = value[:-1]
            return "Meter Profile %s was refused: %s" % (name, value)
        if "Setting " in line and " failed with error" in line:
            value = line.split("failed with error :'", 1)[1] if "failed with error :'" in line else ""
            value = value.split("'", 1)[0]
            return "Meter Profile %s could not be applied: %s" % (name, value)
        if "Calibration Spectral Sample capability" in line:
            return "This meter cannot use a CCSS Meter Profile."
        if "Correction Matrix capability" in line:
            return "This meter cannot use a CCMX Meter Profile."
        if "Non standard observer" in line:
            return "This meter has no spectral or CCSS capability, so it measures only with the CIE 1931 2-degree observer (spotread's default). Choose CIE 1931 as Observer; if it already is, the meter was started in spectrophotometer mode, so select it as a colorimeter."
    return ""


def reading_luminance(reading):
    if not isinstance(reading, dict):
        return None
    for key in ("luminance", "Y"):
        val = number(reading.get(key))
        if val is not None and val > 0.0:
            return val
    return None


def build_step_metadata(step, codes, observer):
    metadata = {
        "ire": step["ire"],
        "name": step["name"],
        "r_code": codes[0],
        "g_code": codes[1],
        "b_code": codes[2],
        "observer": observer,
    }
    for field in READING_FIELDS:
        if field in step:
            metadata[field] = step[field]
    return metadata


class SeriesCancelled(Exception):
    pass


class SeriesFatalError(Exception):
    def __init__(self, message, error_code="meter_read_incomplete", extra=None):
        super(SeriesFatalError, self).__init__(message)
        self.message = message
        self.error_code = error_code
        self.extra = extra or {}


class LocalPatternClient(object):
    """Persistent HTTP/1.1 client for posting patches to local PGenerator API."""

    def __init__(self, api_base):
        self.api_base = api_base.rstrip("/")
        # Parse http://host:port/prefix
        url = self.api_base
        if url.startswith("http://"):
            rest = url[7:]
        elif url.startswith("https://"):
            rest = url[8:]
        else:
            rest = url
        if "/" in rest:
            hostport, path_prefix = rest.split("/", 1)
            self.prefix = "/" + path_prefix.rstrip("/")
        else:
            hostport = rest
            self.prefix = ""
        if ":" in hostport:
            host, port_s = hostport.rsplit(":", 1)
            self.host = host
            self.port = int(port_s)
        else:
            self.host = hostport
            self.port = 80
        self.conn = None

    def _close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def post_json(self, sub_path, body_bytes, timeout=8.0):
        path = self.prefix + sub_path
        headers = {
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "Content-Length": str(len(body_bytes)),
        }
        for attempt in range(2):
            try:
                if self.conn is None:
                    self.conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
                self.conn.timeout = timeout
                self.conn.request("POST", path, body=body_bytes, headers=headers)
                resp = self.conn.getresponse()
                data = resp.read()
                if resp.will_close:
                    self._close()
                return resp.status, data
            except Exception:
                self._close()
                if attempt == 1:
                    return 0, b""
        return 0, b""

    def close(self):
        self._close()


class SpotreadSession(object):
    """Manages one persistent spotread/spotread_sim child over a direct PTY."""

    def __init__(self, argv, env=None):
        self.argv = list(argv)
        self.env = env
        self.master_fd = None
        self.proc = None
        self.raw_buf = ""

    def start(self):
        master_fd, slave_fd = pty.openpty()

        def _preexec():
            os.setsid()
            try:
                fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            except Exception:
                pass

        try:
            self.proc = subprocess.Popen(
                self.argv,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                env=self.env,
                preexec_fn=_preexec,
            )
        except Exception:
            os.close(master_fd)
            os.close(slave_fd)
            raise
        os.close(slave_fd)
        flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
        fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.master_fd = master_fd

    def send_key(self, ch):
        if self.master_fd is None:
            return
        data = ch.encode("ascii") if isinstance(ch, str) else ch
        os.write(self.master_fd, data)

    def read_chunk(self, wait_sec=0.05):
        if self.master_fd is None:
            return ""
        try:
            r, _, _ = select.select([self.master_fd], [], [], wait_sec)
        except select.error as exc:
            if exc.args and exc.args[0] == errno.EINTR:
                return ""
            raise
        except OSError as exc:
            if exc.errno == errno.EINTR:
                return ""
            raise
        if not r:
            return ""
        chunks = []
        while True:
            try:
                data = os.read(self.master_fd, 8192)
                if not data:
                    break
                chunks.append(data)
                if len(data) < 8192:
                    break
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                    break
                if exc.errno == errno.EIO:
                    # PTY slave closed on Linux
                    break
                raise
        if not chunks:
            return ""
        text = b"".join(chunks).decode("utf-8", "replace")
        clean = strip_ansi(text)
        self.raw_buf += clean
        return clean

    def clear_buf(self):
        self.raw_buf = ""

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def close(self, on_term_callback=None):
        if self.master_fd is not None:
            try:
                os.write(self.master_fd, b"Q")
            except OSError:
                pass
        if self.proc is not None:
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and self.proc.poll() is None:
                # Drain PTY so child isn't blocked writing goodbye message
                try:
                    self.read_chunk(0.05)
                except Exception:
                    time.sleep(0.05)
            if self.proc.poll() is None:
                if on_term_callback is not None:
                    try:
                        on_term_callback()
                    except Exception:
                        pass
                try:
                    self.proc.terminate()
                except OSError:
                    pass
                term_deadline = time.monotonic() + 5.0
                while time.monotonic() < term_deadline and self.proc.poll() is None:
                    time.sleep(0.05)
            if self.proc.poll() is None:
                try:
                    self.proc.kill()
                except OSError:
                    pass
            try:
                self.proc.wait()
            except Exception:
                pass
            self.proc = None
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except OSError:
                pass
            self.master_fd = None


class MeterSeriesRunner(object):
    def __init__(self, argv):
        def arg(idx, default=""):
            return argv[idx] if idx < len(argv) else default

        os.environ.setdefault("I1D3_ESCAPE", "c9bfafe002871166")

        self.series_id = arg(1)
        self.display_type = arg(2, "l")
        self.delay_ms = sanitize_ms(arg(3, "0"), 0, 120000)
        self.patch_size = arg(4, "10")
        self.steps_file = arg(5)
        self.state_file = arg(6)
        self.progress_file = self.state_file + ".progress"
        self.ndjson_file = self.state_file + ".ndjson"
        self.ccss_file = arg(7)
        self.patch_insert = arg(8, "0")
        self.refresh_rate = arg(9)
        self.disable_aio = arg(10, "0")
        self.signal_mode = arg(11, "sdr") or "sdr"
        self.max_luma = arg(12, "1000") or "1000"
        self.dv_map_mode = arg(13)
        self.meter_port = arg(14)
        self.tmpdir = os.environ.get("PGEN_TMPDIR", "/tmp")
        self.ready_file = arg(15) or os.path.join(self.tmpdir, "meter_series_ready_%s.signal" % self.series_id)
        self.require_device_ready = arg(16, "0") or "0"
        self.pattern_signal_range = arg(17)
        self.transport_signal_range = arg(18)
        self.pattern_delay_ms = sanitize_ms(arg(19, "0"), 0, 120000)

        self.patch_insert_patch_enabled_raw = arg(20)
        self.patch_insert_patch_every = sanitize_count(arg(21, "1"), 1, 999)
        self.patch_insert_patch_duration_provided = (22 < len(argv))
        self.patch_insert_patch_duration_ms = sanitize_ms(arg(22, "0"), 1000, 120000)
        self.patch_insert_patch_level = sanitize_level(arg(23, "25"), 25.0)
        self.patch_insert_time_enabled_raw = arg(24, "0")
        self.patch_insert_time_frequency_ms = sanitize_ms(arg(25, "5000"), 5000, 120000)
        self.patch_insert_time_duration_ms = sanitize_ms(arg(26, "5000"), 5000, 120000)
        self.patch_insert_time_level = sanitize_level(arg(27, "25"), 25.0)

        low_light_raw = arg(28) or os.environ.get("LOW_LIGHT_MODE", "off")
        self.low_light_mode = "avg" if low_light_raw == "avg" else "off"
        self.patch_insert_patch_precomputed = arg(29)
        self.patch_insert_time_precomputed = arg(30)
        self.color_format = arg(31)
        self.meter_usb_id = arg(32)
        obs = arg(33, "1931_2") or "1931_2"
        self.observer = obs if obs in ("1931_2", "1964_10", "2015_2", "2015_10") else "1931_2"
        os.environ["OBSERVER"] = self.observer
        provider = arg(34, "local") or "local"
        self.pattern_provider = "companion" if provider == "companion" else "local"
        self.min_luma = arg(35, "0.005") or "0.005"
        self.max_cll = arg(36) or self.max_luma
        self.max_fall = arg(37, "400") or "400"
        trigger_raw = arg(38)
        self.low_light_trigger = trigger_raw if number(trigger_raw) is not None else ""
        req_count_raw = arg(39, "1") or "1"
        if req_count_raw not in ("1", "2", "3", "4", "5"):
            sys.stderr.write("Invalid requested_sample_count\n")
            sys.exit(1)
        self.requested_sample_count = 1 if self.low_light_mode == "off" else int(req_count_raw)

        # SpyderX: native display calibrations / CCMX only, no CCSS / refresh override
        if self.meter_usb_id.lower() == "085c:0a00":
            if not self.ccss_file.lower().endswith(".ccmx"):
                self.ccss_file = ""
            self.refresh_rate = ""

        self.companion_command_file = os.environ.get(
            "PGEN_COMPANION_COMMAND_FILE", "/var/lib/PGenerator/icc-companion/command.json"
        )
        self.companion_ack_file = os.environ.get(
            "PGEN_COMPANION_ACK_FILE", os.path.join(self.tmpdir, "pgen_icc_companion.ack.json")
        )
        self.companion_sequence = 0
        self.stop_file = os.path.join(self.tmpdir, "meter_series_stop_%s.signal" % self.series_id)
        self.usb_cancel_suppress_file = os.path.join(self.tmpdir, "meter_series_cancel_usb_suppress.uptime")
        self.debug_log_path = os.environ.get("PGEN_DEBUG_LOG", "/tmp/meter_series_debug.log")

        self.meter_simulated = (self.meter_port == "99")
        env_spotread = os.environ.get("PGEN_SPOTREAD_BIN", "")
        if env_spotread:
            self.spotread_bin = env_spotread
        elif self.meter_simulated:
            self.spotread_bin = "/usr/bin/spotread_sim"
        else:
            self.spotread_bin = "/usr/bin/spotread"
        if self.meter_simulated:
            self.meter_usb_id = ""
            self.ccss_file = ""
            self.refresh_rate = ""

        marker_id = re.sub(r"[^A-Za-z0-9]", "", self.meter_usb_id or "unknown") or "unknown"
        self.spectro_startup_marker = os.path.join(self.tmpdir, "pg_spectro_startup_checked_%s" % marker_id)
        self.initial_ready_pending = (self.require_device_ready == "1")
        self.setup_step_id = 0

        self.delay_sec = self.delay_ms / 1000.0
        self.pattern_delay_sec = self.pattern_delay_ms / 1000.0
        self.first_step_extra_sec = float(os.environ.get("PGEN_FIRST_STEP_EXTRA_SEC", "2.0"))
        self.fresh_daemon_window_sec = 180
        self.fresh_dv_first_white_extra_sec = 8.0
        self.dv_greyscale_first_white_warmup_sec = 5.0
        adaptive_raw = os.environ.get("PGEN_ADAPTIVE_SETTLE")
        self._explicit_adaptive = bool(adaptive_raw is not None and adaptive_raw != "") or (len(argv) > 40 and argv[40] != "")
        if adaptive_raw is None or adaptive_raw == "":
            adaptive_raw = arg(40, "1")
        self.adaptive_settle_enabled = str(adaptive_raw).strip().lower() not in ("0", "off", "false", "no")
        min_d_raw = os.environ.get("PGEN_ADAPTIVE_MIN_DELAY_MS")
        self._explicit_min_d = bool(min_d_raw is not None and min_d_raw != "") or (len(argv) > 41 and argv[41] != "")
        if min_d_raw is None or min_d_raw == "":
            min_d_raw = arg(41, "")
        self.adaptive_min_delay_ms = sanitize_ms(min_d_raw, 0, 120000) if str(min_d_raw).strip() else None
        if self.adaptive_min_delay_ms == 0:
            self.adaptive_min_delay_ms = None
        dark_d_raw = os.environ.get("PGEN_ADAPTIVE_DARK_DELAY_MS")
        self._explicit_dark_d = bool(dark_d_raw is not None and dark_d_raw != "") or (len(argv) > 42 and argv[42] != "")
        if dark_d_raw is None or dark_d_raw == "":
            dark_d_raw = arg(42, "")
        self.adaptive_dark_delay_ms = sanitize_ms(dark_d_raw, 0, 120000) if str(dark_d_raw).strip() else None
        if self.adaptive_dark_delay_ms == 0:
            self.adaptive_dark_delay_ms = None
        self.last_displayed_rgb = None
        self.settle_saved_ms = 0
        black_fast_raw = os.environ.get("PGEN_OLED_BLACK_FAST")
        self._explicit_black_fast = bool(black_fast_raw is not None and black_fast_raw != "") or (len(argv) > 43 and argv[43] != "")
        if black_fast_raw is None or black_fast_raw == "":
            black_fast_raw = arg(43, "smart")
        self.oled_black_fast_mode = normalize_oled_black_fast_mode(black_fast_raw)
        converge_raw = os.environ.get("PGEN_LOW_LIGHT_CONVERGE")
        self._explicit_converge = bool(converge_raw is not None and converge_raw != "") or (len(argv) > 44 and argv[44] != "")
        if converge_raw is None or converge_raw == "":
            converge_raw = arg(44, "0")
        self.low_light_converge = str(converge_raw).strip().lower() in ("1", "true", "on", "yes")
        self.oled_true_black_confirmed = False
        if self.meter_simulated:
            self.delay_sec = 0.0
            self.pattern_delay_sec = 0.0
            self.first_step_extra_sec = 0.0
            self.fresh_dv_first_white_extra_sec = 0.0
            self.dv_greyscale_first_white_warmup_sec = 0.0
            self.adaptive_settle_enabled = False

        pe = self.patch_insert_patch_enabled_raw or self.patch_insert
        self.patch_insert_patch_enabled = (pe in ("1", "true"))
        self.patch_insert_time_enabled = (self.patch_insert_time_enabled_raw in ("1", "true"))
        self.patch_insert_dynamic_settle = (not self.patch_insert_patch_duration_provided)
        self.patch_insert_last_time_ms = int(time.time() * 1000)
        self.patch_insert_patch_counter = 0
        self.patch_insert_fired = False

        self.no_reading_retries = 1
        self.zero_read_retries = 2

        self.api_base = os.environ.get("PGEN_API_BASE", "http://127.0.0.1/api")
        self.http_client = LocalPatternClient(self.api_base)

        # Resolve pgenerator uid/gid once for root-owned atomic writes on Bookworm
        self.pgen_uid = None
        self.pgen_gid = None
        if pwd is not None and hasattr(os, "geteuid") and os.geteuid() == 0:
            try:
                pw = pwd.getpwnam("pgenerator")
                self.pgen_uid = pw.pw_uid
                self.pgen_gid = pw.pw_gid
            except KeyError:
                pass

        # Ownership tracking (O(1) via stat)
        self.claim_lost = False
        self.last_state_stat = None
        self.last_state_utime = 0.0
        self.series_meta = {}
        self.series_meta_loaded = False

        # Runtime state
        self.steps = []
        self.total = 0
        self.readings = []
        self.hdr_white_ys = []
        self.white_reading = None
        self.dv_absolute_targets_applied = False
        self.current_step_num = 0
        self.current_step_name = ""
        self.cancelled_flag = False
        self.terminal_written = False
        self.ndjson_fh = None
        self.session = None
        self.steps_rev = 0

        # Precompute OLED status once (avoids per-patch Python + CCSS read)
        self.is_oled = self._detect_oled_class()

    def _detect_oled_class(self):
        dt = (self.display_type or "").lower()
        ccss = (self.ccss_file or "").lower()
        ccss_name = ccss.rsplit("/", 1)[-1]
        if "oled" in dt or OLED_WORD_RE.search(ccss_name) is not None:
            return True
        if self.ccss_file and os.path.isfile(self.ccss_file):
            try:
                with open(self.ccss_file, "rb") as fh:
                    text = fh.read().decode("latin-1")
                for val in re.findall(r'^(?:DISPLAY|TECHNOLOGY)\s+"([^"]*)"', text, re.M | re.I):
                    if OLED_WORD_RE.search(val):
                        return True
            except Exception:
                pass
        return False

    def debug_log(self, msg):
        try:
            now = time.time()
            lt = time.localtime(now)
            ms = int((now - int(now)) * 1000)
            line = "[%02d:%02d:%02d.%03d] %s\n" % (lt.tm_hour, lt.tm_min, lt.tm_sec, ms, msg)
            with open(self.debug_log_path, "a") as fh:
                fh.write(line)
        except Exception:
            pass

    def _atomic_write_text(self, path, text, mode=0o666, chown_pgen=True):
        directory = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(text)
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
            if chown_pgen and self.pgen_uid is not None:
                try:
                    os.chown(tmp, self.pgen_uid, self.pgen_gid)
                except OSError:
                    pass
            os.replace(tmp, path)
            return True
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass
            return False

    def load_series_identity_meta(self):
        if self.series_meta_loaded:
            return
        self.series_meta_loaded = True
        if not os.path.isfile(self.state_file):
            return
        try:
            st = os.stat(self.state_file)
            self.last_state_stat = (st.st_ino, st.st_mtime_ns, st.st_size)
            with open(self.state_file, "r") as fh:
                state = json.load(fh)
        except Exception:
            return
        if not isinstance(state, dict):
            return
        if isinstance(state.get("true_black_panel"), bool):
            self.is_oled = bool(state["true_black_panel"])
        # Adopt Stage 2A/2C series options stamped into the initial state file
        # by webui.pm when not explicitly overridden via CLI args or env vars.
        if (not self._explicit_adaptive) and (not self.meter_simulated) and isinstance(state.get("adaptive_delay"), bool):
            self.adaptive_settle_enabled = bool(state["adaptive_delay"])
        if (not self._explicit_min_d) and state.get("adaptive_min_delay_ms") is not None:
            v = sanitize_ms(state.get("adaptive_min_delay_ms"), 0, 120000)
            self.adaptive_min_delay_ms = v if v > 0 else None
        if (not self._explicit_dark_d) and state.get("adaptive_dark_delay_ms") is not None:
            v = sanitize_ms(state.get("adaptive_dark_delay_ms"), 0, 120000)
            self.adaptive_dark_delay_ms = v if v > 0 else None
        if (not self._explicit_black_fast) and state.get("oled_black_fast"):
            self.oled_black_fast_mode = normalize_oled_black_fast_mode(state.get("oled_black_fast"))
        if (not self._explicit_converge) and isinstance(state.get("low_light_converge"), bool):
            self.low_light_converge = bool(state["low_light_converge"])
        if "points" not in state:
            return
        try:
            points = int(state.get("points"))
        except Exception:
            return
        meta = {"type": str(state.get("type", "") or ""), "points": points}
        for key in (
            "signal_mode", "target_gamma", "max_luma", "dv_map_mode",
            "dv_interface", "dv_tunnel_grid", "true_black_panel",
        ):
            if key in state and state[key] is not None:
                meta[key] = state[key]
        self.series_meta = meta

    def state_claim_lost(self):
        if self.claim_lost:
            return True
        if not self.state_file:
            return False
        try:
            st = os.stat(self.state_file)
        except OSError:
            return False
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
        if self.last_state_stat is not None and sig == self.last_state_stat:
            return False
        # File changed externally: inspect only its series_id
        try:
            with open(self.state_file, "r") as fh:
                head = fh.read(2048)
            m = re.search(r'"series_id"\s*:\s*"([^"]*)"', head)
            if m:
                owner = m.group(1)
            else:
                with open(self.state_file, "r") as fh:
                    data = json.load(fh)
                owner = str(data.get("series_id", "") or "") if isinstance(data, dict) else ""
        except Exception:
            return False
        if not owner or owner == self.series_id:
            self.last_state_stat = sig
            return False
        self.claim_lost = True
        self.debug_log("series state ownership moved: own=%s current=%s" % (self.series_id, owner))
        return True

    def stop_requested(self):
        if self.cancelled_flag:
            return True
        if os.path.exists(self.stop_file):
            return True
        if self.state_claim_lost():
            return True
        return False

    def check_cancel(self):
        if self.stop_requested():
            raise SeriesCancelled()

    def _merge_meta(self, payload):
        self.load_series_identity_meta()
        if self.series_meta and "points" not in payload:
            payload.update(self.series_meta)
        return payload

    def publish_progress(self, status, current_step, current_name, extra=None, write_main=False):
        if self.state_claim_lost():
            return False
        payload = {
            "status": status,
            "series_id": self.series_id,
            "current_step": int(current_step),
            "total_steps": int(self.total),
            "current_name": str(current_name),
            "readings_count": len(self.readings),
            "steps_rev": self.steps_rev,
            "readings": [],
            "white_reading": self.white_reading,
        }
        if extra:
            payload.update(extra)
        self._merge_meta(payload)
        encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n"
        self._atomic_write_text(self.progress_file, encoded, mode=0o666, chown_pgen=True)
        now = time.monotonic()
        if write_main:
            # Used for setup/awaiting_ready where webui_meter_series_ready reads STATE_FILE
            self._atomic_write_text(self.state_file, encoded, mode=0o666, chown_pgen=True)
            try:
                st = os.stat(self.state_file)
                self.last_state_stat = (st.st_ino, st.st_mtime_ns, st.st_size)
                self.last_state_utime = now
            except OSError:
                pass
        elif (now - self.last_state_utime) >= 3.0 and os.path.isfile(self.state_file):
            # Keep main STATE_FILE mtime fresh for legacy <=30s busy checks (0 bytes I/O)
            try:
                os.utime(self.state_file, None)
                st = os.stat(self.state_file)
                self.last_state_stat = (st.st_ino, st.st_mtime_ns, st.st_size)
                self.last_state_utime = now
            except OSError:
                pass
        return True

    def publish_terminal_state(self, status, current_step, current_name, extra=None):
        if self.state_claim_lost():
            return False
        payload = {
            "status": status,
            "series_id": self.series_id,
            "current_step": int(current_step),
            "total_steps": int(self.total),
            "current_name": str(current_name),
            "readings": self.readings,
            "white_reading": self.white_reading,
        }
        if extra:
            payload.update(extra)
        self._merge_meta(payload)
        encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n"
        ok = self._atomic_write_text(self.state_file, encoded, mode=0o666, chown_pgen=True)
        if ok:
            self.terminal_written = True
            try:
                st = os.stat(self.state_file)
                self.last_state_stat = (st.st_ino, st.st_mtime_ns, st.st_size)
            except OSError:
                pass
        self._cleanup_sidecars()
        return ok

    def _open_ndjson_fresh(self, initial_rows=None):
        """Atomically publish a fresh .ndjson and keep its open handle.

        Never re-opens a pgenerator-owned path in sticky /tmp as root, so it
        remains safe under Linux Bookworm fs.protected_regular.
        """
        self._close_ndjson()
        directory = os.path.dirname(self.ndjson_file) or "."
        fd, tmp = tempfile.mkstemp(
            prefix=os.path.basename(self.ndjson_file) + ".", suffix=".tmp", dir=directory
        )
        fh = None
        try:
            fh = os.fdopen(fd, "w")
            if initial_rows:
                for rd in initial_rows:
                    fh.write(json.dumps(rd, separators=(",", ":"), allow_nan=False) + "\n")
                fh.flush()
            try:
                os.chmod(tmp, 0o666)
            except OSError:
                pass
            if self.pgen_uid is not None:
                try:
                    os.chown(tmp, self.pgen_uid, self.pgen_gid)
                except OSError:
                    pass
            os.replace(tmp, self.ndjson_file)
            self.ndjson_fh = fh
            fh = None
        except Exception:
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass
            self.ndjson_fh = None

    def _open_ndjson(self):
        self._open_ndjson_fresh(None)

    def _append_ndjson(self, reading):
        if self.ndjson_fh is None:
            return
        try:
            self.ndjson_fh.write(json.dumps(reading, separators=(",", ":"), allow_nan=False) + "\n")
            self.ndjson_fh.flush()
        except Exception:
            pass

    def _rewrite_ndjson(self):
        self._open_ndjson_fresh(self.readings)

    def _close_ndjson(self):
        if self.ndjson_fh is not None:
            try:
                self.ndjson_fh.close()
            except Exception:
                pass
            self.ndjson_fh = None

    def _cleanup_sidecars(self):
        self._close_ndjson()
        for path in (self.progress_file, self.ndjson_file):
            try:
                if os.path.exists(path):
                    os.unlink(path)
            except OSError:
                pass

    def sleep_interruptible(self, seconds):
        if seconds <= 0.0:
            self.check_cancel()
            return
        deadline = time.monotonic() + seconds
        while True:
            self.check_cancel()
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                return
            time.sleep(0.05 if rem > 0.05 else rem)

    def cleanup_stale_series_step_files(self):
        keep = os.path.basename(self.steps_file)
        for path in glob.glob(os.path.join(self.tmpdir, "meter_series_steps_*.json")):
            if os.path.basename(path) != keep:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        cutoff = time.time() - 7200
        for path in glob.glob(os.path.join(self.tmpdir, "pgen_series_steps_*")):
            try:
                if os.path.getmtime(path) < cutoff:
                    os.unlink(path)
            except OSError:
                pass

    def prepare_series_steps(self):
        with open(self.steps_file, "r") as fh:
            raw_steps = json.load(fh)
        if not isinstance(raw_steps, list):
            raise ValueError("steps root must be an array")
        if len(raw_steps) > 100000:
            raise ValueError("too many series steps")
        prepared = []
        default_size = self.patch_size
        for idx, step in enumerate(raw_steps):
            codes, input_max, ire, name = validate_step(step, idx)
            raw_ps = step.get("patch_size", "")
            ps_num = number(raw_ps)
            if ps_num is not None and 1.0 <= ps_num <= 100.0:
                step_patch_size = raw_ps
            else:
                step_patch_size = default_size
            raw_delay = step.get("read_delay_ms", "")
            delay_val = None
            if isinstance(raw_delay, (int, float)) and not isinstance(raw_delay, bool) and raw_delay > 0:
                delay_val = int(raw_delay)
            elif isinstance(raw_delay, str) and raw_delay.isdigit() and int(raw_delay) > 0:
                delay_val = int(raw_delay)
            active_mode = effective_low_light_mode(step, self.low_light_mode, self.low_light_trigger)
            req_samples = self.requested_sample_count if active_mode != "off" else 1
            prepared.append({
                "r": codes[0],
                "g": codes[1],
                "b": codes[2],
                "input_max": input_max,
                "patch_size": step_patch_size,
                "read_delay_ms": delay_val,
                "ire": step["ire"],
                "name": name,
                "series_white_reference": step.get("series_white_reference") in (True, "True", "true", "1", 1),
                "final_white_refresh": step.get("final_white_refresh") in (True, "True", "true", "1", 1),
                "autocal_white_reference": step.get("autocal_white_reference") in (True, "True", "true", "1", 1),
                "target_Yn": step.get("target_Yn", ""),
                "low_light_mode": active_mode,
                "requested_sample_count": req_samples,
                "metadata": build_step_metadata(step, codes, self.observer),
            })
        self.steps = prepared
        self.total = len(prepared)

    def read_timeout_seconds(self, ire, r, g, b, input_max):
        large_color = (self.series_id.startswith("colors_") and self.total >= 100)
        sig_mode = self.signal_mode.lower()
        sig_range = (self.pattern_signal_range or "").lower()
        color_fmt = self.color_format or "0"

        ire_t = 10
        iv = number(ire)
        if iv is not None:
            if iv <= 1.0:
                ire_t = 90
            elif iv <= 5.0:
                ire_t = 70
            elif iv <= 20.0:
                ire_t = 20

        code_t = 10
        if input_max and input_max > 0:
            m = float(input_max)
            lo = 0.0
            hi = m
            if sig_range in ("1", "limited") or sig_mode == "dv" or (color_fmt != "" and color_fmt != "0"):
                lo = 16.0 * (m + 1.0) / 256.0
                hi = 235.0 * (m + 1.0) / 256.0
            span = hi - lo
            if span <= 0.0:
                span = m
            rn = clamp01((float(r) - lo) / span)
            gn = clamp01((float(g) - lo) / span)
            bn = clamp01((float(b) - lo) / span)
            luma_pct = 100.0 * (0.2126 * rn + 0.7152 * gn + 0.0722 * bn)
            if sig_mode in ("hdr10", "dv"):
                if luma_pct <= 10.0:
                    code_t = 90
                elif luma_pct <= 20.0:
                    code_t = 70
                elif luma_pct <= 30.0:
                    code_t = 35
            else:
                if luma_pct <= 1.0:
                    code_t = 90
                elif luma_pct <= 5.0:
                    code_t = 70
                elif luma_pct <= 15.0:
                    code_t = 45
                elif luma_pct <= 20.0:
                    code_t = 20

        timeout = code_t if code_t > ire_t else ire_t
        if large_color and timeout < 20:
            timeout = 20
        return timeout

    def _patch_request_bytes(self, r, g, b, size, signal_mode, max_luma, signal_range,
                             transport_signal_range, input_max):
        if not input_max or str(input_max) == "-":
            input_max = 255
        payload = {
            "name": "patch",
            "r": int(r),
            "g": int(g),
            "b": int(b),
            "size": size if isinstance(size, (int, float)) else (int(size) if str(size).isdigit() else float(size)),
            "input_max": int(input_max),
            "signal_mode": str(signal_mode),
            "max_luma": float(max_luma) if "." in str(max_luma) else int(float(max_luma)),
        }
        if signal_range != "":
            payload["signal_range"] = str(signal_range)
        if transport_signal_range != "":
            payload["transport_signal_range"] = str(transport_signal_range)
        return json.dumps(payload, separators=(",", ":")).encode("utf-8")

    def post_patch(self, r, g, b, size, signal_mode=None, max_luma=None,
                   signal_range=None, transport_signal_range=None, input_max=255,
                   preserve_hdr_calibration=0, timeout=8.0, required=True):
        """Show a patch. A required one is about to be measured: the series
        ends when it is not drawn."""
        signal_mode = self.signal_mode if signal_mode is None else signal_mode
        max_luma = self.max_luma if max_luma is None else max_luma
        signal_range = self.pattern_signal_range if signal_range is None else signal_range
        transport_signal_range = (
            self.transport_signal_range if transport_signal_range is None else transport_signal_range
        )
        if self.pattern_provider == "companion":
            return self.post_companion_patch(
                r, g, b, size, signal_mode, max_luma, signal_range, input_max,
                preserve_hdr_calibration=preserve_hdr_calibration,
            )
        body = self._patch_request_bytes(
            r, g, b, size, signal_mode, max_luma, signal_range,
            transport_signal_range, input_max,
        )
        failure = show_patch(
            lambda: self.http_client.post_json("/pattern", body, timeout=timeout),
            self.sleep_interruptible, attempts=3 if required else 1)
        if not failure:
            return True
        if required:
            raise SeriesFatalError("Patch not shown: " + failure, "patch_not_shown")
        self.debug_log("patch %s/%s/%s not shown: %s" % (r, g, b, failure))
        return False

    def post_companion_patch(self, r, g, b, size, signal_mode, max_luma, signal_range,
                             input_max=255, preserve_hdr_calibration=0):
        if not input_max or str(input_max) == "-":
            input_max = 255
        input_max = int(input_max)
        code_min = 0
        code_max = input_max
        if str(signal_range) == "1":
            shift = 4 if input_max == 1023 else (16 if input_max == 4095 else 1)
            code_min = 16 * shift
            code_max = 235 * shift
        seq = int(time.time() * 1000)
        if seq <= self.companion_sequence:
            seq = self.companion_sequence + 1
        self.companion_sequence = seq
        payload = {
            "status": "patch",
            "sequence": seq,
            "r": int(r),
            "g": int(g),
            "b": int(b),
            "size": int(float(size)),
            "input_max": input_max,
            "code_min": code_min,
            "code_max": code_max,
            "signal_mode": str(signal_mode),
            "max_luma": float(max_luma) if "." in str(max_luma) else int(float(max_luma)),
            "min_luma": float(self.min_luma),
            "max_cll": float(self.max_cll) if "." in str(self.max_cll) else int(float(self.max_cll)),
            "max_fall": float(self.max_fall) if "." in str(self.max_fall) else int(float(self.max_fall)),
        }
        if preserve_hdr_calibration:
            payload["preserve_hdr_calibration"] = 1
        text = json.dumps(payload, separators=(",", ":"))
        if not self._atomic_write_text(self.companion_command_file, text, mode=0o644, chown_pgen=False):
            raise SeriesFatalError("Could not send a patch to Patch Companion", "companion_error")
        deadline = time.monotonic() + 30.0
        last_mtime = None
        while time.monotonic() < deadline:
            self.check_cancel()
            try:
                st = os.stat(self.companion_ack_file)
                mtime = (st.st_ino, st.st_mtime_ns, st.st_size)
                if mtime != last_mtime:
                    last_mtime = mtime
                    with open(self.companion_ack_file, "r") as fh:
                        ack = json.load(fh)
                    if isinstance(ack, dict) and int(ack.get("sequence", 0) or 0) == seq:
                        if ack.get("status") == "ok":
                            return True
                        msg = str(ack.get("message") or "Patch Companion could not render the requested patch")
                        raise SeriesFatalError(msg, "companion_error")
            except SeriesFatalError:
                raise
            except Exception:
                pass
            time.sleep(0.002)
        raise SeriesFatalError("Patch Companion did not acknowledge the patch", "companion_error")

    def companion_show_alignment(self):
        if self.pattern_provider != "companion":
            return
        status, data = self.http_client.post_json(
            "/icc/companion/pattern", b'{"name":"align"}', timeout=5.0
        )
        if status == 200 and b'"status":"ok"' in data:
            return
        seq = int(time.time() * 1000)
        if seq <= self.companion_sequence:
            seq = self.companion_sequence + 1
        self.companion_sequence = seq
        text = json.dumps({"status": "align", "sequence": seq}, separators=(",", ":"))
        self._atomic_write_text(self.companion_command_file, text, mode=0o644, chown_pgen=False)

    def record_cancel_usb_suppression(self):
        try:
            with open("/proc/uptime", "r") as fh:
                parts = fh.read().split()
            if not parts or number(parts[0]) is None:
                return
            uptime_now = parts[0]
            lines = []
            if os.path.isfile(self.usb_cancel_suppress_file):
                with open(self.usb_cancel_suppress_file, "r") as fh:
                    lines = [ln.strip() for ln in fh.readlines() if ln.strip()][-19:]
            lines.append(uptime_now)
            self._atomic_write_text(
                self.usb_cancel_suppress_file, "\n".join(lines) + "\n", mode=0o666, chown_pgen=False
            )
        except Exception:
            pass

    def meter_full_cleanup(self):
        if os.environ.get("PGEN_SKIP_STARTUP_CLEANUP") == "1":
            return
        patterns = [
            (["pkill", "-9", "-f", "meter_session.sh"]),
            (["pkill", "-9", "-f", "pgen_meter_session.py"]),
            (["pkill", "-9", "-f", "spotread_wrapper"]),
            (["pkill", "-9", "-f", "script.*spotread"]),
            (["pkill", "-9", "-f", "cat.*spotread_cmd"]),
            (["pkill", "-9", "-f", "sudo.*spotread"]),
            (["pkill", "-9", "-x", "spotread"]),
            (["pkill", "-9", "-x", "spotread_sim"]),
        ]
        for cmd in patterns:
            try:
                subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        for path in (
            "/tmp/meter_session.pid",
            "/tmp/meter_session.cmd",
            "/tmp/meter_session.config",
            "/tmp/meter_read.json.tmp",
        ):
            try:
                os.unlink(path)
            except OSError:
                pass
        for pat in ("/tmp/spotread_cmd_*", "/tmp/spotread_out_*", "/tmp/spotread_series_*"):
            for path in glob.glob(pat):
                try:
                    os.unlink(path)
                except OSError:
                    pass
        cache = os.path.join(self.tmpdir, "spotread_port_cache")
        try:
            if os.path.isfile(cache) and (time.time() - os.path.getmtime(cache)) > 3600:
                os.unlink(cache)
        except OSError:
            pass
        time.sleep(1.0)

    def find_port(self):
        if self.meter_simulated:
            return "99"
        cache = os.path.join(self.tmpdir, "spotread_port_cache")
        proc = None
        try:
            proc = subprocess.Popen(
                [self.spotread_bin, "-?"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            out_bytes, _ = proc.communicate(timeout=5)
            help_out = out_bytes.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            if proc is not None:
                try:
                    proc.kill()
                    proc.communicate()
                except Exception:
                    pass
            help_out = ""
        except Exception:
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                    proc.communicate()
                except Exception:
                    pass
            help_out = ""

        port_lines = []
        for line in help_out.splitlines():
            m = re.match(r"^\s*(\d+)\s*=\s*'/dev/bus/usb/(\d+)/(\d+)", line)
            if m:
                port_lines.append((m.group(1), m.group(2), m.group(3)))

        if self.meter_usb_id:
            try:
                lsusb_out = subprocess.check_output(
                    ["lsusb"], stderr=subprocess.DEVNULL
                ).decode("utf-8", "replace")
            except Exception:
                lsusb_out = ""
            usb_re_template = r"^Bus\s+%s\s+Device\s+%s:\s+ID\s+%s\b"
            for pnum, bus, dev in port_lines:
                pat = usb_re_template % (re.escape(bus), re.escape(dev), re.escape(self.meter_usb_id))
                if re.search(pat, lsusb_out, re.I | re.M):
                    self._write_port_cache(cache, pnum)
                    if os.environ.get("PGEN_SKIP_STARTUP_CLEANUP") != "1":
                        time.sleep(2.0)
                    return pnum

        if self.meter_port:
            for pnum, _, _ in port_lines:
                if pnum == self.meter_port:
                    self._write_port_cache(cache, pnum)
                    if os.environ.get("PGEN_SKIP_STARTUP_CLEANUP") != "1":
                        time.sleep(2.0)
                    return pnum

        if os.path.isfile(cache):
            try:
                age = time.time() - os.path.getmtime(cache)
                with open(cache, "r") as fh:
                    cached = fh.read().strip()
                if age < 1800 and cached.isdigit():
                    for pnum, _, _ in port_lines:
                        if pnum == cached:
                            return cached
            except Exception:
                pass

        if port_lines:
            pnum = port_lines[0][0]
            self._write_port_cache(cache, pnum)
            if os.environ.get("PGEN_SKIP_STARTUP_CLEANUP") != "1":
                time.sleep(2.0)
            return pnum
        return ""

    def _write_port_cache(self, cache, pnum):
        try:
            with open(cache, "w") as fh:
                fh.write(str(pnum) + "\n")
        except OSError:
            pass

    def _build_spotread_argv(self, port_num):
        noinitcal = []
        if self.meter_usb_id.lower() in ("085c:0a00", "085c:0500") and os.path.isfile(self.spectro_startup_marker):
            noinitcal = ["-N"]

        non_refresh_forced = (
            self.require_device_ready != "1" and is_non_refresh_override(self.refresh_rate)
        )
        if self.require_device_ready == "1":
            spectro_flag = ["-N"] if os.path.isfile(self.spectro_startup_marker) else []
            argv = [self.spotread_bin] + spectro_flag + ["-e", "-c", port_num, "-Q", self.observer, "-x"]
            if self.ccss_file:
                self.debug_log("spectrophotometer selected: skipping CCSS (%s)" % self.ccss_file)
        elif self.ccss_file and os.path.isfile(self.ccss_file):
            dt = "l" if non_refresh_forced else self.display_type
            if (not non_refresh_forced) and self.ccss_file.lower().endswith(".ccss"):
                try:
                    with open(self.ccss_file, "rb") as fh:
                        ccss_text = fh.read().decode("latin-1")
                except Exception:
                    ccss_text = ""
                m_ref = re.search(r"^\s*DISPLAY_TYPE_REFRESH\s+(.*)$", ccss_text, re.I | re.M)
                if m_ref and '"NO"' in m_ref.group(1):
                    dt = "l"
                elif m_ref and '"YES"' in m_ref.group(1):
                    dt = "c"
                else:
                    meta_lines = " ".join(
                        re.findall(r"^\s*(?:DISPLAY|TECHNOLOGY)\s+.*$", ccss_text, re.I | re.M)
                    )
                    if re.search(r"(?:OLED|Plasma|CRT)", meta_lines):
                        dt = "c"
                    else:
                        dt = "l"
            self.display_type = dt
            argv = [self.spotread_bin] + noinitcal + [
                "-e", "-y", self.display_type, "-X", self.ccss_file, "-c", port_num,
            ] + colorimeter_observer_args(self.observer) + ["-x"]
        else:
            if non_refresh_forced:
                self.display_type = "l"
            argv = [self.spotread_bin] + noinitcal + [
                "-e", "-y", self.display_type, "-c", port_num,
            ] + colorimeter_observer_args(self.observer) + ["-x"]

        if non_refresh_forced:
            argv.extend(["-Y", "n"])
        elif self.refresh_rate and self.require_device_ready != "1":
            argv.extend(["-Y", "R:%s" % self.refresh_rate])
        return argv

    def manual_calibration_setup_prompt(self, text):
        if self.require_device_ready != "1":
            return False
        if self.meter_usb_id.lower() in ("085c:0a00", "085c:0500"):
            return False
        if REFRESH_CAL_SUPPRESS_RE.search(text):
            return False
        return MANUAL_CAL_SETUP_RE.search(text) is not None

    def colorimeter_dark_cal_prompt(self, text):
        if self.require_device_ready == "1":
            return False
        return COLORIMETER_DARK_CAL_RE.search(text) is not None

    def manual_ready_prompt_reason(self, text):
        if self.colorimeter_dark_cal_prompt(text):
            return "dark_calibration"
        if self.manual_calibration_setup_prompt(text):
            return "calibration_setup"
        return ""

    def manual_ready_prompt_label(self, step_name, reason):
        if reason == "initial_measurement":
            return "%s (click Device Ready when positioned)" % step_name
        if reason == "incorrect_position":
            return "%s (reposition meter and click Device Ready)" % step_name
        if reason == "calibration_setup":
            return "%s (complete meter setup/calibration and click Device Ready)" % step_name
        return "%s (click Device Ready when positioned)" % step_name

    def wait_for_device_ready(self, step_num, step_name, wait_reason=""):
        try:
            os.unlink(self.ready_file)
        except OSError:
            pass
        extra = {"awaiting_ready": True}
        if wait_reason:
            extra["awaiting_ready_reason"] = wait_reason
        self.publish_progress("running", step_num, step_name, extra=extra, write_main=True)
        while not os.path.exists(self.ready_file):
            self.check_cancel()
            time.sleep(0.1)
        try:
            os.unlink(self.ready_file)
        except OSError:
            pass

    def series_setup_step(self, step, message, working=""):
        self.setup_step_id += 1
        sid = self.setup_step_id
        ready_reason = "calibration_setup" if step in ("calibrate_tile", "calibrate_retry", "calibrate_dark") else "initial_measurement"
        try:
            os.unlink(self.ready_file)
        except OSError:
            pass
        self.publish_progress(
            "setup", 0, message,
            extra={
                "step_id": sid,
                "step": step,
                "message": message,
                "awaiting_ready": True,
                "awaiting_ready_reason": ready_reason,
            },
            write_main=True,
        )
        while not os.path.exists(self.ready_file):
            self.check_cancel()
            time.sleep(0.1)
        try:
            os.unlink(self.ready_file)
        except OSError:
            pass
        if working:
            self.publish_progress(
                "running", 0, working,
                extra={"setup_busy": True, "message": working},
                write_main=True,
            )
        else:
            self.publish_progress("running", 0, "Connecting to meter...", write_main=True)

    def maybe_wait_for_initial_ready(self, step_num, step_name):
        if not self.initial_ready_pending:
            return False
        self.wait_for_device_ready(
            step_num,
            self.manual_ready_prompt_label(step_name, "initial_measurement"),
            "initial_measurement",
        )
        self.initial_ready_pending = False
        return True

    def handle_series_manual_prompt(self, step_num, step_name, reason):
        if reason == "dark_calibration":
            self.series_setup_step(
                "calibrate_dark",
                "Cover the meter's sensor (or lay it face-down on a dark surface), then click Calibrate.",
                "Calibrating the meter's black reference - please wait...",
            )
            self.session.clear_buf()
            self.session.send_key(" ")
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                self.check_cancel()
                self.session.read_chunk(0.05)
                if "to take a reading:" in self.session.raw_buf:
                    self.series_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    )
                    return True
                if DARK_CAL_FAIL_RE.search(self.session.raw_buf):
                    self.debug_log("dark calibration failed: step=%d name=%s" % (step_num, step_name))
                    return False
            self.debug_log("dark calibration timed out: step=%d name=%s" % (step_num, step_name))
            return False

        if reason == "calibration_setup":
            self.series_setup_step(
                "calibrate_tile",
                "Place the spectrophotometer flat on its white calibration tile, then click Calibrate.",
                "Calibrating the meter on its tile - please wait a few seconds...",
            )
            self.session.clear_buf()
            self.session.send_key(" ")
            deadline = time.monotonic() + 90.0
            while time.monotonic() < deadline:
                self.check_cancel()
                self.session.read_chunk(0.05)
                if "to take a reading:" in self.session.raw_buf:
                    self.series_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    )
                    return True
                if TILE_CAL_FAIL_RE.search(self.session.raw_buf):
                    self.debug_log("spectrophotometer calibration failed: step=%d name=%s" % (step_num, step_name))
                    return False
            self.debug_log("spectrophotometer calibration timed out: step=%d name=%s" % (step_num, step_name))
            return False

        if self.require_device_ready == "1":
            self.wait_for_device_ready(
                step_num, self.manual_ready_prompt_label(step_name, reason), reason
            )
        else:
            self.sleep_interruptible(1.0)
        return True

    def start_spotread_session(self):
        max_attempts = 3
        env = os.environ.copy()
        if self.disable_aio == "1":
            env["I1D3_DISABLE_AIO"] = "1"

        for attempt in range(1, max_attempts + 1):
            port_num = self.find_port()
            if not port_num:
                if attempt < max_attempts:
                    self.publish_progress("running", 0, "Connecting to meter...")
                    self.meter_full_cleanup()
                    self.sleep_interruptible(2.0)
                    continue
                self.publish_terminal_state(
                    "error", 0, "Meter init failed",
                    extra={"debug": "Meter did not enumerate during initialization"},
                )
                return False

            argv = self._build_spotread_argv(port_num)
            sess = SpotreadSession(argv, env=env)
            sess.start()
            self.session = sess

            deadline = time.monotonic() + 60.0
            refresh_cal_done = False
            white_ref_done = False
            dark_cal_done = False
            handled_idx = 0
            ready = False

            while time.monotonic() < deadline:
                self.check_cancel()
                sess.read_chunk(0.05)
                full = sess.raw_buf
                new_out = full[handled_idx:]
                if "to take a reading:" in full:
                    ready = True
                    break
                if (not refresh_cal_done) and REFRESH_CAL_RE.search(new_out):
                    self.post_patch(204, 204, 204, 100, timeout=5.0, required=False)
                    self.sleep_interruptible(2.0)
                    sess.send_key(" ")
                    refresh_cal_done = True
                    handled_idx = len(sess.raw_buf)
                    self.sleep_interruptible(2.0)
                    deadline = time.monotonic() + 60.0
                    continue
                if self.require_device_ready == "1" and re.search(r"reading is too low|calibration failed", new_out, re.I):
                    self.series_setup_step(
                        "calibrate_retry",
                        "Calibration failed. Re-seat the spectrophotometer flat on its white tile, then click Retry.",
                        "Re-calibrating the meter - please wait...",
                    )
                    sess.send_key(" ")
                    handled_idx = len(sess.raw_buf)
                    deadline = time.monotonic() + 60.0
                    continue
                if self.colorimeter_dark_cal_prompt(new_out):
                    self.series_setup_step(
                        "calibrate_dark",
                        "Cover the meter's sensor (or lay it face-down on a dark surface), then click Calibrate.",
                        "Calibrating the meter's black reference - please wait...",
                    )
                    sess.send_key(" ")
                    dark_cal_done = True
                    handled_idx = len(sess.raw_buf)
                    deadline = time.monotonic() + 60.0
                    continue
                if (not white_ref_done) and self.manual_calibration_setup_prompt(new_out):
                    self.series_setup_step(
                        "calibrate_tile",
                        "Place the spectrophotometer flat on its white calibration tile, then click Calibrate.",
                        "Calibrating the meter on its tile - please wait...",
                    )
                    sess.send_key(" ")
                    white_ref_done = True
                    handled_idx = len(sess.raw_buf)
                    deadline = time.monotonic() + 60.0
                    continue
                if COMM_INIT_FAIL_RE.search(full) or UNSUPPORTED_MODE_RE.search(full):
                    break
                if not sess.is_alive():
                    sess.read_chunk(0.05)
                    if "to take a reading:" in sess.raw_buf:
                        ready = True
                    break

            if ready:
                if (not refresh_cal_done) and REFRESH_CAL_RE.search(sess.raw_buf):
                    self.post_patch(204, 204, 204, 100, timeout=5.0, required=False)
                    self.sleep_interruptible(2.0)
                    sess.send_key(" ")
                    self.sleep_interruptible(2.0)
                self.check_cancel()
                if (self.require_device_ready == "1" and white_ref_done) or dark_cal_done:
                    self.series_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    )
                if self.require_device_ready == "1" or self.meter_usb_id.lower() in ("085c:0a00", "085c:0500"):
                    try:
                        open(self.spectro_startup_marker, "a").close()
                    except OSError:
                        pass
                self.initial_ready_pending = False
                sess.clear_buf()
                return True

            # Failure path
            full = sess.raw_buf
            dbg = "".join(ch for ch in full[:400].replace('"', "'").replace("\n", " ").replace("\\", "") if 32 <= ord(ch) < 127)
            refusal = spotread_refusal_message(full, self.ccss_file)
            sess.close(on_term_callback=self.record_cancel_usb_suppression)
            self.session = None

            if refusal or UNSUPPORTED_MODE_RE.search(dbg):
                self.publish_terminal_state(
                    "error", 0, refusal or "Meter does not support requested mode",
                    extra={"debug": dbg},
                )
                return False

            if attempt < max_attempts:
                self.publish_progress("running", 0, "Connecting to meter...")
                self.meter_full_cleanup()
                try:
                    os.unlink(os.path.join(self.tmpdir, "spotread_port_cache"))
                except OSError:
                    pass
                self.sleep_interruptible(2.0)
                continue

            self.publish_terminal_state("error", 0, "Meter init failed", extra={"debug": dbg})
            return False

        return False

    @staticmethod
    def _result_line_complete(buf):
        # A line cut inside a number still parses, as another number: it
        # counts once its line end is there. The last one, which
        # parse_spotread_result takes, wherever it is cut.
        last = buf.rfind("Result is XYZ:")
        return (last >= 0 and "\n" in buf[last:]
                and RESULT_RE.search(buf, last) is not None)

    def trigger_and_read_once(self, read_timeout, step_num, step_name):
        """Send one space trigger and wait event-driven via select() for Result is XYZ:."""
        sess = self.session
        # Drain any leftover idle prompt bytes before triggering
        sess.read_chunk(0.0)
        sess.clear_buf()
        sess.send_key(" ")
        start_t = time.monotonic()
        timeout_sec = float(read_timeout)
        retried_comm = False
        comm_retry_seen = False

        while (time.monotonic() - start_t) < timeout_sec:
            self.check_cancel()
            sess.read_chunk(0.05)
            buf = sess.raw_buf
            if "Result is XYZ:" in buf:
                if self._result_line_complete(buf):
                    try:
                        parsed = parse_spotread_result(buf)
                    except Exception:
                        parsed = None
                    sess.clear_buf()
                    return parsed, True, comm_retry_seen
            if (not retried_comm) and ("Spot read failed due to communication problem" in buf):
                self.debug_log("spotread communication problem during read - retrying once (+15s) step=%d name=%s" % (step_num, step_name))
                retried_comm = True
                comm_retry_seen = True
                timeout_sec += 15.0
                # Drain the prompt printed after the failed read so it cannot be
                # mistaken for a post-retry prompt with no result.
                drain_end = time.monotonic() + 0.5
                while "to take a reading:" not in sess.raw_buf and time.monotonic() < drain_end:
                    sess.read_chunk(0.05)
                sess.clear_buf()
                sess.send_key(" ")
                continue
            if retried_comm and (
                "Spot read failed due to communication problem" in buf
                or "to take a reading:" in buf
            ):
                self.debug_log("communication retry produced no result; retiring child step=%d name=%s" % (step_num, step_name))
                return None, False, comm_retry_seen
            prompt_reason = self.manual_ready_prompt_reason(buf)
            if prompt_reason:
                self.debug_log("manual prompt: step=%d reason=%s name=%s" % (step_num, prompt_reason, step_name))
                if not self.handle_series_manual_prompt(step_num, step_name, prompt_reason):
                    return None, False, comm_retry_seen
                start_t = time.monotonic()
                timeout_sec += 30.0
                sess.clear_buf()
                sess.send_key(" ")
                continue
            if not sess.is_alive():
                break

        # A result line that began before the deadline may still be arriving.
        tail_end = time.monotonic() + 0.5
        while ("Result is XYZ:" in sess.raw_buf and time.monotonic() < tail_end
               and not self._result_line_complete(sess.raw_buf)):
            sess.read_chunk(0.05)
        if self._result_line_complete(sess.raw_buf):
            try:
                parsed = parse_spotread_result(sess.raw_buf)
            except Exception:
                parsed = None
            sess.clear_buf()
            return parsed, True, comm_retry_seen
        return None, False, comm_retry_seen

    def capture_average_sample(self, read_timeout, step_num, step_name, step):
        zero_discards = 0
        while True:
            parsed, got_result, _ = self.trigger_and_read_once(read_timeout, step_num, step_name)
            if not got_result or parsed is None:
                return None, 1
            if nonblack_zero_reading(parsed, step["ire"], step["r"], step["g"], step["b"], step["input_max"]):
                if zero_discards < self.zero_read_retries:
                    zero_discards += 1
                    self.debug_log(
                        "null averaging sample; re-reading %d/%d step=%d name=%s"
                        % (zero_discards, self.zero_read_retries, step_num, step_name)
                    )
                    continue
                return None, 2
            return parsed, 0

    def wrap_step_reading(self, step, parsed):
        out = dict(step["metadata"])
        if parsed:
            out.update(parsed)
        if "error" in out and "sample_count" not in out:
            out["sample_count"] = 1
            out["requested_sample_count"] = 1
            out["average_mode"] = "off"
        return out

    def implausibly_dim_hdr_profile(self, reading, step):
        if self.signal_mode.lower() != "hdr10":
            return False
        if not (self.series_id.startswith("colors_") and str(step["name"]).startswith("ICC ")):
            return False
        imax = float(step["input_max"] or 0)
        if imax <= 0 or min(step["r"], step["g"], step["b"]) / imax < 0.65:
            return False
        measured_y = number(reading.get("luminance", reading.get("Y")))
        if measured_y is None or measured_y < 0.0:
            return False
        if not self.hdr_white_ys:
            return False
        sorted_w = sorted(self.hdr_white_ys)
        white_y = sorted_w[len(sorted_w) // 2]
        return measured_y < white_y * 0.20

    def record_hdr_white_candidate(self, reading):
        if self.signal_mode.lower() != "hdr10":
            return
        try:
            imax = float(reading.get("input_max", 255) or 255)
            rc = float(reading.get("r_code"))
            gc = float(reading.get("g_code"))
            bc = float(reading.get("b_code"))
        except Exception:
            return
        if imax <= 0 or min(rc, gc, bc) / imax < 0.95:
            return
        y = number(reading.get("luminance", reading.get("Y")))
        if y is not None and y > 0.0:
            self.hdr_white_ys.append(y)

    def normalize_oled_zero_black(self, reading):
        if not self.is_oled or not isinstance(reading, dict):
            return reading
        st = str(reading.get("series_type", "") or "").lower()
        if st not in ("", "greyscale"):
            return reading
        name = str(reading.get("name", "") or "").strip().lower()
        ire_vals = [number(reading.get(k)) for k in ("ire", "nominal_ire", "plot_ire", "stimulus")]
        is_zero = (name in ("0%", "black")) or any(v is not None and abs(v) < 0.05 for v in ire_vals)
        target_yn = number(reading.get("target_Yn"))
        if not is_zero or (target_yn is not None and abs(target_yn) > 1e-9):
            return reading
        rd = dict(reading)
        for src, dst in (
            ("X", "raw_X"), ("Y", "raw_Y"), ("Z", "raw_Z"),
            ("x", "raw_x"), ("y", "raw_y"), ("luminance", "raw_luminance"),
        ):
            if src in rd and dst not in rd:
                rd[dst] = rd[src]
        rd["X"] = 0
        rd["Y"] = 0
        rd["Z"] = 0
        rd["luminance"] = 0
        rd.pop("x", None)
        rd.pop("y", None)
        rd["synthetic_black"] = True
        rd["normalized_black"] = True
        rd["black_normalization_reason"] = "sdr_oled_series_zero_target"
        return rd

    def _patch_insert_code_and_max(self, level, precomputed):
        if precomputed and ":" in precomputed:
            parts = precomputed.split(":", 1)
            if number(parts[0]) is not None:
                im = int(parts[1]) if parts[1].isdigit() and int(parts[1]) > 0 else (4095 if self.signal_mode.lower() == "dv" else 255)
                return int(float(parts[0])), im
        if self.signal_mode.lower() == "dv":
            code = int(256.0 + (level / 100.0) * 3504.0 + 0.5)
            code = max(256, min(3760, code))
            return code, 4095
        code = int((level / 100.0) * 255.0 + 0.5)
        code = max(0, min(255, code))
        return code, 255

    def post_insert_patch(self, level, duration_ms, reason, precomputed):
        code, imax = self._patch_insert_code_and_max(level, precomputed)
        dur_sec = max(0.0, duration_ms / 1000.0)
        self.debug_log(
            "pattern insertion: reason=%s level=%.3f%% code=%d input_max=%d duration=%.3fs"
            % (reason, level, code, imax, dur_sec)
        )
        self.post_patch(code, code, code, 100, input_max=imax, preserve_hdr_calibration=1, required=False)
        self.sleep_interruptible(dur_sec)
        black_code = 256 if self.signal_mode.lower() == "dv" else 0
        self.post_patch(black_code, black_code, black_code, 100, input_max=imax, preserve_hdr_calibration=1, required=False)
        self.sleep_interruptible(0.5)
        self.patch_insert_fired = True

    def would_pattern_insert(self, step_index):
        if self.meter_simulated or step_index <= 0:
            return False
        if self.patch_insert_time_enabled:
            now_ms = int(time.time() * 1000)
            if (now_ms - self.patch_insert_last_time_ms) >= self.patch_insert_time_frequency_ms:
                return True
        if self.patch_insert_patch_enabled:
            if ((self.patch_insert_patch_counter + 1) % self.patch_insert_patch_every) == 0:
                return True
        return False

    def maybe_pattern_insert_before_step(self, step_index, ire):
        if self.meter_simulated or step_index <= 0:
            return
        if self.patch_insert_time_enabled:
            now_ms = int(time.time() * 1000)
            if (now_ms - self.patch_insert_last_time_ms) >= self.patch_insert_time_frequency_ms:
                self.post_insert_patch(
                    self.patch_insert_time_level,
                    self.patch_insert_time_duration_ms,
                    "time",
                    self.patch_insert_time_precomputed,
                )
                self.patch_insert_last_time_ms = int(time.time() * 1000)
        if self.patch_insert_patch_enabled:
            self.patch_insert_patch_counter += 1
            if (self.patch_insert_patch_counter % self.patch_insert_patch_every) == 0:
                dur_ms = self.patch_insert_patch_duration_ms
                if self.patch_insert_dynamic_settle:
                    ire_val = number(ire)
                    dur_ms = 3000 if (ire_val is not None and ire_val <= 25.0) else 1500
                self.post_insert_patch(
                    self.patch_insert_patch_level,
                    dur_ms,
                    "patch",
                    self.patch_insert_patch_precomputed,
                )

    def daemon_elapsed_sec(self):
        try:
            pids = subprocess.check_output(
                ["pgrep", "-o", "-f", "/usr/sbin/PGeneratord\\.pl"],
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", "replace").strip().splitlines()
            if not pids:
                return 999999
            et = subprocess.check_output(
                ["ps", "-o", "etimes=", "-p", pids[0].strip()],
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", "replace").strip()
            return int(et) if et.isdigit() else 999999
        except Exception:
            return 999999

    def should_apply_fresh_dv_first_white_warmup(self):
        if self.signal_mode != "dv":
            return False
        return self.daemon_elapsed_sec() <= self.fresh_daemon_window_sec

    def series_uses_initial_white_reference(self):
        return (
            self.signal_mode == "dv"
            and self.dv_map_mode != "1"
            and (self.series_id.startswith("saturations_") or self.series_id.startswith("colors_"))
        )

    def series_uses_first_white_warmup(self):
        return self.signal_mode == "dv" and self.series_id.startswith("greyscale_") and self.total > 2

    def series_requires_final_white_refresh(self):
        if not (self.series_id.startswith("greyscale_") and self.total > 2):
            return False
        if self.steps[0]["autocal_white_reference"]:
            return False
        return self.steps[0]["final_white_refresh"]

    def dv_absolute_greyscale_series_active(self):
        return (
            self.signal_mode == "dv"
            and self.dv_map_mode == "1"
            and self.series_id.startswith("greyscale_")
        )

    def apply_series_white_reference_to_steps(self, white_y):
        if white_y is None or not finite(white_y) or white_y <= 0.0:
            return False
        try:
            with open(self.steps_file, "r") as fh:
                raw_steps = json.load(fh)
        except Exception:
            return False
        if not isinstance(raw_steps, list):
            return False
        changed = False
        sig_mode = self.signal_mode.lower()
        for step in raw_steps:
            if not isinstance(step, dict):
                continue
            rebase = (step.get("colorchecker_rebase_white") is True)
            if rebase or ("series_target_white_y" not in step and "lg_target_white_y" not in step):
                step["series_target_white_y"] = white_y
                changed = True
            if not rebase or not (sig_mode == "hdr10" or (sig_mode == "dv" and self.dv_map_mode == "1")):
                continue
            code_min = number(step.get("colorchecker_code_min"))
            code_span = number(step.get("colorchecker_code_span"))
            linear = [number(step.get("colorchecker_linear_%s" % ch)) for ch in ("r", "g", "b")]
            if code_min is None or code_span is None or code_span <= 0.0 or any(v is None for v in linear):
                continue
            on_grid = (sig_mode == "dv" and step.get("dv_tunnel_grid") is True)
            imax = number(step.get("input_max"))
            if imax is None:
                imax = 4095 if code_min + code_span > 255 else 255
            for key, value in zip(("r", "g", "b"), linear):
                value = clamp01(value)
                nits = max(0.0, min(10000.0, value * white_y))
                pq = 0.0 if nits <= 0.0 else pq_encode_nits(nits, clamp_peak=True)
                code = int(code_min + pq * code_span + 0.5)
                code = max(int(math.ceil(code_min)), min(int(math.floor(code_min + code_span)), code))
                if on_grid:
                    code = dv_tunnel_grid_code(code, int(imax))
                if step.get(key) != code:
                    step[key] = code
                    changed = True
        if not changed:
            return False
        text = json.dumps(raw_steps, separators=(",", ":")) + "\n"
        self._atomic_write_text(self.steps_file, text, mode=0o644, chown_pgen=False)
        self.steps_rev += 1
        return True

    def apply_dv_absolute_greyscale_targets(self, white_y):
        if white_y is None or not finite(white_y) or white_y <= 0.0:
            self.debug_log("DV absolute greyscale targets NOT applied: invalid white_y")
            return False
        try:
            with open(self.steps_file, "r") as fh:
                raw_steps = json.load(fh)
        except Exception as exc:
            self.debug_log("DV absolute greyscale targets NOT applied: %s" % exc)
            return False
        if not isinstance(raw_steps, list):
            return False
        for step in raw_steps:
            if not isinstance(step, dict):
                continue
            if str(step.get("series_type", "")).lower() != "greyscale":
                continue
            grid_pct = None
            if step.get("dv_tunnel_grid") is True and step.get("grey_custom") is not True:
                code = number(step.get("g"))
                try:
                    im = int(step.get("input_max", 4095))
                except Exception:
                    im = 4095
                limits = {4095: (256.0, 3504.0), 1023: (64.0, 876.0)}.get(im)
                if limits is not None and code is not None:
                    grid_pct = max(0.0, min(100.0, (code - limits[0]) / limits[1] * 100.0))
            if grid_pct is None:
                pct = 0.0
                for key in ("signal_g_pct", "stimulus", "analysis_ire", "target_ire", "ire"):
                    v = number(step.get(key))
                    if v is not None:
                        pct = v
                        break
            else:
                pct = grid_pct
            stim = clamp01(pct / 100.0)
            target_y = 0.0 if stim <= 0.0 else min(white_y, pq_decode_nits(stim))
            step["input_max"] = 4095
            step["dv_absolute_white_y"] = white_y
            step["dv_absolute_target_y"] = target_y
            step["dv_absolute_rolloff_pct"] = pq_encode_nits(max(0.0, min(10000.0, white_y)), clamp_peak=True) * 100.0
            step.pop("dv_absolute_st2084_precomp", None)
            step.pop("dv_absolute_tunnel_gamma", None)
        text = json.dumps(raw_steps, separators=(",", ":")) + "\n"
        self._atomic_write_text(self.steps_file, text, mode=0o644, chown_pgen=False)
        self.steps_rev += 1
        return True

    def _is_white_ref_step(self, step):
        name_l = str(step["name"]).lower()
        tyn = str(step.get("target_Yn", ""))
        return (
            step["series_white_reference"]
            or step["final_white_refresh"]
            or (self.series_id.startswith("greyscale_") and tyn in ("1", "1.0"))
            or name_l in ("white ref", "white", "100% white")
        )

    def _full_step_delay_sec(self, idx, step):
        if step["read_delay_ms"] is not None and step["read_delay_ms"] > 0:
            return step["read_delay_ms"] / 1000.0
        d = self.delay_sec
        if idx == 0:
            d += self.first_step_extra_sec
        return d

    def _step_is_limited_range(self):
        if self.pattern_signal_range == "1":
            return True
        if self.pattern_signal_range == "2":
            return False
        if self.signal_mode == "dv":
            return True
        if self.color_format and self.color_format != "0":
            return True
        return self.transport_signal_range == "1"

    def _step_delay_sec(self, idx, step, after_insert=False):
        if step["read_delay_ms"] is not None and step["read_delay_ms"] > 0:
            return step["read_delay_ms"] / 1000.0
        full_sec = self._full_step_delay_sec(idx, step)
        if self.delay_ms <= 0:
            return full_sec
        if (not self.adaptive_settle_enabled) and (self.adaptive_dark_delay_ms is None):
            return full_sec
        prev = None
        if self.last_displayed_rgb is not None and self.last_displayed_rgb[3] == step["input_max"]:
            prev = self.last_displayed_rgb[:3]
        eff_ms = compute_adaptive_settle_ms(
            prev_rgb=prev,
            curr_rgb=(step["r"], step["g"], step["b"]),
            input_max=step["input_max"],
            full_delay_ms=int(round(full_sec * 1000.0)),
            min_delay_ms=self.adaptive_min_delay_ms,
            curr_ire=number(step.get("ire")),
            after_insert=after_insert,
            is_first_step=(idx == 0),
            adaptive_enabled=self.adaptive_settle_enabled,
            dark_delay_ms=self.adaptive_dark_delay_ms,
            is_limited=self._step_is_limited_range(),
        )
        full_ms = int(round(full_sec * 1000.0))
        if eff_ms < full_ms:
            self.settle_saved_ms += (full_ms - eff_ms)
        return eff_ms / 1000.0

    def _can_pipeline_next(self, idx, is_white_ref):
        nxt = idx + 1
        if nxt >= self.total:
            return False
        if is_white_ref:
            # White reference may rebase subsequent steps' codes
            return False
        if (not self.dv_absolute_targets_applied) and self.dv_absolute_greyscale_series_active():
            ire_v = number(self.steps[idx]["ire"])
            if ire_v is not None and ire_v >= 99.999:
                return False
        if self.initial_ready_pending:
            return False
        if self.would_pattern_insert(nxt):
            return False
        nxt_step = self.steps[nxt]
        if should_skip_oled_black_read(
            self.is_oled, self.oled_black_fast_mode, self.oled_true_black_confirmed,
            nxt_step["r"], nxt_step["g"], nxt_step["b"], nxt_step["ire"], nxt_step["input_max"],
            is_limited=self._step_is_limited_range(),
        ):
            return False
        return True

    def _save_black_cache(self):
        if not (self.series_id.startswith("greyscale_") and self.signal_mode in ("hdr10", "sdr", "hlg")):
            return
        if not self.steps:
            return
        last_imax = self.steps[-1]["input_max"]
        black_candidates = []
        for rd in self.readings:
            lum = number(rd.get("luminance"))
            if lum is None or lum < 0.0:
                continue
            name = str(rd.get("name", "") or "").strip()
            if name == "0%" or rd.get("ire") == 0:
                black_candidates.append(lum)
        if not black_candidates:
            return
        cache_dir = "/var/lib/PGenerator/cache"
        cache_file = os.path.join(
            cache_dir,
            "last_black_%s_%s_%s_%s.json" % (
                self.signal_mode, last_imax, self.color_format, self.transport_signal_range
            ),
        )
        try:
            if not os.path.isdir(cache_dir):
                os.makedirs(cache_dir)
            payload = {
                "source": "greyscale-0-percent",
                "signal_mode": self.signal_mode,
                "input_max": str(last_imax),
                "color_format": str(self.color_format),
                "rgb_quant_range": str(self.transport_signal_range),
                "luminance": min(black_candidates),
                "ts": int(time.time()),
            }
            self._atomic_write_text(
                cache_file, json.dumps(payload, separators=(",", ":")), mode=0o644, chown_pgen=False
            )
        except Exception:
            pass

    def run(self):
        def _sig_handler(signum, frame):
            self.cancelled_flag = True

        signal.signal(signal.SIGTERM, _sig_handler)
        signal.signal(signal.SIGINT, _sig_handler)

        for p in (self.ready_file, self.stop_file):
            try:
                os.unlink(p)
            except OSError:
                pass

        try:
            self.cleanup_stale_series_step_files()
            try:
                self.prepare_series_steps()
            except Exception as exc:
                self.debug_log("series-step normalization failed before meter startup: %s" % exc)
                return 1

            self.load_series_identity_meta()
            self._open_ndjson()
            self.publish_progress("running", 0, "Connecting to meter...")
            self.meter_full_cleanup()

            if not self.start_spotread_session():
                return 1

            self.debug_log("pgen_meter_series.py started: SERIES_ID=%s total=%d" % (self.series_id, self.total))

            # Optional DV Relative initial white pre-read
            start_index = 0
            if self.series_uses_initial_white_reference() and self.total > 0:
                white_code = self.steps[0]["r"]
                self.publish_progress("running", 0, "Reading 100% white for target Y (displaying)")
                self.check_cancel()
                self.post_patch(white_code, white_code, white_code, self.patch_size)
                if self.should_apply_fresh_dv_first_white_warmup():
                    self.sleep_interruptible(self.fresh_dv_first_white_extra_sec)
                    self.post_patch(white_code, white_code, white_code, self.patch_size)
                self.sleep_interruptible(self.pattern_delay_sec)
                preread_delay = self.delay_sec + self.first_step_extra_sec
                if not self.maybe_wait_for_initial_ready(0, "Reading 100% white for target Y"):
                    self.sleep_interruptible(preread_delay)
                self.publish_progress("running", 0, "Reading 100% white for target Y (reading)")
                parsed, got_result, _ = self.trigger_and_read_once(20, 0, "Reading 100% white for target Y")
                if not got_result or parsed is None:
                    raise SeriesFatalError(
                        "Initial white-reference read did not complete; series stopped before a late result could contaminate the first patch"
                    )
                white_rd = dict(parsed)
                white_rd["ire"] = 100
                white_rd["name"] = "White Ref"
                white_rd["r_code"] = white_code
                white_rd["g_code"] = white_code
                white_rd["b_code"] = white_code
                self.white_reading = white_rd
                wy = reading_luminance(white_rd)
                if wy is not None and self.apply_series_white_reference_to_steps(wy):
                    self.prepare_series_steps()
                first_rd = self.wrap_step_reading(self.steps[0], white_rd)
                self.readings.append(first_rd)
                self.record_hdr_white_candidate(first_rd)
                self._append_ndjson(first_rd)
                self.last_displayed_rgb = (white_code, white_code, white_code, self.steps[0]["input_max"])
                start_index = 1
                self.publish_progress("running", 1, self.steps[0]["name"])

            # Main O(1) per-patch measurement loop with post-read pipelining
            pipelined_post_t = None
            i = start_index
            while i < self.total:
                self.check_cancel()
                step = self.steps[i]
                step_num = i + 1
                name = step["name"]
                self.current_step_num = step_num
                self.current_step_name = name

                step_is_limited = self._step_is_limited_range()
                step_is_black = is_true_black_patch(
                    step["r"], step["g"], step["b"], step["ire"], step["input_max"],
                    is_limited=step_is_limited,
                )
                skip_black_reason = should_skip_oled_black_read(
                    self.is_oled,
                    self.oled_black_fast_mode,
                    self.oled_true_black_confirmed,
                    step["r"], step["g"], step["b"], step["ire"], step["input_max"],
                    is_limited=step_is_limited,
                )
                if skip_black_reason and pipelined_post_t is None:
                    reading = self.wrap_step_reading(step, {
                        "X": 0, "Y": 0, "Z": 0, "luminance": 0.0,
                        "timestamp": int(time.time()),
                        "sample_count": 0,
                        "requested_sample_count": step["requested_sample_count"],
                        "average_mode": step["low_light_mode"],
                        "synthetic_black": True,
                        "normalized_black": True,
                        "black_fast_path": skip_black_reason,
                    })
                    self.readings.append(reading)
                    self._append_ndjson(reading)
                    self.publish_progress("running", step_num, "%s (true black)" % name)
                    i += 1
                    continue

                if pipelined_post_t is None:
                    self.publish_progress("running", step_num, "%s (displaying)" % name)
                    self.patch_insert_fired = False
                    self.maybe_pattern_insert_before_step(i, step["ire"])
                    step_after_insert = bool(self.patch_insert_fired)
                    self.post_patch(
                        step["r"], step["g"], step["b"], step["patch_size"],
                        input_max=step["input_max"],
                    )
                    if self.patch_insert_fired:
                        self.sleep_interruptible(0.4)
                        self.patch_insert_fired = False
                    if i == 0 and str(step["ire"]) in ("100", "100.0"):
                        if self.series_uses_first_white_warmup():
                            self.sleep_interruptible(self.dv_greyscale_first_white_warmup_sec)
                            self.post_patch(
                                step["r"], step["g"], step["b"], step["patch_size"],
                                input_max=step["input_max"],
                            )
                        elif self.should_apply_fresh_dv_first_white_warmup():
                            self.sleep_interruptible(self.fresh_dv_first_white_extra_sec)
                            self.post_patch(
                                step["r"], step["g"], step["b"], step["patch_size"],
                                input_max=step["input_max"],
                            )
                    t_posted = time.monotonic()
                else:
                    # Step i was pipelined (would_pattern_insert was false); still
                    # advance the patch-count insertion counter so future steps
                    # trigger on exact multiples of patch_insert_patch_every.
                    step_after_insert = False
                    if (not self.meter_simulated) and i > 0 and self.patch_insert_patch_enabled:
                        self.patch_insert_patch_counter += 1
                    t_posted = pipelined_post_t
                    pipelined_post_t = None

                step_delay = self._step_delay_sec(i, step, after_insert=step_after_insert)
                full_step_delay = max(self._full_step_delay_sec(i, step), step_delay)
                self.last_displayed_rgb = (step["r"], step["g"], step["b"], step["input_max"])
                if not self.maybe_wait_for_initial_ready(step_num, name):
                    total_wait = self.pattern_delay_sec + step_delay
                    if total_wait > 0.0:
                        rem = total_wait - (time.monotonic() - t_posted)
                        if rem > 0.0:
                            self.sleep_interruptible(rem)

                self.publish_progress("running", step_num, "%s (reading)" % name)
                read_timeout = self.read_timeout_seconds(
                    step["ire"], step["r"], step["g"], step["b"], step["input_max"]
                )
                parsed, got_result, comm_retry_seen = self.trigger_and_read_once(read_timeout, step_num, name)
                reading = self.wrap_step_reading(step, parsed) if (got_result and parsed is not None) else None

                if reading is not None and self.implausibly_dim_hdr_profile(reading, step):
                    self.debug_log(
                        "implausibly dim HDR profile read: step=%d rgb=%d/%d/%d name=%s; redisplaying once"
                        % (step_num, step["r"], step["g"], step["b"], name)
                    )
                    reading = None
                    comm_retry_seen = True

                if reading is None:
                    if not got_result:
                        raise SeriesFatalError(
                            "Meter read did not complete for %s; series stopped before a late result could contaminate another patch" % name
                        )
                    retries = max(self.no_reading_retries, 1) if comm_retry_seen else self.no_reading_retries
                    for retry_idx in range(1, retries + 1):
                        self.debug_log("no reading retry: step=%d retry=%d/%d name=%s" % (step_num, retry_idx, retries, name))
                        self.publish_progress("running", step_num, "%s (retry reading %d/%d)" % (name, retry_idx, retries))
                        self.post_patch(step["r"], step["g"], step["b"], step["patch_size"], input_max=step["input_max"])
                        self.sleep_interruptible(self.pattern_delay_sec + full_step_delay)
                        r_parsed, r_got, _ = self.trigger_and_read_once(read_timeout, step_num, name)
                        if not r_got:
                            raise SeriesFatalError(
                                "Meter retry did not complete for %s; series stopped before a late result could contaminate another patch" % name
                            )
                        if r_parsed is None:
                            raise SeriesFatalError(
                                "Meter retry returned an unparseable result for %s; series stopped" % name
                            )
                        parsed = r_parsed
                        reading = self.wrap_step_reading(step, parsed)
                        break

                if reading is not None and nonblack_zero_reading(
                    reading, step["ire"], step["r"], step["g"], step["b"], step["input_max"]
                ):
                    self.debug_log("zero read guard: step=%d ire=%s name=%s" % (step_num, step["ire"], name))
                    for z_idx in range(1, self.zero_read_retries + 1):
                        self.publish_progress(
                            "running", step_num,
                            "%s (redisplaying after zero read %d/%d)" % (name, z_idx, self.zero_read_retries),
                        )
                        self.post_patch(step["r"], step["g"], step["b"], step["patch_size"], input_max=step["input_max"])
                        self.sleep_interruptible(self.pattern_delay_sec + full_step_delay)
                        self.publish_progress(
                            "running", step_num,
                            "%s (retry reading %d/%d)" % (name, z_idx, self.zero_read_retries),
                        )
                        z_parsed, z_got, _ = self.trigger_and_read_once(read_timeout, step_num, name)
                        if not z_got:
                            raise SeriesFatalError(
                                "Meter zero-confirmation read did not complete for %s; series stopped before a late result could contaminate another patch" % name
                            )
                        if z_parsed is None:
                            raise SeriesFatalError(
                                "Meter zero-confirmation read returned an unparseable result for %s; series stopped" % name
                            )
                        z_rd = self.wrap_step_reading(step, z_parsed)
                        if not nonblack_zero_reading(z_rd, step["ire"], step["r"], step["g"], step["b"], step["input_max"]):
                            parsed = z_parsed
                            reading = z_rd
                            break
                    if nonblack_zero_reading(reading, step["ire"], step["r"], step["g"], step["b"], step["input_max"]):
                        reading = mark_measured_zero_reading(reading, self.zero_read_retries)

                # Track empirical OLED true-black confirmation on first black patch:
                # only once a real black read confirms Y <= 0.005 cd/m2 may 'smart'
                # mode skip duplicate 0% blacks in the same run. An elevated black
                # floor (> 0.005 cd/m2) keeps every black patch measured.
                if self.is_oled and step_is_black and reading is not None and "error" not in reading:
                    if reading_confirms_true_black(reading):
                        self.oled_true_black_confirmed = True
                    else:
                        self.oled_true_black_confirmed = False

                # Application-level low-light averaging (with optional noise convergence)
                avg_samples = step["requested_sample_count"]
                if (
                    reading is not None
                    and "error" not in reading
                    and "measured_zero" not in reading
                    and "null_read" not in reading
                    and avg_samples > 1
                ):
                    samples = [parsed]
                    ended_early = False
                    converge_reason = ""
                    allow_oled_stop = (self.oled_black_fast_mode != "off")
                    conv0, conv0_reason = low_light_samples_converged(
                        samples,
                        is_oled=self.is_oled,
                        is_true_black=step_is_black,
                        allow_oled_black_stop=allow_oled_stop,
                        allow_noise_converge=self.low_light_converge,
                    )
                    if conv0:
                        ended_early = True
                        converge_reason = conv0_reason
                    else:
                        for s_idx in range(2, avg_samples + 1):
                            self.publish_progress("running", step_num, "%s (sample %d/%d)" % (name, s_idx, avg_samples))
                            s_parsed, s_rc = self.capture_average_sample(read_timeout, step_num, name, step)
                            if s_rc == 2:
                                ended_early = True
                                break
                            if s_rc != 0 or s_parsed is None:
                                raise SeriesFatalError(
                                    "Meter averaging sample %d of %d timed out or failed for %s; series stopped before a late result could contaminate another patch"
                                    % (s_idx, avg_samples, name),
                                    error_code="averaging_incomplete",
                                    extra={"requested_sample_count": avg_samples},
                                )
                            samples.append(s_parsed)
                            if s_idx < avg_samples and self.low_light_converge:
                                conv, c_reason = low_light_samples_converged(
                                    samples,
                                    is_oled=self.is_oled,
                                    is_true_black=step_is_black,
                                    allow_oled_black_stop=allow_oled_stop,
                                    allow_noise_converge=True,
                                )
                                if conv:
                                    ended_early = True
                                    converge_reason = c_reason
                                    break
                    try:
                        avg_rd = average_record(
                            samples,
                            mode=step["low_light_mode"],
                            requested_sample_count=avg_samples,
                            ended_early=ended_early,
                        )
                        if converge_reason:
                            avg_rd["converged_early"] = True
                            avg_rd["converge_reason"] = converge_reason
                        reading = self.wrap_step_reading(step, avg_rd)
                    except Exception:
                        raise SeriesFatalError(
                            "Meter averaging calculation failed for %s; series stopped before an unaveraged result could be recorded" % name,
                            error_code="averaging_incomplete",
                            extra={"requested_sample_count": avg_samples},
                        )

                if reading is not None:
                    reading = self.normalize_oled_zero_black(reading)
                else:
                    reading = self.wrap_step_reading(step, {"error": "no_reading"})

                # Record step i's finalized reading BEFORE pipelining step i+1 so a
                # cancel or companion failure on step i+1 never drops step i's data.
                is_white = self._is_white_ref_step(step)
                self.readings.append(reading)
                self.record_hdr_white_candidate(reading)

                if is_white:
                    self.white_reading = reading
                    wy = reading_luminance(reading)
                    if wy is not None and self.apply_series_white_reference_to_steps(wy):
                        self.prepare_series_steps()

                if (not self.dv_absolute_targets_applied) and self.dv_absolute_greyscale_series_active():
                    ire_v = number(step["ire"])
                    if ire_v is not None and ire_v >= 99.999:
                        wy = reading_luminance(reading)
                        if wy is not None and self.apply_dv_absolute_greyscale_targets(wy):
                            self.prepare_series_steps()
                            self.dv_absolute_targets_applied = True
                            self.white_reading = reading

                # Post-read pipelining: check cancellation first, then immediately
                # post patch i+1 BEFORE flushing NDJSON + progress so those tiny
                # writes overlap with the display's settle window.
                if self._can_pipeline_next(i, is_white):
                    self.check_cancel()
                    nxt = self.steps[i + 1]
                    self.current_step_num = step_num + 1
                    self.current_step_name = nxt["name"]
                    self.post_patch(
                        nxt["r"], nxt["g"], nxt["b"], nxt["patch_size"],
                        input_max=nxt["input_max"],
                    )
                    pipelined_post_t = time.monotonic()

                self._append_ndjson(reading)

                if pipelined_post_t is not None:
                    self.publish_progress("running", step_num + 1, "%s (displaying)" % self.steps[i + 1]["name"])
                else:
                    self.publish_progress("running", step_num, name)
                i += 1

            # Optional final white refresh for greyscale
            if self.series_requires_final_white_refresh() and self.total > 0:
                first = self.steps[0]
                self.publish_progress("running", 1, "%s (refresh displaying)" % first["name"])
                self.maybe_pattern_insert_before_step(len(self.readings), first["ire"])
                self.post_patch(first["r"], first["g"], first["b"], self.patch_size, input_max=first["input_max"])
                self.sleep_interruptible(self.pattern_delay_sec + self.delay_sec)
                self.publish_progress("running", 1, "%s (refresh reading)" % first["name"])
                rt = self.read_timeout_seconds(first["ire"], first["r"], first["g"], first["b"], first["input_max"])
                f_parsed, f_got, _ = self.trigger_and_read_once(rt, 1, "%s (refresh)" % first["name"])
                if not f_got or f_parsed is None:
                    raise SeriesFatalError(
                        "Final white-reference read did not complete for %s; series stopped without publishing stale white data"
                        % first["name"]
                    )
                refresh_rd = self.wrap_step_reading(first, f_parsed)
                replaced = False
                for idx_r, existing in enumerate(self.readings):
                    if str(existing.get("ire", "")) == str(first["ire"]) or existing.get("name") == first["name"]:
                        self.readings[idx_r] = refresh_rd
                        replaced = True
                        break
                if not replaced:
                    self.readings.append(refresh_rd)
                self.white_reading = refresh_rd
                self._rewrite_ndjson()
                self.publish_progress("running", 1, "%s (refreshed)" % first["name"])

            # Graceful shutdown
            if self.session is not None:
                self.session.close(on_term_callback=self.record_cancel_usb_suppression)
                self.session = None
            if self.pattern_provider == "companion":
                self.companion_show_alignment()
            else:
                self.http_client.post_json("/pattern", b'{"name":"stop"}', timeout=5.0)
            self.publish_terminal_state("complete", self.total, "Done")
            self._save_black_cache()
            return 0

        except SeriesCancelled:
            self.publish_terminal_state("cancelled", 0, "Cancelled")
            if self.session is not None:
                self.session.close(on_term_callback=self.record_cancel_usb_suppression)
                self.session = None
            self.companion_show_alignment()
            return 0

        except SeriesFatalError as exc:
            extra = dict(exc.extra)
            if exc.error_code:
                extra["error"] = exc.error_code
            self.publish_terminal_state("error", self.current_step_num, exc.message, extra=extra)
            if self.session is not None:
                self.session.close(on_term_callback=self.record_cancel_usb_suppression)
                self.session = None
            self.companion_show_alignment()
            return 1

        except Exception as exc:
            self.debug_log("unexpected exception in pgen_meter_series.py: %s" % exc)
            if not self.terminal_written:
                msg = "%s (exited unexpectedly)" % (self.current_step_name or "Series helper")
                self.publish_terminal_state(
                    "error", self.current_step_num, msg,
                    extra={"error": "series_helper_exited_unexpectedly"},
                )
            if self.session is not None:
                self.session.close(on_term_callback=self.record_cancel_usb_suppression)
                self.session = None
            return 1

        finally:
            self._cleanup_sidecars()
            self.http_client.close()
            for p in (self.ready_file, self.stop_file):
                try:
                    os.unlink(p)
                except OSError:
                    pass


def main(argv=None):
    argv = sys.argv if argv is None else argv
    runner = MeterSeriesRunner(argv)
    return runner.run()


if __name__ == "__main__":
    raise SystemExit(main())
