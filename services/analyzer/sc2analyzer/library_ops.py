from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_INVALID_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
REPLAY_EXT = ".SC2Replay"


class FileOpError(ValueError):
    """Raised when a user-requested folder or replay file operation is invalid."""


def normalize_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def path_key(path: str | Path) -> str:
    """Comparison key that matches Windows case-insensitivity."""
    return os.path.normcase(str(normalize_path(path)))


def is_same_path(left: str | Path, right: str | Path) -> bool:
    return path_key(left) == path_key(right)


def is_descendant_path(candidate: str | Path, parent: str | Path) -> bool:
    """Return True when candidate is strictly inside parent."""
    cand = normalize_path(candidate)
    par = normalize_path(parent)
    if path_key(cand) == path_key(par):
        return False
    try:
        cand.relative_to(par)
        return True
    except ValueError:
        cand_key = path_key(cand)
        par_key = path_key(par).rstrip("\\/")
        return cand_key.startswith(par_key + os.sep)


def rewrite_path_prefix(value: str, old_prefix: str | Path, new_prefix: str | Path) -> str:
    """Replace old_prefix with new_prefix on value while keeping the relative tail."""
    old_norm = str(normalize_path(old_prefix)).rstrip("\\/")
    new_norm = str(normalize_path(new_prefix)).rstrip("\\/")
    val_norm = str(normalize_path(value))
    val_key = os.path.normcase(val_norm)
    old_key = os.path.normcase(old_norm)
    if val_key == old_key:
        return new_norm
    sep = os.sep
    if val_key.startswith(old_key + sep):
        tail = val_norm[len(old_norm) :]
        return new_norm + tail
    return value


def _check_name_common(name: str, label: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise FileOpError(f"{label}不能为空")
    if cleaned in {".", ".."}:
        raise FileOpError(f"{label}不能为 . 或 ..")
    if _INVALID_NAME_RE.search(cleaned):
        raise FileOpError(f"{label}包含非法字符: <>:\"/\\|?*")
    if cleaned.endswith(".") or cleaned.endswith(" "):
        raise FileOpError(f"{label}不能以空格或句点结尾")
    stem = cleaned.split(".", 1)[0].upper()
    if stem in _RESERVED_WINDOWS_NAMES:
        raise FileOpError(f"{label}不能使用系统保留名称: {stem}")
    return cleaned


def validate_folder_name(name: str) -> str:
    return _check_name_common(name, "目录名")


def validate_replay_filename(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise FileOpError("文件名不能为空")
    if cleaned.lower().endswith(".sc2replay"):
        stem = cleaned[: -len(REPLAY_EXT)]
        ext = cleaned[-len(REPLAY_EXT) :]
    else:
        stem = cleaned
        ext = REPLAY_EXT
    stem = _check_name_common(stem, "文件名")
    return f"{stem}{ext}"


def ensure_directory(path: str | Path) -> Path:
    target = normalize_path(path)
    if target.exists() and not target.is_dir():
        raise FileOpError(f"路径已存在且不是目录: {target}")
    target.mkdir(parents=True, exist_ok=True)
    return target


def create_child_directory(parent_path: str | Path, name: str) -> Path:
    safe_name = validate_folder_name(name)
    parent = normalize_path(parent_path)
    if not parent.is_dir():
        raise FileOpError(f"父目录不存在: {parent}")
    target = parent / safe_name
    if target.exists():
        if target.is_dir():
            return target
        raise FileOpError(f"目标路径已存在且不是目录: {target}")
    target.mkdir(parents=False, exist_ok=False)
    return target


def relocate_directory(old_path: str | Path, new_path: str | Path) -> Path:
    old = normalize_path(old_path)
    new = normalize_path(new_path)
    if is_same_path(old, new):
        # Case-only rename on Windows needs an intermediate check, otherwise no-op.
        if str(old) != str(new) and old.exists():
            old.rename(new)
        return new
    if is_descendant_path(new, old):
        raise FileOpError("不能将目录移动到自身或子目录中")
    if new.exists():
        raise FileOpError(f"目标目录已存在: {new}")
    if old.exists():
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
    else:
        new.mkdir(parents=True, exist_ok=True)
    return new


def relocate_replay_file(
    src_path: str | Path,
    dest_dir: str | Path,
    new_name: str,
    *,
    action: str = "move",
) -> Path:
    if action not in {"move", "copy"}:
        raise FileOpError(f"不支持的文件操作: {action}")
    src = normalize_path(src_path)
    if not src.is_file():
        raise FileOpError(f"录像文件不存在: {src}")
    safe_name = validate_replay_filename(new_name)
    target_dir = ensure_directory(dest_dir)
    dest = target_dir / safe_name

    if is_same_path(src, dest):
        if str(src) != str(dest):
            src.rename(dest)
        return dest

    if dest.exists():
        raise FileOpError(f"目标位置已存在同名文件: {dest.name}")

    if action == "copy":
        shutil.copy2(str(src), str(dest))
    else:
        shutil.move(str(src), str(dest))
    return dest


def unique_dest_path(dest_dir: str | Path, file_name: str) -> Path:
    """Return a non-colliding file path inside dest_dir by adding a numeric suffix if needed."""
    safe_name = validate_replay_filename(file_name)
    target_dir = ensure_directory(dest_dir)
    candidate = target_dir / safe_name
    if not candidate.exists():
        return candidate
    stem = safe_name[: -len(REPLAY_EXT)]
    ext = safe_name[-len(REPLAY_EXT) :]
    index = 2
    while True:
        candidate = target_dir / f"{stem} ({index}){ext}"
        if not candidate.exists():
            return candidate
        index += 1


def reveal_in_file_manager(path: str | Path) -> None:
    target = normalize_path(path)
    if not target.exists():
        parent = target.parent
        if not parent.exists():
            raise FileOpError(f"文件不存在: {target}")
        target = parent

    if sys.platform.startswith("win"):
        if target.is_file():
            subprocess.Popen(["explorer", f"/select,{target}"])
        else:
            subprocess.Popen(["explorer", str(target)])
    elif sys.platform == "darwin":
        if target.is_file():
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["open", str(target)])
    else:
        folder = target if target.is_dir() else target.parent
        subprocess.Popen(["xdg-open", str(folder)])
