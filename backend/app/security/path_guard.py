"""Klasör bekçisi: dosya araçlarının yalnızca izinli klasörlerde çalışmasını sağlar.

Her yol kullanılmadan önce:
1. Biçim kontrolünden geçer (boş, NUL karakteri, UNC/cihaz yolu, alternatif veri akışı).
2. Göreli ise: ilk parçası bir izinli klasörün adıysa ("Notlar/a.md") o klasöre, değilse
   varsayılan izinli klasöre göre tamamlanır.
3. Tam yola çevrilir (``..``, kısayol ve junction'lar çözülür).
4. İzinli köklerden birinin içinde mi diye bakılır (Windows'ta büyük/küçük harf duyarsız).
5. Yazma isteniyorsa kökün ``read_write`` olduğu ve uzantının engelli olmadığı kontrol edilir.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from app.config_loader import AllowedRoot, PermissionLimits
from app.tools.base import ToolError


@dataclass(frozen=True)
class Root:
    path: Path
    writable: bool
    default: bool
    ad: str


class PathGuard:
    def __init__(self, roots: list[AllowedRoot], limits: PermissionLimits) -> None:
        self.limits = limits
        resolved: list[Root] = []
        for root in roots:
            path = Path(root.path).expanduser()
            try:
                path = path.resolve(strict=False)
            except OSError:
                continue
            resolved.append(Root(path, root.mode == "read_write", root.default, root.ad or path.name))
        self.roots = resolved

    # ------------------------------------------------------------ yardımcılar
    @staticmethod
    def _norm(path: Path) -> str:
        return os.path.normcase(os.path.normpath(str(path)))

    def _root_of(self, path: Path) -> Root | None:
        target = self._norm(path)
        for root in self.roots:
            base = self._norm(root.path)
            if target == base or target.startswith(base.rstrip(os.sep) + os.sep):
                return root
        return None

    @property
    def default_root(self) -> Root | None:
        for root in self.roots:
            if root.default:
                return root
        return self.roots[0] if self.roots else None

    def display(self, path: Path) -> str:
        return str(path)

    # ------------------------------------------------------------ ana kontrol
    def resolve(self, raw: str, *, write: bool = False, must_exist: bool = False) -> Path:
        if not self.roots:
            raise ToolError("Hiç izinli klasör tanımlanmamış (config/permissions.yaml).")
        if not isinstance(raw, str) or not raw.strip():
            raise ToolError("Dosya/klasör yolu boş olamaz.")
        text = raw.strip().strip('"').strip("'")
        if len(text) > 1024 or "\x00" in text:
            raise ToolError("Geçersiz yol.")
        if text.startswith(("\\\\", "//")):
            raise ToolError("Ağ (UNC) ve cihaz yolları desteklenmiyor.")
        # 'C:' sürücü harfi dışındaki ':' → Windows alternatif veri akışı (file.txt:gizli)
        colon_positions = [i for i, ch in enumerate(text) if ch == ":"]
        if any(i != 1 for i in colon_positions):
            raise ToolError("Yolda geçersiz ':' karakteri var.")

        candidate = Path(text)
        if not candidate.is_absolute():
            candidate = self._relative(text)

        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError):
            raise ToolError("Yol çözümlenemedi.") from None

        root = self._root_of(resolved)
        if root is None:
            raise ToolError("Bu konuma erişim izni yok. Sadece izin verilen klasörler kullanılabilir.")

        if write:
            if not root.writable:
                raise ToolError("Bu klasör salt okunur; burada değişiklik yapılamaz.")
            if self._norm(resolved) == self._norm(root.path):
                raise ToolError("İzinli kök klasörün kendisi değiştirilemez.")
            if resolved.suffix.lower() in self.limits.blocked_extensions:
                raise ToolError(f"'{resolved.suffix}' uzantılı dosyalarla işlem yapılamaz.")

        if must_exist and not resolved.exists():
            oneriler = self.benzerleri(resolved.name)
            if oneriler:
                raise ToolError(
                    f"'{text}' bulunamadı. Şunlardan biri olabilir: " + "; ".join(str(o) for o in oneriler)
                )
            raise ToolError(f"'{text}' bulunamadı (izinli klasörlerde bu adda dosya yok).")
        return resolved

    def _relative(self, text: str) -> Path:
        """Göreli yolu çözer; ilk parça bir izinli klasörün adıysa o klasör kullanılır."""
        from app.tools.eslestir import sadelestir

        parcalar = [p for p in text.replace("\\", "/").split("/") if p and p != "."]
        if parcalar:
            ilk = sadelestir(parcalar[0])
            for root in self.roots:
                if ilk and ilk in {sadelestir(root.ad), sadelestir(root.path.name)}:
                    return root.path.joinpath(*parcalar[1:]) if len(parcalar) > 1 else root.path
        default = self.default_root
        assert default is not None
        return default.path / text

    def benzerleri(self, ad: str, limit: int = 5, max_klasor: int = 3000) -> list[Path]:
        """İzinli klasörlerde aynı veya benzer adlı dosyaları bulur (bulunamadı mesajına öneri)."""
        aranan = ad.lower()
        govde = Path(aranan).stem
        tam, benzer, gezilen = [], [], 0
        for root in self.roots:
            for dirpath, dirnames, filenames in os.walk(root.path, followlinks=False):
                gezilen += 1
                if gezilen > max_klasor:
                    break
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for f in filenames:
                    fl = f.lower()
                    if fl == aranan:
                        tam.append(Path(dirpath) / f)
                    elif len(govde) >= 3 and govde in fl:
                        benzer.append(Path(dirpath) / f)
        return (tam + benzer)[:limit]

    def is_inside(self, path: Path) -> bool:
        try:
            return self._root_of(path.resolve(strict=False)) is not None
        except (OSError, RuntimeError):
            return False
