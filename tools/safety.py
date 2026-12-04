"""
Safety guards and path validation for Jarvis system tools.
Author: Abhijit (System & Automation Engineer)
"""

import os
from pathlib import Path
import stat
from typing import IO, Any, List, Optional


# Forbidden system root prefixes on Windows (case-normalized)
_BLOCKED_DIRECTORIES: List[str] = [
    r"c:\windows",
    r"c:\program files",
    r"c:\program files (x86)",
    r"c:\programdata",
]

# Add platform-specific environment paths dynamically
for _env_key in ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
    _val = os.environ.get(_env_key)
    if _val:
        _BLOCKED_DIRECTORIES.append(os.path.normcase(os.path.abspath(_val)))

# Designated project root directory (default: repo root)
_DEFAULT_PROJECT_DIR = str(Path(__file__).resolve().parent.parent)
_custom_project_dir: Optional[str] = None


def set_designated_project_dir(path: Optional[str]) -> None:
    """Sets or clears an explicit designated project directory for safe code inspection.

    Args:
        path: Absolute or relative directory path to designate, or None to reset.
    """
    global _custom_project_dir
    _custom_project_dir = os.path.realpath(path) if path else None


def get_designated_project_dir() -> str:
    """Returns the designated project directory (from custom setting, env vars, or repo root).

    Returns:
        str: Absolute path to the designated project directory.
    """
    if _custom_project_dir:
        return _custom_project_dir
    env_dir = os.environ.get("JARVIS_PROJECT_DIR") or os.environ.get("PROJECT_ROOT")
    if env_dir:
        return os.path.realpath(env_dir)
    return os.path.realpath(_DEFAULT_PROJECT_DIR)


def is_path_safe(path: str) -> bool:
    """Validates whether a given file or directory path is safe for access.

    Enforces security isolation:
    - Resolves symlinks and relative traversals ('..') using os.path.realpath.
    - Explicitly blocks sensitive Windows system paths (C:\\Windows, C:\\Program Files, etc.).
    - Detects directory traversal escape attempts (e.g. escaping workspace/ via '..').
    - Allows paths inside 'workspace/', 'workspace/projects/', 'projects/', or directories starting with 'temp_'.
    - Allows subpaths inside the designated project directory for codebase inspection and project management.

    Args:
        path: The file or directory path string to validate.

    Returns:
        bool: True if path is safe to access, False otherwise.
    """
    try:
        if not path or not isinstance(path, str):
            return False

        clean_path = path.strip()
        if not clean_path or "\x00" in clean_path:
            return False

        # Resolve path to eliminate '.' and '..' traversal tricks
        resolved = os.path.realpath(clean_path)
        norm_resolved = os.path.normcase(resolved)

        # 1. Block explicit dangerous system directories (C:\Windows, C:\Program Files, etc.)
        for blocked in _BLOCKED_DIRECTORIES:
            if norm_resolved == blocked or norm_resolved.startswith(blocked + os.sep) or (os.altsep and norm_resolved.startswith(blocked + os.altsep)):
                return False

        # Also check drive-agnostic Windows/Program Files prefixes
        drive, rest = os.path.splitdrive(norm_resolved)
        blocked_drive_roots = (
            "\\windows",
            "\\windows\\",
            "\\program files",
            "\\program files\\",
            "\\program files (x86)",
            "\\program files (x86)\\",
            "\\programdata",
            "\\programdata\\",
        )
        for blocked_root in blocked_drive_roots:
            if rest == blocked_root or rest.startswith(blocked_root if blocked_root.endswith("\\") else blocked_root + "\\"):
                return False

        # 2. Detect directory traversal escape out of workspace/ or temp_ sandbox
        norm_input = clean_path.replace("\\", "/").lower()
        if norm_input.startswith(("./workspace/", "workspace/")):
            # Must remain inside a workspace directory
            p = Path(resolved)
            if not any(parent.name.lower() == "workspace" for parent in p.parents) and p.name.lower() != "workspace":
                return False
        elif norm_input.startswith(("./temp_", "temp_")):
            p = Path(resolved)
            if not any(parent.name.lower().startswith("temp_") for parent in p.parents) and not p.name.lower().startswith("temp_"):
                return False

        p = Path(resolved)

        # 3. Allow paths inside workspace, workspace/projects, projects, or temp_
        for parent in p.parents:
            parent_name = parent.name.lower()
            if parent_name in ("workspace", "projects") or parent_name.startswith("temp_"):
                return True

        target_name = p.name.lower()
        if target_name in ("workspace", "projects"):
            return True
        if target_name.startswith("temp_") and (os.path.isdir(resolved) or not p.suffix or clean_path.endswith(("/", "\\"))):
            return True

        # 4. Allow paths inside the designated project directory (codebase inspection & projects)
        designated_dir = get_designated_project_dir()
        if designated_dir:
            norm_designated = os.path.normcase(designated_dir)
            # Ensure designated dir is not a drive root or system folder
            if norm_designated not in ("c:\\", "d:\\", "e:\\", "/", "\\"):
                if norm_resolved == norm_designated or norm_resolved.startswith(norm_designated + os.sep) or (os.altsep and norm_resolved.startswith(norm_designated + os.altsep)):
                    return True

        # 5. Allow user Desktop, Documents, and Downloads directories
        # Resolve the full path FIRST, then compare using .is_relative_to() to prevent
        # path traversal bypass (e.g., "desktop/../../Windows" before normalization).
        resolved_p = Path(resolved)
        user_home = Path.home()
        safe_user_roots = [
            user_home / "Desktop",
            user_home / "OneDrive" / "Desktop",
            user_home / "Documents",
            user_home / "Downloads",
        ]
        for safe_root in safe_user_roots:
            try:
                resolved_safe_root = safe_root.resolve()
                if resolved_p == resolved_safe_root or resolved_p.is_relative_to(resolved_safe_root):
                    return True
            except Exception:
                continue

        # Everything else outside is blocked
        return False

    except Exception:
        return False


def _is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symlink or Windows NTFS junction/reparse point."""
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400))
    except OSError:
        return False


def safe_open_in_dir(
    base_dir: str | Path,
    relative_path: str,
    flags: int = os.O_RDONLY,
    mode: int = 0o600,
) -> int:
    """Open a file strictly inside `base_dir` using directory-handle/TOCTOU-safe checks.

    Rejects symlinks, Windows NTFS junctions, and `..` traversals. Uses `dir_fd`
    on POSIX and `O_NOFOLLOW` where supported.
    """
    base = Path(os.path.realpath(base_dir))
    rel = Path(relative_path)
    if rel.is_absolute() or ".." in rel.parts or "\x00" in relative_path:
        raise PermissionError(f"Unsafe relative path: {relative_path!r}")

    cur = base
    for part in rel.parts[:-1]:
        cur = cur / part
        if _is_reparse_or_symlink(cur):
            raise PermissionError(f"Symlink/junction component rejected: {cur}")

    target = cur / (rel.parts[-1] if rel.parts else "")
    if target.exists() and _is_reparse_or_symlink(target):
        raise PermissionError(f"Symlink/junction target rejected: {target}")

    resolved_target = Path(os.path.realpath(target))
    try:
        resolved_target.relative_to(base)
    except ValueError as exc:
        raise PermissionError(f"Path escapes sandbox base directory: {target}") from exc

    no_follow = getattr(os, "O_NOFOLLOW", 0)
    if hasattr(os, "O_RDONLY") and os.name != "nt":
        dir_fd = os.open(str(base), os.O_RDONLY)
        try:
            return os.open(str(rel), flags | no_follow, mode, dir_fd=dir_fd)
        finally:
            os.close(dir_fd)

    return os.open(str(resolved_target), flags | no_follow, mode)


def safe_read_bytes(base_dir: str | Path, relative_path: str) -> bytes:
    """Read file bytes safely from `base_dir` using `safe_open_in_dir`."""
    fd = safe_open_in_dir(base_dir, relative_path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as fh:
        return fh.read()


def safe_write_bytes(base_dir: str | Path, relative_path: str, data: bytes) -> None:
    """Write file bytes safely inside `base_dir` using `safe_open_in_dir`."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
    fd = safe_open_in_dir(base_dir, relative_path, flags)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
