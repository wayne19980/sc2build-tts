from __future__ import annotations

import ctypes
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import SCHEMA
from .db import SessionLocal
from .importer import import_folder, import_replay
from .library_ops import (
    FileOpError,
    create_child_directory,
    default_sc2_root,
    discover_sc2_accounts,
    ensure_directory,
    inspect_replay_fast,
    is_descendant_path,
    is_same_path,
    match_folder_for_candidates,
    normalize_path,
    path_key,
    region_from_handle,
    relocate_directory,
    relocate_replay_file,
    reveal_in_file_manager,
    rewrite_path_prefix,
    scan_disk_folder_tree,
    unique_dest_path,
    validate_folder_name,
    validate_replay_filename,
)
from .migrations import applied_versions, run_migrations
from .parser import sha256_file


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def rows(result: Any) -> list[dict[str, Any]]:
    return [dict(row._mapping) for row in result]


@dataclass
class ImportJob:
    id: str
    path: str
    status: str = "queued"
    phase: str = "queued"
    total: int = 0
    processed: int = 0
    current_file: str | None = None
    imported: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        progress = 0.0
        if self.total:
            progress = min(100.0, round(self.processed * 100.0 / self.total, 1))
        return {
            "id": self.id,
            "path": self.path,
            "status": self.status,
            "phase": self.phase,
            "total": self.total,
            "processed": self.processed,
            "progress": progress,
            "current_file": self.current_file,
            "imported": self.imported,
            "skipped": self.skipped,
            "errors": self.errors,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "message": self.message,
        }


_jobs: dict[str, ImportJob] = {}
_jobs_lock = threading.Lock()
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sc2-import")
_uvicorn_server = None


def _update_job(job_id: str, **changes: Any) -> None:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return
        for key, value in changes.items():
            if key == "error" and value:
                job.errors.append(str(value))
            else:
                setattr(job, key, value)


def _progress(job_id: str, payload: dict[str, Any]) -> None:
    changes: dict[str, Any] = {"phase": payload.get("phase", "running")}
    if payload.get("total") is not None:
        changes["total"] = int(payload["total"])
    if payload.get("index") is not None:
        changes["processed"] = int(payload["index"])
    if payload.get("file") is not None:
        changes["current_file"] = payload["file"]
    if payload.get("message"):
        changes["error"] = payload["message"]
    _update_job(job_id, **changes)


def _run_import(job_id: str, path: str, mode: str) -> None:
    _update_job(job_id, status="running", started_at=now_iso(), phase="scanning")
    session = SessionLocal()
    try:
        result = import_folder(
            session,
            path,
            progress=lambda payload: _progress(job_id, payload),
            mode=mode,
        )
        _update_job(
            job_id,
            status="done",
            phase="done",
            finished_at=now_iso(),
            imported=len(result.imported),
            skipped=len(result.skipped),
            errors=[f"{error.file}: {error.message}" for error in result.errors],
        )
    except Exception as exc:  # noqa: BLE001 - job failure is reported through the API
        _update_job(
            job_id,
            status="failed",
            phase="failed",
            finished_at=now_iso(),
            message=str(exc),
        )
    finally:
        session.close()


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _watch_parent(pid: int) -> None:
    while True:
        time.sleep(2)
        if not _pid_alive(pid):
            try:
                from .embedded_pg import cleanup_database

                cleanup_database()
            finally:
                os._exit(0)


@asynccontextmanager
async def lifespan(app: FastAPI):

    parent_pid = int(os.environ.get("SC2_PARENT_PID", "0") or 0)
    if parent_pid:
        threading.Thread(target=_watch_parent, args=(parent_pid,), daemon=True).start()

    applied = run_migrations()
    app.state.applied_migrations = applied
    yield
    _executor.shutdown(wait=False, cancel_futures=True)
    from .embedded_pg import cleanup_database

    cleanup_database()


app = FastAPI(title="SC2 Build Analyzer", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ImportRequest(BaseModel):
    path: str
    mode: Literal["current", "group", "merge"] = "group"


class ImportFileRequest(BaseModel):
    path: str
    folder_id: int | None = None
    file_action: Literal["none", "copy", "move"] = "none"
    new_name: str | None = None


class CreateFolderRequest(BaseModel):
    path: str | None = None
    parent_id: int | None = None
    name: str | None = None


class UpdateFolderRequest(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    move_to_root: bool = False


class UpdateGameRequest(BaseModel):
    file_name: str | None = None
    folder_id: int | None = None


class ClassifyPathsRequest(BaseModel):
    paths: list[str]
    base_dir: str | None = None


class OrganizeFileRequest(BaseModel):
    path: str
    target_path: str | None = None
    folder_id: int | None = None
    file_action: Literal["move", "copy", "none"] = "move"
    new_name: str | None = None


class ScanAccountsRequest(BaseModel):
    root_path: str | None = None
    paths: list[str] | None = None
    library_root: str | None = None


class FsPathRequest(BaseModel):
    path: str


@app.get("/api/health")
def health() -> dict[str, Any]:
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "schema": SCHEMA,
        "migrations": applied_versions(),
    }


@app.post("/api/shutdown")
def shutdown() -> dict[str, str]:
    """Stop PostgreSQL cleanly, then exit so the sidecar leaves no orphan server."""
    from .embedded_pg import cleanup_database

    cleanup_database()

    def _stop_uvicorn() -> None:
        time.sleep(0.25)
        if _uvicorn_server is not None:
            _uvicorn_server.should_exit = True
        else:
            os._exit(0)

    threading.Thread(target=_stop_uvicorn, daemon=True).start()
    return {"status": "stopped"}


@app.get("/api/imports")
def list_imports() -> list[dict[str, Any]]:
    with _jobs_lock:
        jobs = sorted(_jobs.values(), key=lambda job: job.created_at, reverse=True)
    return [job.to_dict() for job in jobs]


@app.post("/api/imports", status_code=202)
def create_import(request: ImportRequest) -> dict[str, Any]:
    path = Path(request.path).resolve()
    if not path.is_dir():
        raise HTTPException(status_code=400, detail=f"not a directory: {path}")

    job = ImportJob(id=uuid.uuid4().hex[:12], path=str(path))
    with _jobs_lock:
        _jobs[job.id] = job
    _executor.submit(_run_import, job.id, str(path), request.mode)
    return job.to_dict()


def _game_brief(session: Session, game_id: int) -> dict[str, Any] | None:
    game = session.execute(
        text(
            """
            SELECT
                g.id AS game_id,
                g.folder_id,
                f.name AS folder_name,
                f.path AS folder_path,
                g.file_name,
                g.file_path,
                g.file_size,
                g.map_name,
                g.duration_sec,
                g.played_at
            FROM games g
            JOIN folders f ON f.id = g.folder_id
            WHERE g.id = :game_id
            """
        ),
        {"game_id": game_id},
    ).mappings().first()
    if game is None:
        return None
    players = rows(
        session.execute(
            text(
                """
                SELECT id, game_id, pid, name, race, result, is_winner
                FROM game_players
                WHERE game_id = :game_id
                ORDER BY pid
                """
            ),
            {"game_id": game_id},
        )
    )
    payload = dict(game)
    payload["player_details"] = players
    return payload


def _folder_info_row(session: Session, folder_id: int) -> dict[str, Any] | None:
    row = session.execute(
        text(
            """
            SELECT
                f.id,
                f.path,
                f.name,
                f.created_at,
                count(g.id) AS game_count,
                max(g.played_at) AS last_played
            FROM folders f
            LEFT JOIN games g ON g.folder_id = f.id
            WHERE f.id = :folder_id
            GROUP BY f.id
            """
        ),
        {"folder_id": folder_id},
    ).mappings().first()
    return dict(row) if row else None


def _all_folder_rows(session: Session) -> list[dict[str, Any]]:
    return rows(session.execute(text("SELECT id, path, name FROM folders")))


def _descendant_folders(session: Session, root_path: str) -> list[dict[str, Any]]:
    result = []
    for folder in _all_folder_rows(session):
        if is_descendant_path(folder["path"], root_path):
            result.append(folder)
    return result


@app.post("/api/imports/file")
def import_file(request: ImportFileRequest) -> dict[str, Any]:
    src = Path(request.path).resolve()
    if not src.is_file() or src.suffix.lower() != ".sc2replay":
        raise HTTPException(status_code=400, detail=f"not a replay file: {src}")

    with SessionLocal() as session:
        file_hash = sha256_file(src)
        existing_id = session.execute(
            text("SELECT id FROM games WHERE file_hash = :h"), {"h": file_hash}
        ).scalar()
        if existing_id is not None:
            brief = _game_brief(session, int(existing_id)) or {}
            return {
                **brief,
                "folder_id": brief.get("folder_id"),
                "game_id": int(existing_id),
                "imported": 0,
                "skipped": 1,
                "already_exists": True,
            }

        target_folder_path: Path | None = None
        if request.folder_id is not None:
            folder_row = session.execute(
                text("SELECT id, path FROM folders WHERE id = :id"),
                {"id": request.folder_id},
            ).mappings().first()
            if folder_row is None:
                raise HTTPException(status_code=404, detail="目标文件夹不存在")
            target_folder_path = normalize_path(folder_row["path"])

        actual_path = src
        undo_action: Literal["none", "delete_copy", "move_back"] = "none"
        try:
            if request.file_action in {"copy", "move"} and target_folder_path is not None:
                desired_name = (
                    validate_replay_filename(request.new_name)
                    if request.new_name
                    else src.name
                )
                dest = (
                    target_folder_path / desired_name
                    if request.new_name
                    else unique_dest_path(target_folder_path, desired_name)
                )
                actual_path = relocate_replay_file(
                    src,
                    target_folder_path,
                    dest.name,
                    action=request.file_action,
                )
                if not is_same_path(src, actual_path):
                    undo_action = "move_back" if request.file_action == "move" else "delete_copy"
            elif request.new_name:
                desired_name = validate_replay_filename(request.new_name)
                actual_path = relocate_replay_file(
                    src,
                    src.parent,
                    desired_name,
                    action="move",
                )
                if not is_same_path(src, actual_path):
                    undo_action = "move_back"
        except FileOpError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        result = import_replay(
            session,
            actual_path,
            target_folder_path or actual_path.parent,
        )
        if result.errors:
            try:
                if undo_action == "move_back" and actual_path.exists():
                    shutil.move(str(actual_path), str(src))
                elif undo_action == "delete_copy" and actual_path.exists():
                    actual_path.unlink()
            except OSError:
                pass
            raise HTTPException(status_code=400, detail=result.errors[0].message)

        game_id = result.game_ids[0] if result.game_ids else None
        brief = _game_brief(session, game_id) if game_id is not None else {}
        return {
            **(brief or {}),
            "folder_id": result.folder_id,
            "game_id": game_id,
            "imported": len(result.imported),
            "skipped": len(result.skipped),
            "already_exists": False,
        }


@app.post("/api/imports/raw")
async def import_raw_file(
    request: Request,
    file_name: str = Query(...),
    folder_id: int | None = Query(default=None),
) -> dict[str, Any]:
    if not file_name.lower().endswith(".sc2replay"):
        raise HTTPException(status_code=400, detail="仅支持 .SC2Replay 文件")
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="文件内容为空")

    import hashlib

    file_hash = hashlib.sha256(body).hexdigest()
    with SessionLocal() as session:
        existing_id = session.execute(
            text("SELECT id FROM games WHERE file_hash = :h"), {"h": file_hash}
        ).scalar()
        if existing_id is not None:
            brief = _game_brief(session, int(existing_id)) or {}
            return {
                **brief,
                "folder_id": brief.get("folder_id"),
                "game_id": int(existing_id),
                "imported": 0,
                "skipped": 1,
                "already_exists": True,
            }

        if folder_id is not None:
            folder_row = session.execute(
                text("SELECT id, path FROM folders WHERE id = :id"),
                {"id": folder_id},
            ).mappings().first()
            if folder_row is None:
                raise HTTPException(status_code=404, detail="目标文件夹不存在")
            target_dir = normalize_path(folder_row["path"])
        else:
            first_folder = session.execute(
                text("SELECT id, path FROM folders ORDER BY name LIMIT 1")
            ).mappings().first()
            if first_folder is None:
                raise HTTPException(status_code=400, detail="请先选择或创建一个目标文件夹")
            target_dir = normalize_path(first_folder["path"])

        try:
            dest = unique_dest_path(target_dir, file_name)
        except FileOpError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        dest.write_bytes(body)
        result = import_replay(session, dest, target_dir)
        if result.errors:
            try:
                if dest.exists():
                    dest.unlink()
            except OSError:
                pass
            raise HTTPException(status_code=400, detail=result.errors[0].message)

        game_id = result.game_ids[0] if result.game_ids else None
        brief = _game_brief(session, game_id) if game_id is not None else {}
        return {
            **(brief or {}),
            "folder_id": result.folder_id,
            "game_id": game_id,
            "imported": len(result.imported),
            "skipped": len(result.skipped),
            "already_exists": False,
        }


@app.get("/api/imports/{job_id}")
def get_import(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="import job not found")
    return job.to_dict()


@app.get("/api/folders")
def list_folders(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return rows(
        session.execute(
            text(
                """
                SELECT
                    f.id,
                    f.path,
                    f.name,
                    f.created_at,
                    count(g.id) AS game_count,
                    max(g.played_at) AS last_played
                FROM folders f
                LEFT JOIN games g ON g.folder_id = f.id
                GROUP BY f.id
                ORDER BY f.name
                """
            )
        )
    )


@app.post("/api/folders", status_code=201)
def create_folder(
    request: CreateFolderRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        if request.parent_id is not None:
            if not request.name:
                raise FileOpError("目录名不能为空")
            parent = session.execute(
                text("SELECT id, path FROM folders WHERE id = :id"),
                {"id": request.parent_id},
            ).mappings().first()
            if parent is None:
                raise HTTPException(status_code=404, detail="父目录不存在")
            target = create_child_directory(parent["path"], request.name)
        elif request.path:
            raw_path = Path(request.path).expanduser()
            if not raw_path.is_absolute():
                raise FileOpError("请输入绝对路径")
            target = ensure_directory(raw_path)
            if request.name:
                target = create_child_directory(target, request.name)
        else:
            raise FileOpError("请提供 parent_id+name 或 path")
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"创建目录失败: {exc}") from exc

    target_str = str(target)
    existing = next(
        (row for row in _all_folder_rows(session) if path_key(row["path"]) == path_key(target)),
        None,
    )
    if existing is not None:
        info = _folder_info_row(session, int(existing["id"]))
        if info is not None:
            return info

    folder_id = session.execute(
        text(
            """
            INSERT INTO folders (path, name)
            VALUES (:path, :name)
            RETURNING id
            """
        ),
        {"path": target_str, "name": target.name},
    ).scalar_one()
    session.commit()
    info = _folder_info_row(session, int(folder_id))
    assert info is not None
    return info


@app.patch("/api/folders/{folder_id}")
def update_folder(
    folder_id: int,
    request: UpdateFolderRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    folder = session.execute(
        text("SELECT id, path, name FROM folders WHERE id = :id"),
        {"id": folder_id},
    ).mappings().first()
    if folder is None:
        raise HTTPException(status_code=404, detail="folder not found")

    old_path = normalize_path(folder["path"])
    try:
        new_name = (
            validate_folder_name(request.name) if request.name is not None else folder["name"]
        )
        if request.parent_id is not None:
            parent = session.execute(
                text("SELECT id, path FROM folders WHERE id = :id"),
                {"id": request.parent_id},
            ).mappings().first()
            if parent is None:
                raise HTTPException(status_code=404, detail="目标父目录不存在")
            parent_path = normalize_path(parent["path"])
            if is_same_path(parent_path, old_path) or is_descendant_path(parent_path, old_path):
                raise FileOpError("不能将目录移动到自身或子目录中")
            new_path = parent_path / new_name
        else:
            new_path = old_path.parent / new_name

        # Guard against colliding with another tracked folder row in DB.
        for other in _all_folder_rows(session):
            if int(other["id"]) == folder_id:
                continue
            if path_key(other["path"]) == path_key(new_path):
                raise HTTPException(status_code=409, detail="目标目录已存在")

        relocated = relocate_directory(old_path, new_path)
    except HTTPException:
        raise
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"操作目录失败: {exc}") from exc

    descendants = _descendant_folders(session, str(old_path))
    affected_ids = [folder_id, *(int(row["id"]) for row in descendants)]
    new_path_str = str(relocated)

    session.execute(
        text("UPDATE folders SET path = :path, name = :name WHERE id = :id"),
        {"path": new_path_str, "name": relocated.name, "id": folder_id},
    )
    for child in descendants:
        updated_child_path = rewrite_path_prefix(child["path"], old_path, relocated)
        session.execute(
            text("UPDATE folders SET path = :path WHERE id = :id"),
            {"path": updated_child_path, "id": int(child["id"])},
        )

    games_in_tree = rows(
        session.execute(
            text("SELECT id, file_path FROM games WHERE folder_id = ANY(:ids)"),
            {"ids": affected_ids},
        )
    )
    for game in games_in_tree:
        updated_file_path = rewrite_path_prefix(game["file_path"], old_path, relocated)
        if updated_file_path != game["file_path"]:
            session.execute(
                text("UPDATE games SET file_path = :file_path WHERE id = :id"),
                {"file_path": updated_file_path, "id": int(game["id"])},
            )

    session.commit()
    info = _folder_info_row(session, folder_id)
    assert info is not None
    return info


@app.delete("/api/folders/{folder_id}")
def delete_folder(
    folder_id: int,
    delete_files: bool = Query(default=False),
    recursive: bool = Query(default=False),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    folder = session.execute(
        text("SELECT id, path, name FROM folders WHERE id = :id"),
        {"id": folder_id},
    ).mappings().first()
    if folder is None:
        raise HTTPException(status_code=404, detail="folder not found")

    target_path = normalize_path(folder["path"])
    if delete_files:
        if target_path == target_path.parent:
            raise HTTPException(status_code=400, detail="禁止删除磁盘根目录")

    delete_ids = [folder_id]
    if recursive or delete_files:
        descendants = _descendant_folders(session, str(target_path))
        delete_ids.extend(int(row["id"]) for row in descendants)

    if delete_files and target_path.exists():
        try:
            shutil.rmtree(str(target_path))
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"删除磁盘目录失败: {exc}") from exc

    session.execute(
        text("DELETE FROM folders WHERE id = ANY(:ids)"),
        {"ids": delete_ids},
    )
    session.commit()
    return {"deleted": folder_id, "deleted_ids": delete_ids, "deleted_files": delete_files}


@app.get("/api/games")
def list_games(
    folder_id: int | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    where = "WHERE folder_id = :folder_id" if folder_id is not None else ""
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if folder_id is not None:
        params["folder_id"] = folder_id
    return rows(
        session.execute(
            text(
                f"""
                SELECT *
                FROM v_game_summary
                {where}
                ORDER BY played_at DESC NULLS LAST, game_id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
    )


def _hydrate_replay_details(
    session: Session, game_ids: list[int]
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, Any], dict[int, Any]]:
    players = rows(
        session.execute(
            text(
                """
                SELECT id, game_id, pid, name, race, result, is_winner
                FROM game_players
                WHERE game_id = ANY(:ids)
                ORDER BY game_id, pid
                """
            ),
            {"ids": game_ids},
        )
    )
    units = rows(
        session.execute(
            text(
                """
                SELECT game_id, player_id, name AS unit, count(*) AS count
                FROM events
                WHERE game_id = ANY(:ids)
                  AND COALESCE((payload->>'is_building')::boolean, false) = false
                  AND (
                    kind = 'unit_born'
                    OR (
                      kind = 'unit_morph'
                      AND name IN ('Baneling', 'Ravager', 'Lurker', 'BroodLord', 'Overseer')
                    )
                  )
                GROUP BY game_id, player_id, name
                ORDER BY count(*) DESC
                """
            ),
            {"ids": game_ids},
        )
    )
    tech = rows(
        session.execute(
            text(
                """
                SELECT game_id, player_id, name AS tech, min(t_sec) AS t_sec
                FROM events
                WHERE game_id = ANY(:ids) AND kind = 'upgrade_done'
                GROUP BY game_id, player_id, name
                ORDER BY min(t_sec)
                """
            ),
            {"ids": game_ids},
        )
    )
    buildings = rows(
        session.execute(
            text(
                """
                SELECT game_id, player_id, name AS building, count(*) AS count
                FROM events
                WHERE game_id = ANY(:ids)
                  AND COALESCE((payload->>'is_building')::boolean, false) = true
                  AND kind IN ('build_done', 'unit_born', 'unit_morph')
                GROUP BY game_id, player_id, name
                ORDER BY count(*) DESC
                """
            ),
            {"ids": game_ids},
        )
    )

    units_by_player: dict[int, list[dict[str, Any]]] = {}
    for row in units:
        units_by_player.setdefault(row["player_id"], []).append(
            {"unit": row["unit"], "count": row["count"]}
        )
    for items in units_by_player.values():
        items.sort(key=lambda item: (-item["count"], item["unit"]))

    buildings_by_player: dict[int, list[dict[str, Any]]] = {}
    for row in buildings:
        buildings_by_player.setdefault(row["player_id"], []).append(
            {"building": row["building"], "count": row["count"]}
        )

    def phase_for(t_sec: float) -> str:
        if t_sec < 360:
            return "early"
        if t_sec < 840:
            return "mid"
        return "late"

    tech_by_player: dict[int, dict[str, list[dict[str, Any]]]] = {}
    for row in tech:
        phases = tech_by_player.setdefault(
            row["player_id"], {"early": [], "mid": [], "late": []}
        )
        phases[phase_for(float(row["t_sec"]))].append(
            {"tech": row["tech"], "t_sec": row["t_sec"]}
        )

    players_by_game: dict[int, list[dict[str, Any]]] = {}
    for player in players:
        player["units"] = units_by_player.get(player["id"], [])
        player["buildings"] = buildings_by_player.get(player["id"], [])
        player["tech"] = tech_by_player.get(
            player["id"], {"early": [], "mid": [], "late": []}
        )
        players_by_game.setdefault(player["game_id"], []).append(player)

    return players_by_game, units_by_player, tech_by_player


@app.get("/api/folders/{folder_id}/replays")
def list_folder_replays(
    folder_id: int,
    include_subfolders: bool = Query(default=False),
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    folder_ids = [folder_id]
    if include_subfolders:
        root_folder = session.execute(
            text("SELECT path FROM folders WHERE id = :id"), {"id": folder_id}
        ).mappings().first()
        if root_folder is not None:
            folder_ids.extend(
                int(row["id"]) for row in _descendant_folders(session, root_folder["path"])
            )

    games = rows(
        session.execute(
            text(
                """
                SELECT
                    vs.*,
                    g.file_path,
                    g.file_size
                FROM v_game_summary vs
                JOIN games g ON g.id = vs.game_id
                WHERE vs.folder_id = ANY(:folder_ids)
                ORDER BY vs.played_at DESC NULLS LAST, vs.game_id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"folder_ids": folder_ids, "limit": limit, "offset": offset},
        )
    )
    if not games:
        return []

    game_ids = [game["game_id"] for game in games]
    players_by_game, _, _ = _hydrate_replay_details(session, game_ids)
    for game in games:
        game["player_details"] = players_by_game.get(game["game_id"], [])
        game["is_analyzed"] = True
    return games


def _sibling_dirs_for(session: Session, base_dir: Path | None) -> list[dict[str, Any]]:
    if base_dir is None or not base_dir.is_dir():
        return []
    db_folders = _all_folder_rows(session)
    db_by_key = {path_key(row["path"]): int(row["id"]) for row in db_folders}
    siblings: list[dict[str, Any]] = []
    for child in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("__"):
            continue
        siblings.append(
            {
                "name": child.name,
                "path": str(child),
                "folder_id": db_by_key.get(path_key(child)),
            }
        )
    return siblings


def _account_tag_for_file(file_path: Path) -> dict[str, str]:
    """Extract account_id / handle / region info when a file lives inside .../Accounts/<acc>/<handle>/Replays/Multiplayer."""
    try:
        mp = file_path.parent
        if mp.name.lower() == "multiplayer" and mp.parent.name.lower() == "replays":
            handle_dir = mp.parent.parent
            account_dir = handle_dir.parent
            handle = handle_dir.name if "-" in handle_dir.name else ""
            account_id = account_dir.name if account_dir.name.isdigit() else ""
            code, label = region_from_handle(handle)
            return {
                "account_id": account_id,
                "handle": handle,
                "region_code": code,
                "region_label": label,
                "source_dir": str(mp),
            }
    except Exception:  # noqa: BLE001
        pass
    return {
        "account_id": "",
        "handle": "",
        "region_code": "",
        "region_label": "",
        "source_dir": str(file_path.parent),
    }


def _classify_paths_with_folders(
    session: Session,
    paths: list[Path],
    base_dir: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    db_folders = _all_folder_rows(session)
    sibling_dirs = _sibling_dirs_for(session, base_dir)

    items: list[dict[str, Any]] = []
    for file_path in paths:
        tag = _account_tag_for_file(file_path)
        try:
            meta = inspect_replay_fast(file_path)
            candidates = meta.pop("folder_match_candidates", [])
            matched_db = match_folder_for_candidates(candidates, db_folders)
            matched_disk = (
                match_folder_for_candidates(candidates, sibling_dirs)
                if sibling_dirs
                else None
            )
            meta["suggested_folder_id"] = (
                int(matched_db["id"])
                if matched_db
                else (matched_disk.get("folder_id") if matched_disk else None)
            )
            meta["suggested_folder_name"] = (
                matched_db["name"]
                if matched_db
                else (matched_disk["name"] if matched_disk else None)
            )
            meta["suggested_disk_path"] = matched_disk["path"] if matched_disk else None
            meta["error"] = None
            meta.update(tag)
            items.append(meta)
        except Exception as exc:  # noqa: BLE001
            items.append(
                {
                    "path": str(file_path),
                    "file_name": file_path.name,
                    "pretty_name": file_path.name,
                    "suggested_category": "Unknown",
                    "display_label": "Unknown",
                    "suggested_folder_id": None,
                    "suggested_folder_name": None,
                    "suggested_disk_path": None,
                    "error": str(exc),
                    **tag,
                }
            )
    return items, sibling_dirs


@app.get("/api/fs/sc2-accounts")
def list_sc2_accounts(
    path: str | None = Query(default=None),
    detect_names: bool = Query(default=True),
) -> dict[str, Any]:
    target = path.strip() if path else default_sc2_root()
    if not target:
        return {"root_path": "", "accounts": []}
    try:
        accounts = discover_sc2_accounts(target, detect_names=detect_names)
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "root_path": str(normalize_path(target)),
        "accounts": accounts,
    }


@app.get("/api/fs/account-tree")
def get_account_tree(
    path: str = Query(...),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Fast shallow directory tree for ONE account's Replays/Multiplayer folder."""
    try:
        nodes = scan_disk_folder_tree(path)
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db_counts = rows(
        session.execute(
            text(
                """
                SELECT f.id, f.path, count(g.id) AS game_count
                FROM folders f
                LEFT JOIN games g ON g.folder_id = f.id
                GROUP BY f.id
                """
            )
        )
    )
    by_path = {path_key(row["path"]): row for row in db_counts}
    for node in nodes:
        match = by_path.get(path_key(node["path"]))
        node["db_folder_id"] = int(match["id"]) if match else None
        node["analyzed_count"] = int(match["game_count"]) if match else 0

    return {
        "root_path": str(normalize_path(path)),
        "folders": nodes,
    }


@app.get("/api/fs/folder-contents")
def get_folder_contents(
    path: str = Query(...),
    include_subfolders: bool = Query(default=False),
    limit: int = Query(default=150, ge=1, le=500),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Shallow-list replays in a disk folder, enriching with DB data where already analyzed."""
    target_dir = normalize_path(path)
    if not target_dir.is_dir():
        raise HTTPException(status_code=400, detail=f"不是有效的目录: {target_dir}")

    if include_subfolders:
        files = [
            p
            for p in target_dir.rglob("*")
            if p.is_file()
            and p.suffix.lower() == ".sc2replay"
            and "__pycache__" not in p.parts
        ]
    else:
        files = [
            p
            for p in target_dir.iterdir()
            if p.is_file() and p.suffix.lower() == ".sc2replay"
        ]

    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    total_count = len(files)
    sliced = files[:limit]

    # Map existing DB games by normalized file_path (and fallback by exact file_name in folder tree).
    db_folder_rows = _all_folder_rows(session)
    relevant_folder_ids = [
        int(row["id"])
        for row in db_folder_rows
        if is_same_path(row["path"], target_dir)
        or (include_subfolders and is_descendant_path(row["path"], target_dir))
    ]

    db_games_by_path: dict[str, dict[str, Any]] = {}
    if relevant_folder_ids:
        db_games = rows(
            session.execute(
                text(
                    """
                    SELECT vs.*, g.file_path, g.file_size
                    FROM v_game_summary vs
                    JOIN games g ON g.id = vs.game_id
                    WHERE vs.folder_id = ANY(:ids)
                    """
                ),
                {"ids": relevant_folder_ids},
            )
        )
        if db_games:
            game_ids = [g["game_id"] for g in db_games]
            players_by_game, _, _ = _hydrate_replay_details(session, game_ids)
            for game in db_games:
                game["player_details"] = players_by_game.get(game["game_id"], [])
                game["is_analyzed"] = True
                db_games_by_path[path_key(game["file_path"])] = game

    items: list[dict[str, Any]] = []
    for file_path in sliced:
        analyzed = db_games_by_path.get(path_key(file_path))
        if analyzed is not None:
            items.append(analyzed)
            continue
        try:
            meta = inspect_replay_fast(file_path)
            meta.pop("folder_match_candidates", None)
            items.append(
                {
                    "game_id": None,
                    "folder_id": None,
                    "folder_name": file_path.parent.name,
                    "folder_path": str(file_path.parent),
                    "file_name": file_path.name,
                    "file_path": str(file_path),
                    "file_size": meta["file_size"],
                    "map_name": meta["map_name"],
                    "duration_sec": meta["duration_sec"],
                    "played_at": meta["played_at"],
                    "game_version": None,
                    "region": None,
                    "game_type": meta["game_type"],
                    "players": None,
                    "winner": next(
                        (p["name"] for p in meta["player_details"] if p.get("is_winner")),
                        None,
                    ),
                    "player_details": [
                        {
                            "id": idx + 1,
                            "game_id": 0,
                            "pid": p["pid"],
                            "name": p["name"],
                            "race": p["race"],
                            "result": p["result"],
                            "is_winner": p["is_winner"],
                            "units": [],
                            "buildings": [],
                            "tech": {"early": [], "mid": [], "late": []},
                        }
                        for idx, p in enumerate(meta["player_details"])
                    ],
                    "is_analyzed": False,
                    "pretty_name": meta["pretty_name"],
                    "display_label": meta["display_label"],
                    "suggested_category": meta["suggested_category"],
                }
            )
        except Exception:  # noqa: BLE001
            items.append(
                {
                    "game_id": None,
                    "folder_id": None,
                    "folder_name": file_path.parent.name,
                    "folder_path": str(file_path.parent),
                    "file_name": file_path.name,
                    "file_path": str(file_path),
                    "file_size": file_path.stat().st_size if file_path.exists() else 0,
                    "map_name": None,
                    "duration_sec": 0,
                    "played_at": None,
                    "game_version": None,
                    "region": None,
                    "game_type": None,
                    "players": None,
                    "winner": None,
                    "player_details": [],
                    "is_analyzed": False,
                }
            )

    return {
        "path": str(target_dir),
        "total": total_count,
        "truncated": total_count > len(sliced),
        "analyzed_in_view": sum(1 for item in items if item.get("is_analyzed")),
        "items": items,
    }


@app.post("/api/fs/reveal-path")
def reveal_fs_path(request: FsPathRequest) -> dict[str, Any]:
    try:
        reveal_in_file_manager(request.path)
    except FileOpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"revealed": request.path}


@app.post("/api/fs/delete-file")
def delete_fs_file(
    request: FsPathRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    target = normalize_path(request.path)
    if target.is_file():
        try:
            target.unlink()
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"删除文件失败: {exc}") from exc
    # Also clean up DB row if it was analyzed.
    for row in rows(session.execute(text("SELECT id, file_path FROM games"))):
        if path_key(row["file_path"]) == path_key(target):
            session.execute(text("DELETE FROM games WHERE id = :id"), {"id": int(row["id"])})
    session.commit()
    return {"deleted": str(target)}


@app.post("/api/fs/scan-accounts")
def scan_sc2_accounts(
    request: ScanAccountsRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    accounts: list[dict[str, Any]] = []
    if request.root_path:
        try:
            accounts = discover_sc2_accounts(request.root_path)
        except FileOpError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    selected_dirs: list[Path] = []
    if request.paths:
        selected_dirs = [normalize_path(p) for p in request.paths]
    else:
        selected_dirs = [
            normalize_path(acc["path"])
            for acc in accounts
            if acc["root_replay_count"] > 0
        ]

    library_base: Path | None = None
    if request.library_root:
        library_base = normalize_path(request.library_root)
    elif accounts:
        best = max(accounts, key=lambda a: a["subfolder_count"])
        if best["subfolder_count"] > 0:
            library_base = normalize_path(best["path"])
    elif selected_dirs:
        library_base = selected_dirs[0]

    replay_files: list[Path] = []
    for directory in selected_dirs:
        if not directory.is_dir():
            continue
        replay_files.extend(
            sorted(
                (p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == ".sc2replay"),
                key=lambda p: p.name.lower(),
            )
        )

    items, sibling_dirs = _classify_paths_with_folders(session, replay_files, library_base)
    return {
        "root_path": str(normalize_path(request.root_path)) if request.root_path else "",
        "library_root": str(library_base) if library_base else None,
        "accounts": accounts,
        "sibling_folders": sibling_dirs,
        "items": items,
    }


@app.get("/api/fs/list-replays")
def list_fs_replays(
    path: str = Query(...),
    recursive: bool = Query(default=False),
    library_root: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    root = normalize_path(path)
    if not root.is_dir():
        raise HTTPException(status_code=400, detail=f"不是有效的目录: {root}")

    lib_base = normalize_path(library_root) if library_root else None

    # Smartly handle pointing at a StarCraft II / Accounts root directory.
    accounts = discover_sc2_accounts(root) if not recursive else []
    if len(accounts) > 1 or (
        len(accounts) == 1 and not is_same_path(accounts[0]["path"], root)
    ):
        best = max(accounts, key=lambda a: a["subfolder_count"], default=None)
        library_base = (
            lib_base
            or (
                normalize_path(best["path"])
                if best and best["subfolder_count"] > 0
                else None
            )
        )
        replay_files: list[Path] = []
        for acc in accounts:
            if acc["root_replay_count"] <= 0:
                continue
            mp = normalize_path(acc["path"])
            replay_files.extend(
                sorted(
                    (p for p in mp.iterdir() if p.is_file() and p.suffix.lower() == ".sc2replay"),
                    key=lambda p: p.name.lower(),
                )
            )
        items, sibling_dirs = _classify_paths_with_folders(session, replay_files, library_base)
        return {
            "root_path": str(root),
            "library_root": str(library_base) if library_base else None,
            "accounts": accounts,
            "sibling_folders": sibling_dirs,
            "items": items,
        }

    if recursive:
        replay_files = sorted(
            (
                p
                for p in root.rglob("*")
                if p.is_file()
                and p.suffix.lower() == ".sc2replay"
                and "__pycache__" not in p.parts
            ),
            key=lambda p: str(p).lower(),
        )
    else:
        replay_files = sorted(
            (p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".sc2replay"),
            key=lambda p: p.name.lower(),
        )
    target_siblings_base = lib_base or root
    items, sibling_dirs = _classify_paths_with_folders(
        session, replay_files, target_siblings_base
    )
    return {
        "root_path": str(root),
        "library_root": str(target_siblings_base),
        "accounts": accounts,
        "sibling_folders": sibling_dirs,
        "items": items,
    }


@app.post("/api/imports/classify")
def classify_imports(
    request: ClassifyPathsRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    replay_paths = [
        normalize_path(raw)
        for raw in request.paths
        if raw.lower().endswith(".sc2replay")
    ]
    base_dir = normalize_path(request.base_dir) if request.base_dir else None
    items, sibling_dirs = _classify_paths_with_folders(session, replay_paths, base_dir)
    return {
        "sibling_folders": sibling_dirs,
        "items": items,
    }


@app.post("/api/fs/organize-file")
def organize_file_only(
    request: OrganizeFileRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    src = normalize_path(request.path)
    if not src.is_file() or src.suffix.lower() != ".sc2replay":
        raise HTTPException(status_code=400, detail=f"不是有效的录像文件: {src}")

    dest_dir: Path
    folder_id: int | None = request.folder_id
    if request.folder_id is not None:
        folder_row = session.execute(
            text("SELECT id, path FROM folders WHERE id = :id"),
            {"id": request.folder_id},
        ).mappings().first()
        if folder_row is None:
            raise HTTPException(status_code=404, detail="目标文件夹不存在")
        dest_dir = normalize_path(folder_row["path"])
    elif request.target_path:
        dest_dir = normalize_path(request.target_path)
    else:
        dest_dir = src.parent

    try:
        desired_name = (
            validate_replay_filename(request.new_name) if request.new_name else src.name
        )
        if request.file_action == "none":
            dest = relocate_replay_file(src, src.parent, desired_name, action="move")
        else:
            dest = relocate_replay_file(
                src, dest_dir, desired_name, action=request.file_action
            )
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"移动或重命名失败: {exc}") from exc

    return {
        "path": str(dest),
        "file_name": dest.name,
        "folder_id": folder_id,
        "target_dir": str(dest.parent),
    }


@app.get("/api/games/{game_id}")
def get_game(game_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    game = session.execute(
        text("SELECT * FROM v_game_summary WHERE game_id = :game_id"),
        {"game_id": game_id},
    ).mappings().first()
    if game is None:
        raise HTTPException(status_code=404, detail="game not found")

    players = rows(
        session.execute(
            text(
                """
                SELECT id, pid, name, race, team, result, is_winner, is_human, uid, color
                FROM game_players
                WHERE game_id = :game_id
                ORDER BY pid
                """
            ),
            {"game_id": game_id},
        )
    )

    event_counts = rows(
        session.execute(
            text(
                """
                SELECT kind, count(*) AS count
                FROM events
                WHERE game_id = :game_id
                GROUP BY kind
                ORDER BY kind
                """
            ),
            {"game_id": game_id},
        )
    )
    return {
        "game": dict(game),
        "players": players,
        "event_counts": event_counts,
    }


@app.patch("/api/games/{game_id}")
def update_game(
    game_id: int,
    request: UpdateGameRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    game = session.execute(
        text("SELECT id, folder_id, file_path, file_name FROM games WHERE id = :id"),
        {"id": game_id},
    ).mappings().first()
    if game is None:
        raise HTTPException(status_code=404, detail="game not found")

    target_folder_id = request.folder_id if request.folder_id is not None else int(game["folder_id"])
    folder = session.execute(
        text("SELECT id, path, name FROM folders WHERE id = :id"),
        {"id": target_folder_id},
    ).mappings().first()
    if folder is None:
        raise HTTPException(status_code=404, detail="目标文件夹不存在")

    src_path = normalize_path(game["file_path"])
    try:
        desired_name = (
            validate_replay_filename(request.file_name)
            if request.file_name is not None
            else game["file_name"]
        )
        dest_dir = normalize_path(folder["path"])
        dest_path = dest_dir / desired_name

        # If moving/renaming onto an existing tracked file, return 409 cleanly.
        if not is_same_path(src_path, dest_path) and dest_path.exists():
            raise HTTPException(status_code=409, detail=f"目标位置已存在同名文件: {desired_name}")

        if src_path.is_file():
            relocated = relocate_replay_file(src_path, dest_dir, desired_name, action="move")
        else:
            # File is already missing on disk: update DB record only if just renaming/re-homing.
            relocated = dest_path
    except HTTPException:
        raise
    except FileOpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"移动或重命名录像失败: {exc}") from exc

    session.execute(
        text(
            """
            UPDATE games
            SET folder_id = :folder_id, file_name = :file_name, file_path = :file_path
            WHERE id = :id
            """
        ),
        {
            "folder_id": target_folder_id,
            "file_name": relocated.name,
            "file_path": str(relocated),
            "id": game_id,
        },
    )
    session.commit()
    return {
        "game_id": game_id,
        "folder_id": target_folder_id,
        "folder_name": folder["name"],
        "folder_path": folder["path"],
        "file_name": relocated.name,
        "file_path": str(relocated),
    }


@app.delete("/api/games/{game_id}")
def delete_game_endpoint(
    game_id: int,
    delete_file: bool = Query(default=False),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    game = session.execute(
        text("SELECT id, file_path FROM games WHERE id = :id"), {"id": game_id}
    ).mappings().first()
    if game is None:
        raise HTTPException(status_code=404, detail="game not found")

    if delete_file:
        target = normalize_path(game["file_path"])
        if target.is_file():
            try:
                target.unlink()
            except OSError as exc:
                raise HTTPException(status_code=400, detail=f"删除磁盘文件失败: {exc}") from exc

    session.execute(text("DELETE FROM games WHERE id = :id"), {"id": game_id})
    session.commit()
    return {"deleted": game_id, "deleted_file": delete_file}


@app.post("/api/games/{game_id}/reveal")
def reveal_game(game_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    game = session.execute(
        text("SELECT file_path FROM games WHERE id = :id"), {"id": game_id}
    ).mappings().first()
    if game is None:
        raise HTTPException(status_code=404, detail="game not found")
    try:
        reveal_in_file_manager(game["file_path"])
    except FileOpError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"revealed": game["file_path"]}


@app.get("/api/games/{game_id}/timeline")
def get_timeline(
    game_id: int,
    player_id: int | None = None,
    from_sec: float | None = None,
    to_sec: float | None = None,
    kinds: str | None = None,
    limit: int = Query(default=10000, ge=1, le=50000),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    conditions = ["game_id = :game_id"]
    params: dict[str, Any] = {"game_id": game_id, "limit": limit}
    if player_id is not None:
        conditions.append("player_id = :player_id")
        params["player_id"] = player_id
    if from_sec is not None:
        conditions.append("t_sec >= :from_sec")
        params["from_sec"] = from_sec
    if to_sec is not None:
        conditions.append("t_sec <= :to_sec")
        params["to_sec"] = to_sec
    if kinds:
        kind_list = [kind.strip() for kind in kinds.split(",") if kind.strip()]
        if kind_list:
            placeholders = ", ".join(f":kind_{index}" for index in range(len(kind_list)))
            conditions.append(f"kind IN ({placeholders})")
            params.update({f"kind_{index}": kind for index, kind in enumerate(kind_list)})

    return rows(
        session.execute(
            text(
                f"""
                SELECT *
                FROM v_player_events
                WHERE {' AND '.join(conditions)}
                ORDER BY t_sec, frame, kind, name
                LIMIT :limit
                """
            ),
            params,
        )
    )


@app.get("/api/games/{game_id}/tech")
def get_tech(game_id: int, session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return rows(
        session.execute(
            text(
                """
                SELECT *
                FROM v_player_tech_timings
                WHERE game_id = :game_id
                ORDER BY t_sec
                """
            ),
            {"game_id": game_id},
        )
    )


@app.get("/api/games/{game_id}/units")
def get_units(game_id: int, session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return rows(
        session.execute(
            text(
                """
                SELECT *
                FROM v_player_units
                WHERE game_id = :game_id
                ORDER BY player_id, born_t_sec, unit_id
                """
            ),
            {"game_id": game_id},
        )
    )


@app.get("/api/games/{game_id}/buildings")
def get_buildings(game_id: int, session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return rows(
        session.execute(
            text(
                """
                SELECT *
                FROM v_player_events
                WHERE game_id = :game_id
                  AND (
                    kind IN ('build_start', 'build_done')
                    OR (kind IN ('unit_born', 'unit_died', 'unit_morph')
                        AND COALESCE((payload->>'is_building')::boolean, false))
                  )
                ORDER BY t_sec, frame, kind
                """
            ),
            {"game_id": game_id},
        )
    )


@app.get("/api/games/{game_id}/units/alive")
def get_alive_units(
    game_id: int,
    t_sec: float = Query(default=0, ge=0),
    player_id: int | None = None,
    include_workers: bool = False,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    conditions = [
        "game_id = :game_id",
        "born_t_sec <= :t_sec",
        "(died_t_sec IS NULL OR died_t_sec > :t_sec)",
        "NOT is_building",
    ]
    params: dict[str, Any] = {"game_id": game_id, "t_sec": t_sec}
    if player_id is not None:
        conditions.append("player_id = :player_id")
        params["player_id"] = player_id
    if not include_workers:
        conditions.append("NOT is_worker")

    units = rows(
        session.execute(
            text(
                f"""
                SELECT unit_type AS unit, count(*) AS count
                FROM units
                WHERE {' AND '.join(conditions)}
                GROUP BY unit_type
                ORDER BY count(*) DESC, unit_type
                """
            ),
            params,
        )
    )
    return {"t_sec": t_sec, "total": sum(item["count"] for item in units), "units": units}


@app.get("/api/games/{game_id}/units/production")
def get_unit_production(
    game_id: int,
    until_sec: float | None = None,
    player_id: int | None = None,
    include_workers: bool = False,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    conditions = ["game_id = :game_id", "kind = 'unit_born'"]
    params: dict[str, Any] = {"game_id": game_id}
    if until_sec is not None:
        conditions.append("t_sec <= :until_sec")
        params["until_sec"] = until_sec
    if player_id is not None:
        conditions.append("player_id = :player_id")
        params["player_id"] = player_id
    if not include_workers:
        conditions.append("COALESCE((payload->>'is_worker')::boolean, false) = false")
    conditions.append("COALESCE((payload->>'is_building')::boolean, false) = false")

    born = rows(
        session.execute(
            text(
                f"""
                SELECT name AS unit, count(*) AS produced
                FROM events
                WHERE {' AND '.join(conditions)}
                GROUP BY name
                ORDER BY count(*) DESC, name
                """
            ),
            params,
        )
    )

    morph_conditions = ["game_id = :game_id", "kind = 'unit_morph'"]
    morph_params: dict[str, Any] = {"game_id": game_id}
    if until_sec is not None:
        morph_conditions.append("t_sec <= :until_sec")
        morph_params["until_sec"] = until_sec
    if player_id is not None:
        morph_conditions.append("player_id = :player_id")
        morph_params["player_id"] = player_id
    morph_conditions.append("COALESCE((payload->>'is_building')::boolean, false) = false")
    morphed = rows(
        session.execute(
            text(
                f"""
                SELECT name AS unit, count(*) AS produced
                FROM events
                WHERE {' AND '.join(morph_conditions)}
                GROUP BY name
                ORDER BY count(*) DESC, name
                """
            ),
            morph_params,
        )
    )
    return {"born": born, "morphed": morphed}


@app.get("/api/games/{game_id}/stats")
def get_stats(
    game_id: int,
    player_id: int | None = None,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    where = "AND player_id = :player_id" if player_id is not None else ""
    params: dict[str, Any] = {"game_id": game_id}
    if player_id is not None:
        params["player_id"] = player_id
    return rows(
        session.execute(
            text(
                f"""
                SELECT *
                FROM v_player_stats
                WHERE game_id = :game_id {where}
                ORDER BY player_id, t_sec
                """
            ),
            params,
        )
    )


@app.get("/api/games/{game_id}/features")
def get_features(game_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    row = session.execute(
        text("SELECT * FROM v_game_features WHERE game_id = :game_id"),
        {"game_id": game_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="game not found")
    return dict(row)


def main() -> None:
    import uvicorn

    global _uvicorn_server
    config = uvicorn.Config(
        "sc2analyzer.api:app",
        host=os.environ.get("SC2_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("SC2_API_PORT", "8765")),
        reload=False,
    )
    _uvicorn_server = uvicorn.Server(config)
    _uvicorn_server.run()


if __name__ == "__main__":
    main()
