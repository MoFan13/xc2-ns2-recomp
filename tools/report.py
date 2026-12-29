#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Run the game once with every diagnostic on and pack a redacted summary into one zip.

    app\tools\python\python.exe app\tools\report.py                  run, window, diagnostics on (public redacted zip)
    app\tools\python\python.exe app\tools\report.py --headless --seconds 30
    app\tools\python\python.exe app\tools\report.py --from-log work\logs\play-....log
    app\tools\python\python.exe app\tools\report.py --full --no-zip  local preview with raw logs/dumps (review before sharing)

By default, this writes a public (redacted) summary to work\reports\report-<stamp>.zip containing only
allowlisted fields (version/GPU/driver/VUID counts/structured fault counts/sanitized settings/frame times),
omitting raw logs, mod folder names, local paths, and crash dumps. Pass --full only when you explicitly want
a local full bundle to inspect and redact manually before sharing. It never kills a game you started yourself;
with --seconds it stops the one it started.

Pure standard library, so the Python that ships in the package runs it. No PowerShell, no .NET.
"""
import argparse
import ctypes
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
import time
import zipfile

def resolve_install_root(script_path):
    """Resolve the install/repo root from report.py's location.

    Supports both the #92 phase-2 split package layout (<install>\\app\\tools\\report.py -> <install>)
    and the legacy flat / repo checkout layout (<install>\\tools\\report.py -> <install>).
    """
    parent = os.path.dirname(os.path.dirname(os.path.abspath(script_path)))
    if os.path.basename(parent).lower() == "app" and not os.path.isfile(os.path.join(parent, "xc2_boot.exe")):
        outer = os.path.dirname(parent)
        if os.path.isdir(outer):
            return outer
    return parent


ROOT = resolve_install_root(__file__)

VUID_RE = re.compile(r"(VUID-[A-Za-z0-9_-]+|Undefined-Value-[A-Za-z]+)")

# Path redaction patterns: consume up to common delimiters so Windows paths with spaces
# (e.g. a drive path containing spaces) or trailing tokens in the same segment cannot leak.
WIN_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^,;\"'\r\n)\]]*")
UNC_PATH_RE = re.compile(r"\\\\[^\\/\s,;\"'\r\n)\]]+\\[^,;\"'\r\n)\]]*")
UNIX_USER_PATH_RE = re.compile(r"/(?:Users|home|mnt/[a-zA-Z])/[^,;\"'\r\n)\]]*")
FEATURE_KV_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s+([0-9]+)\b")
FAULT_EVENT_PATTERNS = (
    ("DEVICE_LOST", re.compile(r"device lost|DEVICE_LOST")),
    ("vkQueueSubmit2 failed", re.compile(r"vkQueueSubmit2 failed")),
    ("vkWaitForFences", re.compile(r"vkWaitForFences")),
    ("svcBreak", re.compile(r"svcBreak")),
    ("HOST EXCEPTION", re.compile(r"HOST EXCEPTION")),
)
ERROR_CODE_RE = re.compile(r"\b(?:VK_ERROR_[A-Z0-9_]+|0x[0-9A-Fa-f]{4,16}|code\s*=?\s*-?[0-9]+)\b")
SAFE_INI_KEY_BLOCKLIST = (
    "path", "dir", "file", "romfs", "exefs", "save", "dump", "log", "cache",
    "shader", "mod", "user", "name", "host", "url", "token", "key", "secret",
)
SAFE_INI_VALUE_RE = re.compile(
    r"^(?:"
    r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|0x[0-9A-Fa-f]+)"
    r"|[0-9]{3,5}x[0-9]{3,5}"
    r"|(?:true|false|yes|no|on|off|auto|none|default|window|fullscreen|borderless|headless"
    r"|fifo|mailbox|immediate|taau|fsr|fsr1|fsr2|fsr3|fsr4|dlss|nis|bilinear|bicubic|linear|nearest"
    r"|stereo|surround|5\.1|library|ffmpeg|nvdec|d3d11va|vulkan|cpu"
    r"|low|medium|high|ultra|performance|balanced|quality|native)"
    r"|[a-z]{2}(?:-[A-Za-z]{2,4})?"
    r"|(?:Key|Pad|Mouse|Btn|Axis)_[A-Za-z0-9]{1,12}"
    r")$",
    re.IGNORECASE,
)
LOG_PREFIX_RE = re.compile(r"^\[[^\]]*\]\s*")
PRIVACY_NOTICE = (
    "Before submitting, please review and remove any sensitive information such as usernames, "
    "full paths, configs, saves, or debug dumps. For public issues, you can start by sharing "
    "the version, GPU, driver, reproduction steps, and a redacted error summary.\n"
    "提交前请检查并删除用户名、完整路径、配置、存档与调试转储等敏感内容。"
    "公开 Issue 可先提供版本、GPU、驱动、复现步骤和已脱敏错误摘要。"
)


def redact_paths(text, extra_roots=()):
    """Replace local filesystem paths and known roots with neutral placeholders."""
    out = text
    for root in extra_roots:
        if not root:
            continue
        for variant in {str(root), str(root).replace("\\", "/"), str(root).replace("/", "\\")}:
            if len(variant) >= 3:
                out = re.sub(re.escape(variant), "<INSTALL_DIR>", out, flags=re.IGNORECASE)
    out = UNC_PATH_RE.sub("<REDACTED_PATH>", out)
    out = WIN_PATH_RE.sub("<REDACTED_PATH>", out)
    out = UNIX_USER_PATH_RE.sub("<REDACTED_PATH>", out)
    return out


def strip_log_prefix(line):
    return LOG_PREFIX_RE.sub("", line).strip()


def extract_public_features(lines, extra_roots=()):
    """Extract only structured GPU / driver / Vulkan capability lines, redacting any embedded paths."""
    out = []
    for raw in lines:
        body = strip_log_prefix(raw)
        if body.startswith("gfx: features:"):
            kvs = FEATURE_KV_RE.findall(body[len("gfx: features:"):])
            if kvs:
                out.append("gfx: features: " + " ".join(f"{k} {v}" for k, v in kvs))
        elif body.startswith("gfx: device ready:"):
            payload = body[len("gfx: device ready:"):].strip()
            parts = [redact_paths(p.strip(), extra_roots) for p in payload.split(",")]
            out.append("gfx: device ready: " + ", ".join(p for p in parts if p))
        elif body.startswith("gfx: swapchain"):
            out.append(redact_paths(body, extra_roots))
        elif body.startswith(("gfx: driver:", "gfx: vulkan", "runtime: nxrt starting")):
            out.append(redact_paths(body, extra_roots))
    return out


def extract_public_device_lost(lines):
    """Return structured fault event counts and error codes without copying raw log lines."""
    counts = {}
    codes = set()
    for line in lines:
        matched = False
        for label, pat in FAULT_EVENT_PATTERNS:
            if pat.search(line):
                counts[label] = counts.get(label, 0) + 1
                matched = True
        if matched:
            for code in ERROR_CODE_RE.findall(line):
                codes.add(code)
    if not counts:
        return []
    out = ["Public summary (counts and error codes only; run with --full for raw lines):", ""]
    out.append("count  event")
    for label, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        out.append("%-6d %s" % (n, label))
    if codes:
        out.append("")
        out.append("error codes: " + ", ".join(sorted(codes)[:20]))
    return out


def sanitize_ini_lines(text):
    """Strip comments and paths from an INI file, keeping only safe scalar key=value entries."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and "]" in line:
            sec = line[1:line.index("]")].strip()
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", sec):
                out.append(f"[{sec}]")
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", key):
            continue
        value = value.strip()
        if value.startswith('"') and '"' in value[1:]:
            value = value.split('"', 2)[1]
        else:
            value = re.split(r"\s*[;#]", value, 1)[0].strip()
        low_key = key.lower()
        if (any(tok in low_key for tok in SAFE_INI_KEY_BLOCKLIST)
                or "\\" in value or "/" in value or ":" in value
                or not SAFE_INI_VALUE_RE.fullmatch(value)):
            out.append(f"{key} = <REDACTED>")
        else:
            out.append(f"{key} = {value}")
    return out


def detect_build_version(lines):
    """Return a clean version label from PAYLOAD-VERSION or runtime log if available."""
    pv = Path(ROOT) / "PAYLOAD-VERSION"
    if pv.is_file():
        ver = pv.read_text(encoding="utf-8", errors="ignore").strip()
        if re.fullmatch(r"[A-Za-z0-9._+-]{1,48}", ver):
            return ver
    for line in lines:
        m = re.search(r"NXRT_TITLE_DISPLAY_VERSION=([A-Za-z0-9._+-]+)", line)
        if m:
            return "title-" + m.group(1)
    return ""


def read_env(path):
    env = {}
    if os.path.isfile(path):
        for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def standalone_inputs():
    """CLI fallback when the launcher has not supplied resolved Play inputs."""
    root = Path(ROOT)
    env = read_env(root / "launch.env")
    ini = root / "nxrt.ini"
    values = {}
    group = ""
    if ini.is_file():
        for line in ini.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("[") and "]" in line:
                group = line[1:line.index("]")].strip().lower()
            elif "=" in line and not line.startswith(("#", ";")):
                key, value = line.split("=", 1)
                value = value.strip()
                if value.startswith('"') and '"' in value[1:]:
                    value = value.split('"', 2)[1]
                else:
                    value = re.split(r"\s+[;#]", value, 1)[0]
                values.setdefault((group, key.strip().lower()), value.strip())
    lang = values.get(("system", "language"))
    if lang:
        env["NXRT_SYSTEM_LANGUAGE"] = lang
    fps = values.get(("xc2", "fps"), "")
    if fps in ("0", "30"):
        rate, hz = "0", "30"
    else:
        n = int(fps) if re.fullmatch(r"\+?[0-9]{1,10}", fps) else 60
        rate = hz = str(n if 31 <= n <= 240 else 60)
    env.update(NXRT_XC2_FPS=rate, NXRT_NVN_PRESENT_INTERVAL_HZ=hz,
               NXRT_INI=str(ini), NXRT_LAUNCHER_DIR=str(root),
               NXRT_FS_ROMFS=str(root / "game/romfs-301"), NXRT_FS_SAVE_DIR=str(root / "save"),
               NXRT_NVN_SHADER_CACHE=str(root / "shader_cache/spirv"),
               NXRT_NVN_DUMP_MISSING=str(root / "work/missing"))
    if (root / "game/dlc-301").is_dir():
        env["NXRT_AOC_DIR"] = str(root / "game/dlc-301")
    patched = root / "build/exefs-patched"
    use_patch = all((patched / name).is_file() for name in ("main", "m3_state.json"))
    return str(patched if use_patch else root / "exefs"), env


def signature(path):
    try:
        st = path.stat()
        return st.st_mtime_ns, st.st_size, st.st_ino
    except OSError:
        return None


def finish_frame_csv(path):
    """A timed stop can interrupt a buffered write mid-row. Only touch this run's CSV."""
    if not path.is_file():
        return ""
    with path.open("r+b") as stream:
        size = stream.seek(0, os.SEEK_END)
        if size:
            stream.seek(max(0, size - 1024))
            tail = stream.read()
            if tail.endswith(b"\n"):
                return ""
            # The runtime writes five bounded numeric fields followed by a newline.
            # A complete row is much shorter than this window.
            end = tail.rfind(b"\n")
            if end >= 0:
                stream.truncate(size - len(tail) + end + 1)
                return "Timing CSV: omitted an unfinished final line after the run stopped."
    path.unlink()
    return "Timing CSV: no complete lines recorded."


class MovieStartup:
    """Watch the first input separately from frame progress. A loading screen still presents."""
    event = re.compile(r"vcodec: decoder (\d+)( started| first input|: submit | stopped| finalized)")
    timestamp = re.compile(r"^\[\s*(\d+(?:\.\d+)?) ")

    def __init__(self):
        self.offset = 0
        self.pending = {}
        self.finished = set()
        self.seconds = 0.0
        self.requests = 0
        self.last_request = -10.0
        self.created = None

    def feed(self, line):
        stamp = self.timestamp.match(line)
        if not stamp:
            return
        self.seconds = float(stamp[1])
        match = self.event.search(line)
        if not match:
            return
        dec, action = match.groups()
        if action == " started":
            if dec not in self.finished:
                self.pending.setdefault(dec, self.seconds)
        else:
            self.pending.pop(dec, None)
            if action != " stopped":
                self.finished.add(dec)

    def overdue(self):
        return [dec for dec, start in self.pending.items() if self.seconds - start >= 8]

    def poll(self, log, request):
        # Consume only complete records. Use the game clock so buffered output cannot
        # turn a slow log flush into a false timeout. Never target a different PID.
        try:
            with open(log, "rb") as f:
                f.seek(self.offset)
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break
                    self.offset += len(raw)
                    self.feed(raw.decode("utf-8", errors="replace"))
            if self.requests < 2 and self.seconds - self.last_request >= 5 and self.overdue():
                self.requests += 1
                self.last_request = self.seconds
                request.touch(exist_ok=False)
                self.created = signature(request)
                print("movie input delayed, requested thread dump for decoder", *self.overdue())
        except OSError:
            pass  # Missing/locked log or read-only installation: still package the run.


def run_game(args, out_dir):
    exe = args.exe or os.path.join(ROOT, "xc2_boot.exe")
    if not os.path.isfile(exe):
        sys.exit("no game executable at %s (run Set up first)" % exe)
    log_dir = Path(ROOT) / "work/logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = str(log_dir / (Path(out_dir).name + ".log"))
    csv = os.path.join(out_dir, "frame-times.csv")
    env = dict(os.environ)
    spec = env.pop("XC2_REPORT_INPUTS", None)
    exefs, inputs = json.loads(spec) if spec else standalone_inputs()
    env.update(inputs)
    env["NXRT_LOG"] = log
    if not args.no_validation:
        env["NXRT_GFX_VALIDATION"] = "1"
    env["NXRT_NVN_DS_DEBUG"] = "1"
    env["NXRT_NVN_FS_DEBUG"] = "1"
    env["NXRT_NVN_FRAME_CSV"] = csv
    dumps = {folder / name: signature(folder / name)
             for folder in (Path(ROOT), Path(exe).absolute().parent)
             for name in ("xc2_boot_freeze.txt", "xc2_boot_crash.txt", "xc2_boot_devicelost.txt")}
    started = time.time_ns()
    t0 = time.time()
    argv = [exe, "--exefs", exefs, "--link", "host", "--gfx", "headless" if args.headless else "window", "--log", log]
    print("running: %s" % " ".join(argv))
    print("close the game when you have seen enough; this packages the run afterwards.")
    p = subprocess.Popen(argv, cwd=ROOT, env=env)
    # A frozen game never exits, and a report is worth most exactly then: stop when the log has not grown for --stall
    # seconds (a frozen render thread writes nothing), or after --seconds when one is given.
    stall = max(10, args.stall)
    last_size, last_change = -1, time.time()
    movie = MovieStartup()
    request = Path(exe).absolute().parent / ("dump_threads.%s" % p.pid)
    try:
        while p.poll() is None:
            if args.seconds and time.time() - t0 >= args.seconds:
                print("stopping after %d s" % args.seconds)
                break
            try:
                size = os.path.getsize(log)
            except OSError:
                size = -1
            if size > movie.offset:
                movie.poll(log, request)
            if size != last_size:
                last_size, last_change = size, time.time()
            elif time.time() - last_change >= stall:
                print("the log has not grown for %d s: the game looks frozen, stopping it (the report keeps what it wrote)" % stall)
                break
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("interrupted: packaging what the run wrote")
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
    if movie.created and signature(request) == movie.created:
        try:
            request.unlink()
        except OSError:
            pass
    ended = time.time_ns()
    collected_dumps = []
    for path, previous in dumps.items():
        now = signature(path)
        if now and now != previous and started <= now[0] <= ended:
            collected_dumps.append(path.name)
            if args.full:
                (Path(out_dir) / path.name).write_bytes(path.read_bytes())
    header = ["fps / Hz   %s / %s" % (env["NXRT_XC2_FPS"], env["NXRT_NVN_PRESENT_INTERVAL_HZ"])]
    if args.full:
        header.insert(0, "ExeFS      " + exefs)
    else:
        header.insert(0, "ExeFS      " + ("patched" if "exefs-patched" in exefs.replace("\\", "/").lower() else "default"))
    if collected_dumps and not args.full:
        header.append("fault dumps detected locally (omitted from public report; use --full to inspect locally): "
                      + ", ".join(sorted(set(collected_dumps))))
    return log, header


def section(out_dir, name, lines):
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n" if lines else "(nothing in this run)\n")
    return path


def collect_flags(lines, public=True):
    """5-second triage flags: highlight non-default / external conditions at the top of environment.txt."""
    flags = []
    # 1. CPU affinity check on Windows (catches manual core pinning like #82)
    if sys.platform == "win32":
        try:
            proc_mask = ctypes.c_size_t()
            sys_mask = ctypes.c_size_t()
            h = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.kernel32.GetProcessAffinityMask(h, ctypes.byref(proc_mask), ctypes.byref(sys_mask)):
                allowed = bin(proc_mask.value).count("1")
                total = bin(sys_mask.value).count("1")
                if total > 0 and allowed < total:
                    flags.append("FLAG: CPU affinity restricted (%d/%d logical cores)" % (allowed, total))
        except Exception:
            pass
    # 2. Runtime vs link/prefill stamp check (catches mixed builds after upgrade)
    # Note: link-stamp.json records runtime_signature(xc2_rt.lib), whereas prefill-stamp.json
    # records install_runtime_signature() (xc2_rt.dll). Compare each stamp against its own file.
    def _first_file(cands):
        for cand in cands:
            if os.path.isfile(cand):
                return cand
        return ""

    rt_dll = _first_file((
        os.path.join(ROOT, "xc2_rt.dll"),
        os.path.join(ROOT, "app", "runtime", "xc2_rt.dll"),
        os.path.join(ROOT, "runtime", "xc2_rt.dll"),
    ))
    rt_lib = _first_file((
        os.path.join(ROOT, "app", "runtime", "xc2_rt.lib"),
        os.path.join(ROOT, "runtime", "xc2_rt.lib"),
        os.path.join(ROOT, "xc2_rt.lib"),
    ))
    for label, rel, target_path, target_name in (
        ("link-stamp", "link-stamp.json", rt_lib, "xc2_rt.lib"),
        ("prefill-stamp", "prefill-stamp.json", rt_dll, "xc2_rt.dll"),
    ):
        if not target_path:
            continue
        sp = os.path.join(ROOT, "build", rel)
        if not os.path.isfile(sp):
            continue
        try:
            st = os.stat(target_path)
            cur = {"size": st.st_size, "mtime": int(st.st_mtime)}
            got = json.loads(open(sp, encoding="utf-8").read())
            if got.get("size") != cur["size"] or got.get("mtime") != cur["mtime"]:
                flags.append("FLAG: %s mismatch vs %s (mixed build?)" % (label, target_name))
        except Exception:
            pass
    # 3. Mods / ExeFS patches present
    mods_dir = os.path.join(ROOT, "mods")
    if os.path.isdir(mods_dir):
        mods = sorted(d for d in os.listdir(mods_dir)
                      if not d.startswith(".") and os.path.isdir(os.path.join(mods_dir, d)))
        if mods:
            if public:
                flags.append("FLAG: %d mod folder(s) present (names omitted in public report)" % len(mods))
            else:
                flags.append("FLAG: %d mod folder(s) present: %s" % (len(mods), ", ".join(mods[:8])))
    # 4. Vulkan validation actually active (impacts performance measurements)
    if any("validation on," in l for l in lines):
        flags.append("FLAG: Vulkan validation layer was ACTIVE in this run (perf numbers are lower than normal)")
    return flags


def main():
    ap = argparse.ArgumentParser(description="Collect one diagnostics report into a zip (public redacted mode by default).")
    ap.add_argument("--headless", action="store_true", help="no window")
    ap.add_argument("--seconds", type=int, default=0, help="stop the game this many seconds after it starts")
    ap.add_argument("--stall", type=int, default=60, help="stop when the log has not grown for this many seconds (a frozen game)")
    ap.add_argument("--from-log", default="", help="package this log instead of running the game")
    ap.add_argument("--exe", default="", help="the game executable (default: <install>\\xc2_boot.exe)")
    ap.add_argument("--no-validation", action="store_true", help="do not force NXRT_GFX_VALIDATION=1 (better for perf captures)")
    ap.add_argument("--full", action="store_true", help="include raw run.log, full configs, mod names, and crash dumps (review/redact before sharing)")
    ap.add_argument("--no-zip", action="store_true", help="keep the report folder unzipped for local preview")
    args = ap.parse_args()

    public_mode = not args.full
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    reports = Path(ROOT) / "work/reports"
    reports.mkdir(parents=True, exist_ok=True)
    out_dir = tempfile.mkdtemp(prefix="report-%s-" % stamp, dir=reports)
    if args.from_log:
        log = args.from_log
        env_lines = ["Historical log only. Original settings and environment unknown."]
    else:
        log, env_lines = run_game(args, out_dir)
        note = finish_frame_csv(Path(out_dir) / "frame-times.csv")
        if note:
            env_lines.append(note)
    if not os.path.isfile(log):
        sys.exit("no log at %s; refusing to substitute another session" % log)
    with open(log, encoding="utf-8", errors="ignore") as f:
        lines = [l.rstrip("\n") for l in f]
    ready = next((line for line in reversed(lines) if "gfx: device ready:" in line), "")
    validation = "Vulkan validation status unknown (no confirmed device status)."
    if "validation on," in ready:
        validation = "Vulkan validation active."
    elif any("VK_LAYER_KHRONOS_validation is not installed" in l for l in lines):
        validation = "Vulkan validation inactive (requested but layer missing). An empty list is inconclusive."
        print("note: the log reports a missing Vulkan validation layer -")
        print("      nothing in this run checked the API usage. The rest of the report is still useful.")

    elif "validation off," in ready:
        validation = "Vulkan validation inactive. An empty list is inconclusive."

    extra_roots = [ROOT, os.path.dirname(os.path.abspath(log))]
    if args.exe:
        extra_roots.append(os.path.dirname(os.path.abspath(args.exe)))

    # 1. the validation layer, which is the whole point
    vuids = [l for l in lines if "VUID-" in l or "Undefined-Value-" in l]
    counts = {}
    for l in vuids:
        m = VUID_RE.search(l)
        if m:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    summary = ["count  id"] + ["%-6d %s" % (n, k) for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    if public_mode:
        section(out_dir, "vuids.txt", [validation, ""] + summary)
    else:
        section(out_dir, "vuids.txt",
                [validation, ""] + summary + ["", "--- first 20 full messages ---"] + vuids[:20])

    # 2. what the driver says it can do
    if public_mode:
        section(out_dir, "features.txt", extract_public_features(lines, extra_roots))
    else:
        section(out_dir, "features.txt",
                [l for l in lines if "gfx: features:" in l or "gfx: device ready:" in l or "gfx: swapchain" in l])

    # 3. did the device go away
    if public_mode:
        section(out_dir, "device-lost.txt", extract_public_device_lost(lines))
    else:
        section(out_dir, "device-lost.txt",
                [l for l in lines if re.search(r"device lost|DEVICE_LOST|svcBreak|HOST EXCEPTION|vkQueueSubmit2 failed|vkWaitForFences", l)])

    movie = MovieStartup()
    for line in lines:
        movie.feed(line)
    for dec in movie.overdue():
        env_lines.append("Movie decoder %s started at %.3fs. No first input logged through %.3fs."
                         % (dec, movie.pending[dec], movie.seconds))

    # 4. what was running
    build_ver = detect_build_version(lines)
    if build_ver:
        env_lines.insert(0, "version    " + build_ver)
    env_lines.insert(0, "mode       " + ("public (redacted)" if public_mode else "full (unredacted - review before sharing)"))
    if not args.from_log:
        flags = collect_flags(lines, public=public_mode)
        if flags:
            env_lines.append("triage flags:")
            for fl in flags:
                env_lines.append("  " + fl)
        else:
            env_lines.append("triage flags: none")
        exe = args.exe or os.path.join(ROOT, "xc2_boot.exe")
        if os.path.isfile(exe):
            st = os.stat(exe)
            if public_mode:
                env_lines.append("exe        %s  %.1f MB" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                                                            st.st_size / 1048576.0))
            else:
                env_lines.append("exe        %s  %.1f MB  %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                                                                st.st_size / 1048576.0, exe))
        for ini_name in ("nxrt.ini", "controls.ini"):
            ini = os.path.join(ROOT, ini_name)
            if os.path.isfile(ini):
                raw_text = Path(ini).read_text(encoding="utf-8", errors="ignore")
                if public_mode:
                    env_lines.append("%-10s (sanitized)" % ini_name)
                    for l in sanitize_ini_lines(raw_text):
                        env_lines.append("  " + l)
                else:
                    env_lines.append("%-10s %s" % (ini_name, ini))
                    for l in raw_text.splitlines():
                        if l.strip():
                            env_lines.append("  " + l.rstrip())
        if os.path.isdir(os.path.join(ROOT, "shader_cache", "spirv")):
            count_spv = len([f for f in os.listdir(os.path.join(ROOT, "shader_cache", "spirv")) if f.endswith(".spv")])
            if public_mode:
                env_lines.append("shaders    %d shader(s)" % count_spv)
            else:
                env_lines.append("serial     %s" % os.path.join(ROOT, "shader_cache", "spirv"))
                env_lines.append("  %d shader(s)" % count_spv)
        env_lines.append("python     %s" % (sys.version.split()[0] if public_mode else sys.version.replace("\n", " ")))
        env_lines.append("platform   %s" % sys.platform)
    section(out_dir, "environment.txt", env_lines)

    if not public_mode:
        (Path(out_dir) / "run.log").write_bytes(Path(log).read_bytes())

    if public_mode:
        readme = """Rendering report (public / redacted), %s
%s

vuids.txt          VUID counts only (raw log lines omitted in public mode)
features.txt       structured GPU / driver / Vulkan capability summary (paths redacted)
device-lost.txt    structured fault counts and error codes (empty is good)
environment.txt    sanitized settings, triage flags (mod count only), and build version
frame-times.csv    one line per presented frame (when generated)

Raw logs (run.log), mod folder names, full local paths, and crash dumps (xc2_boot_*.txt)
are omitted by default. Use --full --no-zip locally if you want to inspect and redact them
by hand before sharing.

%s
""" % (stamp, validation, PRIVACY_NOTICE)
    else:
        readme = """Rendering report (FULL / UNREDACTED), %s
%s

run.log            the whole log of one run
vuids.txt          every VUID by count, then the first 20 in full
features.txt       the capability lines the driver reported
device-lost.txt    anything that says the device went away (empty is good)
environment.txt    live settings when available, omitted for historical logs
frame-times.csv    one line per presented frame (when generated)
xc2_boot_*.txt     freeze / crash / device-lost dumps from the run (when generated)

WARNING: This FULL report contains raw logs, local paths, configs, and/or fault dumps.
%s
""" % (stamp, validation, PRIVACY_NOTICE)
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(readme)

    if args.no_zip:
        print("report folder: %s" % out_dir)
        print(PRIVACY_NOTICE)
        return
    zip_path = out_dir + ".zip"
    with zipfile.ZipFile(zip_path, "x", zipfile.ZIP_DEFLATED) as z:
        for name in os.listdir(out_dir):
            z.write(os.path.join(out_dir, name), name)
    print("report zip: %s" % zip_path)
    print(PRIVACY_NOTICE)


if __name__ == "__main__":
    main()