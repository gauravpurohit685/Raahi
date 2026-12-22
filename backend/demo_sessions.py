"""Small, bounded set of isolated synthetic demo stores for one Render process."""

from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path

from fastapi import HTTPException

from backend.services.engine import RaahiService


class DemoSessions:
    def __init__(self, template_db: Path, max_sessions: int = 32) -> None:
        self.template_db = template_db
        self.directory = template_db.parent / "raahi_sessions"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.max_sessions = max_sessions
        self._lock = threading.RLock()
        self._services: dict[str, RaahiService] = {}

    def get(self, session_id: str) -> RaahiService:
        if not re.fullmatch(r"[0-9a-f]{32}", session_id):
            raise HTTPException(status_code=400, detail="Invalid demo session identifier.")
        with self._lock:
            if session_id in self._services:
                return self._services[session_id]
            if len(self._services) >= self.max_sessions:
                raise HTTPException(status_code=503, detail="The public demo is at session capacity. Please retry later.")
            db_path = self.directory / f"{session_id}.sqlite3"
            shutil.copyfile(self.template_db, db_path)
            service = RaahiService(db_path=db_path, reset_public_demo=False)
            self._services[session_id] = service
            return service

    def find_customer_token(self, token: str) -> RaahiService | None:
        with self._lock:
            for service in self._services.values():
                if service.storage.load_customer_by_token(token) is not None:
                    return service
        return None
