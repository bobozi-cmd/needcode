"""SQLite persistence layer for NeedCode practice sessions and submission history."""

from __future__ import annotations

import difflib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from needcode.exceptions import WorkspaceError
from needcode.models.practice import DraftState, PracticeStatus, SubmissionRecord
from needcode.paths import NeedCodePaths, get_paths


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


class PracticeStore:
    """Tracks active problem, draft workspaces, elapsed time, and submission history."""

    def __init__(self, paths: NeedCodePaths | None = None) -> None:
        self.paths = paths or get_paths()
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        self.paths.submissions_dir.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.paths.db_file))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS drafts (
                    problem_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    workspace_dir TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                    attempt_number INTEGER NOT NULL DEFAULT 1,
                    container_name TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS submissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    problem_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    elapsed_seconds INTEGER NOT NULL,
                    user_test_passed INTEGER NOT NULL,
                    verify_test_passed INTEGER NOT NULL,
                    overall_passed INTEGER NOT NULL,
                    user_test_output TEXT NOT NULL,
                    verify_test_output TEXT NOT NULL,
                    snapshot_dir TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    files_json TEXT NOT NULL DEFAULT '[]'
                );
                """
            )

    # --- Active Problem Pointer ---

    def set_active_problem(self, problem_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO kv_state(key, value) VALUES('active_problem', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (problem_id,),
            )

    def get_active_problem(self) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM kv_state WHERE key='active_problem'"
            ).fetchone()
            return str(row["value"]) if row else None

    # --- Draft Management ---

    def upsert_draft(
        self,
        *,
        problem_id: str,
        source: str,
        workspace_dir: Path,
        container_name: str,
        reset_attempt: bool = False,
    ) -> DraftState:
        now = utc_now_iso()
        existing = self.get_draft(problem_id)

        if existing is None:
            status = PracticeStatus.DRAFT
            started_at = now
            elapsed = 0
            attempt = 1
        elif reset_attempt:
            # Redo increments attempt counter while preserving whether ever solved?
            # Keep status as DRAFT during active redo so user sees work in progress;
            # historical submissions preserve solved history.
            status = PracticeStatus.DRAFT
            started_at = now
            elapsed = 0
            attempt = existing.attempt_number + 1
        else:
            status = existing.status
            started_at = existing.started_at
            elapsed = existing.elapsed_seconds
            attempt = existing.attempt_number

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO drafts(
                    problem_id, source, workspace_dir, status, started_at,
                    updated_at, elapsed_seconds, attempt_number, container_name
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(problem_id) DO UPDATE SET
                    source=excluded.source,
                    workspace_dir=excluded.workspace_dir,
                    status=excluded.status,
                    started_at=excluded.started_at,
                    updated_at=excluded.updated_at,
                    elapsed_seconds=excluded.elapsed_seconds,
                    attempt_number=excluded.attempt_number,
                    container_name=excluded.container_name
                """,
                (
                    problem_id,
                    source,
                    str(workspace_dir.resolve()),
                    status.value,
                    started_at,
                    now,
                    elapsed,
                    attempt,
                    container_name,
                ),
            )
        self.set_active_problem(problem_id)
        return self.get_draft(problem_id)  # type: ignore[return-value]

    def get_draft(self, problem_id: str) -> DraftState | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM drafts WHERE problem_id = ?", (problem_id,)
            ).fetchone()
        if not row:
            return None
        return self._row_to_draft(row)

    def list_drafts(self) -> list[DraftState]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM drafts ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_draft(r) for r in rows]

    def status_map(self) -> dict[str, PracticeStatus]:
        """Return problem_id -> PracticeStatus across drafts & solved submissions."""
        result: dict[str, PracticeStatus] = {}
        with self._connect() as conn:
            for row in conn.execute("SELECT problem_id, status FROM drafts").fetchall():
                result[str(row["problem_id"])] = PracticeStatus(str(row["status"]))
            for row in conn.execute(
                "SELECT DISTINCT problem_id FROM submissions WHERE overall_passed = 1"
            ).fetchall():
                pid = str(row["problem_id"])
                if result.get(pid) != PracticeStatus.DRAFT:
                    result[pid] = PracticeStatus.SOLVED
        return result

    def compute_elapsed_seconds(self, draft: DraftState) -> int:
        try:
            delta = int(
                (datetime.now(timezone.utc) - _parse_iso(draft.started_at)).total_seconds()
            )
            return max(draft.elapsed_seconds, max(0, delta))
        except ValueError:
            return draft.elapsed_seconds

    def touch_draft(
        self,
        problem_id: str,
        *,
        status: PracticeStatus | None = None,
        elapsed_seconds: int | None = None,
    ) -> None:
        draft = self.get_draft(problem_id)
        if draft is None:
            return
        new_status = (status or draft.status).value
        new_elapsed = (
            elapsed_seconds
            if elapsed_seconds is not None
            else self.compute_elapsed_seconds(draft)
        )
        with self._connect() as conn:
            conn.execute(
                "UPDATE drafts SET status=?, updated_at=?, elapsed_seconds=? WHERE problem_id=?",
                (new_status, utc_now_iso(), new_elapsed, problem_id),
            )

    def delete_draft(self, problem_id: str) -> bool:
        """Delete draft record for `problem_id` and clear `active_problem` if it pointed there."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM drafts WHERE problem_id = ?", (problem_id,))
            deleted = cur.rowcount > 0
            conn.execute(
                "DELETE FROM kv_state WHERE key = 'active_problem' AND value = ?",
                (problem_id,),
            )
        return deleted

    def delete_submissions(self, problem_id: str) -> int:
        """Delete all submission records and snapshot directories for `problem_id`."""
        records = self.list_submissions(problem_id=problem_id, limit=10000)
        for rec in records:
            if rec.snapshot_dir.exists() and rec.snapshot_dir.is_dir():
                shutil.rmtree(rec.snapshot_dir, ignore_errors=True)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM submissions WHERE problem_id = ?", (problem_id,))
            return int(cur.rowcount)

    @staticmethod
    def _row_to_draft(row: sqlite3.Row) -> DraftState:
        return DraftState(
            problem_id=str(row["problem_id"]),
            source=str(row["source"]),
            workspace_dir=Path(str(row["workspace_dir"])),
            status=PracticeStatus(str(row["status"])),
            started_at=str(row["started_at"]),
            updated_at=str(row["updated_at"]),
            elapsed_seconds=int(row["elapsed_seconds"]),
            attempt_number=int(row["attempt_number"]),
            container_name=str(row["container_name"]),
        )

    # --- Submissions & Snapshots ---

    def record_submission(
        self,
        *,
        problem_id: str,
        source: str,
        attempt_number: int,
        elapsed_seconds: int,
        user_test_passed: bool,
        verify_test_passed: bool,
        user_test_output: str,
        verify_test_output: str,
        workspace_dir: Path,
        snapshot_files: list[str],
        notes: str = "",
    ) -> SubmissionRecord:
        created_at = utc_now_iso()
        overall_passed = bool(user_test_passed and verify_test_passed)

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO submissions(
                    problem_id, source, attempt_number, created_at, elapsed_seconds,
                    user_test_passed, verify_test_passed, overall_passed,
                    user_test_output, verify_test_output, snapshot_dir, notes, files_json
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    problem_id,
                    source,
                    attempt_number,
                    created_at,
                    elapsed_seconds,
                    int(user_test_passed),
                    int(verify_test_passed),
                    int(overall_passed),
                    user_test_output,
                    verify_test_output,
                    "",
                    notes,
                    json.dumps(snapshot_files),
                ),
            )
            sub_id = int(cur.lastrowid)

        snap_dir = self.paths.submissions_dir / f"{sub_id:06d}_{problem_id}"
        snap_dir.mkdir(parents=True, exist_ok=True)
        saved_files: list[str] = []
        for rel in snapshot_files:
            src_file = workspace_dir / rel
            if src_file.is_file():
                dst_file = snap_dir / rel
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
                saved_files.append(rel)

        with self._connect() as conn:
            conn.execute(
                "UPDATE submissions SET snapshot_dir=?, files_json=? WHERE id=?",
                (str(snap_dir), json.dumps(saved_files), sub_id),
            )

        if overall_passed:
            self.touch_draft(
                problem_id,
                status=PracticeStatus.SOLVED,
                elapsed_seconds=elapsed_seconds,
            )
        else:
            self.touch_draft(problem_id, elapsed_seconds=elapsed_seconds)

        return self.get_submission(sub_id)  # type: ignore[return-value]

    def get_submission(self, submission_id: int) -> SubmissionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM submissions WHERE id = ?", (submission_id,)
            ).fetchone()
        return self._row_to_submission(row) if row else None

    def list_submissions(
        self, *, problem_id: str | None = None, limit: int = 50
    ) -> list[SubmissionRecord]:
        with self._connect() as conn:
            if problem_id:
                rows = conn.execute(
                    "SELECT * FROM submissions WHERE problem_id = ? ORDER BY id DESC LIMIT ?",
                    (problem_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM submissions ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_submission(r) for r in rows]

    def diff_submissions(self, sub_id_a: int, sub_id_b: int) -> str:
        rec_a = self.get_submission(sub_id_a)
        rec_b = self.get_submission(sub_id_b)
        if rec_a is None:
            raise WorkspaceError(f"Submission #{sub_id_a} not found.")
        if rec_b is None:
            raise WorkspaceError(f"Submission #{sub_id_b} not found.")

        all_files = sorted(set(rec_a.files) | set(rec_b.files))
        chunks: list[str] = []
        for rel in all_files:
            path_a = rec_a.snapshot_dir / rel
            path_b = rec_b.snapshot_dir / rel
            lines_a = (
                path_a.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
                if path_a.is_file()
                else []
            )
            lines_b = (
                path_b.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
                if path_b.is_file()
                else []
            )
            diff = list(
                difflib.unified_diff(
                    lines_a,
                    lines_b,
                    fromfile=f"#{sub_id_a}/{rel}",
                    tofile=f"#{sub_id_b}/{rel}",
                )
            )
            if diff:
                chunks.append("".join(diff))
        return "\n".join(chunks)

    @staticmethod
    def _row_to_submission(row: sqlite3.Row) -> SubmissionRecord:
        try:
            files = json.loads(str(row["files_json"]))
        except json.JSONDecodeError:
            files = []
        return SubmissionRecord(
            id=int(row["id"]),
            problem_id=str(row["problem_id"]),
            source=str(row["source"]),
            attempt_number=int(row["attempt_number"]),
            created_at=str(row["created_at"]),
            elapsed_seconds=int(row["elapsed_seconds"]),
            user_test_passed=bool(row["user_test_passed"]),
            verify_test_passed=bool(row["verify_test_passed"]),
            overall_passed=bool(row["overall_passed"]),
            user_test_output=str(row["user_test_output"]),
            verify_test_output=str(row["verify_test_output"]),
            snapshot_dir=Path(str(row["snapshot_dir"])),
            notes=str(row["notes"]),
            files=[str(f) for f in files],
        )
