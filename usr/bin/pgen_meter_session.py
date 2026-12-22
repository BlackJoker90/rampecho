#!/usr/bin/env python3
"""Persistent spotread session worker for Read Once, Continuous, and LG AutoCal.

Drop-in fast engine delegated to by usr/bin/meter_session.sh (which stays alive
as the parent process so sudoers rules and webui_meter_session_alive() remain
100% intact). Replaces per-READ curl/awk/stat/tail/sed/python subprocess churn
and 100 ms file polling with:
- direct PTY + select() communication with spotread (sub-ms result wakeup)
- persistent HTTP/1.1 keep-alive connection to /api/pattern
- in-process result parsing, null-read guard, zero-black check, and averaging
- 2 ms stat polling for Patch Companion ACK files
- Bookworm fs.protected_regular-safe atomic state writes

Python 3.5 compatible (no f-strings, no variable type annotations).
"""
import errno
import fcntl
import http.client
import json
import os
import pty
import pwd
import re
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import termios
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

try:
    import pgen_meter_result as _meter_result
    import pgen_meter_opt as _meter_opt
except ImportError:
    _helper = os.environ.get("PGEN_METER_RESULT_HELPER", "")
    if _helper and os.path.isfile(_helper):
        _hdir = os.path.dirname(os.path.abspath(_helper))
        if _hdir not in sys.path:
            sys.path.insert(0, _hdir)
        import pgen_meter_result as _meter_result
        import pgen_meter_opt as _meter_opt
    else:
        raise

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
REFRESH_CAL_RE = re.compile(
    r"calibrate\s+refresh|refresh\s+frequency|80%\s*(?:or\s+greater\s+)?white\s+test\s+patch",
    re.IGNORECASE,
)
DARK_CAL_RE = re.compile(
    r"place cap on the instrument|place on a dark surface",
    re.IGNORECASE,
)
MANUAL_CAL_REFRESH_EXCLUDE_RE = re.compile(
    r"calibrate\s+refresh|refresh\s+(?:rate|frequency)|80%\s+or\s+greater",
    re.IGNORECASE,
)
MANUAL_CAL_SETUP_RE = re.compile(
    r"white[\s-]+reference|calibration[\s-]+tile|place cap|dark surface"
    r"|needs\s+a\s+calibration|spot read needs a calibration|calibration retry with correct setup",
    re.IGNORECASE,
)
STARTUP_COMM_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found|instrument is not connected",
    re.IGNORECASE,
)
STARTUP_UNSUPPORTED_RE = re.compile(
    r"doesn't have|does not support|instrument doesn't support|Display/calibration type ignored"
    r"|no suitable|not supported|Colorimeter Calibration Spectral Sample|usage:"
    r"|Reading CCMX/CCSS File|Setting Colorimeter Correction Matrix|Setting CCSS? Observer",
    re.IGNORECASE,
)
REFUSAL_LINE_RE = re.compile(
    r"Failed to locate display type matching"
    r"|Reading CCMX/CCSS File .* failed"
    r"|Setting (?:Colorimeter (?:Calibration Spectral Samples|Correction Matrix)|CCSS? Observer) failed"
    r"|Instrument doesn't have Colorimeter (?:Calibration Spectral Sample|Correction Matrix) capability"
    r"|Non standard observer needs spectral information or CCSS capability"
)
CALIBRATE_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found"
    r"|instrument is not connected|calibration failed|fatal error",
    re.IGNORECASE,
)
DARK_CAL_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found"
    r"|instrument is not connected|calibration failed",
    re.IGNORECASE,
)
WHITE_CAL_FAIL_RE = re.compile(
    r"Communications failure|Instrument initialisation failed|No device found"
    r"|instrument is not connected|calibration failed|reading is too low",
    re.IGNORECASE,
)
SPECTRO_STARTUP_RETRY_RE = re.compile(
    r"reading is too low|calibration failed",
    re.IGNORECASE,
)
USB_PORT_LINE_RE = re.compile(r"^\s*([0-9]+)\s*=\s*'/dev/bus/usb/([0-9]+)/([0-9]+)")
USB_ANY_PORT_RE = re.compile(r"^\s*([0-9]+)\s*=\s*'/dev/bus/usb/")

READ_PROTOCOL = 3
NULL_READ_RETRIES = 2

_PGEN_UID = None
_PGEN_GID = None
try:
    _pw = pwd.getpwnam("pgenerator")
    _PGEN_UID = _pw.pw_uid
    _PGEN_GID = _pw.pw_gid
except Exception:
    pass


def strip_ansi(text):
    return ANSI_RE.sub("", text).replace("\r", "")


def parse_api_base(api_base):
    base = api_base.rstrip("/")
    if base.startswith("http://"):
        rest = base[7:]
    elif base.startswith("https://"):
        rest = base[8:]
    else:
        rest = base
    slash = rest.find("/")
    if slash >= 0:
        hostport = rest[:slash]
        prefix = rest[slash:]
    else:
        hostport = rest
        prefix = ""
    if ":" in hostport:
        host, port_s = hostport.rsplit(":", 1)
        try:
            port = int(port_s)
        except ValueError:
            port = 80
    else:
        host = hostport
        port = 80
    return host or "127.0.0.1", port, prefix


class KeepAliveHTTP(object):
    def __init__(self, api_base):
        self.host, self.port, self.prefix = parse_api_base(api_base)
        self.conn = None

    def _connect(self, timeout):
        self.close()
        self.conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def post_json(self, path, payload_str, timeout=10.0):
        """Return (HTTP status, body), (0, b"") without an answer."""
        full_path = self.prefix + path
        body = payload_str.encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "Content-Length": str(len(body)),
        }
        for attempt in (1, 2):
            try:
                if self.conn is None:
                    self._connect(timeout)
                elif self.conn.sock is not None:
                    self.conn.sock.settimeout(timeout)
                self.conn.request("POST", full_path, body=body, headers=headers)
                resp = self.conn.getresponse()
                data = resp.read()
                if resp.will_close:
                    self.close()
                return resp.status, data
            except Exception:
                self.close()
        return 0, b""


def atomic_write_text(path, content, mode=0o666, chown_pgen=True):
    parent = os.path.dirname(os.path.abspath(path)) or "/tmp"
    base = os.path.basename(path)
    fd, tmp = tempfile.mkstemp(prefix="." + base + ".", suffix=".tmp", dir=parent)
    try:
        data = content.encode("utf-8") if not isinstance(content, bytes) else content
        view = memoryview(data)
        written = 0
        while written < len(data):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("short write")
            written += n
        os.close(fd)
        fd = -1
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        if chown_pgen and _PGEN_UID is not None:
            try:
                os.chown(tmp, _PGEN_UID, _PGEN_GID)
            except OSError:
                pass
        os.replace(tmp, path)
        return True
    except Exception:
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


def parse_float(val, default=0.0):
    try:
        return float(val)
    except Exception:
        return default


def parse_int(val, default=0):
    try:
        return int(val)
    except Exception:
        return default


def patch_drives_light(r, g, b, ire, input_max):
    if parse_float(ire, 0.0) > 0.0:
        return True
    m = parse_float(input_max, 255.0)
    if m <= 0.0:
        m = 255.0
    black_floor = int(16.0 * (m + 1.0) / 256.0 + 0.5)
    hi = max(parse_float(r, 0.0), parse_float(g, 0.0), parse_float(b, 0.0))
    return hi > black_floor


def reports_zero_black(cmd_zero_black, display_type, r, g, b, ire, input_max):
    if str(cmd_zero_black) != "1" or display_type != "c":
        return False
    if not (str(r) == str(g) and str(g) == str(b)):
        return False
    if parse_float(ire, 0.0) > 0.0:
        return False
    return not patch_drives_light(r, g, b, ire, input_max)


def null_meter_reading(reading):
    if not isinstance(reading, dict):
        return False
    lum = reading.get("luminance")
    y_val = reading.get("Y")
    v = lum if lum is not None else y_val
    if v is None:
        return False
    try:
        vf = float(v)
    except Exception:
        return False
    if vf <= 0.0:
        return True
    x_chr = reading.get("x")
    y_chr = reading.get("y")
    if x_chr is None or y_chr is None:
        return False
    try:
        xf = float(x_chr)
        yf = float(y_chr)
    except Exception:
        return False
    return vf < 0.5 and abs(xf - 0.333333) < 0.0002 and abs(yf - 0.333333) < 0.0002


def spotread_refusal_message(out, ccss_file):
    name = os.path.basename(ccss_file) if ccss_file else ""
    found = ""
    for line in out.splitlines():
        if REFUSAL_LINE_RE.search(line):
            found = line
            break
    if not found:
        return ""
    cleaned = "".join(ch for ch in found if 32 <= ord(ch) < 127 and ch not in ('"', "\\"))
    if "Failed to locate display type matching" in cleaned:
        value = cleaned.split("matching ", 1)[1] if "matching " in cleaned else ""
        return "This meter has no display type %s. Choose another Display Type or Meter Profile." % value
    if "Reading CCMX/CCSS File" in cleaned:
        value = cleaned.split("failed with error ", 1)[1] if "failed with error " in cleaned else ""
        if ":'" in value:
            value = value.split(":'", 1)[1]
        if value.endswith("'"):
            value = value[:-1]
        return "Meter Profile %s was refused: %s" % (name, value)
    if "Setting " in cleaned and " failed with error" in cleaned:
        value = cleaned.split("failed with error :'", 1)[1] if "failed with error :'" in cleaned else ""
        if "'" in value:
            value = value.split("'", 1)[0]
        return "Meter Profile %s could not be applied: %s" % (name, value)
    if "Calibration Spectral Sample capability" in cleaned:
        return "This meter cannot use a CCSS Meter Profile."
    if "Correction Matrix capability" in cleaned:
        return "This meter cannot use a CCMX Meter Profile."
    if "Non standard observer" in cleaned:
        return "This meter has no spectral or CCSS capability, so it measures only with the CIE 1931 2-degree observer (spotread's default). Choose CIE 1931 as Observer; if it already is, the meter was started in spectrophotometer mode, so select it as a colorimeter."
    return ""


class SpotreadPTY(object):
    def __init__(self, cmd_argv, env=None):
        self.cmd_argv = cmd_argv
        self.env = env
        self.master_fd = -1
        self.proc = None
        self.buf = ""
        self.closed = False

    def start(self):
        master_fd, slave_fd = pty.openpty()
        self.master_fd = master_fd
        try:
            # Disable echo on slave PTY so sent keypresses don't clutter output
            attrs = termios.tcgetattr(slave_fd)
            attrs[3] = attrs[3] & ~termios.ECHO
            termios.tcsetattr(slave_fd, termios.TCSANOW, attrs)
        except Exception:
            pass
        try:
            self.proc = subprocess.Popen(
                self.cmd_argv,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                env=self.env,
                close_fds=True,
                start_new_session=True,
            )
        except Exception:
            try:
                os.close(master_fd)
            except OSError:
                pass
            self.master_fd = -1
            raise
        finally:
            try:
                os.close(slave_fd)
            except OSError:
                pass
        fl = fcntl.fcntl(self.master_fd, fcntl.F_GETFL)
        fcntl.fcntl(self.master_fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)

    def send(self, data):
        if self.master_fd < 0 or self.closed:
            return False
        raw = data.encode("ascii") if not isinstance(data, bytes) else data
        try:
            os.write(self.master_fd, raw)
            return True
        except OSError:
            return False

    def drain(self, timeout=0.0):
        if self.master_fd < 0 or self.closed:
            if timeout > 0.0:
                time.sleep(min(timeout, 0.05))
            return ""
        chunks = []
        first = True
        while True:
            t = timeout if first else 0.0
            first = False
            try:
                r, _, _ = select.select([self.master_fd], [], [], max(0.0, t))
            except select.error as exc:
                if exc.args and exc.args[0] == errno.EINTR:
                    continue
                break
            except OSError:
                break
            if not r:
                break
            try:
                data = os.read(self.master_fd, 8192)
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    break
                if exc.errno == errno.EIO:
                    self.closed = True
                    break
                break
            if not data:
                self.closed = True
                break
            chunks.append(data.decode("utf-8", "replace"))
        if chunks:
            cleaned = strip_ansi("".join(chunks))
            self.buf += cleaned
            return cleaned
        return ""

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def close_and_terminate(self, is_simulated=False):
        if self.proc is not None:
            if self.alive():
                self.send("Q")
                deadline = time.monotonic() + 6.0
                while time.monotonic() < deadline and self.alive():
                    self.drain(0.05)
            if self.alive():
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                except Exception:
                    try:
                        self.proc.terminate()
                    except Exception:
                        pass
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline and self.alive():
                    self.drain(0.05)
            if self.alive():
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except Exception:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
                try:
                    self.proc.wait(timeout=1.0)
                except Exception:
                    pass
        if self.master_fd >= 0:
            try:
                os.close(self.master_fd)
            except OSError:
                pass
            self.master_fd = -1
        self.closed = True
        if not is_simulated:
            time.sleep(1.0)


class MeterSessionWorker(object):
    def __init__(self, argv):
        self.display_type = argv[1] if len(argv) > 1 and argv[1] else "l"
        self.ccss_file = argv[2] if len(argv) > 2 else ""
        self.refresh_rate = argv[3] if len(argv) > 3 else ""
        self.disable_aio = argv[4] if len(argv) > 4 and argv[4] else "0"
        self.signal_mode_default = argv[5] if len(argv) > 5 and argv[5] else "sdr"
        self.max_luma_default = argv[6] if len(argv) > 6 and argv[6] else "1000"
        self.meter_port = argv[7] if len(argv) > 7 else ""
        self.idle_timeout = float(parse_int(argv[8], 300) if len(argv) > 8 and argv[8] else 300)
        self.require_device_ready = argv[9] if len(argv) > 9 and argv[9] else "0"
        self.meter_averaging = "off"
        self.meter_usb_id = argv[11] if len(argv) > 11 else ""
        obs = argv[12] if len(argv) > 12 and argv[12] else "1931_2"
        if obs not in ("1931_2", "1964_10", "2015_2", "2015_10"):
            obs = "1931_2"
        self.observer = obs
        os.environ["OBSERVER"] = self.observer
        os.environ["I1D3_ESCAPE"] = os.environ.get("I1D3_ESCAPE", "c9bfafe002871166")

        provider = argv[13] if len(argv) > 13 and argv[13] else "local"
        self.pattern_provider = "companion" if provider == "companion" else "local"

        if self.meter_usb_id.lower() == "085c:0a00":
            if not self.ccss_file.lower().endswith(".ccmx"):
                self.ccss_file = ""
            self.refresh_rate = ""

        marker_id = re.sub(r"[^A-Za-z0-9]", "", self.meter_usb_id or "unknown") or "unknown"
        tmpdir = os.environ.get("PGEN_SESSION_TMPDIR", "/tmp")
        self.spectro_startup_marker = os.path.join(tmpdir, "pg_spectro_startup_checked_" + marker_id)
        self.noinitcal_flag = ""
        if self.meter_usb_id.lower() in ("085c:0a00", "085c:0500"):
            if os.path.isfile(self.spectro_startup_marker):
                self.noinitcal_flag = "-N"

        self.meter_simulated = False
        if self.meter_port == "99":
            self.meter_simulated = True
            self.spotread_bin = os.environ.get("PGEN_SESSION_SPOTREAD_BIN", "/usr/bin/spotread_sim")
            self.meter_usb_id = ""
            self.ccss_file = ""
            self.refresh_rate = ""
        else:
            self.spotread_bin = os.environ.get("PGEN_SESSION_SPOTREAD_BIN", "/usr/bin/spotread")

        self.api_base = os.environ.get("PGEN_SESSION_API_BASE", "http://127.0.0.1/api")
        self.cmd_fifo = os.environ.get("PGEN_SESSION_CMD_FIFO", "/tmp/meter_session.cmd")
        self.state_file = os.environ.get("PGEN_SESSION_STATE_FILE", "/tmp/meter_read.json")
        self.pid_file = os.environ.get("PGEN_SESSION_PID_FILE", "/tmp/meter_session.pid")
        self.config_file = os.environ.get("PGEN_SESSION_CONFIG_FILE", "/tmp/meter_session.config")
        self.lock_file = os.environ.get("PGEN_SESSION_LOCK_FILE", "/tmp/meter_session.lock")
        self.log_file = os.environ.get("PGEN_SESSION_LOG_FILE", "/tmp/meter_session.log")
        self.ready_file = os.environ.get("PGEN_SESSION_READY_FILE", "/tmp/meter_session_ready.signal")
        self.startup_ready_file = os.environ.get(
            "PGEN_SESSION_START_READY_FILE", "/tmp/meter_session_start_ready.signal"
        )
        self.ack_file = os.environ.get("PGEN_SESSION_ACK_FILE", "/tmp/meter_session.ack")
        self.companion_cmd_file = os.environ.get(
            "PGEN_SESSION_COMPANION_CMD", "/var/lib/PGenerator/icc-companion/command.json"
        )
        self.companion_ack_file = os.environ.get(
            "PGEN_SESSION_COMPANION_ACK", "/tmp/pgen_icc_companion.ack.json"
        )
        self.port_cache_file = os.environ.get("PGEN_SESSION_PORT_CACHE", "/tmp/spotread_port_cache")
        self.port_settle_sec = parse_float(os.environ.get("PGEN_SESSION_PORT_SETTLE_SEC", "2.0"), 2.0)

        self.advertised_pid = os.environ.get("PGEN_SESSION_PID", "").strip() or str(os.getpid())
        self.initial_ppid = os.getppid()
        self.companion_sequence = 0
        self.read_request_id = ""
        self.setup_step_id = 0
        self.port_num = ""
        self.lock_fd = -1
        self.fifo_fd = -1
        self.fifo_buf = b""
        self.spotread = None
        self.http = KeepAliveHTTP(self.api_base)
        self.stop_requested = False
        self.cleaned_up = False
        self.startup_calibration_completed = False

    def log(self, msg):
        try:
            ts = time.strftime("%H:%M:%S")
            with open(self.log_file, "a", encoding="utf-8", errors="replace") as fh:
                fh.write("[%s] %s\n" % (ts, msg))
        except Exception:
            pass

    def _parent_dead(self):
        return self.initial_ppid > 1 and os.getppid() == 1

    def _parse_complete_result(self, text):
        idx = text.rfind("Result is XYZ:")
        if idx < 0:
            return None
        if "\n" not in text[idx:]:
            return None
        try:
            return _meter_result.parse_spotread_result(text)
        except (ValueError, TypeError):
            return None

    def _wait_comm_error_prompt(self, offset):
        # Consume the trailing "to take a reading:" prompt of a failed read
        # before issuing the retry trigger so it cannot trip the second-failure
        # fatal check.
        dl = time.monotonic() + 0.5
        while time.monotonic() < dl and not self.stop_requested:
            if "to take a reading:" in self.spotread.buf[offset:]:
                self.spotread.drain(0.01)
                return
            if not self.spotread.alive():
                return
            self.spotread.drain(0.02)

    def startup_marker(self, msg):
        self.log("startup marker: " + msg)

    def write_state(self, payload):
        if isinstance(payload, dict):
            text = json.dumps(payload, separators=(",", ":"))
        else:
            text = str(payload)
        return atomic_write_text(self.state_file, text + "\n", mode=0o666, chown_pgen=True)

    def signal_startup_ready(self):
        atomic_write_text(self.startup_ready_file, "", mode=0o666, chown_pgen=True)

    def colorimeter_dark_cal_prompt(self, text):
        if self.require_device_ready == "1":
            return False
        return bool(DARK_CAL_RE.search(text))

    def manual_calibration_setup_prompt(self, text):
        if self.require_device_ready != "1":
            return False
        if self.meter_usb_id.lower() in ("085c:0a00", "085c:0500"):
            return False
        if MANUAL_CAL_REFRESH_EXCLUDE_RE.search(text):
            return False
        return bool(MANUAL_CAL_SETUP_RE.search(text))

    def await_setup_step(self, step, message, working=""):
        self.setup_step_id += 1
        sid = self.setup_step_id
        try:
            os.unlink(self.ack_file)
        except OSError:
            pass
        self.write_state({
            "status": "setup",
            "step_id": sid,
            "step": step,
            "message": message,
        })
        while not self.stop_requested and not self._parent_dead():
            if os.path.isfile(self.ack_file):
                try:
                    with open(self.ack_file, "r", encoding="utf-8", errors="replace") as fh:
                        acked = re.sub(r"[^0-9]", "", fh.read())
                except Exception:
                    acked = ""
                try:
                    os.unlink(self.ack_file)
                except OSError:
                    pass
                if acked == str(sid):
                    break
            time.sleep(0.05)
        if self.stop_requested or self._parent_dead():
            return False
        if working:
            self.write_state({"status": "measuring", "setup_busy": True, "message": working})
        else:
            self.write_state({"status": "measuring"})
        return True

    def patch_request_body(self, r, g, b, size, signal_mode, max_luma, signal_range, transport_signal_range, input_max):
        if not input_max or input_max == "-":
            input_max = "255"
        payload = (
            '{"name":"patch","r":%s,"g":%s,"b":%s,"size":%s,"input_max":%s,'
            '"signal_mode":"%s","max_luma":%s'
            % (r, g, b, size, input_max, signal_mode, max_luma)
        )
        if signal_range:
            payload += ',"signal_range":"%s"' % signal_range
        if transport_signal_range:
            payload += ',"transport_signal_range":"%s"' % transport_signal_range
        payload += "}"
        return payload

    def companion_patch_failed(self, message):
        # With the id of the read it belongs to (none while the session
        # starts): the session goes on, and a read that waits behind this one
        # must not take the error for its own.
        self.patch_failure = message
        self.write_state({"status": "error", "request_id": self.read_request_id, "message": message})
        return False

    def post_companion_patch(self, r, g, b, size, signal_mode, max_luma, signal_range, input_max):
        if not input_max or input_max == "-":
            input_max = "255"
        imax = parse_int(input_max, 255)
        code_min = 0
        code_max = imax
        if str(signal_range) == "1":
            scale = 4 if imax == 1023 else (16 if imax == 4095 else 1)
            code_min = 16 * scale
            code_max = 235 * scale
        seq = int(time.time() * 1000)
        if seq <= self.companion_sequence:
            seq = self.companion_sequence + 1
        self.companion_sequence = seq
        payload = (
            '{"status":"patch","sequence":%d,"r":%s,"g":%s,"b":%s,"size":%s,'
            '"input_max":%d,"code_min":%d,"code_max":%d,"signal_mode":"%s","max_luma":%s}'
            % (seq, r, g, b, size, imax, code_min, code_max, signal_mode, max_luma)
        )
        if not atomic_write_text(self.companion_cmd_file, payload, mode=0o644, chown_pgen=False):
            return self.companion_patch_failed("Could not send a patch to Patch Companion")

        deadline = time.monotonic() + 30.0
        last_sig = None
        while time.monotonic() < deadline and not self.stop_requested:
            try:
                st = os.stat(self.companion_ack_file)
                sig = (st.st_ino, st.st_size, st.st_mtime_ns)
            except OSError:
                sig = None
            if sig is not None and sig != last_sig:
                try:
                    with open(self.companion_ack_file, "r", encoding="utf-8", errors="replace") as fh:
                        ack = json.loads(fh.read())
                    last_sig = sig
                except Exception:
                    ack = None
                if isinstance(ack, dict) and parse_int(ack.get("sequence"), -1) == seq:
                    if ack.get("status") == "ok":
                        return True
                    return self.companion_patch_failed(
                        str(ack.get("message") or "Patch Companion could not render the requested patch"))
            time.sleep(0.002)
        if self.stop_requested:
            return False
        return self.companion_patch_failed("Patch Companion did not acknowledge the patch")

    def companion_show_alignment(self):
        if self.pattern_provider != "companion":
            return
        seq = int(time.time() * 1000)
        if seq <= self.companion_sequence:
            seq = self.companion_sequence + 1
        self.companion_sequence = seq
        atomic_write_text(
            self.companion_cmd_file,
            '{"status":"align","sequence":%d}' % seq,
            mode=0o644,
            chown_pgen=False,
        )

    def _patch_pause(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not self.stop_requested:
            time.sleep(0.05)
        return not self.stop_requested

    def post_patch(self, r, g, b, size, signal_mode, max_luma, signal_range="", transport_signal_range="", input_max="255", timeout=10.0, attempts=3):
        """True once the patch is drawn; patch_failure says why it is not."""
        self.patch_failure = ""
        if self.pattern_provider == "companion":
            return self.post_companion_patch(r, g, b, size, signal_mode, max_luma, signal_range, input_max)
        body = self.patch_request_body(r, g, b, size, signal_mode, max_luma, signal_range, transport_signal_range, input_max)
        self.patch_failure = _meter_result.show_patch(
            lambda: self.http.post_json("/pattern", body, timeout=timeout),
            self._patch_pause, attempts=attempts)
        return self.patch_failure == ""

    def _run_quick_cmd(self, argv, timeout=5.0):
        proc = None
        try:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out, _ = proc.communicate(timeout=timeout)
            return out.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    out, _ = proc.communicate(timeout=1.0)
                    return out.decode("utf-8", "replace")
                except Exception:
                    return ""
            return ""
        except Exception:
            return ""

    def find_port(self):
        if self.meter_simulated:
            return "99"
        help_out = self._run_quick_cmd([self.spotread_bin, "-?"], timeout=5.0)
        if self.meter_usb_id:
            lsusb_out = self._run_quick_cmd(["lsusb"], timeout=5.0)
            for line in help_out.splitlines():
                m = USB_PORT_LINE_RE.match(line)
                if not m:
                    continue
                pnum, bus, dev = m.group(1), m.group(2), m.group(3)
                pat = re.compile(
                    r"^Bus\s+%s\s+Device\s+%s:\s+ID\s+%s\b" % (re.escape(bus), re.escape(dev), re.escape(self.meter_usb_id)),
                    re.IGNORECASE | re.MULTILINE,
                )
                if pat.search(lsusb_out):
                    atomic_write_text(self.port_cache_file, pnum + "\n", mode=0o666, chown_pgen=False)
                    if self.port_settle_sec > 0:
                        time.sleep(self.port_settle_sec)
                    return pnum
        if self.meter_port:
            pat = re.compile(r"^\s*%s\s*=\s*'/dev/bus/usb/" % re.escape(self.meter_port), re.MULTILINE)
            if pat.search(help_out):
                atomic_write_text(self.port_cache_file, self.meter_port + "\n", mode=0o666, chown_pgen=False)
                if self.port_settle_sec > 0:
                    time.sleep(self.port_settle_sec)
                return self.meter_port
        if os.path.isfile(self.port_cache_file):
            try:
                with open(self.port_cache_file, "r", encoding="utf-8", errors="replace") as cfh:
                    cached = cfh.read().strip()
                age = time.time() - os.path.getmtime(self.port_cache_file)
                if age < 1800 and cached.isdigit():
                    pat = re.compile(r"^\s*%s\s*=\s*'/dev/bus/usb/" % re.escape(cached), re.MULTILINE)
                    if pat.search(help_out):
                        return cached
            except Exception:
                pass
        for line in help_out.splitlines():
            m = USB_ANY_PORT_RE.match(line)
            if m:
                pnum = m.group(1)
                atomic_write_text(self.port_cache_file, pnum + "\n", mode=0o666, chown_pgen=False)
                if self.port_settle_sec > 0:
                    time.sleep(self.port_settle_sec)
                return pnum
        return ""

    def resolve_ccss_display_type(self):
        if self.require_device_ready == "1" and self.ccss_file:
            self.log("spectrophotometer selected: skipping CCSS (%s) -- spectros measure spectrally" % self.ccss_file)
            return
        if self.require_device_ready != "1" and _meter_opt.is_non_refresh_override(self.refresh_rate):
            self.display_type = "l"
            return
        if self.ccss_file and os.path.isfile(self.ccss_file) and self.ccss_file.lower().endswith(".ccss") and self.require_device_ready != "1":
            try:
                with open(self.ccss_file, "r", encoding="utf-8", errors="replace") as fh:
                    content = fh.read()
            except Exception:
                return
            refresh_line = ""
            meta_parts = []
            for line in content.splitlines():
                if not refresh_line and re.match(r"^\s*DISPLAY_TYPE_REFRESH\s", line, re.IGNORECASE):
                    refresh_line = line
                if re.match(r"^\s*(?:DISPLAY|TECHNOLOGY)\s", line, re.IGNORECASE):
                    meta_parts.append(line)
            if '"NO"' in refresh_line:
                self.display_type = "l"
            elif '"YES"' in refresh_line:
                self.display_type = "c"
            else:
                meta = " ".join(meta_parts)
                if re.search(r"OLED|Plasma|CRT", meta):
                    self.display_type = "c"
                else:
                    self.display_type = "l"

    def build_sr_argv(self):
        argv = [self.spotread_bin]
        if self.require_device_ready == "1":
            if os.path.isfile(self.spectro_startup_marker):
                argv.append("-N")
            argv.extend(["-e", "-c", self.port_num, "-Q", self.observer, "-x"])
        else:
            if self.noinitcal_flag:
                argv.append(self.noinitcal_flag)
            argv.extend(["-e", "-y", self.display_type])
            if self.ccss_file and os.path.isfile(self.ccss_file):
                argv.extend(["-X", self.ccss_file])
            argv.extend(["-c", self.port_num] + _meter_opt.colorimeter_observer_args(self.observer) + ["-x"])
        if self.require_device_ready != "1" and _meter_opt.is_non_refresh_override(self.refresh_rate):
            argv.extend(["-Y", "n"])
        elif self.refresh_rate and self.require_device_ready != "1":
            argv.extend(["-Y", "R:" + self.refresh_rate])
        return argv

    def _spawn_spotread_process(self):
        env = os.environ.copy()
        env["HOME"] = env.get("HOME") or "/root"
        for sub in (".cache", ".local/share", ".config"):
            try:
                os.makedirs(os.path.join(env["HOME"], sub), exist_ok=True)
            except Exception:
                pass
        if self.disable_aio == "1":
            env["I1D3_DISABLE_AIO"] = "1"
        sr = SpotreadPTY(self.build_sr_argv(), env=env)
        sr.start()
        return sr

    def perform_colorimeter_dark_calibration(self, context="read"):
        self.log("colorimeter dark-calibration prompt during " + context)
        if not self.await_setup_step(
            "calibrate_dark",
            "Cover the meter's sensor (or lay it face-down on a dark surface), then click Calibrate.",
            "Calibrating the meter's black reference - please wait...",
        ):
            return False
        self.spotread.drain(0.0)
        cal_offset = len(self.spotread.buf)
        self.spotread.send(" ")
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline and not self.stop_requested:
            self.spotread.drain(0.05)
            clean = self.spotread.buf[cal_offset:]
            if "to take a reading:" in clean:
                return self.await_setup_step(
                    "position_screen",
                    "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                )
            if DARK_CAL_FAIL_RE.search(clean):
                self.log("dark calibration failed during %s: %s" % (context, clean.replace("\n", " ")[:300]))
                return False
            if not self.spotread.alive():
                self.spotread.drain(0.02)
                clean = self.spotread.buf[cal_offset:]
                if "to take a reading:" in clean:
                    return self.await_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    )
                break
        if self.stop_requested:
            return False
        self.log("dark calibration did not return to the read prompt during " + context)
        return False

    def perform_spectro_white_calibration(self, context="read"):
        self.log("spectrophotometer white-tile calibration prompt during " + context)
        if not self.await_setup_step(
            "calibrate_tile",
            "Place the spectrophotometer flat on its white calibration tile, then click Calibrate.",
            "Calibrating the meter on its tile - please wait a few seconds...",
        ):
            return False
        self.spotread.drain(0.0)
        cal_offset = len(self.spotread.buf)
        self.spotread.send(" ")
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline and not self.stop_requested:
            self.spotread.drain(0.05)
            clean = self.spotread.buf[cal_offset:]
            if "to take a reading:" in clean:
                return self.await_setup_step(
                    "position_screen",
                    "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                )
            if WHITE_CAL_FAIL_RE.search(clean):
                self.log("spectrophotometer calibration failed during %s: %s" % (context, clean.replace("\n", " ")[:300]))
                return False
            if not self.spotread.alive():
                self.spotread.drain(0.02)
                clean = self.spotread.buf[cal_offset:]
                if "to take a reading:" in clean:
                    return self.await_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    )
                break
        if self.stop_requested:
            return False
        self.log("spectrophotometer calibration did not return to the read prompt during " + context)
        return False

    def perform_requested_calibration(self):
        self.log("manual meter calibration requested")
        # Drain any trailing prompt left in the PTY from a preceding READ
        self.spotread.drain(0.02)
        scan_offset = len(self.spotread.buf)
        self.write_state({
            "status": "measuring",
            "setup_busy": True,
            "message": "Checking the meter calibration requirements...",
        })
        self.spotread.send("k")
        deadline = time.monotonic() + 90.0
        prompted = False
        while time.monotonic() < deadline and not self.stop_requested:
            self.spotread.drain(0.05)
            clean = self.spotread.buf[scan_offset:]
            if self.colorimeter_dark_cal_prompt(clean):
                if self.perform_colorimeter_dark_calibration("manual request"):
                    self.write_state({"status": "ok", "message": "Meter calibration complete"})
                    return True
                if not self.stop_requested:
                    self.write_state({"status": "error", "message": "Meter dark calibration did not complete"})
                return False
            if self.manual_calibration_setup_prompt(clean):
                prompted = True
                if not self.await_setup_step(
                    "calibrate_tile",
                    "Place the spectrophotometer flat on its white calibration tile, then click Calibrate.",
                    "Calibrating the meter on its tile - please wait a few seconds...",
                ):
                    return False
                self.spotread.drain(0.0)
                scan_offset = len(self.spotread.buf)
                self.spotread.send(" ")
                deadline = time.monotonic() + 90.0
                continue
            if "to take a reading:" in clean:
                if prompted:
                    if not self.await_setup_step(
                        "position_screen",
                        "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                    ):
                        return False
                self.write_state({"status": "ok", "message": "Meter calibration complete"})
                return True
            if CALIBRATE_FAIL_RE.search(clean):
                self.log("manual calibration failed: %s" % clean.replace("\n", " ")[:300])
                self.write_state({"status": "error", "message": "Meter calibration failed"})
                return False
            if not self.spotread.alive():
                break
        if self.stop_requested:
            return False
        self.log("manual calibration timed out")
        self.write_state({"status": "error", "message": "Meter calibration timed out"})
        return False

    def respawn_spotread(self, reason):
        if self.stop_requested:
            return False
        self.log("respawn: restarting spotread for " + reason)
        if self.spotread is not None:
            self.spotread.close_and_terminate(is_simulated=self.meter_simulated)
            self.spotread = None
        for attempt in (1, 2):
            if self.stop_requested:
                return False
            self.spotread = self._spawn_spotread_process()
            self.log("respawn: spotread respawned (pid=%s reason=%s attempt=%d)" % (
                self.spotread.proc.pid, reason, attempt
            ))
            deadline = time.monotonic() + 15.0
            refresh_done = False
            while time.monotonic() < deadline and not self.stop_requested:
                self.spotread.drain(0.05)
                co = self.spotread.buf
                if "to take a reading:" in co:
                    return True
                if not refresh_done and REFRESH_CAL_RE.search(co):
                    self.log("performing refresh-rate calibration during continuous-read recovery")
                    self.post_patch("204", "204", "204", "100", self.signal_mode_default, self.max_luma_default, timeout=5.0, attempts=1)
                    time.sleep(2.0)
                    self.spotread.send(" ")
                    refresh_done = True
                    time.sleep(2.0)
                    continue
                if self.colorimeter_dark_cal_prompt(co):
                    if not self.perform_colorimeter_dark_calibration("continuous-read recovery"):
                        if not self.stop_requested:
                            self.write_state({"status": "error", "message": "Meter dark calibration did not complete"})
                        return False
                    return True
                if not self.spotread.alive():
                    break
            if self.stop_requested:
                return False
            if "to take a reading:" in self.spotread.buf:
                return True
            self.log("respawn: spotread failed to ready within 15s on attempt %d, will retry with clean re-exec" % attempt)
            self.spotread.close_and_terminate(is_simulated=self.meter_simulated)
            self.spotread = None
        if self.stop_requested:
            return False
        self.log("respawn: spotread failed to ready within 15s on both attempts after %s, surfacing error" % reason)
        self.write_state({"status": "error", "message": "Meter respawn failed"})
        return False

    def capture_additional_average_sample(self, read_timeout, r, g, b, ire, input_max, name):
        self.spotread.drain(0.0)
        scan_offset = len(self.spotread.buf)
        self.spotread.send(" ")
        read_start = time.monotonic()
        retried_comm = 0
        null_discards = 0
        while (time.monotonic() - read_start) < read_timeout and not self.stop_requested:
            self.spotread.drain(0.05)
            read_output = self.spotread.buf[scan_offset:]
            if read_output:
                if retried_comm == 0 and "Spot read failed due to communication problem" in read_output:
                    self.log("spotread communication problem during averaging sample - retrying once (+30s)")
                    retried_comm = 1
                    read_timeout += 30.0
                    self._wait_comm_error_prompt(scan_offset)
                    if self.stop_requested:
                        return 1, None
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
                if "Result is XYZ:" in read_output:
                    parsed = self._parse_complete_result(read_output)
                    if parsed is not None:
                        if null_discards < NULL_READ_RETRIES and patch_drives_light(r, g, b, ire, input_max) and null_meter_reading(parsed):
                            null_discards += 1
                            self.log("null meter reading during averaging sample for %s; re-reading %d/%d" % (
                                name, null_discards, NULL_READ_RETRIES
                            ))
                            self.spotread.drain(0.01)
                            scan_offset = len(self.spotread.buf)
                            read_start = time.monotonic()
                            self.spotread.send(" ")
                            continue
                        if patch_drives_light(r, g, b, ire, input_max) and null_meter_reading(parsed):
                            self.log("averaging sample remained null after %d re-reads" % NULL_READ_RETRIES)
                            return 2, None
                        return 0, parsed
                if retried_comm == 1 and (
                    "Spot read failed due to communication problem" in read_output
                    or "to take a reading:" in read_output
                ):
                    self.log("spotread communication retry produced no averaging result; retiring session")
                    return 1, None
                if self.colorimeter_dark_cal_prompt(read_output):
                    if not self.perform_colorimeter_dark_calibration("averaging read"):
                        return 1, None
                    read_start = time.monotonic()
                    read_timeout += 30.0
                    self.spotread.drain(0.0)
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
                if self.require_device_ready == "1" and self.manual_calibration_setup_prompt(read_output):
                    self.log("manual prompt during averaging read: reason=calibration_setup name=%s" % name)
                    if not self.perform_spectro_white_calibration("averaging read"):
                        return 1, None
                    read_start = time.monotonic()
                    read_timeout += 30.0
                    self.spotread.drain(0.0)
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
            if not self.spotread.alive():
                self.spotread.drain(0.02)
                parsed = self._parse_complete_result(self.spotread.buf[scan_offset:])
                if parsed is not None:
                    return 0, parsed
                return 1, None
        return 1, None

    def _compact_spotread_buf(self):
        # Prevent unbounded memory growth across thousands of READ commands.
        if self.spotread is not None and len(self.spotread.buf) > 65536:
            self.spotread.buf = self.spotread.buf[-8192:]

    def handle_read_command(self, line):
        self.startup_calibration_completed = False
        parts = line.split()
        # READ R G B PSIZE IRE NAME [SETTLE_MS] [SIGNAL_MODE] [MAX_LUMA] [SIGNAL_RANGE] [TRANSPORT_SIGNAL_RANGE] [REQUEST_ID] [INPUT_MAX] [READ_TIMEOUT] [LOW_LIGHT_MODE] [CONTINUOUS] [REQUESTED_SAMPLE_COUNT] [ZERO_BLACK]
        def arg(idx, default=""):
            if idx < len(parts) and parts[idx] != "":
                return parts[idx]
            return default

        r = arg(1, "0")
        g = arg(2, "0")
        b = arg(3, "0")
        psize = arg(4, "10")
        ire = arg(5, "0")
        name = arg(6, "manual")
        settle_ms = parse_int(arg(7, "0"), 0)
        signal_mode = arg(8, self.signal_mode_default)
        max_luma = arg(9, self.max_luma_default)
        signal_range = arg(10, "")
        transport_signal_range = arg(11, "")
        request_id = arg(12, "")
        self.read_request_id = request_id
        input_max = arg(13, "255")
        cmd_read_timeout = arg(14, "")
        cmd_low_light_mode = arg(15, "off")
        cmd_continuous = arg(16, "0")
        cmd_requested_sample_count = arg(17, "1")
        cmd_zero_black = arg(18, "0")
        cmd_low_light_converge = arg(19, "0")

        if signal_range == "-":
            signal_range = ""
        if transport_signal_range == "-":
            transport_signal_range = ""
        if input_max == "-":
            input_max = "255"
        if cmd_read_timeout == "-":
            cmd_read_timeout = ""
        if cmd_low_light_mode != "avg":
            cmd_low_light_mode = "off"
        if cmd_requested_sample_count not in ("1", "2", "3", "4", "5"):
            self.write_state({
                "status": "error",
                "request_id": request_id,
                "message": "Invalid requested_sample_count",
            })
            return True
        requested_sample_count = int(cmd_requested_sample_count)

        state_timeout_per_sample = 170
        if cmd_read_timeout.isdigit():
            v = int(cmd_read_timeout)
            if v >= 10:
                state_timeout_per_sample = v
        state_timeout = min(1800, state_timeout_per_sample * requested_sample_count)

        if self.meter_simulated:
            settle_ms = 0

        self.write_state({
            "status": "measuring",
            "request_id": request_id,
            "timeout_sec": state_timeout,
        })

        if not self.post_patch(r, g, b, psize, signal_mode, max_luma, signal_range, transport_signal_range, input_max):
            self.log("pattern provider failed for %s: %s" % (name, self.patch_failure))
            if not self.stop_requested and self.pattern_provider == "local":
                self.write_state({
                    "status": "error",
                    "request_id": request_id,
                    "message": "Failed to display measurement patch: " + self.patch_failure,
                })
            return True

        if settle_ms > 0:
            time.sleep(settle_ms / 1000.0)

        if reports_zero_black(cmd_zero_black, self.display_type, r, g, b, ire, input_max):
            ts = int(time.time())
            ire_num = parse_float(ire, 0.0)
            if abs(ire_num - int(ire_num)) < 0.000001:
                ire_num = int(ire_num)
            self.write_state({
                "status": "complete",
                "request_id": request_id,
                "readings": [{
                    "X": 0, "Y": 0, "Z": 0, "x": 0, "y": 0,
                    "luminance": 0.0, "cct": 0, "timestamp": ts,
                    "ire": ire_num, "name": name,
                    "r_code": parse_int(r, 0), "g_code": parse_int(g, 0), "b_code": parse_int(b, 0),
                    "request_id": request_id, "sample_count": 0,
                    "requested_sample_count": requested_sample_count,
                    "average_mode": cmd_low_light_mode,
                    "synthetic_black": True,
                }],
                "count": 1,
            })
            return True

        self._compact_spotread_buf()
        self.spotread.drain(0.0)
        scan_offset = len(self.spotread.buf)
        self.spotread.send(" ")

        ire_f = parse_float(ire, 0.0)
        read_timeout = 90.0
        if ire_f <= 25.0:
            read_timeout = 120.0
        if ire_f <= 5.0:
            read_timeout = 140.0
        if cmd_continuous == "1" and self.meter_usb_id.lower() == "0765:5020":
            read_timeout = 45.0
        if cmd_read_timeout.isdigit():
            v = int(cmd_read_timeout)
            if v >= 10:
                read_timeout = float(min(300, v))

        read_start = time.monotonic()
        got_result = False
        parsed_result = None
        read_session_fatal = False
        read_failure_message = ""
        retried_comm = 0
        null_read_discards = 0
        null_read_flagged = False

        while (time.monotonic() - read_start) < read_timeout and not self.stop_requested:
            self.spotread.drain(0.05)
            read_output = self.spotread.buf[scan_offset:]
            if read_output:
                if retried_comm == 0 and "Spot read failed due to communication problem" in read_output:
                    self.log("spotread communication problem during read - retrying once (+30s)")
                    retried_comm = 1
                    read_timeout += 30.0
                    self._wait_comm_error_prompt(scan_offset)
                    if self.stop_requested:
                        return False
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
                if "Result is XYZ:" in read_output:
                    parsed = self._parse_complete_result(read_output)
                    if parsed is not None:
                        if null_read_discards < NULL_READ_RETRIES and patch_drives_light(r, g, b, ire, input_max) and null_meter_reading(parsed):
                            null_read_discards += 1
                            self.log(
                                "null meter reading (all-zero XYZ) for %s at a light-driving patch "
                                "(rgb=%s/%s/%s ire=%s input_max=%s); re-reading %d/%d"
                                % (name, r, g, b, ire, input_max, null_read_discards, NULL_READ_RETRIES)
                            )
                            self.write_state({
                                "status": "measuring",
                                "request_id": request_id,
                                "timeout_sec": state_timeout,
                            })
                            self.spotread.drain(0.01)
                            scan_offset = len(self.spotread.buf)
                            read_start = time.monotonic()
                            self.spotread.send(" ")
                            continue
                        parsed_result = parsed
                        got_result = True
                        break
                if retried_comm == 1 and (
                    "Spot read failed due to communication problem" in read_output
                    or "to take a reading:" in read_output
                ):
                    read_failure_message = "Meter communication retry returned no result; meter session closed for clean retry"
                    read_session_fatal = True
                    break
                if self.colorimeter_dark_cal_prompt(read_output):
                    if not self.perform_colorimeter_dark_calibration("read"):
                        if self.stop_requested:
                            return False
                        read_failure_message = "Meter dark calibration did not complete; meter session closed for clean retry"
                        read_session_fatal = True
                        break
                    read_start = time.monotonic()
                    read_timeout += 30.0
                    self.spotread.drain(0.0)
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
                if self.require_device_ready == "1" and self.manual_calibration_setup_prompt(read_output):
                    self.log("manual prompt during read: reason=calibration_setup name=%s" % name)
                    if not self.perform_spectro_white_calibration("read"):
                        if self.stop_requested:
                            return False
                        read_failure_message = "Meter white-tile calibration did not complete; meter session closed for clean retry"
                        read_session_fatal = True
                        break
                    read_start = time.monotonic()
                    read_timeout += 30.0
                    self.spotread.drain(0.0)
                    scan_offset = len(self.spotread.buf)
                    self.spotread.send(" ")
                    continue
            if not self.spotread.alive():
                self.spotread.drain(0.02)
                parsed = self._parse_complete_result(self.spotread.buf[scan_offset:])
                if parsed is not None:
                    parsed_result = parsed
                    got_result = True
                break

        if self.stop_requested:
            return False

        if got_result and null_read_discards >= NULL_READ_RETRIES and patch_drives_light(r, g, b, ire, input_max) and null_meter_reading(parsed_result):
            null_read_flagged = True
            self.log(
                "null meter reading persisted for %s after %d re-reads; recording it flagged "
                "(check the meter is on the patch, awake, and its USB link)"
                % (name, NULL_READ_RETRIES)
            )

        if got_result:
            read_failure_message = ""
            if (not null_read_flagged) and requested_sample_count > 1:
                samples = [parsed_result]
                set_ended_early = False
                converge_reason = ""
                converge_enabled = (str(cmd_low_light_converge) == "1")
                read_is_oled = (str(cmd_zero_black) == "1")
                read_is_limited = (
                    signal_range == "1"
                    or (signal_range == "" and (transport_signal_range == "1" or str(signal_mode or "").lower() == "dv"))
                )
                read_is_black = _meter_opt.is_true_black_patch(
                    r, g, b, ire, input_max, is_limited=read_is_limited
                )
                conv0, conv0_reason = _meter_opt.low_light_samples_converged(
                    samples,
                    is_oled=read_is_oled,
                    is_true_black=read_is_black,
                    allow_oled_black_stop=converge_enabled,
                    allow_noise_converge=converge_enabled,
                )
                if conv0:
                    set_ended_early = True
                    converge_reason = conv0_reason
                else:
                    for sample_index in range(2, requested_sample_count + 1):
                        self.write_state({
                            "status": "measuring",
                            "request_id": request_id,
                            "sample": sample_index,
                            "sample_count": requested_sample_count,
                            "timeout_sec": state_timeout,
                        })
                        rc, extra = self.capture_additional_average_sample(
                            read_timeout, r, g, b, ire, input_max, name
                        )
                        if self.stop_requested:
                            return False
                        if rc == 2:
                            set_ended_early = True
                            break
                        if rc != 0 or extra is None:
                            got_result = False
                            read_session_fatal = True
                            read_failure_message = (
                                "Meter averaging sample %d of %d timed out or failed; meter session closed for clean retry"
                                % (sample_index, requested_sample_count)
                            )
                            break
                        samples.append(extra)
                        if converge_enabled and sample_index < requested_sample_count:
                            conv, c_reason = _meter_opt.low_light_samples_converged(
                                samples,
                                is_oled=read_is_oled,
                                is_true_black=read_is_black,
                                allow_oled_black_stop=True,
                                allow_noise_converge=True,
                            )
                            if conv:
                                set_ended_early = True
                                converge_reason = c_reason
                                break
                if got_result:
                    try:
                        parsed_result = _meter_result.average_record(
                            samples,
                            mode=cmd_low_light_mode,
                            requested_sample_count=requested_sample_count,
                            ended_early=set_ended_early,
                        )
                        if converge_reason:
                            parsed_result["converged_early"] = True
                            parsed_result["converge_reason"] = converge_reason
                    except Exception as exc:
                        got_result = False
                        read_failure_message = "Meter averaging calculation failed"
                        self.log("averaging helper: %s" % exc)

        if got_result and isinstance(parsed_result, dict):
            rec = dict(parsed_result)
            ire_num = parse_float(ire, 0.0)
            if abs(ire_num - int(ire_num)) < 0.000001:
                ire_num = int(ire_num)
            rec["ire"] = ire_num
            rec["name"] = name
            rec["r_code"] = parse_int(r, 0)
            rec["g_code"] = parse_int(g, 0)
            rec["b_code"] = parse_int(b, 0)
            rec["request_id"] = request_id
            rec["observer"] = self.observer
            rec["average_mode"] = cmd_low_light_mode
            rec["requested_sample_count"] = requested_sample_count
            if "sample_count" not in rec:
                rec["sample_count"] = 1
            out = {
                "status": "complete",
                "request_id": request_id,
                "readings": [rec],
                "count": 1,
            }
            if null_read_flagged:
                rec["null_read"] = 1
                rec["measured_zero"] = 1
                rec["null_read_retries"] = null_read_discards
                out["null_read"] = True
                out["null_read_warning"] = (
                    "The meter returned an all-zero reading for %s after %d re-reads. "
                    "Check the meter is aimed at the patch, awake, and still on its USB link."
                    % (rec["name"], null_read_discards)
                )
                out["message"] = out["null_read_warning"]
            elif null_read_discards > 0:
                rec["null_read_retries"] = null_read_discards
            self.write_state(out)
            return True

        if self.stop_requested:
            return False
        if not read_failure_message:
            if cmd_continuous == "1":
                read_failure_message = "Read timed out"
            else:
                read_failure_message = "Meter read timed out; meter session closed for clean retry"
                read_session_fatal = True
        self.log("%s after per-sample timeout %ds" % (read_failure_message, int(read_timeout)))
        if cmd_continuous == "1" and not read_session_fatal:
            if not self.respawn_spotread("continuous read timeout"):
                self.log("continuous read-timeout recovery failed")
                return False
        failure = {"status": "error", "message": read_failure_message}
        # Without the id when the session ends here: a read that waits behind
        # this one is lost with it, and its caller must see the error.
        if not read_session_fatal:
            failure["request_id"] = request_id
        self.write_state(failure)
        if read_session_fatal:
            self.log("retiring spotread after incomplete read so no late result can reach another patch")
            return False
        return True

    def read_fifo_line(self):
        deadline = time.monotonic() + self.idle_timeout
        while not self.stop_requested:
            nl = self.fifo_buf.find(b"\n")
            if nl >= 0:
                raw = self.fifo_buf[:nl]
                self.fifo_buf = self.fifo_buf[nl + 1:]
                return raw.decode("utf-8", "replace").rstrip("\r")
            rem = deadline - time.monotonic()
            if rem <= 0:
                return None
            # Wake every 1s to notice stop_requested or orphaned parent (SIGKILL)
            wait = min(1.0, rem)
            try:
                r, _, _ = select.select([self.fifo_fd], [], [], wait)
            except select.error as exc:
                if exc.args and exc.args[0] == errno.EINTR:
                    continue
                return None
            except OSError:
                return None
            if self.stop_requested:
                return None
            if self.initial_ppid > 1 and os.getppid() == 1:
                self.log("parent process disappeared, exiting")
                return None
            if not r:
                continue
            try:
                chunk = os.read(self.fifo_fd, 4096)
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    continue
                return None
            if chunk:
                self.fifo_buf += chunk
        return None

    def cleanup(self):
        if self.cleaned_up:
            return
        self.cleaned_up = True
        self.log("cleanup: tearing down spotread")
        try:
            self.companion_show_alignment()
        except Exception:
            pass
        if self.spotread is not None:
            try:
                self.spotread.close_and_terminate(is_simulated=self.meter_simulated)
            except Exception:
                pass
            self.spotread = None
        if self.fifo_fd >= 0:
            try:
                os.close(self.fifo_fd)
            except OSError:
                pass
            self.fifo_fd = -1
        self.http.close()
        for path in (self.cmd_fifo, self.pid_file, self.config_file, self.ready_file, self.startup_ready_file):
            try:
                os.unlink(path)
            except OSError:
                pass
        if self.lock_fd >= 0:
            try:
                os.close(self.lock_fd)
            except OSError:
                pass
            self.lock_fd = -1

    def run(self):
        def _on_signal(signum, frame):
            self.stop_requested = True

        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)

        # Single-instance lock
        self.lock_fd = os.open(self.lock_file, os.O_CREAT | os.O_WRONLY, 0o666)
        try:
            fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.log("another session already holds the lock, exiting")
            os.close(self.lock_fd)
            self.lock_fd = -1
            return 0

        try:
            atomic_write_text(self.pid_file, self.advertised_pid + "\n", mode=0o666, chown_pgen=True)
            cfg_line = "%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%d\n" % (
                self.display_type,
                self.ccss_file,
                self.refresh_rate,
                self.disable_aio,
                self.meter_port,
                self.require_device_ready,
                self.meter_averaging,
                self.meter_usb_id,
                self.observer,
                self.pattern_provider,
                READ_PROTOCOL,
            )
            atomic_write_text(self.config_file, cfg_line, mode=0o666, chown_pgen=True)
            self.log(
                "session %s starting (engine=python display=%s ccss=%s refresh=%s aio_off=%s "
                "port=%s usb_id=%s observer=%s provider=%s ready_gate=%s averaging=%s idle=%ds)"
                % (
                    self.advertised_pid,
                    self.display_type,
                    self.ccss_file,
                    self.refresh_rate,
                    self.disable_aio,
                    self.meter_port,
                    self.meter_usb_id,
                    self.observer,
                    self.pattern_provider,
                    self.require_device_ready,
                    self.meter_averaging,
                    int(self.idle_timeout),
                )
            )
            self.startup_marker("pid/config written")

            # Resolve port
            for attempt in range(3):
                self.port_num = self.find_port()
                if self.port_num or self.stop_requested:
                    break
                time.sleep(2.0)
            if not self.port_num:
                self.log("meter failed to enumerate during session startup")
                self.write_state({"status": "error", "message": "Meter enumeration failed"})
                return 1
            self.startup_marker("meter port resolved (%s)" % self.port_num)

            self.resolve_ccss_display_type()
            self.spotread = self._spawn_spotread_process()
            self.startup_marker("spotread spawned (pid=%s)" % self.spotread.proc.pid)

            # Publish command FIFO immediately so WebUI can queue a READ while startup runs
            for path in (self.cmd_fifo, self.ready_file, self.startup_ready_file):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            os.mkfifo(self.cmd_fifo)
            try:
                os.chmod(self.cmd_fifo, 0o666)
            except OSError:
                pass
            self.fifo_fd = os.open(self.cmd_fifo, os.O_RDWR | os.O_NONBLOCK)
            self.startup_marker("command FIFO created")

            # Startup readiness wait (90s responsive budget; resets after interactive steps)
            t_start = time.monotonic()
            deadline = t_start + 90.0
            last_log_t = t_start
            refresh_cal_done = False
            white_ref_done = False
            dark_cal_done = False
            handled_offset = 0
            startup_log_offset = 0
            startup_hint = ""

            while time.monotonic() < deadline and not self.stop_requested and not self._parent_dead():
                self.spotread.drain(0.05)
                clean_out = self.spotread.buf
                if "to take a reading:" in clean_out:
                    break
                new_out = clean_out[handled_offset:]
                now = time.monotonic()
                if now - last_log_t >= 5.0:
                    last_log_t = now
                    sn = re.sub(r"\s+", " ", clean_out[startup_log_offset:].replace("\n", " ")).strip()
                    if sn:
                        self.log("startup output: " + sn)
                        startup_log_offset = len(clean_out)
                if (not refresh_cal_done) and REFRESH_CAL_RE.search(new_out):
                    self.log("performing refresh-rate calibration during startup")
                    self.post_patch("204", "204", "204", "100", self.signal_mode_default, self.max_luma_default, timeout=5.0, attempts=1)
                    time.sleep(2.0)
                    self.spotread.send(" ")
                    refresh_cal_done = True
                    handled_offset = len(self.spotread.buf)
                    time.sleep(2.0)
                    deadline = time.monotonic() + 90.0
                    continue
                if self.colorimeter_dark_cal_prompt(new_out):
                    self.log("colorimeter dark-calibration prompt during startup")
                    self.startup_marker("dark_cal prompt seen")
                    dark_cal_done = True
                    if not self.await_setup_step(
                        "calibrate_dark",
                        "Cover the meter's sensor (or lay it face-down on a dark surface), then click Calibrate.",
                        "Calibrating the meter's black reference - please wait...",
                    ):
                        return 0
                    self.spotread.drain(0.0)
                    self.spotread.send(" ")
                    handled_offset = len(self.spotread.buf)
                    deadline = time.monotonic() + 90.0
                    continue
                if self.require_device_ready == "1" and SPECTRO_STARTUP_RETRY_RE.search(new_out):
                    self.log("calibration failed during startup, surfacing retry")
                    startup_hint = "interactive_setup"
                    white_ref_done = True
                    if not self.await_setup_step(
                        "calibrate_retry",
                        "Calibration failed. Re-seat the spectro flat on its white tile, then click Retry.",
                        "Re-calibrating the meter - please wait...",
                    ):
                        return 0
                    self.spotread.drain(0.0)
                    self.spotread.send(" ")
                    handled_offset = len(self.spotread.buf)
                    deadline = time.monotonic() + 90.0
                    continue
                if self.manual_calibration_setup_prompt(new_out):
                    self.log("calibrate_tile prompt during startup")
                    self.startup_marker("calibrate_tile prompt seen")
                    startup_hint = "interactive_setup"
                    white_ref_done = True
                    if not self.await_setup_step(
                        "calibrate_tile",
                        "Place the spectrophotometer flat on its white calibration tile, then click Calibrate.",
                        "Calibrating the meter on its tile - please wait a few seconds...",
                    ):
                        return 0
                    self.spotread.drain(0.0)
                    self.spotread.send(" ")
                    handled_offset = len(self.spotread.buf)
                    deadline = time.monotonic() + 90.0
                    continue
                if STARTUP_COMM_FAIL_RE.search(new_out):
                    startup_hint = "communications_failure"
                    break
                if STARTUP_UNSUPPORTED_RE.search(clean_out):
                    startup_hint = "unsupported_mode"
                    break
                if not self.spotread.alive():
                    self.spotread.drain(0.05)
                    clean_out = self.spotread.buf
                    new_out = clean_out[handled_offset:]
                    if "to take a reading:" not in clean_out:
                        if not startup_hint:
                            if STARTUP_COMM_FAIL_RE.search(new_out):
                                startup_hint = "communications_failure"
                            elif STARTUP_UNSUPPORTED_RE.search(clean_out):
                                startup_hint = "unsupported_mode"
                        break

            if self.stop_requested or self._parent_dead():
                return 0

            if "to take a reading:" not in self.spotread.buf:
                lines = [l for l in self.spotread.buf.splitlines() if l.strip()]
                fail_ctx = re.sub(r"\s+", " ", " ".join(lines[-8:])).strip()
                suffix = (": " + fail_ctx) if fail_ctx else ""
                if startup_hint == "interactive_setup":
                    self.log("spotread init failed after interactive setup" + suffix)
                    self.write_state({
                        "status": "error",
                        "message": "Meter setup did not complete. Re-seat the spectro on its tile, then aim at the screen, and try the read again.",
                    })
                elif startup_hint == "communications_failure":
                    self.log("spotread init failed after communications failure" + suffix)
                    self.write_state({"status": "error", "message": "Meter communication failed during init"})
                elif startup_hint == "unsupported_mode":
                    refusal = spotread_refusal_message(self.spotread.buf, self.ccss_file)
                    self.log("spotread rejected the requested mode%s%s" % ((": " + refusal) if refusal else "", suffix))
                    self.write_state({"status": "error", "message": refusal or "Meter does not support requested mode"})
                else:
                    self.log("spotread init failed" + suffix)
                    self.write_state({"status": "error", "message": "Meter init failed"})
                return 1

            self.log("spotread ready in %.2fs" % (time.monotonic() - t_start))
            self.startup_marker("ready prompt reached")

            if (not refresh_cal_done) and REFRESH_CAL_RE.search(self.spotread.buf):
                self.log("performing refresh-rate calibration")
                self.post_patch("204", "204", "204", "100", self.signal_mode_default, self.max_luma_default, timeout=5.0, attempts=1)
                time.sleep(2.0)
                self.spotread.send(" ")
                time.sleep(2.0)

            if (self.require_device_ready == "1" and white_ref_done) or dark_cal_done:
                if not self.await_setup_step(
                    "position_screen",
                    "Calibration complete. Aim the meter at where the test patches appear on the screen, then click Ready.",
                ):
                    return 0
            if self.require_device_ready == "1" or self.meter_usb_id.lower() in ("085c:0a00", "085c:0500"):
                try:
                    open(self.spectro_startup_marker, "a").close()
                except Exception:
                    pass

            self.signal_startup_ready()
            self.startup_marker("startup ready signaled")
            self.log("command loop ready")

            self.startup_calibration_completed = bool(white_ref_done or dark_cal_done)

            # Main command loop
            while not self.stop_requested:
                line = self.read_fifo_line()
                if line is None:
                    if not self.stop_requested:
                        self.log("idle timeout reached, exiting")
                    break
                if not line:
                    continue
                if line == "STOP":
                    self.log("STOP received")
                    break
                if line == "CALIBRATE":
                    self.read_request_id = ""
                    if self.startup_calibration_completed:
                        self.startup_calibration_completed = False
                        self.write_state({"status": "ok", "message": "Meter calibration complete"})
                    else:
                        self.perform_requested_calibration()
                    continue
                if line.startswith("READ "):
                    if not self.handle_read_command(line):
                        return 0 if self.stop_requested else 1
                    continue
                self.log("unknown command: " + line)
            return 0
        finally:
            self.cleanup()


def main():
    worker = MeterSessionWorker(sys.argv)
    rc = worker.run()
    sys.exit(rc)


if __name__ == "__main__":
    main()
