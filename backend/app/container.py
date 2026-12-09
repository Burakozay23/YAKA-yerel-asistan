"""Uygulama bileşenlerini oluşturup birbirine bağlar."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.agent.conversation import Conversation
from app.agent.loop import Agent
from app.agent.router import ToolRouter
from app.agent.tasks import TaskManager
from app.auth.service import AuthService
from app.config_loader import AppConfig, load_app_config
from app.llm.ollama_client import ChatModel, OllamaClient
from app.mcp_client.manager import McpManager
from app.security.approvals import ApprovalStore
from app.security.path_guard import PathGuard
from app.settings import Settings
from app.storage.db import Database
from app.stt import SesTanima
from app.tools.base import ToolContext
from app.tools.registry import ToolRegistry

log = logging.getLogger(__name__)


@dataclass
class Container:
    settings: Settings
    config: AppConfig
    db: Database
    auth: AuthService
    registry: ToolRegistry
    approvals: ApprovalStore
    tasks: TaskManager
    conversation: Conversation
    llm: ChatModel
    agent: Agent
    router: ToolRouter | None = None
    mcp: McpManager | None = None
    stt: SesTanima | None = None

    async def aclose(self) -> None:
        if self.mcp is not None:
            await self.mcp.stop()
        close = getattr(self.llm, "aclose", None)
        if close is not None:
            await close()
        self.db.close()


def build_registry(settings: Settings, config: AppConfig) -> ToolRegistry:
    guard = PathGuard(config.permissions.allowed_roots, config.permissions.limits)
    ctx = ToolContext(apps=config.applications.applications, guard=guard, limits=config.permissions.limits)
    registry = ToolRegistry()
    registry.build_local(ctx, config.tools)
    return registry


def ses_ipuclari(config: AppConfig) -> list[str]:
    """Whisper'a verilecek ipucu kelimeler: uygulama adları ve takma adları."""
    kelimeler: list[str] = []
    for app in config.applications.applications.values():
        kelimeler.append(app.display_name)
        kelimeler.extend(app.aliases)
    return kelimeler


def build_stt(settings: Settings, config: AppConfig) -> SesTanima:
    return SesTanima(
        enabled=settings.stt_enabled,
        model=settings.stt_model,
        device=settings.stt_device,
        compute_type=settings.stt_compute_type,
        cpu_threads=settings.stt_cpu_threads,
        beam_size=settings.stt_beam_size,
        max_seconds=settings.stt_max_seconds,
        ipuclari=ses_ipuclari(config),
    )


async def build_container(settings: Settings, *, llm: ChatModel | None = None, enable_mcp: bool = True,
                          router: ToolRouter | None = None, stt: SesTanima | None = None) -> Container:
    config = load_app_config(settings.config_dir)
    db = Database(settings.db_path)
    auth = AuthService(
        db,
        token_ttl_hours=settings.token_ttl_hours,
        max_attempts=settings.login_max_attempts,
        lock_minutes=settings.login_lock_minutes,
    )
    registry = build_registry(settings, config)

    mcp: McpManager | None = None
    if enable_mcp and config.mcp.servers:
        mcp = McpManager(config.mcp, registry, settings)
        await mcp.start()

    if llm is None:
        llm = OllamaClient(
            base_url=settings.ollama_url,
            model=settings.ollama_model,
            num_ctx=settings.ollama_num_ctx,
            temperature=settings.ollama_temperature,
            think=settings.think_value(),
            timeout_seconds=settings.ollama_timeout_seconds,
        )

    if router is None:
        router = ToolRouter(
            enabled=settings.tool_router_enabled,
            top_k=settings.tool_router_top_k,
            model=settings.tool_router_model,
            ollama_url=settings.ollama_url,
        )
    await router.hazirla(registry.all())  # MCP araçları eklendikten sonra

    if stt is None:
        stt = build_stt(settings, config)
    stt.arka_planda_yukle()

    approvals = ApprovalStore(settings.approval_ttl_seconds)
    conversation = Conversation(settings.history_max_turns, settings.history_enabled)
    agent = Agent(
        llm=llm,
        registry=registry,
        approvals=approvals,
        db=db,
        conversation=conversation,
        max_tool_calls=settings.max_tool_calls,
        tool_timeout=settings.tool_timeout_seconds,
        docstring_mode=settings.docstring_mode,
        router=router,
    )
    log.info("%d araç aktif (%d kapalı). Model: %s", len(registry), len(registry.disabled()), llm.model)
    return Container(
        settings=settings,
        config=config,
        db=db,
        auth=auth,
        registry=registry,
        approvals=approvals,
        tasks=TaskManager(),
        conversation=conversation,
        llm=llm,
        agent=agent,
        router=router,
        mcp=mcp,
        stt=stt,
    )
