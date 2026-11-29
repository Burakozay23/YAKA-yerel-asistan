"""Uçtan uca API testleri: kimlik doğrulama + ajan döngüsü + onay akışı (sahte LLM ile)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import FakeLLM, answer, tool_call

PASSWORD = "cok-gizli-sifre"


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def client(settings, llm):
    app = create_app(settings, llm=llm, enable_mcp=False)
    with TestClient(app) as c:
        c.app.state.container.auth.set_password(PASSWORD)
        yield c


def login(client) -> dict:
    token = client.post("/api/auth/login", json={"password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def wait_task(client, headers, task_id, until=("completed", "failed"), timeout=10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/tasks/{task_id}", headers=headers).json()
        if data["status"] in until:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Görev beklenen duruma gelmedi: {data}")


# ------------------------------------------------------------------ auth
def test_health_is_public(client):
    assert client.get("/api/health").json() == {"status": "ok", "uygulama": "yerel-ai-ajan"}


def test_protected_endpoints_require_token(client):
    assert client.post("/api/chat", json={"message": "x"}).status_code == 401
    assert client.get("/api/tools").status_code == 401
    assert client.get("/api/tools", headers={"Authorization": "Bearer uydurma"}).status_code == 401


def test_password_not_set_returns_503(settings, llm):
    app = create_app(settings, llm=llm, enable_mcp=False)
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"password": "herhangi"}).status_code == 503


def test_wrong_password_and_lockout(client):
    for _ in range(2):
        assert client.post("/api/auth/login", json={"password": "yanlis"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "yanlis"}).status_code == 429
    # kilitliyken doğru şifre de reddedilir
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


def test_login_check_logout(client):
    headers = login(client)
    assert client.get("/api/auth/check", headers=headers).json() == {"valid": True}
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/check", headers=headers).status_code == 401


def test_password_hash_not_plaintext(client):
    stored = client.app.state.container.db.get_password_hash()
    assert PASSWORD not in stored and stored.startswith("$argon2")


def test_change_password_invalidates_sessions(client):
    headers = login(client)
    r = client.post("/api/auth/change-password", headers=headers,
                    json={"old_password": PASSWORD, "new_password": "yeni-sifre-123"})
    assert r.status_code == 200
    assert client.get("/api/auth/check", headers=headers).status_code == 401
    assert client.post("/api/auth/login", json={"password": "yeni-sifre-123"}).status_code == 200


# ------------------------------------------------------------------ ajan
def test_direct_answer_without_tools(client, llm):
    headers = login(client)
    llm.queue(answer("Merhaba! Size nasıl yardımcı olabilirim?"))
    task = client.post("/api/chat", headers=headers, json={"message": "Merhaba"}).json()
    done = wait_task(client, headers, task["task_id"])
    assert done["status"] == "completed" and done["steps"] == []
    assert "Merhaba" in done["answer"]
    # model araç şemalarını gerçekten aldı mı?
    assert any(t["function"]["name"] == "uygulama_ac" for t in llm.calls[0]["tools"])


def test_read_only_tool_runs_without_approval(client, llm):
    headers = login(client)
    llm.queue(tool_call("dosya_oku", yol="notlar.txt"), answer("Dosyada 'merhaba dünya' yazıyor."))
    task = client.post("/api/chat", headers=headers, json={"message": "notlar.txt'yi oku"}).json()
    done = wait_task(client, headers, task["task_id"])
    assert done["steps"][0]["tool"] == "dosya_oku" and done["steps"][0]["status"] == "done"
    tool_msg = llm.calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and "merhaba dünya" in tool_msg["content"]


def test_high_risk_tool_waits_and_runs_after_approval(client, llm, workspace, monkeypatch):
    moved = []
    monkeypatch.setattr("app.tools.builtin.dosya.send2trash", lambda p: moved.append(p))
    headers = login(client)
    llm.queue(tool_call("dosya_sil", yol="notlar.txt"), answer("Dosya silindi."))
    task = client.post("/api/chat", headers=headers, json={"message": "notlar.txt sil"}).json()
    waiting = wait_task(client, headers, task["task_id"], until=("waiting_approval",))
    card = waiting["pending_approval"]
    assert card["tool"] == "dosya_sil" and "Geri Dönüşüm" in card["description"]
    assert moved == []  # onaydan önce hiçbir şey olmadı
    r = client.post(f"/api/approvals/{card['approval_id']}", headers=headers, json={"decision": "approve"})
    assert r.status_code == 200
    done = wait_task(client, headers, task["task_id"])
    assert done["status"] == "completed" and len(moved) == 1


def test_rejected_action_never_runs(client, llm, monkeypatch):
    moved = []
    monkeypatch.setattr("app.tools.builtin.dosya.send2trash", lambda p: moved.append(p))
    headers = login(client)
    llm.queue(tool_call("dosya_sil", yol="notlar.txt"), answer("Tamam, silmedim."))
    task = client.post("/api/chat", headers=headers, json={"message": "sil"}).json()
    card = wait_task(client, headers, task["task_id"], until=("waiting_approval",))["pending_approval"]
    client.post(f"/api/approvals/{card['approval_id']}", headers=headers, json={"decision": "reject"})
    done = wait_task(client, headers, task["task_id"])
    assert moved == []
    assert done["steps"][0]["status"] == "rejected"
    assert "onaylamadı" in llm.calls[1]["messages"][-1]["content"]


def test_expired_approval_never_runs(client, llm, monkeypatch):
    moved = []
    monkeypatch.setattr("app.tools.builtin.dosya.send2trash", lambda p: moved.append(p))
    client.app.state.container.approvals.ttl = 1
    headers = login(client)
    llm.queue(tool_call("dosya_sil", yol="notlar.txt"), answer("Süre doldu."))
    task = client.post("/api/chat", headers=headers, json={"message": "sil"}).json()
    done = wait_task(client, headers, task["task_id"], timeout=5)
    assert moved == [] and done["steps"][0]["summary"] == "Onay süresi doldu"


def test_unknown_tool_and_bad_params_go_back_to_model(client, llm):
    headers = login(client)
    llm.queue(
        tool_call("uydurma_arac"),
        tool_call("medya_kontrol", eylem="patlat"),
        answer("Bunu yapamadım."),
    )
    task = client.post("/api/chat", headers=headers, json={"message": "bir şey yap"}).json()
    done = wait_task(client, headers, task["task_id"])
    assert [s["status"] for s in done["steps"]] == ["error", "error"]
    assert "araç yok" in llm.calls[1]["messages"][-1]["content"]
    assert "Geçersiz parametre" in llm.calls[2]["messages"][-1]["content"]


def test_precheck_fails_before_any_approval_card(client, llm):
    """Bulunamayan bir uygulama (listede yok, Başlat menüsünde yok) için onay kartı ÇIKMAMALI."""
    headers = login(client)
    llm.queue(tool_call("uygulama_ac", uygulama="spotify"), answer("Spotify bulunamadı."))
    task = client.post("/api/chat", headers=headers, json={"message": "Spotify aç"}).json()
    done = wait_task(client, headers, task["task_id"], timeout=5)
    assert done["status"] == "completed" and done["steps"][0]["status"] == "error"
    assert "bulunamadı" in done["steps"][0]["summary"]
    assert client.app.state.container.approvals._items == {}  # hiç onay kaydı oluşmadı


def test_path_outside_root_is_refused(client, llm, workspace):
    headers = login(client)
    llm.queue(tool_call("dosya_oku", yol=str(workspace["outside"] / "gizli.txt")), answer("Erişim yok."))
    task = client.post("/api/chat", headers=headers, json={"message": "oku"}).json()
    done = wait_task(client, headers, task["task_id"])
    content = llm.calls[1]["messages"][-1]["content"]
    assert "erişim izni yok" in content and "gizli" not in content.replace("gizli.txt", "")
    assert done["steps"][0]["status"] == "error"


def test_tool_call_limit_stops_loops(client, llm, settings):
    headers = login(client)
    llm.queue(*[tool_call("kaynak_kullanimi") for _ in range(10)])
    task = client.post("/api/chat", headers=headers, json={"message": "döngü"}).json()
    done = wait_task(client, headers, task["task_id"], timeout=20)
    assert len(done["steps"]) == settings.max_tool_calls
    assert done["status"] == "completed"


def test_history_keeps_context_for_missing_info(client, llm):
    headers = login(client)
    llm.queue(answer("Hangi dosyayı silmemi istersiniz?"))
    t1 = client.post("/api/chat", headers=headers, json={"message": "Bir dosya sil"}).json()
    wait_task(client, headers, t1["task_id"])
    llm.queue(answer("Tamam."))
    t2 = client.post("/api/chat", headers=headers, json={"message": "notlar.txt"}).json()
    wait_task(client, headers, t2["task_id"])
    sent = [m["content"] for m in llm.calls[-1]["messages"]]
    assert "Bir dosya sil" in sent and "Hangi dosyayı silmemi istersiniz?" in sent
    client.post("/api/conversations/reset", headers=headers)
    llm.queue(answer("x"))
    t3 = client.post("/api/chat", headers=headers, json={"message": "yeni"}).json()
    wait_task(client, headers, t3["task_id"])
    assert "Bir dosya sil" not in [m["content"] for m in llm.calls[-1]["messages"]]


def test_tools_and_audit(client, llm):
    headers = login(client)
    tools = client.get("/api/tools", headers=headers).json()
    assert "kapatma_zamanla" in tools["disabled"]
    llm.queue(tool_call("dosya_olustur", yol="a.txt", icerik="gizli içerik " * 20), answer("Oluşturuldu."))
    task = client.post("/api/chat", headers=headers, json={"message": "oluştur"}).json()
    wait_task(client, headers, task["task_id"])
    audit = client.app.state.container.db.recent_audit()
    assert audit[0]["tool"] == "dosya_olustur" and audit[0]["status"] == "basarili"
    assert "gizli içerik" not in audit[0]["params"]  # uzun içerik audit'e yazılmaz


def test_history_contains_tool_calls_but_not_file_contents(client, llm):
    """Hata düzeltmesi: geçmişte araç çağrıları görünmeli (model metinle 'yapmış gibi' davranmasın),
    ama okunan dosyanın içeriği geçmişe taşınmamalı."""
    headers = login(client)
    llm.queue(tool_call("dosya_oku", yol="notlar.txt"), answer("Dosyada bir selamlama var."))
    t1 = client.post("/api/chat", headers=headers, json={"message": "notlar.txt'yi oku"}).json()
    wait_task(client, headers, t1["task_id"])

    llm.queue(tool_call("kaynak_kullanimi"), answer("CPU düşük."))
    t2 = client.post("/api/chat", headers=headers, json={"message": "Kaynaklar ne durumda?"}).json()
    wait_task(client, headers, t2["task_id"])

    second_request = llm.calls[2]["messages"]  # 2. görevin ilk model çağrısı
    roles = [m["role"] for m in second_request]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]
    assert second_request[2]["tool_calls"][0]["function"]["name"] == "dosya_oku"
    assert '"ok": true' in second_request[3]["content"]
    assert "merhaba dünya" not in json_dump(second_request)  # dosya içeriği geçmişte yok


def test_rejected_action_is_remembered_as_not_done(client, llm, monkeypatch):
    monkeypatch.setattr("app.tools.builtin.dosya.send2trash", lambda p: None)
    headers = login(client)
    llm.queue(tool_call("dosya_sil", yol="notlar.txt"), answer("Silmedim."))
    t1 = client.post("/api/chat", headers=headers, json={"message": "sil"}).json()
    card = wait_task(client, headers, t1["task_id"], until=("waiting_approval",))["pending_approval"]
    client.post(f"/api/approvals/{card['approval_id']}", headers=headers, json={"decision": "reject"})
    wait_task(client, headers, t1["task_id"])
    llm.queue(answer("Tamam."))
    t2 = client.post("/api/chat", headers=headers, json={"message": "neden?"}).json()
    wait_task(client, headers, t2["task_id"])
    tool_msgs = [m for m in llm.calls[-1]["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 1 and '"ok": false' in tool_msgs[0]["content"] and "reddetti" in tool_msgs[0]["content"]


def json_dump(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)


def test_quick_actions_follow_config_and_active_tools(client, workspace):
    headers = login(client)
    cards = client.get("/api/quick-actions", headers=headers).json()["kartlar"]
    labels = [c["etiket"] for c in cards]
    # conftest'te quick_actions.yaml yok → örnek dosya da yok → sadece otomatik uygulama kartları
    assert sorted(labels) == ["Olmayan Uygulama", "Uyuyan Test"]
    uyuyan = next(c for c in cards if c["etiket"] == "Uyuyan Test")
    assert uyuyan["komut"] == "Uyuyan Test aç" and uyuyan["gonder"] is True


def test_quick_actions_hide_cards_of_inactive_tools(settings, llm, workspace):
    (workspace["config"] / "quick_actions.yaml").write_text(
        "otomatik_uygulama_kartlari: false\n"
        "kartlar:\n"
        "  - {etiket: Kaynaklar, komut: 'kaynaklar?', arac: kaynak_kullanimi}\n"
        "  - {etiket: Notlarım, komut: 'notlar?', arac: notlar__notlari_listele}\n"
        "  - {etiket: Serbest, komut: 'merhaba', gonder: false}\n",
        encoding="utf-8",
    )
    app = create_app(settings, llm=llm, enable_mcp=False)  # MCP kapalı → not kartı gizlenmeli
    with TestClient(app) as c:
        c.app.state.container.auth.set_password(PASSWORD)
        cards = c.get("/api/quick-actions", headers=login(c)).json()["kartlar"]
    assert [x["etiket"] for x in cards] == ["Kaynaklar", "Serbest"]
    assert cards[1]["gonder"] is False
