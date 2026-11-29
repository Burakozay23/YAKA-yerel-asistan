"""Ajan döngüsü: kullanıcı mesajı → model → araç çağrısı → doğrulama → izin → çalıştırma → model.

Bir mesajın yolculuğu:

1. Sistem promptu + (varsa) kısa geçmiş + kullanıcı mesajı, araç şemalarıyla birlikte modele gider.
2. Model ya doğrudan cevap verir ya da bir/birkaç ``tool_call`` üretir.
3. Her çağrı için:
   a. Araç gerçekten var mı? (yoksa hata modele geri döner)
   b. Parametreler şemaya uyuyor mu? (Pydantic / JSON Schema doğrulaması)
   c. İzin katmanı karar verir: izin / onay gerekli / ret.
   d. Onay gerekiyorsa görev "waiting_approval" olur; telefondan karar beklenir.
   e. Araç zaman aşımıyla çalıştırılır; sonuç (veya güvenli hata mesajı) modele geri verilir.
4. Model sonuçlara bakarak Türkçe son cevabı yazar.

Sonsuz döngüye karşı bir mesajda en fazla ``max_tool_calls`` araç çağrısı yapılır.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from typing import Any

from app.agent.conversation import Action as HistoryAction, Conversation
from app.agent.prompts import build_system_prompt
from app.agent.router import ToolRouter
from app.agent.tasks import Step, Task
from app.llm.ollama_client import ChatModel, LLMError, normalize_tool_calls, strip_thinking
from app.security.approvals import ApprovalState, ApprovalStore
from app.security.policy import Action, decide
from app.storage.db import Database
from app.tools.base import ParamError, ToolError
from app.tools.registry import ToolRegistry

log = logging.getLogger(__name__)

_MAX_RESULT_CHARS = 12_000


def _to_tool_message(name: str, result: dict[str, Any]) -> dict[str, Any]:
    content = json.dumps(result, ensure_ascii=False, default=str)
    if len(content) > _MAX_RESULT_CHARS:
        content = content[:_MAX_RESULT_CHARS] + '…"(kırpıldı)"'
    return {"role": "tool", "tool_name": name, "content": content}


class Agent:
    def __init__(
        self,
        *,
        llm: ChatModel,
        registry: ToolRegistry,
        approvals: ApprovalStore,
        db: Database,
        conversation: Conversation,
        max_tool_calls: int,
        tool_timeout: float,
        docstring_mode: str = "full",
        router: ToolRouter | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.approvals = approvals
        self.db = db
        self.conversation = conversation
        self.max_tool_calls = max_tool_calls
        self.tool_timeout = tool_timeout
        self.docstring_mode = docstring_mode
        self.router = router

    # ------------------------------------------------------------------ ana döngü
    async def run(self, task: Task) -> None:
        try:
            answer = await self._run(task)
            task.answer = answer
            task.status = "completed"
            self.conversation.add_turn(task.message, answer, task.actions)
        except LLMError as exc:
            task.status = "failed"
            task.error = str(exc)
        except Exception:  # beklenmeyen hata: ayrıntı logda, telefona genel mesaj
            error_id = secrets.token_hex(3).upper()
            log.exception("Görev hatası #%s", error_id)
            task.status = "failed"
            task.error = f"Beklenmeyen bir hata oluştu (#{error_id})."
        finally:
            task.pending = None
            task.phase = ""
            task.finished_at = time.time()
            self.approvals.cancel_for_task(task.id)

    async def _run(self, task: Task) -> str:
        messages: list[dict[str, Any]] = [{"role": "system", "content": build_system_prompt()}]
        messages += self.conversation.messages()
        messages.append({"role": "user", "content": task.message})
        secilen = None
        if self.router is not None:
            secim = await self.router.sec(task.message, ek=self.conversation.son_araclar())
            secilen = secim.araclar
            if secilen is not None:
                log.debug("Araç seçici: %s", secim.puanlar)
        task.offered_tools = secilen
        tools = self.registry.ollama_tools(self.docstring_mode, names=secilen)

        calls_done = 0
        for _round in range(self.max_tool_calls + 1):
            task.phase = "Düşünüyor…"
            reply = await self.llm.chat(messages, tools)
            calls = normalize_tool_calls(reply)
            log.debug("Model cevabı: tool_calls=%s içerik=%r", [c["name"] for c in calls], (reply.get("content") or "")[:200])
            if not calls:
                answer = strip_thinking(reply.get("content") or "")
                return answer or "İşlem tamamlandı."

            messages.append(
                {"role": "assistant", "content": reply.get("content") or "", "tool_calls": reply.get("tool_calls")}
            )
            for call in calls:
                if calls_done >= self.max_tool_calls:
                    result = {"ok": False, "hata": "Bu mesaj için araç çağrısı sınırına ulaşıldı."}
                else:
                    calls_done += 1
                    result = await self.handle_call(task, call["name"], call["arguments"])
                messages.append(_to_tool_message(call["name"], result))

        return "İstek çok fazla adım gerektirdi. Lütfen daha basit parçalara bölün."

    # ------------------------------------------------------------------ tek araç çağrısı
    async def handle_call(self, task: Task, name: str, args: dict[str, Any]) -> dict[str, Any]:
        step = Step(tool=name)
        task.steps.append(step)
        spec = self.registry.get(name)

        # a) araç var mı?
        if spec is None:
            step.status, step.summary = "error", "Bilinmeyen araç"
            self._audit(task, name, "?", args, "-", "ret", "bilinmeyen_arac")
            return {"ok": False, "hata": f"'{name}' adında bir araç yok. Listeden bir araç seç veya araçsız cevap ver."}

        # b) parametre doğrulama
        try:
            params = spec.validate(args)
        except ParamError as exc:
            step.status, step.summary = "error", "Geçersiz parametre"
            self._audit(task, name, spec.source, args, spec.risk.name, "ret", "gecersiz_parametre", error=str(exc))
            return {"ok": False, "hata": "Geçersiz parametre", "ayrinti": exc.details}

        # c) ön kontrol: hedef gerçekten var mı, izin var mı? (boşuna onay kartı çıkmasın)
        if spec.precheck is not None:
            try:
                spec.precheck(params)
            except ToolError as exc:
                step.status, step.summary = "error", str(exc)
                self._audit(task, name, spec.source, params, spec.risk.name, "on_kontrol", "hata", error=str(exc))
                task.actions.append(HistoryAction(tool=name, arguments=params, ok=False, summary=str(exc)))
                return {"ok": False, "hata": str(exc)}

        # d) izin kararı
        decision = decide(spec, params)

        def remember(ok: bool, summary: str) -> None:
            task.actions.append(HistoryAction(tool=name, arguments=params, ok=ok, summary=summary))

        step.risk = decision.risk.name
        if decision.action is Action.DENY:
            step.status, step.summary = "error", "İzin verilmedi"
            self._audit(task, name, spec.source, params, decision.risk.name, "ret", decision.reason)
            remember(False, "Araç kullanılamaz")
            return {"ok": False, "hata": "Bu araç şu anda kullanılamaz."}

        # e) onay
        if decision.action is Action.APPROVE:
            approval = self.approvals.create(
                task_id=task.id,
                tool=name,
                params=params,
                risk=decision.risk.name,
                description=spec.describe(params),
            )
            task.pending = approval
            task.status = "waiting_approval"
            task.phase = "Onayınız bekleniyor…"
            step.status = "waiting_approval"
            state = await self.approvals.wait(approval)
            task.pending = None
            task.status = "running"
            if state is not ApprovalState.APPROVED or not self.approvals.consume(approval, name, params):
                expired = state is ApprovalState.EXPIRED
                step.status = "rejected"
                step.summary = "Onay süresi doldu" if expired else "Kullanıcı reddetti"
                self._audit(task, name, spec.source, params, decision.risk.name, "onay", state.value)
                remember(False, step.summary)
                return {
                    "ok": False,
                    "hata": "Onay süresi doldu; işlem yapılmadı." if expired else "Kullanıcı bu işlemi onaylamadı; işlem yapılmadı.",
                }
            decision_label = "onaylandi"
        else:
            decision_label = "izin"

        # f) çalıştırma
        task.phase = f"Çalıştırılıyor: {name}"
        step.status = "running"
        started = time.perf_counter()
        try:
            data = await asyncio.wait_for(spec.run(params), timeout=self.tool_timeout)
        except ToolError as exc:
            step.status, step.summary = "error", str(exc)
            self._audit(task, name, spec.source, params, decision.risk.name, decision_label, "hata",
                        duration=started, error=str(exc))
            remember(False, str(exc))
            return {"ok": False, "hata": str(exc)}
        except asyncio.TimeoutError:
            step.status, step.summary = "error", "Zaman aşımı"
            self._audit(task, name, spec.source, params, decision.risk.name, decision_label, "zaman_asimi", duration=started)
            remember(False, "Zaman aşımı")
            return {"ok": False, "hata": "Araç zamanında tamamlanamadı."}
        except Exception:
            error_id = secrets.token_hex(3).upper()
            log.exception("Araç hatası %s #%s", name, error_id)
            step.status, step.summary = "error", f"Beklenmeyen hata (#{error_id})"
            self._audit(task, name, spec.source, params, decision.risk.name, decision_label, "hata",
                        duration=started, error=f"#{error_id}")
            remember(False, "Beklenmeyen hata")
            return {"ok": False, "hata": f"Araç çalışırken beklenmeyen bir hata oluştu (#{error_id})."}

        step.status = "done"
        step.summary = (data.get("ozet") if isinstance(data, dict) else None) or "Tamamlandı"
        self._audit(task, name, spec.source, params, decision.risk.name, decision_label, "basarili", duration=started)
        remember(True, step.summary)
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k != "ozet"}
        return {"ok": True, "sonuc": data}

    # ------------------------------------------------------------------ yardımcı
    def _audit(self, task: Task, tool: str, source: str, params: dict[str, Any], risk: str,
               decision: str, status: str, *, duration: float | None = None, error: str | None = None) -> None:
        try:
            self.db.add_audit(
                task_id=task.id,
                tool=tool,
                source=source,
                params=params if isinstance(params, dict) else {"ham": str(params)},
                risk=risk,
                decision=decision,
                status=status,
                duration_ms=int((time.perf_counter() - duration) * 1000) if duration else None,
                error=error,
            )
        except Exception:
            log.exception("Audit kaydı yazılamadı")
