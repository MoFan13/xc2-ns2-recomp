"""Shared path normalization and forbidden-content rules for both repo CI and release payload gates."""

GAME_EXTENSIONS = (
    ".nsp", ".xci", ".nca", ".nup", ".ard", ".arh", ".nro", ".nso",
    ".spv", ".kef", ".kips", ".keys", ".pack", ".sav",
)

PAYLOAD_EXTRA_FORBIDDEN_EXTENSIONS = (
    ".pyc", ".ilk", ".dmp",
)

PRIVATE_MARKER_FILENAMES = frozenset({
    "private-do-not-distribute.txt",
})

EXEFS_MODULE_NAMES = frozenset({
    "main", "sdk", "subsdk0", "subsdk1", "subsdk2", "subsdk3", "rtld",
})

FORBIDDEN_ANY_DEPTH_DIRS = frozenset({
    "romfs", "exefs", "shader_cache", "nup_dump",
})

FORBIDDEN_PAYLOAD_TOP_DIRS = frozenset({
    "app", "work", "save", "game",
})

FORBIDDEN_PAYLOAD_PREFIXES = (
    ("docs", "internal"),
    ("xc2", "game"),
    ("xc2", "build"),
)

FORBIDDEN_PAYLOAD_FILENAMES = frozenset({
    "main.npdm",
    "xc2_boot.exe",
    "xc2_boot.names",
    "setup_state.tsv",
    "setup.log",
    "nxrt.ini",
    "nxrt.log",
    "private-do-not-distribute.txt",
})


def normalize_rel_path(raw_path, *, reject_backslash=False):
    """Normalize a relative archive/tree path to forward-slash lowercase segments."""
    if not raw_path:
        raise ValueError("empty path")
    if reject_backslash and "\\" in raw_path:
        raise ValueError("backslash in path: " + raw_path)
    norm = raw_path.replace("\\", "/")
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        raise ValueError("absolute path not allowed: " + raw_path)
    parts = [p for p in norm.split("/") if p]
    if any(p == ".." for p in parts):
        raise ValueError("path traversal not allowed: " + raw_path)
    return "/".join(parts), [p.lower() for p in parts]


def find_payload_violation(raw_path, *, reject_backslash=False):
    """Return a reason string if raw_path violates release-payload rules, or None if allowed."""
    try:
        _norm, parts = normalize_rel_path(raw_path, reject_backslash=reject_backslash)
    except ValueError as exc:
        return str(exc)
    if not parts:
        return None
    leaf = parts[-1]
    if parts[0] in FORBIDDEN_PAYLOAD_TOP_DIRS:
        return f"forbidden top-level directory '{parts[0]}'"
    if tuple(parts[:2]) in FORBIDDEN_PAYLOAD_PREFIXES:
        return f"forbidden path prefix '{parts[0]}/{parts[1]}'"
    for seg in parts[:-1]:
        if seg in FORBIDDEN_ANY_DEPTH_DIRS:
            return f"forbidden directory segment '{seg}'"
    if leaf in FORBIDDEN_ANY_DEPTH_DIRS:
        return f"forbidden directory '{leaf}'"
    if leaf in FORBIDDEN_PAYLOAD_FILENAMES:
        return f"forbidden filename '{leaf}'"
    for ext in GAME_EXTENSIONS + PAYLOAD_EXTRA_FORBIDDEN_EXTENSIONS:
        if leaf.endswith(ext):
            return f"forbidden extension '{ext}'"
    return None
