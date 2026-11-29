"""Erişim şifresini ilk kez belirler veya değiştirir.

Kullanım (backend klasöründe, sanal ortam açıkken):
    python -m scripts.set_password

Şifre ekrana yazılmaz, Argon2 hash'i olarak veritabanına kaydedilir.
Şifre değişince telefondaki tüm oturumlar kapanır.
"""

from __future__ import annotations

import getpass
import sys

from app.auth.service import MIN_PASSWORD_LENGTH, AuthError, AuthService
from app.settings import get_settings
from app.storage.db import Database


def main() -> None:
    settings = get_settings()
    db = Database(settings.db_path)
    auth = AuthService(db, token_ttl_hours=settings.token_ttl_hours,
                       max_attempts=settings.login_max_attempts, lock_minutes=settings.login_lock_minutes)

    if auth.is_password_set():
        print("Mevcut bir şifre var; yenisi onun yerine geçecek ve tüm oturumlar kapanacak.")
    print(f"Yeni erişim şifresi (en az {MIN_PASSWORD_LENGTH} karakter, ekranda görünmez):")
    first = getpass.getpass("Şifre: ")
    second = getpass.getpass("Tekrar: ")
    if first != second:
        print("Şifreler aynı değil. Hiçbir şey değişmedi.")
        sys.exit(1)
    try:
        auth.set_password(first)
    except AuthError as exc:
        print(exc)
        sys.exit(1)
    finally:
        db.close()
    print("Şifre kaydedildi.")


if __name__ == "__main__":
    main()
