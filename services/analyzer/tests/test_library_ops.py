from __future__ import annotations

from pathlib import Path

import pytest

from sc2analyzer.library_ops import (
    FileOpError,
    create_child_directory,
    is_descendant_path,
    relocate_directory,
    relocate_replay_file,
    rewrite_path_prefix,
    unique_dest_path,
    validate_folder_name,
    validate_replay_filename,
)


def test_validate_folder_name() -> None:
    assert validate_folder_name("  TvP GSL  ") == "TvP GSL"
    for bad in ["", "   ", ".", "..", "a/b", "a\\b", "bad:name", "bad?", "trail.", "CON"]:
        with pytest.raises(FileOpError):
            validate_folder_name(bad)


def test_validate_replay_filename() -> None:
    assert validate_replay_filename("TvP_Clem_vs_Classic") == "TvP_Clem_vs_Classic.SC2Replay"
    assert validate_replay_filename("match.sc2replay") == "match.sc2replay"
    for bad in ["", "   ", ".SC2Replay", "a/b.SC2Replay", "bad*.SC2Replay"]:
        with pytest.raises(FileOpError):
            validate_replay_filename(bad)


def test_descendant_and_prefix_rewrite(tmp_path: Path) -> None:
    parent = tmp_path / "Replays"
    child = parent / "TvP" / "GSL"
    sibling = tmp_path / "Replays2"

    assert is_descendant_path(child, parent)
    assert not is_descendant_path(parent, parent)
    assert not is_descendant_path(sibling, parent)

    renamed = tmp_path / "SortedReplays"
    rewritten = rewrite_path_prefix(str(child / "game.SC2Replay"), parent, renamed)
    assert rewritten == str(renamed / "TvP" / "GSL" / "game.SC2Replay")


def test_create_and_relocate_directory(tmp_path: Path) -> None:
    root = tmp_path / "Root"
    root.mkdir()
    child = create_child_directory(root, "TvP")
    assert child.is_dir()

    sub = create_child_directory(child, "Week1")
    replay = sub / "test.SC2Replay"
    replay.write_bytes(b"data")

    moved = relocate_directory(child, root / "TvP_Renamed")
    assert not child.exists()
    assert (moved / "Week1" / "test.SC2Replay").is_file()

    with pytest.raises(FileOpError):
        relocate_directory(moved, moved / "nested")


def test_relocate_replay_move_copy_and_unique(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    dest_dir = tmp_path / "dest"
    src_dir.mkdir()
    dest_dir.mkdir()

    src = src_dir / "game.SC2Replay"
    src.write_bytes(b"replay-bytes")

    copied = relocate_replay_file(src, dest_dir, "renamed", action="copy")
    assert src.is_file()
    assert copied.name == "renamed.SC2Replay"
    assert copied.read_bytes() == b"replay-bytes"

    unique = unique_dest_path(dest_dir, "renamed.SC2Replay")
    assert unique.name == "renamed (2).SC2Replay"

    moved = relocate_replay_file(src, dest_dir, "moved.SC2Replay", action="move")
    assert not src.exists()
    assert moved.is_file()

    with pytest.raises(FileOpError):
        relocate_replay_file(moved, dest_dir, "renamed.SC2Replay", action="move")
