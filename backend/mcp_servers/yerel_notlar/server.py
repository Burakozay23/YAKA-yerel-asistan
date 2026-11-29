"""yerel_notlar: tamamen yerel çalışan küçük bir MCP sunucusu.

Notlar, görevler ve hatırlatıcılar ``NOTLAR_DIR`` klasöründe saklanır
(varsayılan: kullanıcı klasöründe ``AjanNotlari``; Dosya Gezgini'nden açılıp okunabilir):
- notlar         → ``<baslik>.md`` dosyaları (Not Defteri ile açılabilir)
- görevler       → ``gorevler.json``
- hatırlatıcılar → ``hatirlaticilar.json``

İnternet bağlantısı gerektirmez. Ajan bu sunucuya stdio üzerinden bağlanır.
Hatırlatıcılar: sunucu açık olduğu sürece arka planda her 20 saniyede bir kontrol edilir; zamanı
gelen hatırlatıcı Windows bildirimi olarak ekranda gösterilir ve "bildirildi" olarak işaretlenir.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

from pydantic import Field

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

DATA_DIR = Path(os.environ.get("NOTLAR_DIR", Path.home() / "AjanNotlari")).expanduser()
NOTES_DIR = DATA_DIR
TASKS_FILE = DATA_DIR / "gorevler.json"
REMINDERS_FILE = DATA_DIR / "hatirlaticilar.json"
MAX_NOTE_CHARS = 20_000
KONTROL_ARALIGI_SN = 20
_KILIT = threading.Lock()  # araçlar ile hatırlatıcı zamanlayıcısı aynı dosyaya yazmasın diye
log = logging.getLogger("yerel_notlar")

server = MCPServer(
    "yerel_notlar",
    instructions="Local notes, to-do tasks and reminders stored on this computer.",
)


# ------------------------------------------------------------------ yardımcılar
def _ensure_dirs() -> None:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)


def _slug(title: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    slug = re.sub(r"[^a-z0-9]+", "-", title.translate(table).lower()).strip("-")
    if not slug:
        raise ToolError("Başlık geçerli bir karakter içermeli.")
    return slug[:80]


def _note_path(title: str) -> Path:
    path = (NOTES_DIR / f"{_slug(title)}.md").resolve()
    if path.parent != NOTES_DIR.resolve():
        raise ToolError("Geçersiz not başlığı.")
    return path


def _load(path: Path) -> list[dict]:
    with _KILIT:
        return _load_unlocked(path)


def _load_unlocked(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _save(path: Path, items: list[dict]) -> None:
    with _KILIT:
        _save_unlocked(path, items)


def _save_unlocked(path: Path, items: list[dict]) -> None:
    _ensure_dirs()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _parse_dt(text: str, fmt: str, label: str) -> datetime:
    try:
        return datetime.strptime(text.strip(), fmt)
    except ValueError as exc:
        raise ToolError(f"{label} biçimi hatalı; beklenen biçim: {fmt.replace('%Y','YYYY').replace('%m','AA').replace('%d','GG').replace('%H','SS').replace('%M','DD')}") from exc


# ------------------------------------------------------------------ notlar
@server.tool()
def not_olustur(
    baslik: Annotated[str, Field(description="Short title of the note, e.g. 'Alışveriş listesi'.")],
    icerik: Annotated[str, Field(description="Text content of the note.")],
) -> str:
    """Create a new note (or replace a note with the same title).

    Use when the user wants to write down / save a note
    (e.g. "Bir not al: yarın 10'da toplantı").
    Do NOT use for to-do items -> use `gorev_ekle`. Do NOT use for timed reminders -> use `hatirlatici_ekle`.
    """
    _ensure_dirs()
    if len(icerik) > MAX_NOTE_CHARS:
        raise ToolError("Not çok uzun.")
    path = _note_path(baslik)
    existed = path.exists()
    path.write_text(f"# {baslik.strip()}\n\n{icerik.strip()}\n", encoding="utf-8")
    return f"Not {'güncellendi' if existed else 'oluşturuldu'}: {baslik.strip()}\nDosya: {path}"


@server.tool()
def notlari_listele() -> str:
    """List the titles of all saved notes.

    Use when the user asks which notes exist (e.g. "Notlarımı listele").
    Do NOT use to read a note's content -> use `not_oku`.
    """
    _ensure_dirs()
    notes = sorted(NOTES_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not notes:
        return f"Hiç not yok. Notlar klasörü: {NOTES_DIR}"
    lines = []
    for path in notes:
        first = path.read_text(encoding="utf-8").splitlines()[0:1]
        title = first[0].lstrip("# ").strip() if first else path.stem
        lines.append(f"- {title} ({datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M})")
    return f"{len(notes)} not (klasör: {NOTES_DIR}):\n" + "\n".join(lines)


@server.tool()
def not_oku(baslik: Annotated[str, Field(description="Title of the note to read.")]) -> str:
    """Read the full content of one saved note by its title.

    Use when the user wants to see what a note says (e.g. "Alışveriş notunu oku").
    """
    path = _note_path(baslik)
    if not path.exists():
        raise ToolError("Bu başlıkta bir not bulunamadı. Önce notları listeleyin.")
    return path.read_text(encoding="utf-8")


@server.tool()
def not_sil(baslik: Annotated[str, Field(description="Title of the note to delete.")]) -> str:
    """Delete one saved note by its title.

    Use only when the user explicitly asks to delete a note.
    """
    path = _note_path(baslik)
    if not path.exists():
        raise ToolError("Bu başlıkta bir not bulunamadı.")
    path.unlink()
    return f"Not silindi: {baslik.strip()}"


# ------------------------------------------------------------------ görevler
@server.tool()
def gorev_ekle(
    baslik: Annotated[str, Field(description="What needs to be done, e.g. 'Ödevi teslim et'.")],
    son_tarih: Annotated[str | None, Field(description="Optional due date as YYYY-MM-DD.")] = None,
) -> str:
    """Add an item to the to-do task list.

    Use when the user wants to add a task / to-do (e.g. "Görevlerime 'market alışverişi' ekle").
    Do NOT use for free-form notes -> use `not_olustur`.
    """
    if son_tarih:
        _parse_dt(son_tarih, "%Y-%m-%d", "Son tarih")
    tasks = _load(TASKS_FILE)
    next_id = max((t["no"] for t in tasks), default=0) + 1
    tasks.append({"no": next_id, "baslik": baslik.strip(), "son_tarih": son_tarih, "tamamlandi": False,
                  "eklenme": datetime.now().strftime("%Y-%m-%d %H:%M")})
    _save(TASKS_FILE, tasks)
    return f"Görev eklendi (#{next_id}): {baslik.strip()}"


@server.tool()
def gorevleri_listele(
    sadece_acik: Annotated[bool, Field(description="If true, only unfinished tasks are listed.")] = True,
) -> str:
    """List the to-do tasks with their numbers.

    Use when the user asks about their tasks / to-do list (e.g. "Görevlerim neler?").
    """
    tasks = _load(TASKS_FILE)
    if sadece_acik:
        tasks = [t for t in tasks if not t["tamamlandi"]]
    if not tasks:
        return "Listelenecek görev yok."
    lines = [
        f"#{t['no']} [{'x' if t['tamamlandi'] else ' '}] {t['baslik']}"
        + (f" (son tarih: {t['son_tarih']})" if t.get("son_tarih") else "")
        for t in tasks
    ]
    return "\n".join(lines)


@server.tool()
def gorev_tamamla(gorev_no: Annotated[int, Field(description="Number of the task (from gorevleri_listele).", ge=1)]) -> str:
    """Mark one to-do task as done by its number.

    Use when the user says a task is finished (e.g. "2 numaralı görevi tamamladım").
    """
    tasks = _load(TASKS_FILE)
    for task in tasks:
        if task["no"] == gorev_no:
            task["tamamlandi"] = True
            _save(TASKS_FILE, tasks)
            return f"Görev tamamlandı: #{gorev_no} {task['baslik']}"
    raise ToolError("Bu numarada bir görev yok.")


# ------------------------------------------------------------------ hatırlatıcılar
@server.tool()
def hatirlatici_ekle(
    mesaj: Annotated[str, Field(description="What to be reminded of.")],
    zaman: Annotated[str, Field(description="Date and time as 'YYYY-MM-DD HH:MM' (24-hour).")],
) -> str:
    """Save a reminder; at that date and time a notification pops up on the computer screen.

    Use when the user wants to be reminded at a time (e.g. "Yarın 14:00'te dişçiyi hatırlat",
    "20 dakika sonra çamaşırı hatırlat"). Convert relative times like "yarın" or "20 dakika sonra"
    to an absolute date and time first, using the current date and time.
    Do NOT use for tasks without a time -> use `gorev_ekle`.
    """
    when = _parse_dt(zaman, "%Y-%m-%d %H:%M", "Zaman")
    if when < datetime.now() - timedelta(minutes=1):
        raise ToolError("Bu zaman geçmişte kalmış; ileri bir tarih ve saat ver.")
    reminders = _load(REMINDERS_FILE)
    next_id = max((r["no"] for r in reminders), default=0) + 1
    reminders.append({"no": next_id, "mesaj": mesaj.strip(), "zaman": when.strftime("%Y-%m-%d %H:%M")})
    _save(REMINDERS_FILE, reminders)
    return (f"Hatırlatıcı kaydedildi (#{next_id}): {when:%Y-%m-%d %H:%M} – {mesaj.strip()}. "
            "Zamanı gelince bilgisayarda bildirim çıkacak.")


@server.tool()
def hatirlaticilari_listele(
    sadece_gelecek: Annotated[bool, Field(description="If true, past reminders are hidden.")] = True,
) -> str:
    """List saved reminders sorted by time.

    Use when the user asks about their reminders (e.g. "Hatırlatıcılarım neler?").
    """
    reminders = sorted(_load(REMINDERS_FILE), key=lambda r: r["zaman"])
    if sadece_gelecek:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        reminders = [r for r in reminders if r["zaman"] >= now]
    if not reminders:
        return "Hatırlatıcı yok."
    return "\n".join(
        f"#{r['no']} {r['zaman']} – {r['mesaj']}" + (" (bildirildi)" if r.get("bildirildi") else "")
        for r in reminders
    )


# ------------------------------------------------------------------ hatırlatıcı zamanlayıcısı
def zamani_gelenler(simdi: datetime, reminders: list[dict], en_eski: timedelta = timedelta(hours=12)) -> list[dict]:
    """Bildirimi gösterilecek hatırlatıcılar: zamanı gelmiş, henüz bildirilmemiş ve çok eskimemiş olanlar."""
    gelenler = []
    for r in reminders:
        if r.get("bildirildi"):
            continue
        try:
            zaman = datetime.strptime(r["zaman"], "%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            continue
        if simdi - en_eski <= zaman <= simdi:
            gelenler.append(r)
    return gelenler


def bir_tur_kontrol(bildir, simdi: datetime | None = None) -> int:
    """Zamanı gelenleri bildirir ve işaretler. Bildirilen sayıyı döner."""
    simdi = simdi or datetime.now()
    with _KILIT:
        reminders = _load_unlocked(REMINDERS_FILE)
        gelenler = zamani_gelenler(simdi, reminders)
        for r in gelenler:
            try:
                bildir("Hatırlatıcı", r["mesaj"])
            except Exception as exc:  # bildirim gösterilemese de tekrar tekrar denenmesin
                log.warning("Bildirim gösterilemedi: %s", exc)
            r["bildirildi"] = True
        if gelenler:
            _save_unlocked(REMINDERS_FILE, reminders)
    return len(gelenler)


def _zamanlayici() -> None:
    try:
        from app.tools.winapi import IS_WINDOWS, bildirim
    except Exception:  # backend modülleri bulunamazsa sadece kaydetme çalışır
        return
    if not IS_WINDOWS:
        return
    while True:
        try:
            bir_tur_kontrol(bildirim)
        except Exception as exc:
            log.warning("Hatırlatıcı kontrolü başarısız: %s", exc)
        time.sleep(KONTROL_ARALIGI_SN)


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    threading.Thread(target=_zamanlayici, daemon=True, name="hatirlatici").start()
    server.run("stdio")
