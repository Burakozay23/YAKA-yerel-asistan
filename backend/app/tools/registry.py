"""Tool Registry: araçları bulur, docstring'den şema üretir ve isimle erişim sağlar.

Docstring → modelin gördüğü şema dönüşümü şu adımlarla yapılır:

1. ``@arac`` ile işaretlenmiş fonksiyon bulunur (``app/tools/builtin`` altındaki her modül).
2. Fonksiyon imzası (parametre adları, tip ipuçları, varsayılanlar) okunur.
3. Google tarzı docstring ayrıştırılır: ilk satır → kısa açıklama, gövde → "ne zaman
   kullan / kullanma" kuralları, ``Args:`` → her parametrenin açıklaması.
4. Bu bilgilerle bir Pydantic modeli oluşturulur (tipler, zorunluluk, enum, açıklamalar).
5. Pydantic modelinden JSON Schema üretilir, sadeleştirilir ve Ollama formatına konur.

Aynı Pydantic modeli, modelden gelen çağrının parametrelerini doğrulamak için de
kullanılır. Yani modele gösterilen şema ile kabul edilen parametreler her zaman aynıdır.

Risk seviyesi docstring'de değil, dekoratörde ve ``config/tools.yaml``'da tutulur;
model aracın riskini göremez ve etkileyemez.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import pkgutil
import re
from dataclasses import dataclass
from typing import Any, Callable, Literal, get_args, get_origin, Annotated

from docstring_parser import Style, parse as parse_docstring
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from app.config_loader import ToolsConfig
from app.tools.base import ParamError, Risk, ToolContext, ToolSpec, UygulamaAdi

log = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


# ------------------------------------------------------------------ dekoratör
@dataclass
class _LocalToolDef:
    func: Callable[..., Any]
    risk: Risk
    category: str
    describe: Callable[[ToolContext, dict[str, Any]], str] | None
    assess: Callable[[ToolContext, dict[str, Any]], Risk] | None
    label: str = ""
    examples: tuple[str, ...] = ()
    precheck: Callable[[ToolContext, dict[str, Any]], None] | None = None
    default_enabled: bool = True


_DEFINITIONS: dict[str, _LocalToolDef] = {}


def arac(
    *,
    risk: Risk,
    kategori: str,
    etiket: str = "",
    ornekler: tuple[str, ...] | list[str] = (),
    describe: Callable[[ToolContext, dict[str, Any]], str] | None = None,
    assess: Callable[[ToolContext, dict[str, Any]], Risk] | None = None,
    onkontrol: Callable[[ToolContext, dict[str, Any]], None] | None = None,
    varsayilan_acik: bool = True,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Bir fonksiyonu yerel araç olarak kaydeder.

    Args:
        risk: Varsayılan risk seviyesi (config'te değiştirilebilir).
        kategori: Gruplama için kategori adı (uygulama, sistem, dosya...).
        etiket: Telefonda gösterilen Türkçe kısa açıklama. Modele GİTMEZ; model docstring'i görür.
        ornekler: Bu aracı gerektiren birkaç Türkçe kullanıcı cümlesi. Araç seçici, her mesaja
            en uygun araçları bulurken bunları kullanır. Modele GİTMEZ.
        onkontrol: Onay istenmeden ÖNCE çalışan kontrol (ör. uygulama gerçekten açık mı, dosya var
            mı). Sorun varsa ToolError fırlatır; böylece boşuna onay kartı çıkmaz.
        varsayilan_acik: False ise araç kodda durur ama ``tools.yaml``'da açılmadıkça modele gösterilmez.
        describe: Onay kartında gösterilecek insan dilindeki açıklamayı üretir.
            Bu metni LLM değil, kod üretir.
        assess: Parametreye göre riski yükseltebilen fonksiyon (örn. üzerine yazma).
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        name = func.__name__
        if not _NAME_RE.match(name):
            raise ValueError(f"Araç adı '{name}' küçük harf ASCII olmalı (örn. uygulama_ac).")
        if not func.__doc__:
            raise ValueError(f"'{name}' aracının docstring'i yok; model aracı tanıyamaz.")
        _DEFINITIONS[name] = _LocalToolDef(
            func, risk, kategori, describe, assess, etiket, tuple(ornekler), onkontrol, varsayilan_acik
        )
        return func

    return decorator


def discover_builtin_tools() -> None:
    """``app.tools.builtin`` paketindeki tüm modülleri içe aktarır (dekoratörler çalışır).

    Yeni bir araç eklemek için o klasöre bir ``.py`` dosyası koymak yeterlidir.
    """
    import app.tools.builtin as pkg

    for module in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{module.name}")


# ------------------------------------------------------------------ şema yardımcıları
def clean_schema(schema: Any) -> Any:
    """Pydantic'in ürettiği şemayı modele uygun hale getirir.

    - ``title`` anahtarlarını atar (gereksiz token).
    - ``Optional[X]`` için üretilen ``anyOf: [X, null]`` yapısını ``X``'e indirger.
    - ``default: null`` değerlerini atar.
    """
    if isinstance(schema, list):
        return [clean_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema

    result: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "title" and isinstance(value, str):
            continue
        if key == "$schema":
            continue
        if key == "default" and value is None:
            continue
        if key == "properties" and isinstance(value, dict):
            result[key] = {pname: clean_schema(pval) for pname, pval in value.items()}
            continue
        result[key] = clean_schema(value)

    any_of = result.get("anyOf")
    if isinstance(any_of, list) and len(any_of) == 2:
        non_null = [s for s in any_of if s != {"type": "null"}]
        if len(non_null) == 1:
            merged = {k: v for k, v in result.items() if k != "anyOf"}
            merged.update(non_null[0])
            result = merged
    return result


def strip_descriptions(schema: Any) -> Any:
    """Kısa docstring deneyi için parametre açıklamalarını kaldırır."""
    if isinstance(schema, list):
        return [strip_descriptions(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "description" and isinstance(value, str):
            continue
        if key == "properties" and isinstance(value, dict):
            out[key] = {p: strip_descriptions(v) for p, v in value.items()}
        else:
            out[key] = strip_descriptions(value)
    return out


def _resolve_annotation(annotation: Any, app_keys: list[str]) -> Any:
    """``UygulamaAdi`` işaretini düz metne (str) çevirir; bilinen adlar açıklamaya eklenir."""
    if annotation is UygulamaAdi:
        return str
    origin = get_origin(annotation)
    if origin is Annotated:
        base, *meta = get_args(annotation)
        return Annotated[(_resolve_annotation(base, app_keys), *meta)]  # type: ignore[misc]
    return annotation


def _format_validation_error(exc: ValidationError) -> list[str]:
    details = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ())) or "parametreler"
        if err.get("type") == "extra_forbidden":
            details.append(f"'{loc}' diye bir parametre yok")
        elif err.get("type") == "missing":
            details.append(f"'{loc}' zorunlu ama verilmedi")
        else:
            details.append(f"'{loc}': {err.get('msg')}")
    return details


# ------------------------------------------------------------------ registry
class ToolRegistry:
    """Aktif araçların listesi. Hem yerel hem MCP araçlarını tutar."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._disabled: dict[str, ToolSpec] = {}

    # -------- oluşturma
    def build_local(self, ctx: ToolContext, tools_config: ToolsConfig) -> None:
        discover_builtin_tools()
        app_keys = sorted(ctx.apps.keys())
        for name, definition in sorted(_DEFINITIONS.items()):
            spec = self._spec_from_function(name, definition, ctx, app_keys)
            self.add(spec, tools_config)
        unknown = set(tools_config.tools) - set(_DEFINITIONS)
        for name in sorted(unknown):
            if "__" not in name:  # MCP araç adları config'te başka yerde yönetilir
                log.warning("tools.yaml içinde bilinmeyen araç: %s (yok sayıldı)", name)

    def add(self, spec: ToolSpec, tools_config: ToolsConfig | None = None) -> None:
        """Bir aracı ekler; ``tools.yaml``'daki ayarlar (kapatma, risk) burada uygulanır."""
        if tools_config and spec.name in tools_config.tools:
            override = tools_config.tools[spec.name]
            if override.enabled is not None:
                spec.enabled = override.enabled
            if override.risk:
                spec.risk = Risk.parse(override.risk)
            if override.require_approval is not None:
                spec.require_approval = override.require_approval
            if override.description_override:
                spec.description = override.description_override
            if getattr(override, "etiket", None):
                spec.label = override.etiket
        if spec.name in self._tools or spec.name in self._disabled:
            raise ValueError(f"Araç adı çakışması: {spec.name}")
        (self._tools if spec.enabled else self._disabled)[spec.name] = spec

    def _spec_from_function(
        self, name: str, definition: _LocalToolDef, ctx: ToolContext, app_keys: list[str]
    ) -> ToolSpec:
        func = definition.func
        app_names = [ctx.apps[k].display_name for k in app_keys]
        doc = parse_docstring(inspect.getdoc(func) or "", style=Style.GOOGLE)
        param_docs = {p.arg_name: (p.description or "").strip() for p in doc.params}

        fields: dict[str, Any] = {}
        signature = inspect.signature(func, eval_str=True)
        for pname, param in signature.parameters.items():
            if pname == "ctx":
                continue
            if param.annotation is inspect.Parameter.empty:
                raise ValueError(f"{name}.{pname} için tip ipucu yok.")
            annotation = _resolve_annotation(param.annotation, app_keys)
            default = ... if param.default is inspect.Parameter.empty else param.default
            description = param_docs.get(pname)
            if not description:
                raise ValueError(f"{name}.{pname} docstring'deki Args bölümünde açıklanmamış.")
            if param.annotation is UygulamaAdi and app_keys:
                description += " Known apps: " + ", ".join(app_names) + "."
            fields[pname] = (annotation, Field(default, description=description))

        model: type[BaseModel] = create_model(  # type: ignore[call-overload]
            f"{name}_params", __config__=ConfigDict(extra="forbid"), **fields
        )
        schema = clean_schema(model.model_json_schema())
        schema.setdefault("properties", {})
        schema.setdefault("required", [])

        short = (doc.short_description or "").strip()
        parts = [short]
        if doc.long_description:
            parts.append(doc.long_description.strip())
        if doc.returns and doc.returns.description:
            parts.append(f"Returns: {doc.returns.description.strip()}")
        full = "\n\n".join(p for p in parts if p)

        def validate(args: dict[str, Any]) -> dict[str, Any]:
            if not isinstance(args, dict):
                raise ParamError(["parametreler bir JSON nesnesi olmalı"])
            try:
                return model.model_validate(args).model_dump()
            except ValidationError as exc:
                raise ParamError(_format_validation_error(exc)) from exc

        async def run(params: dict[str, Any]) -> Any:
            return await asyncio.to_thread(func, ctx, **params)

        def describe(params: dict[str, Any]) -> str:
            if definition.describe:
                try:
                    return definition.describe(ctx, params)
                except Exception:  # açıklama üretimi işlemi engellememeli
                    log.exception("describe hatası: %s", name)
            return f"{name} çalıştırılacak: {params}"

        precheck = None
        if definition.precheck:
            precheck_fn = definition.precheck

            def precheck(params: dict[str, Any]) -> None:
                precheck_fn(ctx, params)

        assess = None
        if definition.assess:
            assess_fn = definition.assess

            def assess(params: dict[str, Any]) -> Risk:
                return assess_fn(ctx, params)

        return ToolSpec(
            name=name,
            description=full,
            short_description=short,
            schema=schema,
            short_schema=strip_descriptions(schema),
            risk=definition.risk,
            category=definition.category,
            source="yerel",
            validate=validate,
            run=run,
            describe=describe,
            assess=assess,
            label=definition.label or short,
            examples=list(definition.examples),
            precheck=precheck,
            enabled=definition.default_enabled,
        )

    # -------- erişim
    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def disabled(self) -> list[ToolSpec]:
        return list(self._disabled.values())

    def ollama_tools(self, mode: str = "full", names: list[str] | None = None) -> list[dict[str, Any]]:
        """Modele gönderilecek araç şemaları. ``names`` verilirse sadece o araçlar (araç seçici)."""
        if names is None:
            return [spec.to_ollama(mode) for spec in self._tools.values()]
        return [self._tools[n].to_ollama(mode) for n in names if n in self._tools]

    def __len__(self) -> int:
        return len(self._tools)
