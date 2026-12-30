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


def test_region_and_discover_sc2_accounts(tmp_path: Path) -> None:
    from sc2analyzer.library_ops import discover_sc2_accounts, region_from_handle

    assert region_from_handle("1-S2-1-11487318") == ("US", "美服")
    assert region_from_handle("2-S2-1-9266786") == ("EU", "欧服")
    assert region_from_handle("3-S2-1-6630879") == ("KR", "韩服")
    assert region_from_handle("5-S2-1-9870396") == ("CN", "国服")
    assert region_from_handle("98-S2-1-28792") == ("PTR", "PTR")

    sc2_root = tmp_path / "StarCraft II"
    cn_mp = sc2_root / "Accounts" / "592428938" / "5-S2-1-9870396" / "Replays" / "Multiplayer"
    us_mp = sc2_root / "Accounts" / "386604348" / "1-S2-1-11487318" / "Replays" / "Multiplayer"
    (cn_mp / "A.I").mkdir(parents=True)
    (cn_mp / "match.SC2Replay").write_bytes(b"x")
    us_mp.mkdir(parents=True)
    (us_mp / "nested").mkdir()
    (us_mp / "nested" / "ignored.SC2Replay").write_bytes(b"y")

    found = discover_sc2_accounts(sc2_root)
    assert len(found) == 2
    assert found[0]["region_code"] == "CN"
    assert found[0]["root_replay_count"] == 1
    assert found[0]["subfolder_count"] == 1
    assert found[1]["region_code"] == "US"
    assert found[1]["root_replay_count"] == 0


def test_classify_replay_metadata_and_folder_matching() -> None:
    from sc2analyzer.library_ops import (
        classify_replay_metadata,
        match_folder_for_candidates,
    )

    folders = [
        {"id": 1, "name": "A.I"},
        {"id": 2, "name": "Archon"},
        {"id": 3, "name": "Ladder 1v1"},
        {"id": 4, "name": "unranked 1v1"},
        {"id": 5, "name": "Private 1v1"},
        {"id": 6, "name": "Arcade"},
    ]

    # Ladder vs AI must classify as A.I, not Ladder 1v1.
    ai = classify_replay_metadata(
        category="Ladder",
        game_type="1v1",
        real_type="1v1",
        teams=[
            [{"name": "Wayne", "pick_race": "Terran", "play_race": "Terran", "is_human": True}],
            [{"name": "电脑难度（专家）", "pick_race": "Random", "play_race": "Terran", "is_human": False}],
        ],
    )
    assert ai["suggested_category"] == "A.I"
    assert ai["display_label"] == "A.I 1v1"
    assert ai["matchup"] == "TvT"
    assert match_folder_for_candidates(ai["folder_match_candidates"], folders)["name"] == "A.I"

    # Private 2 Teams with 1 player per side is Private 1v1.
    priv = classify_replay_metadata(
        category="Private",
        game_type="2 Teams",
        real_type="1v1",
        teams=[
            [{"name": "hlq", "pick_race": "Terran", "play_race": "Terran", "is_human": True}],
            [{"name": "Buqun", "pick_race": "Protoss", "play_race": "Protoss", "is_human": True}],
        ],
    )
    assert priv["suggested_category"] == "Private 1v1"
    assert priv["display_label"] == "Private 1v1"
    assert priv["matchup"] == "TvP"

    # Private 2v2 with Unknown pick_race partner is Archon 1v2.
    archon = classify_replay_metadata(
        category="Private",
        game_type="2v2",
        real_type="1v2",
        teams=[
            [{"name": "十七者", "pick_race": "Protoss", "play_race": "Protoss", "is_human": True}],
            [
                {"name": "hlq", "pick_race": "Terran", "play_race": "Terran", "is_human": True},
                {"name": "Wayne", "pick_race": "Unknown", "play_race": "Terran", "is_human": True},
            ],
        ],
    )
    assert archon["suggested_category"] == "Archon"
    assert archon["display_label"] == "Archon 1v2"
    assert match_folder_for_candidates(archon["folder_match_candidates"], folders)["name"] == "Archon"

    # Ladder 1v1 human vs human.
    ladder = classify_replay_metadata(
        category="Ladder",
        game_type="1v1",
        real_type="1v1",
        teams=[
            [{"name": "Wayne", "pick_race": "Terran", "play_race": "Terran", "is_human": True}],
            [{"name": "Opp", "pick_race": "Zerg", "play_race": "Zerg", "is_human": True}],
        ],
    )
    assert ladder["suggested_category"] == "Ladder 1v1"
    assert ladder["display_label"] == "Ladder 1v1"
    assert match_folder_for_candidates(ladder["folder_match_candidates"], folders)["name"] == "Ladder 1v1"

    # Single-team custom map is Arcade.
    arcade = classify_replay_metadata(
        category="Public",
        game_type="1v1",
        real_type="7",
        teams=[[{"name": "Wayne", "pick_race": "Terran", "play_race": "Terran", "is_human": True}]],
    )
    assert arcade["suggested_category"] == "Arcade"
    assert arcade["display_label"] == "Arcade"

    # FFA and Team 2v2 and Co-op.
    ffa = classify_replay_metadata(
        category="Private",
        game_type="1v1",
        real_type="FFA",
        teams=[
            [{"name": "A", "pick_race": "Terran", "play_race": "Terran", "is_human": True}],
            [{"name": "B", "pick_race": "Zerg", "play_race": "Zerg", "is_human": True}],
            [{"name": "C", "pick_race": "Protoss", "play_race": "Protoss", "is_human": True}],
        ],
    )
    assert ffa["display_label"] == "FFA"

    team = classify_replay_metadata(
        category="Private",
        game_type="1v1",
        real_type="2v2",
        teams=[
            [
                {"name": "A", "pick_race": "Terran", "play_race": "Terran", "is_human": True},
                {"name": "B", "pick_race": "Terran", "play_race": "Terran", "is_human": True},
            ],
            [
                {"name": "C", "pick_race": "Zerg", "play_race": "Zerg", "is_human": True},
                {"name": "D", "pick_race": "Protoss", "play_race": "Protoss", "is_human": True},
            ],
        ],
    )
    assert team["display_label"] == "Team 2v2"

    coop = classify_replay_metadata(
        category="Private",
        game_type="2v2",
        real_type="2v2",
        teams=[[{"name": "A", "pick_race": "Terran", "play_race": "Terran", "is_human": True, "commander": "Raynor"}]],
        has_commander=True,
    )
    assert coop["display_label"] == "Co-op"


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
