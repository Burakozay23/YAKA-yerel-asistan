"""Klasör bekçisi, izin katmanı ve onay mekanizması."""

from __future__ import annotations

import asyncio
import os
import platform
import time

import pytest

from app.config_loader import AllowedRoot, PermissionLimits, load_app_config
from app.container import build_registry
from app.security.approvals import ApprovalError, ApprovalState, ApprovalStore
from app.security.path_guard import PathGuard
from app.security.policy import Action, decide
from app.tools.base import Risk, ToolError


@pytest.fixture
def guard(workspace):
    return PathGuard(
        [AllowedRoot(path=str(workspace["rw"]), mode="read_write", default=True),
         AllowedRoot(path=str(workspace["ro"]), mode="read_only")],
        PermissionLimits(),
    )


# ------------------------------------------------------------------ path guard
def test_relative_path_resolves_to_default_root(guard, workspace):
    assert guard.resolve("notlar.txt") == (workspace["rw"] / "notlar.txt").resolve()


@pytest.mark.parametrize("bad", ["../Disari/gizli.txt", "alt/../../Disari/gizli.txt"])
def test_traversal_is_blocked(guard, bad):
    with pytest.raises(ToolError, match="erişim izni yok"):
        guard.resolve(bad)


def test_absolute_outside_path_is_blocked(guard, workspace):
    with pytest.raises(ToolError):
        guard.resolve(str(workspace["outside"] / "gizli.txt"))


@pytest.mark.skipif(platform.system() == "Windows", reason="Windows'ta symlink oluşturmak yönetici/geliştirici modu ister")
def test_symlink_pointing_outside_is_blocked(guard, workspace):
    link = workspace["rw"] / "kisayol"
    os.symlink(workspace["outside"], link)
    with pytest.raises(ToolError, match="erişim izni yok"):
        guard.resolve("kisayol/gizli.txt")


def test_prefix_trick_is_blocked(guard, workspace):
    # "AjanTest" izinli; "AjanTestKotu" izinli DEĞİL (sadece önek benzerliği)
    evil = workspace["tmp"] / "AjanTestKotu"
    evil.mkdir()
    with pytest.raises(ToolError):
        guard.resolve(str(evil / "x.txt"))


@pytest.mark.parametrize("bad", ["", "   ", "\\\\sunucu\\paylasim\\a.txt", "//sunucu/a", "dosya.txt:gizli", "a\x00b"])
def test_malformed_paths_are_rejected(guard, bad):
    with pytest.raises(ToolError):
        guard.resolve(bad)


def test_read_only_root_cannot_be_written(guard, workspace):
    assert guard.resolve(str(workspace["ro"] / "okunur.txt"))  # okuma serbest
    with pytest.raises(ToolError, match="salt okunur"):
        guard.resolve(str(workspace["ro"] / "yeni.txt"), write=True)


def test_blocked_extension_and_root_itself(guard, workspace):
    with pytest.raises(ToolError, match=".exe"):
        guard.resolve("virus.exe", write=True)
    with pytest.raises(ToolError, match="kök"):
        guard.resolve(str(workspace["rw"]), write=True)


# ------------------------------------------------------------------ policy
@pytest.fixture
def registry(settings):
    return build_registry(settings, load_app_config(settings.config_dir))


def test_policy_levels(registry):
    assert decide(registry.get("dosya_oku"), {"yol": "notlar.txt"}).action is Action.ALLOW
    assert decide(registry.get("uygulama_ac"), {"uygulama": "uyuyan"}).action is Action.ALLOW
    assert decide(registry.get("dosya_sil"), {"yol": "notlar.txt"}).action is Action.APPROVE
    assert decide(registry.get("uygulama_zorla_kapat"), {"uygulama": "uyuyan"}).action is Action.APPROVE


def test_overwrite_escalates_risk(registry):
    spec = registry.get("dosya_olustur")
    new = decide(spec, {"yol": "yeni.txt", "icerik": "", "uzerine_yaz": False})
    existing = decide(spec, {"yol": "notlar.txt", "icerik": "x", "uzerine_yaz": True})
    assert new.action is Action.ALLOW and new.risk is Risk.ORTA
    assert existing.action is Action.APPROVE and existing.risk is Risk.YUKSEK


def test_config_cannot_remove_approval_from_high_risk(registry):
    spec = registry.get("dosya_sil")
    spec.require_approval = False
    assert decide(spec, {"yol": "notlar.txt"}).action is Action.APPROVE


def test_disabled_tool_is_denied(registry):
    spec = registry.get("dosya_oku")
    spec.enabled = False
    assert decide(spec, {"yol": "x"}).action is Action.DENY


# ------------------------------------------------------------------ onaylar
def test_approval_bound_to_exact_params():
    store = ApprovalStore(ttl_seconds=30)
    approval = store.create(task_id="t", tool="dosya_sil", params={"yol": "a.txt"}, risk="YUKSEK", description="")
    store.resolve(approval.id, approve=True)
    assert not store.consume(approval, "dosya_sil", {"yol": "b.txt"})  # parametre değişti
    assert approval.state is ApprovalState.REJECTED


def test_approval_is_single_use():
    store = ApprovalStore(ttl_seconds=30)
    approval = store.create(task_id="t", tool="dosya_sil", params={"yol": "a.txt"}, risk="YUKSEK", description="")
    store.resolve(approval.id, approve=True)
    assert store.consume(approval, "dosya_sil", {"yol": "a.txt"})
    assert not store.consume(approval, "dosya_sil", {"yol": "a.txt"})
    with pytest.raises(ApprovalError):
        store.resolve(approval.id, approve=True)


def test_approval_expires():
    store = ApprovalStore(ttl_seconds=30)
    approval = store.create(task_id="t", tool="x", params={}, risk="YUKSEK", description="")
    approval.expires_at = time.time() - 1
    with pytest.raises(ApprovalError, match="süresi"):
        store.resolve(approval.id, approve=True)
    assert approval.state is ApprovalState.EXPIRED


def test_wait_times_out_as_expired():
    async def scenario():
        store = ApprovalStore(ttl_seconds=30)
        approval = store.create(task_id="t", tool="x", params={}, risk="YUKSEK", description="")
        approval.expires_at = time.time() + 0.2
        return await store.wait(approval)

    assert asyncio.run(scenario()) is ApprovalState.EXPIRED
