"""Exercise report creation without launching a game."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(report, "ROOT", tmp.name))
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("XC2_REPORT_INPUTS", None)
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        (self.root / "xc2_boot.exe").touch()
        self.reports = self.root / "work/reports"
        self.reports.mkdir(parents=True)
        (self.reports / "frame-times.csv").write_text("stale")
        (self.root / "xc2_boot_crash.txt").write_text("unrelated")
        (self.root / "launch.env").write_text("NXRT_XC2_FPS=60\nNXRT_LOG=stale")
        self.calls = []

    def intercept(self, argv, cwd, env):
        self.assertEqual(cwd, str(self.root))
        self.assertEqual(argv[argv.index("--log")+1], env["NXRT_LOG"])
        self.assertEqual(argv[argv.index("--link")+1], "host")
        Path(env["NXRT_LOG"]).write_text("fresh")
        self.calls.append((Path(argv[argv.index("--exefs")+1]), env))
        return Mock(poll=lambda: 0)

    def collect(self, *args):
        before = set(self.reports.glob("*.zip"))
        with patch.object(sys, "argv", ["report.py", *args]), patch.object(report.subprocess, "Popen", self.intercept):
            report.main()
        archive, = set(self.reports.glob("*.zip")) - before
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn("xc2_boot_crash.txt", z.namelist())
            return {name: z.read(name) for name in z.namelist()}

    def test_cli(self):
        patched = self.root / "build/exefs-patched"
        patched.mkdir(parents=True)
        (patched / "main").touch()
        self.assertEqual(report.standalone_inputs()[0], str(self.root / "exefs"))
        (patched / "m3_state.json").touch()
        for fps, rate, hz in [(0,0,30), (30,0,30), (60,60,60), (90,90,90), (120,120,120), (240,240,240), (241,60,60)]:
            (self.root / "nxrt.ini").write_text(f'[XC2]\nfps = {fps} ; hi\n[system]\nlanguage="ja"')
            files = self.collect("--no-validation")
            self.assertNotIn("run.log", files)
            self.assertNotIn("frame-times.csv", files)
            exefs, env = self.calls[-1]
            self.assertEqual(exefs, patched)
            self.assertEqual(env["NXRT_SYSTEM_LANGUAGE"], "ja")
            self.assertEqual((env["NXRT_XC2_FPS"], env["NXRT_NVN_PRESENT_INTERVAL_HZ"]), (str(rate), str(hz)))
        self.assertEqual(len({env["NXRT_NVN_FRAME_CSV"] for _, env in self.calls}), len(self.calls))

    def test_launcher(self):
        os.environ["XC2_REPORT_INPUTS"] = json.dumps(["chosen", {"NXRT_XC2_FPS":"90", "NXRT_NVN_PRESENT_INTERVAL_HZ":"90"}])
        original = self.intercept

        def with_csv(argv, cwd, env):
            Path(env["NXRT_NVN_FRAME_CSV"]).write_bytes(b"current\n")
            return original(argv, cwd, env)

        self.intercept = with_csv
        self.assertEqual(self.collect()["frame-times.csv"], b"current\n")
        self.assertEqual(self.calls[0][0], Path("chosen"))
        self.assertNotIn("XC2_REPORT_INPUTS", self.calls[0][1])

    def test_interrupted_frame_csv(self):
        path = self.root / "this-run.csv"
        rows = b"present,start_ms,end_ms,wait_ms,game_fps\r\n1,1.000,2.000,0.000,60.00\r\n"
        path.write_bytes(rows + b"2,3.000,4.000,0.00")
        self.assertIn("unfinished", report.finish_frame_csv(path))
        self.assertEqual(path.read_bytes(), rows)
        self.assertEqual(report.finish_frame_csv(path), "")
        path.write_bytes(b"")
        self.assertTrue(report.finish_frame_csv(path))
        self.assertFalse(path.exists())

    def test_movie_startup(self):
        log = self.root / "movie.log"
        request = self.root / "dump_threads.123"
        watch = report.MovieStartup()
        log.write_bytes(b"[ 68.609 I t1] vcodec: decoder 1 started\n[ 80.100 I t2] hitch: 60 fps")
        watch.poll(log, request)
        self.assertFalse(request.exists())
        with log.open("ab") as f:
            f.write(b"\n")
        watch.poll(log, request)
        self.assertTrue(request.exists())
        request.unlink()
        for sec in (81, 86, 100):
            with log.open("ab") as f:
                f.write(("[ %d.000 I t2] hitch: 60 fps\n" % sec).encode())
            watch.poll(log, request)
            self.assertEqual(request.exists(), sec == 86)
            request.unlink(missing_ok=True)

    def test_movie_requests_only_own_pid(self):
        os.environ["XC2_REPORT_INPUTS"] = json.dumps(["chosen", {"NXRT_XC2_FPS":"60", "NXRT_NVN_PRESENT_INTERVAL_HZ":"60"}])
        request = self.root / "dump_threads.123"
        unrelated = self.root / "dump_threads.456"
        unrelated.write_bytes(b"keep")
        def launch(argv, cwd, env):
            Path(env["NXRT_LOG"]).write_text("[ 68.610 I t1] vcodec: decoder 1 started\n[ 90.1 I t2] hitch: 60 fps\n")
            proc = Mock(pid=123)
            proc.poll.side_effect = [None, 0, 0]
            return proc
        self.intercept = launch
        with patch.object(report.time, "sleep", side_effect=lambda _: self.assertTrue(request.exists())):
            files = self.collect()
        self.assertIn(b"No first input logged", files["environment.txt"])
        self.assertFalse(request.exists())
        self.assertEqual(unrelated.read_bytes(), b"keep")

    def test_movie_no_false_alarm(self):
        for event in ("first input", "stopped", "finalized", ": submit 400 bytes"):
            watch = report.MovieStartup()
            watch.feed("[ 1.2 I t1] vcodec: decoder 1 started")
            watch.feed("[ 1.3 I t1] vcodec: decoder 1" + ("" if event.startswith(":") else " ") + event)
            watch.feed("[ 55.0 I t2] hitch: 60 fps")
            self.assertFalse(watch.overdue())

    def test_validation_status(self):
        log = self.root / "validation.log"
        for text, status in [
            ("gfx: device ready: GPU, validation on, headless", b"validation active."),
            ("gfx: device ready: GPU, validation off, window", b"validation inactive."),
            ("VK_LAYER_KHRONOS_validation is not installed\ngfx: device ready: GPU, validation off, window",
             b"requested but layer missing"),
            ("NXRT_GFX_VALIDATION=1", b"validation status unknown"),
        ]:
            with self.subTest(status=status):
                log.write_text(text, encoding="utf-8")
                files = self.collect("--from-log", str(log))
                for name in ("README.txt", "vuids.txt"):
                    self.assertIn(status, files[name])

    def test_historical(self):
        old = self.root / "old.log"
        old.write_bytes(b"old")
        (self.root / "nxrt.ini").write_text("unrelated")
        files = self.collect("--from-log", str(old))
        self.assertNotIn("run.log", files)
        self.assertNotIn(b"unrelated", files["environment.txt"])
        self.assertNotIn("frame-times.csv", files)
        self.assertFalse(self.calls)
        full_files = self.collect("--from-log", str(old), "--full")
        self.assertEqual(full_files["run.log"], b"old")
        with self.assertRaises(SystemExit):
            self.collect("--from-log", str(self.root / "missing.log"))

    def test_public_report_redacts_all_planted_markers_and_keeps_diagnostics(self):
        """PRIV-01 regression: planted markers across log, driver summary, INI, mod names, and crash dump must not leak."""
        (self.root / "PAYLOAD-VERSION").write_text("0.6.1", encoding="utf-8")
        (self.root / "mods" / "SECRET_MOD_ALPHA").mkdir(parents=True)
        (self.root / "mods" / "SECRET_MOD_BETA").mkdir(parents=True)
        fake_home = "C:" + "\\Users" + "\\QA_FIXTURE"
        (self.root / "nxrt.ini").write_text(
            "[XC2]\n"
            "fps = 60 ; SECRET_INI_COMMENT\n"
            f"custom_dump_dir = {fake_home}\\SECRET_INI_PATH\n"
            "custom_note = SECRET_INI_VALUE\n"
            "[system]\n"
            "language = \"zh-Hans\"\n",
            encoding="utf-8",
        )
        (self.root / "controls.ini").write_text(
            "# SECRET_CONTROLS_COMMENT\n"
            "[pad]\n"
            "confirm = Pad_A\n"
            "profile_path = D:\\Secret\\SECRET_CONTROLS_PATH\n",
            encoding="utf-8",
        )

        def launch_with_markers(argv, cwd, env):
            log_text = "\n".join([
                "[ 0.001 I t1] runtime: nxrt starting (ABI version 3)",
                f"[ 0.100 I t1] fs: RomFS from {fake_home}\\SECRET_LOG_PATH",
                "[ 0.200 I t1] gfx: device ready: AMD Radeon RX 6800 XT (driver 26.10.1), queue family 0, validation on, window surface",
                f"[ 0.201 I t1] gfx: device ready: {fake_home}\\ SECRET_DRIVER_FIXTURE",
                "[ 0.202 I t1] gfx: features: geometry 1 float64 1 SECRET_FEATURE_MARKER",
                f"[ 0.300 E t1] Validation Error: [ VUID-vkCmdDraw-None-08600 ] {fake_home}\\SECRET_VUID_MARKER",
                f"[ 0.400 E t1] gfx: vkQueueSubmit2 failed: VK_ERROR_DEVICE_LOST in {fake_home}\\SECRET_FAULT_MARKER",
            ]) + "\n"
            Path(env["NXRT_LOG"]).write_text(log_text, encoding="utf-8")
            (self.root / "xc2_boot_freeze.txt").write_text("SECRET_DUMP_MARKER guest_mem=0xdeadbeef", encoding="utf-8")
            return Mock(poll=lambda: 0)

        self.intercept = launch_with_markers
        files = self.collect()

        planted = (
            "QA_FIXTURE",
            "SECRET_MOD_ALPHA",
            "SECRET_MOD_BETA",
            "SECRET_INI_COMMENT",
            "SECRET_INI_PATH",
            "SECRET_INI_VALUE",
            "SECRET_CONTROLS_COMMENT",
            "SECRET_CONTROLS_PATH",
            "SECRET_LOG_PATH",
            "SECRET_DRIVER_FIXTURE",
            "SECRET_FEATURE_MARKER",
            "SECRET_VUID_MARKER",
            "SECRET_FAULT_MARKER",
            "SECRET_DUMP_MARKER",
        )
        self.assertNotIn("run.log", files)
        self.assertNotIn("xc2_boot_freeze.txt", files)
        for member_name, blob in files.items():
            text = blob.decode("utf-8", errors="replace")
            for marker in planted:
                self.assertNotIn(marker, member_name, f"leaked {marker} in member name {member_name}")
                self.assertNotIn(marker, text, f"leaked {marker} in {member_name}:\n{text}")

        # Verify essential diagnostic fields are preserved
        env_txt = files["environment.txt"].decode("utf-8")
        feat_txt = files["features.txt"].decode("utf-8")
        vuid_txt = files["vuids.txt"].decode("utf-8")
        lost_txt = files["device-lost.txt"].decode("utf-8")
        self.assertIn("0.6.1", env_txt)
        self.assertIn("2 mod folder(s) present", env_txt)
        self.assertIn("fps = 60", env_txt)
        self.assertIn("language = zh-Hans", env_txt)
        self.assertIn("confirm = Pad_A", env_txt)
        self.assertIn("AMD Radeon RX 6800 XT", feat_txt)
        self.assertIn("driver 26.10.1", feat_txt)
        self.assertIn("geometry 1 float64 1", feat_txt)
        self.assertIn("VUID-vkCmdDraw-None-08600", vuid_txt)
        self.assertIn("VK_ERROR_DEVICE_LOST", lost_txt)
        self.assertIn("vkQueueSubmit2 failed", lost_txt)

    def test_from_log_redacts_audit_repro_fixture(self):
        """Exact audit repro: --from-log with a Windows user-profile path and trailing secret token."""
        fixture = self.root / "audit.log"
        fake_home = "C:" + "\\Users" + "\\QA_FIXTURE"
        fixture.write_text(f"gfx: device ready: {fake_home}\\ SECRET_FIXTURE\n", encoding="utf-8")
        files = self.collect("--from-log", str(fixture))
        self.assertNotIn("run.log", files)
        for name, blob in files.items():
            text = blob.decode("utf-8", errors="replace")
            self.assertNotIn("QA_FIXTURE", text, name)
            self.assertNotIn("SECRET_FIXTURE", text, name)
