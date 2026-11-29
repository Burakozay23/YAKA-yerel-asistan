"""Kullanıcı onayı mekanizması.

Bir onay kaydı yalnızca gösterilen araç ve parametreler için geçerlidir:
- Araç adı + sıralanmış parametrelerden bir parmak izi (SHA-256) çıkarılır.
- Çalıştırmadan hemen önce parmak izi yeniden hesaplanır; değişmişse işlem yapılmaz.
- Onay tek kullanımlıktır ve belirli bir süre sonra (varsayılan 120 sn) geçersiz olur.
- Kullanıcı reddederse veya süre dolarsa işlem kesinlikle çalışmaz.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ApprovalState(str, Enum):
    PENDING = "bekliyor"
    APPROVED = "onaylandi"
    REJECTED = "reddedildi"
    EXPIRED = "suresi_doldu"
    USED = "kullanildi"


def fingerprint(tool: str, params: dict[str, Any]) -> str:
    canonical = json.dumps({"tool": tool, "params": params}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class Approval:
    id: str
    task_id: str
    tool: str
    params: dict[str, Any]
    risk: str
    description: str
    fingerprint: str
    expires_at: float
    state: ApprovalState = ApprovalState.PENDING
    event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    def remaining_seconds(self) -> int:
        return max(0, int(self.expires_at - time.time()))

    def public(self) -> dict[str, Any]:
        """Telefona gönderilen hali."""
        return {
            "approval_id": self.id,
            "tool": self.tool,
            "params": self.params,
            "risk": self.risk,
            "description": self.description,
            "expires_in": self.remaining_seconds(),
        }


class ApprovalError(Exception):
    pass


class ApprovalStore:
    def __init__(self, ttl_seconds: int = 120) -> None:
        self.ttl = ttl_seconds
        self._items: dict[str, Approval] = {}

    def create(self, *, task_id: str, tool: str, params: dict[str, Any], risk: str, description: str) -> Approval:
        self._cleanup()
        approval = Approval(
            id="a_" + secrets.token_urlsafe(9),
            task_id=task_id,
            tool=tool,
            params=params,
            risk=risk,
            description=description,
            fingerprint=fingerprint(tool, params),
            expires_at=time.time() + self.ttl,
        )
        self._items[approval.id] = approval
        return approval

    def get(self, approval_id: str) -> Approval | None:
        return self._items.get(approval_id)

    def resolve(self, approval_id: str, approve: bool) -> Approval:
        """Telefondan gelen kararı kaydeder."""
        approval = self._items.get(approval_id)
        if approval is None:
            raise ApprovalError("Onay kaydı bulunamadı.")
        if approval.state is not ApprovalState.PENDING:
            raise ApprovalError("Bu onay zaten sonuçlanmış.")
        if time.time() > approval.expires_at:
            approval.state = ApprovalState.EXPIRED
            approval.event.set()
            raise ApprovalError("Onay süresi dolmuş; işlem iptal edildi.")
        approval.state = ApprovalState.APPROVED if approve else ApprovalState.REJECTED
        approval.event.set()
        return approval

    async def wait(self, approval: Approval) -> ApprovalState:
        """Kullanıcı karar verene ya da süre dolana kadar bekler."""
        try:
            await asyncio.wait_for(approval.event.wait(), timeout=max(0.0, approval.expires_at - time.time()))
        except asyncio.TimeoutError:
            if approval.state is ApprovalState.PENDING:
                approval.state = ApprovalState.EXPIRED
        return approval.state

    def consume(self, approval: Approval, tool: str, params: dict[str, Any]) -> bool:
        """Çalıştırmadan hemen önce çağrılır. Onay geçerliyse ``True`` döner ve onayı tüketir."""
        if approval.state is not ApprovalState.APPROVED:
            return False
        if time.time() > approval.expires_at + 5:  # karar ile çalıştırma arasında küçük tolerans
            approval.state = ApprovalState.EXPIRED
            return False
        if fingerprint(tool, params) != approval.fingerprint:
            approval.state = ApprovalState.REJECTED
            return False
        approval.state = ApprovalState.USED
        return True

    def cancel_for_task(self, task_id: str) -> None:
        for approval in self._items.values():
            if approval.task_id == task_id and approval.state is ApprovalState.PENDING:
                approval.state = ApprovalState.REJECTED
                approval.event.set()

    def _cleanup(self) -> None:
        now = time.time()
        stale = [k for k, a in self._items.items() if a.state is not ApprovalState.PENDING and now - a.expires_at > 600]
        for key in stale:
            del self._items[key]
