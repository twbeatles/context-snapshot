from __future__ import annotations

import ctypes
import fnmatch
import logging
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, TypedDict

import psutil
from PySide6 import QtWidgets

from ctxsnap.constants import APP_NAME, DEFAULT_PROCESS_KEYWORDS
from ctxsnap.i18n import tr

LOGGER = logging.getLogger(APP_NAME)


class ProcessInfo(TypedDict):
    pid: int
    name: str
    exe: str
    cmdline: List[str]


class RunningAppInfo(TypedDict):
    pid: int
    name: str
    exe: str
    title: str
    cmdline: List[str]


def _to_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _to_str_list(value: object, *, max_items: Optional[int] = None) -> List[str]:
    if not isinstance(value, list):
        return []
    out = [str(item) for item in value if str(item).strip()]
    if max_items is None:
        return out
    return out[:max_items]


def resource_path(relative_path: str) -> Path:
    """Get absolute path to resource, works for dev and for PyInstaller"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(str(meipass)) / relative_path
    return Path(__file__).parent.parent / relative_path


def safe_parse_datetime(s: str) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def recent_files_under(
    root: Path,
    limit: int = 30,
    *,
    exclude_dirs: Optional[List[str]] = None,
    include_patterns: Optional[List[str]] = None,
    exclude_patterns: Optional[List[str]] = None,
    scan_limit: int = 20000,
    scan_seconds: float = 2.0,
) -> List[str]:
    if not root.exists():
        return []

    exclude_dirs_set = {d.lower() for d in (exclude_dirs or [])}
    include_globs = [p.lower() for p in (include_patterns or []) if p.strip()]
    exclude_globs = [p.lower() for p in (exclude_patterns or []) if p.strip()]

    files: List[Tuple[float, Path]] = []
    start_time = time.monotonic()
    scanned_count = 0
    truncated_reason: Optional[str] = None

    # Stack-based recursive scan (iterative) to avoid recursion depth limits
    # Stack items: (Path object)
    stack = [root]

    while stack:
        if truncated_reason:
            break

        current_dir = stack.pop()

        try:
            # os.scandir is faster than Path.iterdir or rglob as it yields DirEntry objects with cached stat
            with os.scandir(current_dir) as entries:
                for entry in entries:
                    if truncated_reason:
                        break

                    # Check limits
                    if scanned_count >= scan_limit:
                        truncated_reason = "scan_limit"
                        break
                    if time.monotonic() - start_time >= scan_seconds:
                        truncated_reason = "scan_seconds"
                        break

                    entry_name_lower = entry.name.lower()

                    # 1. Directory handling (Pruning)
                    if entry.is_dir(follow_symlinks=False):
                        # Skip hidden dirs if implicit rule (checking "." prefix)
                        if entry.name.startswith("."):
                            continue
                        # Skip excluded dirs
                        if entry_name_lower in exclude_dirs_set:
                            continue
                        # Skip if dir matches exclude patterns (broad check)
                        # (Optimized: Checking directory name against globs might be aggressive,
                        # but standard usage usually implies excluding folder names)
                        if exclude_globs and any(
                            fnmatch.fnmatch(entry_name_lower, pat)
                            for pat in exclude_globs
                        ):
                            continue

                        stack.append(Path(entry.path))
                        continue

                    # 2. File handling
                    if not entry.is_file(follow_symlinks=False):
                        continue

                    # Skip hidden files
                    if entry.name.startswith("."):
                        continue

                    scanned_count += 1

                    # File-level Excludes
                    if exclude_globs and any(
                        fnmatch.fnmatch(entry_name_lower, pat) for pat in exclude_globs
                    ):
                        continue

                    # File-level Includes (if specified, must match at least one)
                    if include_globs and not any(
                        fnmatch.fnmatch(entry_name_lower, pat) for pat in include_globs
                    ):
                        continue

                    try:
                        # entry.stat() is cached on Windows for os.scandir
                        mtime = entry.stat().st_mtime
                        files.append((mtime, Path(entry.path)))
                    except OSError:
                        pass

        except (PermissionError, OSError):
            continue

    if truncated_reason:
        LOGGER.info(
            "Recent file scan truncated (%s): root=%s scanned=%s limit=%s seconds=%.2f",
            truncated_reason,
            root,
            scanned_count,
            scan_limit,
            scan_seconds,
        )

    files.sort(key=lambda x: x[0], reverse=True)
    return [str(p.resolve()) for _, p in files[:limit]]


def list_processes_filtered(keywords: Optional[List[str]] = None) -> List[ProcessInfo]:
    kws = keywords or DEFAULT_PROCESS_KEYWORDS
    out: List[ProcessInfo] = []
    for proc in psutil.process_iter(attrs=["pid", "name", "exe", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            exe = (proc.info.get("exe") or "").lower()
            hay = f"{name} {exe}"
            if any(k in hay for k in kws):
                pid = _to_int(proc.info.get("pid"), 0)
                raw_name = str(proc.info.get("name") or "")
                raw_exe = str(proc.info.get("exe") or "")
                cmdline = _to_str_list(proc.info.get("cmdline"), max_items=6)
                out.append(
                    {
                        "pid": pid,
                        "name": raw_name,
                        "exe": raw_exe,
                        "cmdline": cmdline,
                    }
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    seen: set[Tuple[str, str]] = set()
    uniq: List[ProcessInfo] = []
    for p in out:
        key = (p.get("name") or "", p.get("exe") or "")
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def list_running_apps() -> List[RunningAppInfo]:
    user32 = ctypes.windll.user32
    get_window_text_length = user32.GetWindowTextLengthW
    get_window_text = user32.GetWindowTextW
    is_window_visible = user32.IsWindowVisible
    get_window_thread_process_id = user32.GetWindowThreadProcessId

    results: List[RunningAppInfo] = []
    seen: set[Tuple[str, str]] = set()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_proc(hwnd: int, lparam: int) -> bool:
        if not is_window_visible(hwnd):
            return True
        length = get_window_text_length(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        get_window_text(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True

        pid = ctypes.c_uint()
        get_window_thread_process_id(hwnd, ctypes.byref(pid))
        try:
            proc = psutil.Process(pid.value)
            exe = proc.exe()
            name = proc.name()
            cmdline = proc.cmdline()
        except (psutil.NoSuchProcess, psutil.AccessDenied, FileNotFoundError):
            return True

        key = ((exe or name).lower(), title.lower())
        if key in seen:
            return True
        seen.add(key)
        results.append(
            {
                "pid": int(pid.value),
                "name": str(name or ""),
                "exe": str(exe or ""),
                "title": title,
                "cmdline": [str(part) for part in (cmdline[:10] if cmdline else [])],
            }
        )
        return True

    user32.EnumWindows(enum_proc, 0)
    return results


def sanitize_restorable_apps(apps: object) -> List[Dict[str, object]]:
    """Keep only restorable app entries with bounded exe/cmdline values.

    Snapshots can come from imported backup files, so entries are validated
    here instead of trusting stored paths and arguments blindly.
    """
    clean: List[Dict[str, object]] = []
    if not isinstance(apps, list):
        return clean
    for app in apps:
        if not isinstance(app, dict):
            continue
        exe = str(app.get("exe") or "").strip()
        if not exe or len(exe) > 2048:
            continue
        cmdline = app.get("cmdline")
        if not isinstance(cmdline, list):
            cmdline = []
        cmdline = [str(part)[:4096] for part in cmdline[:10]]
        clean.append(
            {
                "pid": _to_int(app.get("pid"), 0),
                "name": str(app.get("name") or "")[:256],
                "exe": exe,
                "title": str(app.get("title") or "")[:512],
                "cmdline": cmdline,
            }
        )
    return clean


def restore_running_apps(
    apps: List[Dict[str, object]], parent: Optional[QtWidgets.QWidget] = None
) -> List[str]:
    apps = sanitize_restorable_apps(apps)
    if not apps:
        return []
    running: set[str] = set()
    failures: List[str] = []
    for proc in psutil.process_iter(attrs=["exe"]):
        try:
            exe = (proc.info.get("exe") or "").lower()
            if exe:
                running.add(exe)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    for app in apps:
        exe = str(app.get("exe") or "").strip()
        cmdline = _to_str_list(app.get("cmdline"))
        exe_lower = exe.lower() if exe else ""
        if exe_lower and exe_lower in running:
            continue
        try:
            launch_cmd: List[str] = []
            if cmdline:
                launch_cmd = cmdline
            elif exe:
                launch_cmd = [exe]
            if launch_cmd:
                if launch_cmd[0] and not Path(launch_cmd[0]).exists() and exe:
                    launch_cmd = [exe]
                if not Path(launch_cmd[0]).exists():
                    failures.append(
                        f"{app.get('name') or app.get('exe') or 'unknown'} (path missing)"
                    )
                    continue
                subprocess.Popen(launch_cmd, shell=False)
            else:
                failures.append(
                    f"{app.get('name') or app.get('exe') or 'unknown'} (no command)"
                )
        except Exception:
            LOGGER.exception("restore running app")
            failures.append(f"{app.get('name') or app.get('exe') or 'unknown'} (error)")
    if failures:
        QtWidgets.QMessageBox.information(
            parent,
            tr("Restore"),
            tr("Failed to restore some apps")
            + ":\n"
            + "\n".join(sorted(set(failures))),
        )
    return failures


def build_search_blob(snap: Dict[str, object]) -> str:
    parts: List[str] = []
    parts.append(str(snap.get("note", "") or ""))
    parts.extend(_to_str_list(snap.get("todos")))
    parts.extend(_to_str_list(snap.get("recent_files")))

    processes = snap.get("processes")
    if isinstance(processes, list):
        for proc in processes:
            if isinstance(proc, dict):
                parts.append(str(proc.get("name", "")))
                parts.append(str(proc.get("exe", "")))

    running_apps = snap.get("running_apps")
    if isinstance(running_apps, list):
        for app in running_apps:
            if isinstance(app, dict):
                parts.append(str(app.get("name", "")))

    return " ".join(p for p in parts if p).lower()


def snapshot_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except (FileNotFoundError, PermissionError):
        return 0.0


def git_title_suggestion(root: Path) -> Optional[str]:
    git = shutil.which("git")
    if not git:
        return None
    try:
        subprocess.check_output(
            [git, "-C", str(root), "rev-parse", "--show-toplevel"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        branch = subprocess.check_output(
            [git, "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        ).strip()
        subj = subprocess.check_output(
            [git, "-C", str(root), "log", "-1", "--pretty=%s"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        ).strip()
        return f"{root.name} [{branch}] - {subj}"
    except Exception as e:
        LOGGER.debug("Git title suggestion failed: %s", e)
        return None


def git_state_details(root: Path) -> Optional[Dict[str, Any]]:
    git = shutil.which("git")
    if not git:
        return None
    try:
        subprocess.check_output(
            [git, "-C", str(root), "rev-parse", "--show-toplevel"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        branch = subprocess.check_output(
            [git, "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        ).strip()
        sha = subprocess.check_output(
            [git, "-C", str(root), "rev-parse", "HEAD"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        ).strip()
        porcelain = subprocess.check_output(
            [git, "-C", str(root), "status", "--porcelain"],
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        changed = 0
        staged = 0
        untracked = 0
        for line in porcelain.splitlines():
            if not line:
                continue
            if line.startswith("??"):
                untracked += 1
                continue
            x = line[0:1]
            y = line[1:2]
            if x and x != " ":
                staged += 1
            if y and y != " ":
                changed += 1
        dirty = bool(changed or staged or untracked)
        return {
            "branch": branch,
            "sha": sha,
            "dirty": dirty,
            "changed": changed,
            "staged": staged,
            "untracked": untracked,
        }
    except Exception as e:
        LOGGER.debug("Git state check failed: %s", e)
        return None


def git_state(root: Path) -> Optional[Tuple[str, str]]:
    details = git_state_details(root)
    if not details:
        return None
    return str(details.get("branch", "")), str(details.get("sha", ""))


def git_state_key(root: Path) -> Optional[Tuple[str, str, bool, int, int, int]]:
    details = git_state_details(root)
    if not details:
        return None
    return (
        str(details.get("branch", "")),
        str(details.get("sha", "")),
        bool(details.get("dirty", False)),
        _to_int(details.get("changed"), 0),
        _to_int(details.get("staged"), 0),
        _to_int(details.get("untracked"), 0),
    )


def log_exc(context: str, e: Exception) -> None:
    try:
        LOGGER.exception("%s: %s", context, e)
    except Exception:
        pass
