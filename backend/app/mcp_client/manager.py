"""MCP Client: ``config/mcp_servers.yaml``'daki sabit sunuculara bağlanır.

Açılışta her etkin sunucu için:
1. Sunucu bir alt süreç olarak başlatılır ve stdio üzerinden bağlanılır (port açılmaz).
2. ``list_tools`` ile araçları keşfedilir.
3. Her araç :class:`ToolSpec`'e sarılıp registry'ye eklenir. Ad: ``<sunucu>__<araç>``.
   Böylece iki sunucuda aynı adlı araç olsa bile isimler çakışmaz.
4. Parametreler, sunucunun verdiği JSON Schema ile doğrulanır.
5. Risk seviyesi sunucunun beyanından DEĞİL, config'ten gelir (varsayılan YÜKSEK).

Bir sunucuya bağlanılamazsa hata loglanır ve sistemin geri kalanı çalışmaya devam eder.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from app.config_loader import McpServerEntry, McpServersConfig
from app.settings import BACKEND_DIR, PROJECT_DIR, Settings
from app.tools.base import ParamError, Risk, ToolError, ToolSpec
from app.tools.registry import ToolRegistry, clean_schema, strip_descriptions

log = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[^a-z0-9_]")


def sanitize_tool_name(name: str) -> str:
    """MCP araç adını ASCII ve küçük harfe çevirir (Türkçe karakterler dahil)."""
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    cleaned = _SAFE_NAME.sub("_", name.translate(table).lower()).strip("_")
    return cleaned or "arac"


def _expand(value: str, settings: Settings) -> str:
    return (
        value.replace("{python}", sys.executable)
        .replace("{backend}", str(BACKEND_DIR))
        .replace("{project}", str(PROJECT_DIR))
        .replace("{data}", str(settings.data_dir))
        .replace("{home}", str(Path.home()))
    )


class McpManager:
    def __init__(self, config: McpServersConfig, registry: ToolRegistry, settings: Settings) -> None:
        self.config = config
        self.registry = registry
        self.settings = settings
        self._stacks: dict[str, AsyncExitStack] = {}
        self._clients: dict[str, Any] = {}
        self.status: dict[str, str] = {}

    async def start(self) -> None:
        for name, entry in self.config.servers.items():
            if not entry.enabled:
                self.status[name] = "kapalı"
                continue
            try:
                count = await asyncio.wait_for(self._connect(name, entry), timeout=entry.timeout_seconds)
                self.status[name] = f"bağlı ({count} araç)"
                log.info("MCP sunucusu '%s' bağlandı: %d araç", name, count)
            except Exception as exc:
                self.status[name] = "bağlanamadı"
                log.error("MCP sunucusu '%s' başlatılamadı: %s", name, exc)
                await self._close_one(name)

    async def _connect(self, name: str, entry: McpServerEntry) -> int:
        from mcp import Client, StdioServerParameters

        params = StdioServerParameters(
            command=_expand(entry.command, self.settings),
            args=[_expand(a, self.settings) for a in entry.args],
            env={k: _expand(v, self.settings) for k, v in entry.env.items()} or None,
            cwd=_expand(entry.cwd, self.settings) if entry.cwd else None,
        )
        stack = AsyncExitStack()
        self._stacks[name] = stack
        client = await stack.enter_async_context(Client(params, read_timeout_seconds=entry.timeout_seconds))
        self._clients[name] = client

        listed = await client.list_tools()
        count = 0
        for tool in listed.tools:
            spec = self._wrap(name, entry, client, tool)
            if spec is None:
                continue
            self.registry.add(spec)
            if spec.enabled:
                count += 1
        return count

    def _wrap(self, server: str, entry: McpServerEntry, client: Any, tool: Any) -> ToolSpec | None:
        original = tool.name
        override = entry.tool_overrides.get(original)
        if override and not override.enabled:
            return None

        full_name = f"{server}__{sanitize_tool_name(original)}"[:64]
        raw_schema = dict(tool.input_schema or {"type": "object", "properties": {}})
        schema = clean_schema(raw_schema)
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        try:
            validator = Draft202012Validator(raw_schema)
        except SchemaError:
            log.warning("MCP aracı %s geçersiz şema verdi, atlandı", full_name)
            return None

        description = (override.description_override if override and override.description_override
                       else (tool.description or original)).strip()
        short = description.splitlines()[0] if description else original
        risk = Risk.parse(override.risk) if override and override.risk else Risk.parse(entry.default_risk)
        timeout = entry.timeout_seconds

        def validate(args: dict[str, Any]) -> dict[str, Any]:
            if not isinstance(args, dict):
                raise ParamError(["parametreler bir JSON nesnesi olmalı"])
            errors = sorted(validator.iter_errors(args), key=lambda e: list(e.path))
            if errors:
                raise ParamError([f"{'.'.join(map(str, e.path)) or 'parametreler'}: {e.message}" for e in errors[:5]])
            return args

        async def run(params: dict[str, Any]) -> Any:
            result = await client.call_tool(original, params, read_timeout_seconds=timeout)
            texts = [getattr(block, "text", "") for block in (result.content or []) if getattr(block, "text", None)]
            text = "\n".join(texts).strip()
            if result.is_error:
                raise ToolError(text[:500] or "MCP aracı hata döndürdü.")
            output: dict[str, Any] = {"metin": text}
            if result.structured_content:
                output["veri"] = result.structured_content
            output["ozet"] = (text.splitlines()[0][:80] if text else "Tamamlandı")
            return output

        def describe(params: dict[str, Any]) -> str:
            shown = ", ".join(f"{k}={str(v)[:60]}" for k, v in params.items())
            return f"[{server}] {original} çalıştırılacak ({shown})."

        spec = ToolSpec(
            name=full_name,
            description=description,
            short_description=short,
            schema=schema,
            short_schema=strip_descriptions(schema),
            risk=risk,
            category=f"mcp:{server}",
            source=f"mcp:{server}",
            validate=validate,
            run=run,
            describe=describe,
            label=(override.etiket if override and override.etiket else short),
            examples=list(override.ornekler) if override else [],
        )
        if override and override.require_approval is not None:
            spec.require_approval = override.require_approval
        return spec

    async def _close_one(self, name: str) -> None:
        stack = self._stacks.pop(name, None)
        self._clients.pop(name, None)
        if stack is not None:
            try:
                await stack.aclose()
            except BaseException as exc:  # alt süreç kapanırken oluşan hatalar sistemi durdurmamalı
                log.debug("MCP '%s' kapatılırken: %s", name, exc)

    async def stop(self) -> None:
        for name in list(self._stacks)[::-1]:
            await self._close_one(name)
