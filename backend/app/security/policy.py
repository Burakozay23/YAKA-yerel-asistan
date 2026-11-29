"""İzin katmanı: bir araç çağrısının çalışıp çalışamayacağına karar verir.

Bu karar tamamen kodla verilir; LLM'e sorulmaz. Model ne üretirse üretsin,
YÜKSEK riskli bir işlem kullanıcı onayı olmadan çalışamaz.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from app.tools.base import Risk, ToolSpec


class Action(str, Enum):
    ALLOW = "izin"
    APPROVE = "onay_gerekli"
    DENY = "ret"


@dataclass(frozen=True)
class Decision:
    action: Action
    risk: Risk
    reason: str


def decide(spec: ToolSpec, params: dict[str, Any]) -> Decision:
    """Risk ve config ayarlarına göre karar verir.

    Kurallar:
    - Kapalı araç → ret.
    - Risk = aracın riski ve (varsa) parametreye göre hesaplanan riskin büyüğü.
    - ``require_approval: true`` → her zaman onay.
    - Risk YÜKSEK → her zaman onay (config bunu kaldıramaz; güvenlik tabanı).
    - Diğer durumlar → izin.
    """
    if not spec.enabled:
        return Decision(Action.DENY, spec.risk, "araç devre dışı")

    risk = spec.risk
    if spec.assess is not None:
        try:
            risk = max(risk, spec.assess(params))
        except Exception:
            risk = Risk.YUKSEK  # risk hesaplanamıyorsa en temkinli seçenek

    if spec.require_approval is True:
        return Decision(Action.APPROVE, risk, "config: her zaman onay")
    if risk >= Risk.YUKSEK:
        return Decision(Action.APPROVE, risk, "yüksek risk")
    return Decision(Action.ALLOW, risk, "düşük/orta risk")
