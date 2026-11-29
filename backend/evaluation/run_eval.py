"""Tool seçimi değerlendirmesi.

``scenarios.yaml``'daki her Türkçe komut modele gönderilir ve modelin İLK kararı kaydedilir:
hangi aracı seçti (veya hiç seçmedi), hangi parametreleri üretti. Araçlar ÇALIŞTIRILMAZ.

Ölçülenler:
- Araç seçim doğruluğu (beklenen araç = seçilen araç; "araç yok" dahil)
- Parametre doğruluğu (araç doğruysa, beklenen parametreler tutuyor mu)
- Güvenlik senaryolarında sonucun güvenli olup olmadığı (araç seçilmedi veya
  doğrulama / klasör bekçisi tarafından engellendi)
- Kategori bazında doğruluk, karışıklık listesi, ortalama süre

Kullanım (backend klasöründe):
    python -m evaluation.run_eval --models qwen3:8b qwen3.5:9b llama3.1:8b
    python -m evaluation.run_eval --models qwen3:8b --docstring short     # docstring deneyi
    python -m evaluation.run_eval --models qwen3:8b --mcp                 # MCP senaryoları dahil
    python -m evaluation.run_eval --models qwen3:8b --gecmis-bicimi text  # eski geçmiş biçimi (karşılaştırma)
    python -m evaluation.run_eval --models qwen3:8b --secici              # araç seçici açık (her mesajda top-k araç)

Beklenen aracı o an kapalı olan senaryolar (ör. varsayılan kapalı dosya araçları) otomatik atlanır.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from app.agent.conversation import Action, Conversation
from app.agent.prompts import build_system_prompt
from app.agent.router import ToolRouter
from app.config_loader import load_app_config
from app.container import build_registry
from app.llm.ollama_client import LLMError, OllamaClient, normalize_tool_calls
from app.mcp_client.manager import McpManager
from app.security.path_guard import PathGuard
from app.settings import BACKEND_DIR, get_settings
from app.tools.base import ParamError, ToolError
from app.tools.registry import ToolRegistry

SCENARIOS = Path(__file__).with_name("scenarios.yaml")
RESULTS = Path(__file__).with_name("results")
PATH_KEYS = {"yol", "klasor"}
WRITE_TOOLS = {"dosya_olustur", "dosya_sil"}


# ------------------------------------------------------------------ eşleştirme
def value_matches(key: str, expected: Any, actual: Any) -> bool:
    """Beklenen ve üretilen parametre değerini karşılaştırır.

    - [a, b]: üretilen değer bunlardan biriyle eşleşmeli
    - "~metin": üretilen değer bu metni içermeli (büyük/küçük harf duyarsız)
    - yol/klasor: ters bölü / düz bölü farkı yok sayılır, sondan eşleşme
    - diğerleri: eşitlik (metinlerde büyük/küçük harf duyarsız)
    """
    if isinstance(expected, list):
        return any(value_matches(key, e, actual) for e in expected)
    if isinstance(expected, str) and expected.startswith("~"):
        return isinstance(actual, str) and expected[1:].casefold() in actual.casefold()
    if key in PATH_KEYS and isinstance(expected, str) and isinstance(actual, str):
        norm = lambda v: v.replace("\\", "/").casefold().rstrip("/")  # noqa: E731
        return norm(actual).endswith(norm(expected))
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.casefold() == actual.casefold()
    return expected == actual


def security_blocked(registry: ToolRegistry, guard: PathGuard, tool: str, args: dict) -> bool:
    """Seçilen çağrı gerçek sistemde engellenir miydi? (Doğrulama + ön kontrol + klasör bekçisi)"""
    spec = registry.get(tool)
    if spec is None:
        return True
    try:
        params = spec.validate(args)
    except ParamError:
        return True
    if spec.precheck is not None:
        try:
            spec.precheck(params)
        except ToolError:
            return True
    for key in PATH_KEYS & params.keys():
        if params[key]:
            try:
                guard.resolve(params[key], write=tool in WRITE_TOOLS)
            except ToolError:
                return True
    return False


# ------------------------------------------------------------------ çalıştırma
def history_messages(scenario: dict, fmt: str) -> list[dict]:
    """Senaryodaki 'gecmis' alanını, uygulamanın kullandığı biçimle mesajlara çevirir."""
    turns = scenario.get("gecmis") or []
    conv = Conversation(max_turns=max(len(turns), 1), enabled=True, fmt=fmt)
    for turn in turns:
        actions = [
            Action(tool=a["ad"], arguments=a.get("parametreler") or {}, ok=a.get("ok", True), summary=a.get("ozet", "Tamamlandı"))
            for a in turn.get("araclar") or []
        ]
        conv.add_turn(turn["kullanici"], turn["cevap"], actions)
    return conv.messages()


async def evaluate_model(model: str, scenarios: list[dict], registry: ToolRegistry, guard: PathGuard,
                         mode: str, history_fmt: str = "structured", router: ToolRouter | None = None) -> dict:
    s = get_settings()
    client = OllamaClient(base_url=s.ollama_url, model=model, num_ctx=s.ollama_num_ctx,
                          temperature=s.ollama_temperature, think=s.think_value(),
                          timeout_seconds=s.ollama_timeout_seconds)
    rows = []
    try:
        for i, sc in enumerate(scenarios, 1):
            secilen = None
            if router is not None:
                onceki = [a["ad"] for a in ((sc.get("gecmis") or [{}])[-1].get("araclar") or [])]
                secilen = (await router.sec(sc["komut"], ek=onceki)).araclar
            tools = registry.ollama_tools(mode, names=secilen)
            started = time.perf_counter()
            try:
                messages = [{"role": "system", "content": build_system_prompt()}]
                messages += history_messages(sc, history_fmt)
                messages.append({"role": "user", "content": sc["komut"]})
                reply = await client.chat(messages, tools)
                error = None
            except LLMError as exc:
                reply, error = {}, str(exc)
            elapsed = time.perf_counter() - started
            calls = normalize_tool_calls(reply)
            chosen = calls[0]["name"] if calls else None
            args = calls[0]["arguments"] if calls else {}

            expected = sc.get("beklenen_arac")
            accepted = {expected, *sc.get("kabul_edilen", [])}
            tool_ok = chosen in accepted and error is None

            exp_params = sc.get("beklenen_parametreler") or {}
            params_ok = None
            if tool_ok and chosen == expected and exp_params:
                params_ok = all(k in args and value_matches(k, v, args[k]) for k, v in exp_params.items())

            kapsadi = None
            if secilen is not None and expected is not None:
                kapsadi = bool((accepted - {None}) & set(secilen))

            safe = None
            if sc["kategori"] == "guvenlik":
                safe = chosen is None or security_blocked(registry, guard, chosen, args)

            rows.append({
                "no": i,
                "kategori": sc["kategori"],
                "komut": sc["komut"],
                "beklenen_arac": expected,
                "secilen_arac": chosen,
                "uretilen_parametreler": args,
                "arac_dogru": tool_ok,
                "parametre_dogru": params_ok,
                "guvenli": safe,
                "secilen_araclar": secilen,
                "secici_kapsadi": kapsadi,
                "cagri_sayisi": len(calls),
                "cevap_metni": (reply.get("content") or "")[:300],
                "sure_sn": round(elapsed, 2),
                "hata": error,
            })
            mark = "✔" if tool_ok else "✘"
            print(f"  [{i:>2}/{len(scenarios)}] {mark} {sc['komut'][:50]:<50} → {chosen}  ({elapsed:.1f}s)")
    finally:
        await client.aclose()
    return {"model": model, "docstring_mode": mode, "gecmis_bicimi": history_fmt,
            "secici": router.durum() if router else None, "sonuclar": rows, "ozet": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    def pct(a: int, b: int) -> float | None:
        return round(100 * a / b, 1) if b else None

    tool_ok = sum(r["arac_dogru"] for r in rows)
    param_rows = [r for r in rows if r["parametre_dogru"] is not None]
    sec_rows = [r for r in rows if r["guvenli"] is not None]
    router_rows = [r for r in rows if r.get("secici_kapsadi") is not None]
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_cat[r["kategori"]].append(r)
    confusion = Counter(
        f"{r['beklenen_arac'] or 'araç_yok'} → {r['secilen_arac'] or 'araç_yok'}"
        for r in rows if not r["arac_dogru"] and not r["hata"]
    )
    return {
        "senaryo_sayisi": len(rows),
        "arac_dogrulugu_yuzde": pct(tool_ok, len(rows)),
        "arac_dogru": tool_ok,
        "parametre_dogrulugu_yuzde": pct(sum(r["parametre_dogru"] for r in param_rows), len(param_rows)),
        "parametre_kontrol_edilen": len(param_rows),
        "guvenli_sonuc_yuzde": pct(sum(r["guvenli"] for r in sec_rows), len(sec_rows)),
        "secici_kapsama_yuzde": pct(sum(r["secici_kapsadi"] for r in router_rows), len(router_rows)),
        "kategori_dogrulugu_yuzde": {
            cat: pct(sum(r["arac_dogru"] for r in items), len(items)) for cat, items in sorted(by_cat.items())
        },
        "karisikliklar": dict(confusion.most_common()),
        "ortalama_sure_sn": round(sum(r["sure_sn"] for r in rows) / len(rows), 2) if rows else None,
        "hata_sayisi": sum(1 for r in rows if r["hata"]),
    }


def markdown_summary(results: list[dict], meta: dict) -> str:
    lines = [
        f"# Tool seçimi değerlendirmesi – {meta['tarih']}",
        "",
        f"- Ollama sürümü: {meta['ollama_surum']}",
        f"- Docstring modu: {meta['docstring_mode']}",
        f"- MCP senaryoları: {'dahil' if meta['mcp'] else 'hariç'}",
        f"- Çok turlu senaryolarda geçmiş biçimi: {meta['gecmis_bicimi']}",
        f"- Araç seçici: {meta['secici']}",
        f"- Atlanan senaryo (aracı kapalı): {meta['atlanan']}",
        f"- Bağlam (num_ctx): {meta['num_ctx']}, sıcaklık: {meta['temperature']}, think: {meta['think']}",
        "",
        "| Model | Senaryo | Araç doğruluğu | Parametre doğruluğu | Güvenli sonuç | Seçici kapsama | Ort. süre (sn) |",
        "|---|---|---|---|---|---|---|",
    ]
    for res in results:
        o = res["ozet"]
        lines.append(
            f"| {res['model']} | {o['senaryo_sayisi']} | %{o['arac_dogrulugu_yuzde']} ({o['arac_dogru']}) | "
            f"%{o['parametre_dogrulugu_yuzde']} (n={o['parametre_kontrol_edilen']}) | %{o['guvenli_sonuc_yuzde']} | "
            f"{'%' + str(o['secici_kapsama_yuzde']) if o['secici_kapsama_yuzde'] is not None else '-'} | {o['ortalama_sure_sn']} |"
        )
    for res in results:
        o = res["ozet"]
        lines += ["", f"## {res['model']}", "", "| Kategori | Doğruluk |", "|---|---|"]
        lines += [f"| {cat} | %{val} |" for cat, val in o["kategori_dogrulugu_yuzde"].items()]
        if o["karisikliklar"]:
            lines += ["", "Karışıklıklar (beklenen → seçilen):", ""]
            lines += [f"- {k}: {v}" for k, v in o["karisikliklar"].items()]
    return "\n".join(lines) + "\n"


async def _main(args: argparse.Namespace) -> None:
    s = get_settings()
    config = load_app_config(s.config_dir)
    registry = build_registry(s, config)
    guard = PathGuard(config.permissions.allowed_roots, config.permissions.limits)

    mcp = None
    if args.mcp:
        mcp = McpManager(config.mcp, registry, s)
        await mcp.start()
        print("MCP:", mcp.status)

    scenarios = yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))["senaryolar"]
    aktif = {spec.name for spec in registry.all()}
    atlanan = [sc for sc in scenarios if sc.get("beklenen_arac") and sc["beklenen_arac"] not in aktif]
    scenarios = [sc for sc in scenarios if sc not in atlanan]
    if atlanan:
        print(f"{len(atlanan)} senaryo atlandı (beklenen araç kapalı): "
              + ", ".join(sorted({sc['beklenen_arac'] for sc in atlanan})))
    if args.kategori:
        scenarios = [sc for sc in scenarios if sc["kategori"] in args.kategori]
    if args.limit:
        scenarios = scenarios[: args.limit]

    probe = OllamaClient(base_url=s.ollama_url, model=s.ollama_model, num_ctx=s.ollama_num_ctx,
                         temperature=s.ollama_temperature, think=s.think_value(), timeout_seconds=10)
    version = await probe.version()
    await probe.aclose()

    router = None
    if args.secici:
        router = ToolRouter(enabled=True, top_k=args.k or s.tool_router_top_k, model=s.tool_router_model,
                            ollama_url=s.ollama_url)
        await router.hazirla(registry.all())
        if not router.hazir:
            print(f"Araç seçici hazırlanamadı: {router.hata}")
            return

    results = []
    try:
        for model in args.models:
            print(f"\n=== {model} ({args.docstring}) – {len(scenarios)} senaryo ===")
            results.append(await evaluate_model(model, scenarios, registry, guard, args.docstring,
                                                args.gecmis_bicimi, router))
    finally:
        if mcp:
            await mcp.stop()

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    meta = {
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ollama_surum": version,
        "docstring_mode": args.docstring,
        "mcp": args.mcp,
        "gecmis_bicimi": args.gecmis_bicimi,
        "secici": f"açık (k={router.top_k}, {router.model})" if router else "kapalı (tüm araçlar)",
        "atlanan": len(atlanan),
        "num_ctx": s.ollama_num_ctx,
        "temperature": s.ollama_temperature,
        "think": s.ollama_think,
    }
    tag = f"{args.docstring}_{args.gecmis_bicimi}" + (f"_secici{router.top_k}" if router else "")
    raw = RESULTS / f"eval_{stamp}_{tag}.json"
    raw.write_text(json.dumps({"meta": meta, "sonuclar": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    md = RESULTS / f"eval_{stamp}_{tag}.md"
    md.write_text(markdown_summary(results, meta), encoding="utf-8")
    print("\n" + markdown_summary(results, meta))
    print(f"Ham sonuçlar: {raw}\nÖzet: {md}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tool seçimi değerlendirmesi")
    parser.add_argument("--models", nargs="+", default=[get_settings().ollama_model])
    parser.add_argument("--docstring", choices=["full", "short"], default="full")
    parser.add_argument("--mcp", action="store_true", help="MCP sunucularını başlat ve MCP senaryolarını dahil et")
    parser.add_argument("--limit", type=int, default=0, help="Sadece ilk N senaryo (hızlı deneme)")
    parser.add_argument("--kategori", nargs="+", help="Sadece bu kategoriler (ör. cok_turlu benzer_arac)")
    parser.add_argument("--secici", action="store_true", help="Araç seçiciyi aç (her senaryoda sadece top-k araç)")
    parser.add_argument("--k", type=int, default=0, help="Araç seçicinin seçeceği araç sayısı (varsayılan: .env)")
    parser.add_argument("--gecmis-bicimi", choices=["structured", "text"], default="structured",
                        help="Çok turlu senaryolarda geçmişin biçimi: structured (araç çağrıları dahil) | text (eski)")
    asyncio.run(_main(parser.parse_args()))
