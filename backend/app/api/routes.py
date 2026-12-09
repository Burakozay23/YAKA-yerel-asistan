"""HTTP uçları (REST + JSON). Bu dosya iş mantığı içermez; isteği ilgili bileşene iletir."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from app.api.deps import get_container, require_auth
from app.auth.service import AuthError, LockedError, PasswordNotSetError
from app.container import Container
from app.security.approvals import ApprovalError
from app.stt import SesHatasi
from app.stt.service import EN_FAZLA_BAYT

router = APIRouter(prefix="/api")

# Arka planda çalışan görevlerin çöp toplayıcı tarafından silinmemesi için referans tutulur.
_background: set[asyncio.Task] = set()


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=1, max_length=256)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class DecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")


@router.get("/health")
async def health() -> dict:
    """Kimlik doğrulama gerektirmez; sadece sunucunun ayakta olduğunu ve bu projenin sunucusu
    olduğunu söyler (telefon, bilgisayarı otomatik bulurken bununla doğrular)."""
    return {"status": "ok", "uygulama": "yerel-ai-ajan"}


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request, c: Container = Depends(get_container)) -> dict:
    client = request.client.host if request.client else "?"
    try:
        token, expires_at = c.auth.login(body.password, client)
    except PasswordNotSetError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Şifre henüz ayarlanmamış. Bilgisayarda 'python -m scripts.set_password' çalıştırın.")
    except LockedError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc))
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc))
    return {"token": token, "expires_at": expires_at}


@router.get("/auth/check")
async def check(_: str = Depends(require_auth)) -> dict:
    return {"valid": True}


@router.post("/auth/logout")
async def logout(token: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    c.auth.logout(token)
    return {"ok": True}


@router.post("/auth/change-password")
async def change_password(body: ChangePasswordRequest, _: str = Depends(require_auth),
                          c: Container = Depends(get_container)) -> dict:
    try:
        c.auth.change_password(body.old_password, body.new_password)
    except AuthError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return {"ok": True, "message": "Şifre değişti. Tüm cihazlarda yeniden giriş yapın."}


@router.post("/chat")
async def chat(body: ChatRequest, _: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    if c.tasks.active() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Önceki görev hâlâ sürüyor. Bitmesini bekleyin.")
    task = c.tasks.create(body.message.strip())
    runner = asyncio.create_task(c.agent.run(task))
    _background.add(runner)
    runner.add_done_callback(_background.discard)
    return task.public()


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, _: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    task = c.tasks.get(task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görev bulunamadı.")
    return task.public()


@router.post("/approvals/{approval_id}")
async def decide_approval(approval_id: str, body: DecisionRequest, _: str = Depends(require_auth),
                          c: Container = Depends(get_container)) -> dict:
    try:
        approval = c.approvals.resolve(approval_id, body.decision == "approve")
    except ApprovalError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return {"ok": True, "state": approval.state.value}


@router.post("/conversations/reset")
async def reset_conversation(_: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    c.conversation.reset()
    return {"ok": True}


@router.get("/tools")
async def list_tools(_: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    return {
        "tools": [
            {"name": s.name, "risk": s.risk.name, "source": s.source, "summary": s.label or s.short_description}
            for s in c.registry.all()
        ],
        "disabled": [s.name for s in c.registry.disabled()],
    }


@router.get("/quick-actions")
async def quick_actions(_: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    """Hızlı eylem kartları; aracı aktif olmayan kartlar gizlenir."""
    cfg = c.config.quick_actions
    cards: list[dict] = []
    if cfg.otomatik_uygulama_kartlari and c.registry.get("uygulama_ac") is not None:
        for key, app in c.config.applications.applications.items():
            cards.append({"id": f"app_{key}", "etiket": app.display_name, "ikon": "open-outline",
                          "komut": f"{app.display_name} aç", "gonder": True})
    for i, card in enumerate(cfg.kartlar):
        if card.arac and c.registry.get(card.arac) is None:
            continue
        cards.append({"id": f"k{i}", "etiket": card.etiket, "ikon": card.ikon, "komut": card.komut, "gonder": card.gonder})
    return {"kartlar": cards}


@router.get("/status")
async def server_status(_: str = Depends(require_auth), c: Container = Depends(get_container)) -> dict:
    ollama_ok = True
    version = None
    list_models = getattr(c.llm, "list_models", None)
    if list_models is not None:
        try:
            models = await list_models()
            ollama_ok = c.llm.model in models or f"{c.llm.model}:latest" in models
            version = await c.llm.version()  # type: ignore[attr-defined]
        except Exception:
            ollama_ok = False
    return {
        "model": c.llm.model,
        "ollama_hazir": ollama_ok,
        "ollama_surum": version,
        "arac_sayisi": len(c.registry),
        "mcp": c.mcp.status if c.mcp else {},
        "sohbet_gecmisi": c.conversation.enabled,
        "arac_secici": c.router.durum() if c.router else None,
        "ses": c.stt.durum() if c.stt else None,
    }


@router.post("/stt")
async def speech_to_text(dosya: UploadFile = File(...), _: str = Depends(require_auth),
                         c: Container = Depends(get_container)) -> dict:
    """Sesi yazıya çevirir; metin telefonda yazı kutusuna konur, otomatik gönderilmez."""
    if c.stt is None or not c.stt.acik:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sesli komut kapalı.")
    if not c.stt.hazir:
        neden = ("Ses modeli yükleniyor, birkaç saniye sonra tekrar dene." if c.stt.yukleniyor
                 else f"Sesli komut hazır değil: {c.stt.hata or 'bilinmeyen neden'}")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, neden)
    veri = await dosya.read(EN_FAZLA_BAYT + 1)
    if len(veri) > EN_FAZLA_BAYT:
        raise HTTPException(413, "Ses kaydı çok büyük.")
    try:
        sonuc = await c.stt.cevir(veri)
    except SesHatasi as exc:
        raise HTTPException(422, str(exc))
    return {"metin": sonuc.metin, "ses_sn": sonuc.ses_sn, "sure_sn": sonuc.sure_sn}
