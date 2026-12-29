"""Run release gates on synthetic data, with one fault per case."""
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "build"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "setup"))
import verify_payload
from verify_payload import REQUIRED_LICENSES, check_archive, check_tree
import xc2_setup


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "dist"
        self.archive = Path(tmp.name) / "package.zip"
        for name, text in {
            "PAYLOAD-VERSION": "0.4.0", "WHATSNEW.txt": "v0.4.0",
            "RELEASE-NOTES.md": "# XC2 v0.4.0",
            "README.txt": "Release 0.4.0\nXC2-package-dist-0.4.0.zip\nxc2-launcher-0.4.0-src.zip\nXC2-FFmpeg-01-source.zip",
            "tools/report.py": "report", "tools/pbr/workbench_server.py": "workbench",
            "engine/xc2_setup.py": "setup",
            "xc2-launcher.exe": "launcher", "runtime/xc2_rt.dll": "runtime",
        }.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        for rel in REQUIRED_LICENSES:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("license text for " + rel)
        check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)

    def _populate_synthetic_ffmpeg(self):
        dll_bytes = {
            "avcodec-63.dll": b"lgpl-avcodec-63",
            "avutil-61.dll": b"lgpl-avutil-61",
            "swresample-7.dll": b"lgpl-swresample-7",
        }
        lic_bytes = {
            "LICENSE.txt": b"GNU LESSER GENERAL PUBLIC LICENSE Version 2.1",
            "NOTICE.txt": b"FFmpeg LGPL notice",
            "licenses/Vulkan-Apache-2.0.txt": b"Apache-2.0",
        }
        for name, data in dll_bytes.items():
            p = self.root / "runtime" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        (self.root / "licenses" / "FFMPEG-LICENSE.txt").write_bytes(lic_bytes["LICENSE.txt"])
        (self.root / "licenses" / "FFMPEG-NOTICE.txt").write_bytes(lic_bytes["NOTICE.txt"])
        ff_dir = self.root / "licenses" / "ffmpeg"
        ff_dir.mkdir(parents=True, exist_ok=True)
        (ff_dir / "Vulkan-Apache-2.0.txt").write_bytes(lic_bytes["licenses/Vulkan-Apache-2.0.txt"])
        return {
            "build": "XC2-FFmpeg-LGPL-7ddf7bc8-01",
            "source_zip": "XC2-FFmpeg-01-source.zip",
            "runtime_dlls": {k: _sha256_bytes(v) for k, v in dll_bytes.items()},
            "obsolete_dlls": ["avformat-63.dll", "swscale-10.dll"],
            "licenses": {k: _sha256_bytes(v) for k, v in lic_bytes.items()},
        }

    def test_mismatches(self):
        for name, value in [("PAYLOAD-VERSION", "0.0.1"), ("PAYLOAD-VERSION", "0.4.01"),
                            ("RELEASE-NOTES.md", "v0.4.01"), ("README.txt", "Release 0.4.0")]:
            path = self.root / name
            original = path.read_bytes()
            path.write_text(value)
            with self.assertRaisesRegex(ValueError, name):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)
            path.write_bytes(original)

    def test_missing_tool(self):
        (self.root / "tools/report.py").unlink()
        with self.assertRaisesRegex(ValueError, "report.py"):
            check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)

    def test_missing_required_license(self):
        for rel in ("licenses/LICENSE.nxnative.MIT", "licenses/COPYING.libvpx", "licenses/LICENSE.imgui.txt"):
            p = self.root / rel
            original = p.read_bytes()
            p.unlink()
            with self.assertRaisesRegex(ValueError, "missing or empty license"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)
            p.write_bytes(original)

    def test_ffmpeg_positive_and_negative_gates(self):
        lock_data = self._populate_synthetic_ffmpeg()
        lock_path = self.root.parent / "ffmpeg-lock.json"
        lock_path.write_text(json.dumps(lock_data), encoding="utf-8")

        orig_read = Path.read_text

        def patched_read(p, *args, **kwargs):
            if p.name == "ffmpeg-lock.json":
                return orig_read(lock_path, *args, **kwargs)
            return orig_read(p, *args, **kwargs)

        with mock.patch.object(Path, "read_text", patched_read):
            check_tree(self.root, "0.4.0", allow_no_ffmpeg=False)

            # 1. Missing one of the 3 DLLs
            swr = self.root / "runtime" / "swresample-7.dll"
            orig_swr = swr.read_bytes()
            swr.unlink()
            with self.assertRaisesRegex(ValueError, "missing FFmpeg DLL"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=False)
            swr.write_bytes(orig_swr)

            # 2. Same-named wrong-hash DLL (e.g. old GPL avcodec-63.dll)
            avc = self.root / "runtime" / "avcodec-63.dll"
            orig_avc = avc.read_bytes()
            avc.write_bytes(b"old-btbn-gpl-avcodec-63")
            with self.assertRaisesRegex(ValueError, "FFmpeg DLL hash mismatch"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=False)
            avc.write_bytes(orig_avc)

            # 3. Obsolete 5-DLL leftovers mixed into runtime/
            for old_name in ("avformat-63.dll", "swscale-10.dll"):
                old_p = self.root / "runtime" / old_name
                old_p.write_bytes(b"stale-gpl-dll")
                with self.assertRaisesRegex(ValueError, "obsolete FFmpeg DLL"):
                    check_tree(self.root, "0.4.0", allow_no_ffmpeg=False)
                old_p.unlink()

            # 4. Tampered FFMPEG-LICENSE.txt (e.g. old GPLv3 text)
            ff_lic = self.root / "licenses" / "FFMPEG-LICENSE.txt"
            orig_lic = ff_lic.read_bytes()
            ff_lic.write_bytes(b"GNU GENERAL PUBLIC LICENSE Version 3")
            with self.assertRaisesRegex(ValueError, "FFmpeg license hash mismatch"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=False)
            ff_lic.write_bytes(orig_lic)

    def test_bytecode(self):
        (self.root / "tools/test.pyc").touch()
        with self.assertRaisesRegex(ValueError, "pyc"):
            check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)

    def test_forbidden_game_extensions_and_case_variants(self):
        """DIST-02 regression: all forbidden game/key/cache extensions (including uppercase) must be rejected."""
        for name in (
            "test.nso", "test.spv", "test.keys", "test.pack", "test.ard", "test.arh",
            "test.nro", "test.nca", "test.nup", "test.xci", "test.nsp", "test.kef",
            "test.kips", "test.sav", "tools/TEST.KEYS", "tools/SUB/DUMP.NSP",
        ):
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "forbidden extension"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)
            p.unlink()

    def test_nested_forbidden_dirs_and_private_marker(self):
        """DIST-01/02 regression: nested romfs/exefs/shader_cache and PRIVATE-DO-NOT-DISTRIBUTE.txt must be rejected."""
        for rel in (
            "tools/romfs/fake",
            "tools/sub/exefs/main",
            "extra/shader_cache/foo.txt",
            "PRIVATE-DO-NOT-DISTRIBUTE.txt",
            "tools/private-do-not-distribute.txt",
            "tools/main.npdm",
        ):
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("forbidden")
            with self.assertRaisesRegex(ValueError, "unexpected payload entry"):
                check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)
            p.unlink()
            # clean up empty forbidden directory if created
            for parent in p.parents:
                if parent == self.root:
                    break
                if parent.exists() and not any(parent.iterdir()):
                    parent.rmdir()

    def test_legitimate_toolchain_files_pass(self):
        """Positive control: legitimate bundled toolchain artifacts remain allowed."""
        extras = (
            "tools/spirv_harness/Ryujinx.Graphics.Shader.dll",
            "tools/cxxfilt/llvm-cxxfilt.exe",
            "runtime/xc2_rt.map",
            "fonts/SourceHanSansSC-Regular.otf",
        )
        for rel in extras:
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"ok")
        check_tree(self.root, "0.4.0", allow_no_ffmpeg=True)

    def test_final_zip(self):
        with zipfile.ZipFile(self.archive, "w") as z:
            for path in self.root.rglob("*"):
                if path.is_file():
                    z.write(path, path.relative_to(self.root).as_posix())
        check_archive(self.root, self.archive)

        # Backslash path must be rejected by shared payload rules
        self.assertIsNotNone(verify_payload.find_payload_violation(r"tools\report.py", reject_backslash=True))
        self.assertIsNotNone(verify_payload.find_payload_violation(r"tools\romfs\fake"))

        # ZIP missing required licenses must be rejected independently
        bad_lic = self.root.parent / "bad-lic.zip"
        with zipfile.ZipFile(bad_lic, "w") as z:
            z.writestr("tools/report.py", "report")
        with self.assertRaisesRegex(ValueError, "missing or empty license in ZIP"):
            check_archive(self.root, bad_lic)

        # Case-colliding duplicate entry in ZIP must be rejected
        bad_dup = self.root.parent / "bad-dup.zip"
        with zipfile.ZipFile(bad_dup, "w") as z:
            z.writestr("tools/report.py", "report")
            z.writestr("tools/REPORT.PY", "report")
        with self.assertRaisesRegex(ValueError, "duplicate or case-colliding"):
            check_archive(self.root, bad_dup)

        # Private marker smuggled directly into ZIP must be rejected
        bad_priv = self.root.parent / "bad-priv.zip"
        with zipfile.ZipFile(bad_priv, "w") as z:
            z.writestr("PRIVATE-DO-NOT-DISTRIBUTE.txt", "private")
        with self.assertRaisesRegex(ValueError, "forbidden ZIP entry"):
            check_archive(self.root, bad_priv)

        # Content tampered after zip creation must be rejected
        (self.root / "tools/report.py").write_text("change")
        with self.assertRaisesRegex(ValueError, "ZIP mismatch"):
            check_archive(self.root, self.archive)

    def test_setup_copy_runtime_dlls_upgrades_five_to_three_and_preserves_user_dlls(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        rt_dir = base / "app" / "runtime"
        install = base / "install"
        rt_dir.mkdir(parents=True)
        install.mkdir(parents=True)

        # Previous 5-DLL install + player-added DLL
        old_shipped = [
            "xc2_rt.dll",
            "avcodec-63.dll",
            "avformat-63.dll",
            "avutil-61.dll",
            "swresample-7.dll",
            "swscale-10.dll",
        ]
        for name in old_shipped:
            (install / name).write_bytes(b"old-" + name.encode())
        (install / "player_reshade.dll").write_bytes(b"user-mod")

        # New 3-DLL LGPL runtime
        new_shipped = {
            "xc2_rt.dll": b"new-xc2-rt",
            "avcodec-63.dll": b"new-lgpl-avcodec",
            "avutil-61.dll": b"new-lgpl-avutil",
            "swresample-7.dll": b"new-lgpl-swresample",
        }
        for name, data in new_shipped.items():
            (rt_dir / name).write_bytes(data)

        class _DummyRunner:
            dry = False
            logs = []
            def log(self, msg):
                self.logs.append(msg)

        xc2_setup.copy_runtime_dlls(_DummyRunner(), rt_dir, install, prev_dlls=old_shipped)

        for name, data in new_shipped.items():
            self.assertEqual((install / name).read_bytes(), data)
        self.assertFalse((install / "avformat-63.dll").exists())
        self.assertFalse((install / "swscale-10.dll").exists())
        self.assertEqual((install / "player_reshade.dll").read_bytes(), b"user-mod")
