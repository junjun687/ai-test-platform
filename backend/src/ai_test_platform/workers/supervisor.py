"""Managed in-process worker for the desktop sidecar lifecycle."""

from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from ai_test_platform.application.execution_reconciliation import recover_interrupted_worker_jobs
from ai_test_platform.settings import Settings
from ai_test_platform.workers.execution import run_worker_loop


logger = logging.getLogger(__name__)


class EmbeddedWorkerSupervisor:
    """Own one durable queue worker for the lifetime of the API process."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._worker_id = settings.embedded_worker_id.strip() or "desktop-sidecar"
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._failure: str | None = None
        self._recovery: dict[str, Any] = {
            "worker_id": self._worker_id,
            "recovered_count": 0,
            "cancelled_count": 0,
            "recovered": [],
            "cancelled": [],
        }

    @property
    def worker_id(self) -> str:
        return self._worker_id

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._failure = None
        if self._settings.embedded_worker_recover_interrupted:
            with self._session_factory() as session:
                self._recovery = recover_interrupted_worker_jobs(
                    session,
                    self._settings,
                    self._worker_id,
                )
                session.commit()
        self._thread = threading.Thread(
            target=self._run,
            name=f"embedded-worker-{self._worker_id}",
            daemon=True,
        )
        self._thread.start()

    def wake(self) -> None:
        self._wake_event.set()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=max(timeout, 0.0))

    def status(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "worker_id": self._worker_id,
            "running": self.running,
            "failure": self._failure,
            "recovery": self._recovery,
        }

    def _run(self) -> None:
        try:
            run_worker_loop(
                self._session_factory,
                self._settings,
                worker_id=self._worker_id,
                poll_interval=max(self._settings.embedded_worker_poll_interval_seconds, 0.01),
                stop_event=self._stop_event,
                wake_event=self._wake_event,
            )
        except Exception as exc:  # pragma: no cover - surfaced through runtimez
            self._failure = str(exc)
            logger.exception("embedded worker %s stopped unexpectedly", self._worker_id)

