"""Görev (task) yönetimi.

Telefondan gelen her mesaj bir görev başlatır. Görev arka planda çalışır; telefon
``GET /api/tasks/{id}`` ile durumu ~1 sn arayla sorar (polling).

Durumlar: running → (waiting_approval) → completed | failed
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from app.agent.conversation import Action
from app.security.approvals import Approval

_MAX_TASKS = 100


@dataclass
class Step:
    tool: str
    status: str = "running"      # running | waiting_approval | done | error | rejected
    summary: str = ""
    risk: str | None = None

    def public(self) -> dict[str, Any]:
        return {"tool": self.tool, "status": self.status, "summary": self.summary, "risk": self.risk}


@dataclass
class Task:
    id: str
    message: str
    status: str = "running"
    phase: str = "Düşünüyor…"
    steps: list[Step] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)  # sohbet geçmişi için (telefona gönderilmez)
    offered_tools: list[str] | None = None  # araç seçicinin bu mesaj için seçtikleri (None = hepsi)
    pending: Approval | None = None
    answer: str | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    @property
    def finished(self) -> bool:
        return self.status in {"completed", "failed"}

    def public(self) -> dict[str, Any]:
        return {
            "task_id": self.id,
            "status": self.status,
            "phase": self.phase,
            "steps": [s.public() for s in self.steps],
            "pending_approval": self.pending.public() if self.pending else None,
            "answer": self.answer,
            "error": self.error,
        }


class TaskManager:
    def __init__(self) -> None:
        self._tasks: OrderedDict[str, Task] = OrderedDict()

    def active(self) -> Task | None:
        for task in reversed(self._tasks.values()):
            if not task.finished:
                return task
        return None

    def create(self, message: str) -> Task:
        task = Task(id="t_" + secrets.token_urlsafe(9), message=message)
        self._tasks[task.id] = task
        while len(self._tasks) > _MAX_TASKS:
            oldest_id, oldest = next(iter(self._tasks.items()))
            if not oldest.finished:
                break
            del self._tasks[oldest_id]
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)
