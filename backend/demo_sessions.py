"""Small, bounded set of isolated ephemeral demo stores for one Render/API process."""

from __future__ import annotations

import re
import shutil
import threading
import time
from pathlib import Path

from fastapi import HTTPException

from backend.services.engine import RaahiService


class DemoSessions:
    def __init__(
        self,
        template_db: Path,
        max_sessions: int = 32,
        ttl_seconds: float = 1800.0,
    ) -> None:
        self.template_db = template_db
        self.directory = template_db.parent / "raahi_sessions"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.max_sessions = max_sessions
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._services: dict[str, RaahiService] = {}
        self._last_used: dict[str, float] = {}
        self._cleanup_stale_files()

    def _cleanup_stale_files(self) -> None:
        """Remove any orphaned ephemeral session SQLite databases and caches on startup."""
        for item in self.directory.iterdir():
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                elif ".sqlite3" in item.name:
                    item.unlink(missing_ok=True)
            except OSError:
                pass

    def _remove_session_files(self, session_id: str) -> None:
        for suffix in (".sqlite3", ".sqlite3-wal", ".sqlite3-shm"):
            p = self.directory / f"{session_id}{suffix}"
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        cache_dir = self.directory / f"{session_id}_cache"
        if cache_dir.exists():
            shutil.rmtree(cache_dir, ignore_errors=True)

    def prune_expired(self) -> int:
        """Release expired sessions, shut down executors, and delete temporary files."""
        now = time.monotonic()
        removed = 0
        with self._lock:
            expired_ids = [
                sid
                for sid, ts in self._last_used.items()
                if (now - ts) >= self.ttl_seconds
            ]
            for sid in expired_ids:
                svc = self._services.pop(sid, None)
                self._last_used.pop(sid, None)
                if svc is not None:
                    svc.close()
                self._remove_session_files(sid)
                removed += 1
        return removed

    def active_count(self) -> int:
        with self._lock:
            return len(self._services)

    def get(self, session_id: str) -> RaahiService:
        if not re.fullmatch(r"[0-9a-f]{32}", session_id):
            raise HTTPException(status_code=400, detail="Invalid demo session identifier.")
        with self._lock:
            self.prune_expired()
            now = time.monotonic()
            if session_id in self._services:
                self._last_used[session_id] = now
                return self._services[session_id]
            if len(self._services) >= self.max_sessions:
                raise HTTPException(
                    status_code=503,
                    detail="The public demo is at session capacity. Please retry later.",
                )
            db_path = self.directory / f"{session_id}.sqlite3"
            cache_dir = self.directory / f"{session_id}_cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.template_db, db_path)
            service = RaahiService(db_path=db_path, reset_public_demo=False, cache_dir=cache_dir)
            self._services[session_id] = service
            self._last_used[session_id] = now
            return service

    def find_customer_token(self, token: str) -> RaahiService | None:
        with self._lock:
            self.prune_expired()
            now = time.monotonic()
            for sid, service in self._services.items():
                if service.storage.load_customer_by_token(token) is not None:
                    self._last_used[sid] = now
                    return service
        return None

    def close_all(self) -> None:
        with self._lock:
            for sid, svc in list(self._services.items()):
                svc.close()
                self._remove_session_files(sid)
            self._services.clear()
            self._last_used.clear()
