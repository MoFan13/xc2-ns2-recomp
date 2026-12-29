"""Verify an embedded Python tree or compare a final archive with the verified tree."""
import argparse
import base64
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from payload_rules import find_payload_violation


def check_environment():
    import capstone
    import lz4.block
    import numpy
    import PIL
    import PIL.Image
    import zstandard
    import nxrecomp  # noqa: F401

    if sys.version_info[:3] != (3, 13, 17) or sys.maxsize <= 2**32:
        raise ValueError("expected 64-bit Python 3.13.17")
    site = Path(sys.executable).parent / "Lib/site-packages"
    lock = json.loads(Path(__file__).with_name("python-lock.json").read_text())
    for name, module in (
        ("capstone", capstone),
        ("lz4", lz4),
        ("zstandard", zstandard),
        ("pillow", PIL),
        ("numpy", numpy),
    ):
        version = lock[name]["version"]
        runtime = lock[name].get("runtime", version)
        records = list(site.glob(name + "-*.dist-info"))
        if records != [site / f"{name}-{version}.dist-info"] or module.__version__ != runtime:
            raise ValueError(f"{name}: expected one distribution at {version} and runtime version {runtime}, got {records} / {module.__version__}")
        if importlib.metadata.version(name) != version:
            raise ValueError(f"{name}: wrong metadata version")
        with (records[0] / "RECORD").open(encoding="utf-8", newline="") as f:
            checked = set()
            for rel, digest, size in csv.reader(f):
                path = site / rel
                if path == records[0] / "RECORD" and not digest:
                    continue
                data = path.read_bytes()
                actual = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
                if digest != "sha256=" + actual or int(size) != len(data):
                    raise ValueError("RECORD mismatch: " + rel)
                checked.add(path)
            if Path(module.__file__) not in checked:
                raise ValueError(f"{name}: incomplete RECORD")
    sample = b"package smoke test"
    for codec in (lz4.block, zstandard):
        if codec.decompress(codec.compress(sample)) != sample:
            raise ValueError(f"{codec.__name__}: round trip failed")
    arr = numpy.zeros((4, 4, 4), dtype=numpy.uint8)
    if PIL.Image.fromarray(arr).size != (4, 4):
        raise ValueError("pillow/numpy smoke test failed")


REQUIRED_LICENSES = (
    "licenses/LICENSE",
    "licenses/THIRD_PARTY_NOTICES.md",
    "licenses/BUNDLED_TOOLS.txt",
    "licenses/OFL-1.1.txt",
    "licenses/LICENSE.nxnative.MIT",
    "licenses/LICENSE.miniz.MIT",
    "licenses/LICENSE.Ryubing.MIT",
    "licenses/COPYING.dav1d",
    "licenses/COPYING.libvorbis",
    "licenses/COPYING.libogg",
    "licenses/COPYING.libvpx",
    "licenses/LICENSE.imgui.txt",
    "licenses/LICENSE.xc3_lib.MIT",
    "licenses/LICENSE.sdl3.txt",
    "licenses/LICENSE.vma.txt",
    "licenses/LICENSE.volk.txt",
    "licenses/LICENSE.zstd.txt",
    "licenses/LICENSE.glam.MIT",
    "licenses/LICENSE.amd_ffx_api.txt",
    "licenses/LICENSE.amd_ffx_api_fg.txt",
    "licenses/LICENSE.ffx_fsr1.txt",
    "licenses/LICENSE.nvidia_nis.txt",
    "licenses/LICENSE.nvidia_streamline.txt",
)


def _sha256_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest().lower()


def check_tree(root, version, allow_no_ffmpeg=False):
    for rel in ("tools/report.py", "tools/pbr/workbench_server.py", "engine/xc2_setup.py", "xc2-launcher.exe", "runtime/xc2_rt.dll"):
        if not (root / rel).is_file():
            raise ValueError("missing: " + rel)
    for rel in REQUIRED_LICENSES:
        p = root / rel
        if not p.is_file() or p.stat().st_size == 0:
            raise ValueError("missing or empty license: " + rel)
    actual = (root / "PAYLOAD-VERSION").read_text().strip()
    if actual != version:
        raise ValueError(f"PAYLOAD-VERSION {actual}, expected {version}")
    readme_text = ""
    for name in ("RELEASE-NOTES.md", "WHATSNEW.txt", "README.txt"):
        text = (root / name).read_text(encoding="utf-8-sig")
        if name == "README.txt":
            readme_text = text
        header = text.splitlines()[0] if name != "README.txt" else next(
            (line for line in text.splitlines() if line.startswith("Release ")), "")
        if not re.search(r"(?<![\w.])v?" + re.escape(version) + r"(?=\s|$)", header):
            raise ValueError(f"{name}: expected {version}")
    for pattern in ("XC2-package-dist-{}.zip", "xc2-launcher-{}-src.zip"):
        if pattern.format(version) not in readme_text:
            raise ValueError("README.txt: missing " + pattern.format(version))
    ff_lock = json.loads(Path(__file__).with_name("ffmpeg-lock.json").read_text(encoding="utf-8"))
    if not allow_no_ffmpeg:
        if ff_lock["source_zip"] not in readme_text:
            raise ValueError("README.txt: missing " + ff_lock["source_zip"])
        expected_ff = {k.lower(): v.lower() for k, v in ff_lock["runtime_dlls"].items()}
        for name, want_hash in ff_lock["runtime_dlls"].items():
            dll_path = root / "runtime" / name
            if not dll_path.is_file():
                raise ValueError("missing FFmpeg DLL: runtime/" + name)
            got_hash = _sha256_file(dll_path)
            if got_hash != want_hash.lower():
                raise ValueError(f"FFmpeg DLL hash mismatch for runtime/{name}: {got_hash} != {want_hash}")
        for old_name in ff_lock.get("obsolete_dlls", ()):
            if (root / "runtime" / old_name).exists():
                raise ValueError("obsolete FFmpeg DLL present: runtime/" + old_name)
        for dll_path in (root / "runtime").glob("*.dll"):
            low = dll_path.name.lower()
            if (low.startswith("av") or low.startswith("sw")) and low not in expected_ff:
                raise ValueError("unexpected FFmpeg DLL: runtime/" + dll_path.name)
        for rel, want_hash in ff_lock["licenses"].items():
            if rel == "LICENSE.txt":
                dst = root / "licenses" / "FFMPEG-LICENSE.txt"
            elif rel == "NOTICE.txt":
                dst = root / "licenses" / "FFMPEG-NOTICE.txt"
            else:
                dst = root / "licenses" / "ffmpeg" / Path(rel).name
            if not dst.is_file():
                raise ValueError("missing FFmpeg license: " + dst.relative_to(root).as_posix())
            got_hash = _sha256_file(dst)
            if got_hash != want_hash.lower():
                raise ValueError(f"FFmpeg license hash mismatch for {dst.relative_to(root).as_posix()}: {got_hash} != {want_hash}")
    seen_lower = set()
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        violation = find_payload_violation(rel)
        if violation:
            raise ValueError(f"unexpected payload entry ({violation}): {rel}")
        low = rel.lower()
        if low in seen_lower:
            raise ValueError("case-colliding payload entry: " + rel)
        seen_lower.add(low)


def check_archive(root, archive):
    pending = {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}
    seen_lower = set()
    present_files = {}
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            raw_name = entry.filename
            if "\\" in raw_name:
                raise ValueError("backslash in ZIP entry: " + raw_name)
            norm = raw_name.rstrip("/")
            violation = find_payload_violation(norm, reject_backslash=True)
            if violation:
                raise ValueError(f"forbidden ZIP entry ({violation}): {raw_name}")
            low = norm.lower()
            if entry.is_dir():
                if not (root / norm).is_dir():
                    raise ValueError("unexpected ZIP directory: " + raw_name)
                continue
            if low in seen_lower:
                raise ValueError("duplicate or case-colliding ZIP entry: " + raw_name)
            seen_lower.add(low)
            present_files[norm] = entry.file_size
            path = pending.pop(raw_name, None)
            if path is None:
                raise ValueError("unexpected or duplicate ZIP entry: " + raw_name)
            with path.open("rb") as src, z.open(entry) as packed:
                if hashlib.file_digest(src, "sha256").digest() != hashlib.file_digest(packed, "sha256").digest():
                    raise ValueError("ZIP mismatch: " + raw_name)
    for req_lic in REQUIRED_LICENSES:
        if present_files.get(req_lic, 0) <= 0:
            raise ValueError("missing or empty license in ZIP: " + req_lic)
    if pending:
        raise ValueError("missing ZIP entry: " + next(iter(pending)))
    with archive.open("rb") as f:
        print("SHA256", hashlib.file_digest(f, "sha256").hexdigest(), archive.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--allow-no-ffmpeg", action="store_true")
    args = parser.parse_args()
    check_environment()
    if args.root:
        check_tree(args.root, args.version, allow_no_ffmpeg=args.allow_no_ffmpeg)
        if args.archive:
            check_archive(args.root, args.archive)
