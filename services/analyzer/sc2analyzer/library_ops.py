from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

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
PRETTY_TIME_OFFSET = timedelta(hours=8)
_AI_NAME_TOKENS = ("电脑难度", "a.i.", "a.i ", "computer")
_REGION_MAP: dict[str, tuple[str, str]] = {
    "1": ("US", "美服"),
    "2": ("EU", "欧服"),
    "3": ("KR", "韩服"),
    "5": ("CN", "国服"),
    "98": ("PTR", "PTR"),
}


def region_from_handle(handle: str) -> tuple[str, str]:
    """Map Battle.net handle prefix (e.g. '5-S2-1-9870396') to (code, label)."""
    prefix = handle.split("-", 1)[0].strip()
    return _REGION_MAP.get(prefix, (f"R{prefix}" if prefix else "UNK", f"区服{prefix}" if prefix else "未知"))


def _is_multiplayer_dir(path: Path) -> bool:
    return (
        path.is_dir()
        and path.name.lower() == "multiplayer"
        and path.parent.name.lower() == "replays"
    )


_PLAYER_NAME_CACHE: dict[str, str] = {}


def detect_handle_player_name(mp_dir: Path, handle: str) -> str:
    """Best-effort in-game player name matching handle via toon_handle (cached)."""
    if not handle or "-" not in handle:
        return ""
    cached = _PLAYER_NAME_CACHE.get(handle)
    if cached is not None:
        return cached

    import sc2reader

    checked = 0
    found = ""
    candidates: list[Path] = []
    try:
        candidates = sorted(
            (p for p in mp_dir.iterdir() if p.is_file() and p.suffix.lower() == ".sc2replay"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:6]
        if len(candidates) < 6:
            for p in mp_dir.rglob("*.SC2Replay"):
                candidates.append(p)
                if len(candidates) >= 6:
                    break
    except OSError:
        candidates = []

    for rep in candidates:
        checked += 1
        try:
            r = sc2reader.load_replay(str(rep), load_level=2)
            for person in list(getattr(r, "players", []) or []) + list(getattr(r, "observers", []) or []):
                if getattr(person, "toon_handle", "") == handle and getattr(person, "name", ""):
                    found = str(person.name)
                    break
        except Exception:  # noqa: BLE001
            continue
        if found or checked >= 6:
            break

    _PLAYER_NAME_CACHE[handle] = found
    return found


def discover_sc2_accounts(
    root_path: str | Path,
    *,
    detect_names: bool = False,
) -> list[dict[str, Any]]:
    """Discover all <account>/<handle>/Replays/Multiplayer dirs under a SC2 folder."""
    root = normalize_path(root_path)
    if not root.is_dir():
        raise FileOpError(f"不是有效的目录: {root}")

    candidates: list[Path] = []
    if _is_multiplayer_dir(root):
        candidates = [root]
    elif root.name.lower() == "replays" and (root / "Multiplayer").is_dir():
        candidates = [root / "Multiplayer"]
    else:
        accounts_dir = root / "Accounts" if (root / "Accounts").is_dir() else root
        seen: set[str] = set()
        for pattern in (
            "*/*/Replays/Multiplayer",
            "*/Replays/Multiplayer",
            "Replays/Multiplayer",
        ):
            for match in sorted(accounts_dir.glob(pattern)):
                if not match.is_dir():
                    continue
                key = path_key(match)
                if key in seen:
                    continue
                seen.add(key)
                candidates.append(match)

    results: list[dict[str, Any]] = []
    for mp in candidates:
        handle_dir = mp.parent.parent
        account_dir = handle_dir.parent
        handle = handle_dir.name if "-" in handle_dir.name else ""
        account_id = account_dir.name if account_dir.name.isdigit() else ""
        region_code, region_label = region_from_handle(handle)
        try:
            root_count = sum(
                1 for p in mp.iterdir() if p.is_file() and p.suffix.lower() == ".sc2replay"
            )
            sub_count = sum(
                1 for d in mp.iterdir() if d.is_dir() and not d.name.startswith("__")
            )
        except OSError:
            root_count = 0
            sub_count = 0
        player_name = detect_handle_player_name(mp, handle) if (detect_names and (root_count > 0 or sub_count > 0)) else ""
        results.append(
            {
                "path": str(mp),
                "account_id": account_id,
                "handle": handle,
                "player_name": player_name,
                "region_code": region_code,
                "region_label": region_label,
                "root_replay_count": root_count,
                "subfolder_count": sub_count,
            }
        )

    results.sort(
        key=lambda item: (
            -(item["subfolder_count"] > 0),
            -(item["root_replay_count"] > 0),
            -item["subfolder_count"],
            -item["root_replay_count"],
            item["region_code"],
            item["account_id"],
        )
    )
    return results


def scan_disk_folder_tree(root_dir: str | Path) -> list[dict[str, Any]]:
    """Fast shallow directory tree scan (counts .SC2Replay files only, no parsing)."""
    root = normalize_path(root_dir)
    if not root.is_dir():
        raise FileOpError(f"不是有效的目录: {root}")

    nodes: list[dict[str, Any]] = []

    def walk(current: Path, parent_path: str | None, depth: int) -> int:
        direct_replays = 0
        child_dirs: list[Path] = []
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            if entry.name.lower().endswith(".sc2replay"):
                                direct_replays += 1
                        elif entry.is_dir(follow_symlinks=False):
                            if entry.name.startswith("__"):
                                continue
                            child_dirs.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError:
            pass

        child_dirs.sort(key=lambda p: p.name.lower())
        node: dict[str, Any] = {
            "path": str(current),
            "name": "待整理根目录" if parent_path is None else current.name,
            "is_root": parent_path is None,
            "parent_path": parent_path,
            "depth": depth,
            "direct_count": direct_replays,
            "subtree_count": direct_replays,
            "has_children": bool(child_dirs),
        }
        nodes.append(node)
        total = direct_replays
        for child in child_dirs:
            total += walk(child, str(current), depth + 1)
        node["subtree_count"] = total
        return total

    walk(root, None, 0)
    return nodes


def default_sc2_root() -> str | None:
    """Return ~/Documents/StarCraft II if it exists on this machine."""
    candidate = Path.home() / "Documents" / "StarCraft II"
    return str(candidate) if candidate.is_dir() else None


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


def _race_initial(race: str | None) -> str:
    if not race:
        return "U"
    return race.strip()[0].upper() if race.strip() else "U"


def _is_ai_player(player: Any) -> bool:
    if getattr(player, "is_human", True) is False:
        return True
    name = str(getattr(player, "name", "") or "").lower()
    return any(token in name for token in _AI_NAME_TOKENS)


def _team_shape_label(team_sizes: list[int], real_type: str | None) -> str:
    if real_type and "v" in real_type.lower():
        return real_type
    if len(team_sizes) == 2:
        left, right = sorted(team_sizes)
        return f"{left}v{right}"
    if len(team_sizes) == 1:
        return str(team_sizes[0])
    return ""


def classify_replay_metadata(
    *,
    category: str | None,
    game_type: str | None,
    real_type: str | None = None,
    teams: list[list[dict[str, Any]]],
    map_name: str | None = None,
    has_commander: bool = False,
) -> dict[str, Any]:
    """Classify a replay accurately using real_type, is_human, pick_race, and commander."""
    cat = (category or "").strip()
    gtype = (game_type or "").strip()
    rtype = (real_type or "").strip()
    players = [player for team in teams for player in team]
    team_sizes = [len(team) for team in teams if team]
    shape = _team_shape_label(team_sizes, rtype or None)

    has_ai = any(
        player.get("is_human") is False
        or any(token in str(player.get("name") or "").lower() for token in _AI_NAME_TOKENS)
        for player in players
    )
    has_unknown_pick = any(
        str(player.get("pick_race") or "").strip().lower() == "unknown"
        for player in players
    )
    is_archon = "archon" in gtype.lower() or has_unknown_pick
    is_ffa = rtype.upper() == "FFA" or (
        len(team_sizes) >= 3 and all(size == 1 for size in team_sizes)
    )
    is_coop = has_commander or any(bool(player.get("commander")) for player in players)

    if is_coop:
        suggested = "Co-op"
        display_label = "Co-op"
        match_candidates = ["co-op", "coop", "合作"]
    elif has_ai:
        suggested = "A.I"
        display_label = f"A.I {shape}".strip() if shape else "A.I"
        match_candidates = ["a.i", "a.i.", "ai", "vs ai", "人机"]
    elif is_archon:
        suggested = "Archon"
        display_label = f"Archon {shape}".strip() if shape else "Archon"
        match_candidates = ["archon", "执政官"]
    elif is_ffa:
        suggested = "FFA"
        display_label = "FFA"
        match_candidates = ["ffa", "arcade", "混战"]
    elif cat.lower() == "public" or len(team_sizes) <= 1 or len(team_sizes) > 2:
        suggested = "Arcade"
        display_label = "Arcade"
        match_candidates = ["arcade", "游乐场", "自定义"]
    elif team_sizes == [1, 1] and cat.lower() == "ladder":
        suggested = "Ladder 1v1"
        display_label = "Ladder 1v1"
        match_candidates = ["ladder 1v1", "ranked 1v1", "ranked", "ladder", "天梯"]
    elif team_sizes == [1, 1] and cat.lower() == "private":
        suggested = "Private 1v1"
        display_label = "Private 1v1"
        match_candidates = ["private 1v1", "private", "自定义1v1", "内战"]
    elif len(team_sizes) == 2 and any(size > 1 for size in team_sizes):
        suggested = f"Team {shape}".strip() if shape else "Team"
        display_label = suggested
        match_candidates = [shape.lower(), "teammatch", "team matches", "team", "arcade", "团队"]
    else:
        suggested = "Arcade"
        display_label = "Arcade"
        match_candidates = ["arcade", "others", "其他"]

    # Matchup string from play_race (only meaningful for 2-team games).
    matchup = "?"
    if len(teams) == 2 and teams[0] and teams[1]:
        r1 = _race_initial(teams[0][0].get("play_race") or teams[0][0].get("pick_race"))
        r2 = _race_initial(teams[1][0].get("play_race") or teams[1][0].get("pick_race"))
        if r1 in {"T", "P", "Z"} and r2 in {"T", "P", "Z"}:
            matchup = f"{r1}v{r2}"

    return {
        "suggested_category": suggested,
        "display_label": display_label,
        "real_type": rtype or shape,
        "folder_match_candidates": match_candidates,
        "matchup": matchup,
        "map_name": map_name,
    }


def match_folder_for_candidates(
    candidates: list[str], folders: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Pick the best matching folder row by exact name first, then substring."""
    lowered = [(str(folder.get("name") or "").strip().lower(), folder) for folder in folders]
    for candidate in candidates:
        for name, folder in lowered:
            if name == candidate:
                return folder
    for candidate in candidates:
        for name, folder in lowered:
            if candidate in name:
                return folder
    return None


def inspect_replay_fast(
    replay_path: str | Path,
    *,
    time_offset: timedelta = PRETTY_TIME_OFFSET,
) -> dict[str, Any]:
    """Read header/player metadata quickly (load_level=2) and build prettyPrint name."""
    import sc2reader

    target = normalize_path(replay_path)
    if not target.is_file():
        raise FileOpError(f"录像文件不存在: {target}")

    replay = sc2reader.load_replay(str(target), load_level=2)
    start_time = getattr(replay, "start_time", None)
    timestamp = (
        (start_time + time_offset).strftime("%Y-%m-%d %H-%M-%S")
        if start_time is not None
        else "UnknownDate"
    )
    played_at = (
        start_time.isoformat() if start_time is not None else None
    )
    category = getattr(replay, "category", "") or ""
    game_type = getattr(replay, "type", "") or ""
    real_type = getattr(replay, "real_type", "") or ""
    map_name = getattr(replay, "map_name", "") or "UnknownMap"
    duration_sec = float(replay.length.total_seconds()) if getattr(replay, "length", None) else 0.0

    teams_data: list[list[dict[str, Any]]] = []
    team_strings: list[str] = []
    has_commander = False
    for team in getattr(replay, "teams", []) or []:
        members: list[dict[str, Any]] = []
        member_labels: list[str] = []
        for player in getattr(team, "players", []) or []:
            pick_race = getattr(player, "pick_race", None) or "Unknown"
            play_race = getattr(player, "play_race", None) or pick_race
            result = getattr(player, "result", None) or ""
            commander = getattr(player, "commander", None) or ""
            if commander:
                has_commander = True
            members.append(
                {
                    "name": getattr(player, "name", "") or "Unknown",
                    "pick_race": pick_race,
                    "play_race": play_race,
                    "race": play_race,
                    "commander": commander,
                    "is_human": not _is_ai_player(player),
                    "result": result,
                    "is_winner": result.lower() == "win",
                }
            )
            member_labels.append(f"{getattr(player, 'name', '')}({_race_initial(pick_race)})")
        if members:
            teams_data.append(members)
            team_strings.append("+".join(member_labels))

    classified = classify_replay_metadata(
        category=category,
        game_type=game_type,
        real_type=real_type,
        teams=teams_data,
        map_name=map_name,
        has_commander=has_commander,
    )

    label = classified["display_label"]
    raw_pretty = f"{timestamp} {label} {' vs '.join(team_strings)} on {map_name}".strip()
    raw_pretty = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", raw_pretty)
    raw_pretty = re.sub(r"\s+", " ", raw_pretty).strip().rstrip(". ")
    pretty_name = f"{raw_pretty}{REPLAY_EXT}" if raw_pretty else target.name

    if classified["suggested_category"] == "Archon" and len(teams_data) == 2:
        raw_players_for_display = [
            {
                "pid": team_idx + 1,
                "name": " + ".join(player["name"] for player in team),
                "race": team[0]["play_race"],
                "pick_race": team[0]["pick_race"],
                "is_human": any(player["is_human"] for player in team),
                "result": "Win" if any(player["is_winner"] for player in team) else team[0]["result"],
                "is_winner": any(player["is_winner"] for player in team),
                "team": team_idx + 1,
            }
            for team_idx, team in enumerate(teams_data)
        ]
    else:
        raw_players_for_display = [
            {
                "pid": idx + 1,
                "name": player["name"],
                "race": player["play_race"],
                "pick_race": player["pick_race"],
                "is_human": player["is_human"],
                "result": player["result"],
                "is_winner": player["is_winner"],
                "team": team_idx + 1,
            }
            for team_idx, team in enumerate(teams_data)
            for idx, player in enumerate(team)
        ]

    return {
        "path": str(target),
        "file_name": target.name,
        "file_size": target.stat().st_size,
        "pretty_name": pretty_name,
        "category": category,
        "game_type": game_type,
        "real_type": classified["real_type"],
        "display_label": label,
        "map_name": map_name,
        "played_at": played_at,
        "duration_sec": duration_sec,
        "player_details": raw_players_for_display,
        "matchup": classified["matchup"],
        "suggested_category": classified["suggested_category"],
        "folder_match_candidates": classified["folder_match_candidates"],
    }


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
