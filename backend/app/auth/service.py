"""Tek kullanıcılı kimlik doğrulama: erişim şifresi + oturum token'ı.

- Şifre Argon2 ile hash'lenir; düz metin şifre hiçbir yerde tutulmaz.
- Giriş başarılıysa 32 baytlık rastgele bir token üretilir. Veritabanında token'ın
  kendisi değil SHA-256 özeti saklanır; veritabanı sızsa bile token kullanılamaz.
- Hatalı girişler istemci IP'si başına sınırlanır (varsayılan 5 deneme → 5 dk kilit).
- Şifre değişince tüm oturumlar düşer.

Bu modül yalnızca "kim olduğunu" doğrular. Hangi aracın çalışabileceğine
:mod:`app.security.policy` karar verir; iki mekanizma birbirinden bağımsızdır.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.storage.db import Database

MIN_PASSWORD_LENGTH = 8


class AuthError(Exception):
    pass


class LockedError(AuthError):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"Çok fazla hatalı deneme. {seconds} saniye sonra tekrar deneyin.")
        self.seconds = seconds


class PasswordNotSetError(AuthError):
    pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class _Attempts:
    failures: int = 0
    locked_until: float = 0.0


class AuthService:
    def __init__(self, db: Database, *, token_ttl_hours: int, max_attempts: int, lock_minutes: int) -> None:
        self.db = db
        self.ttl_seconds = token_ttl_hours * 3600
        self.max_attempts = max_attempts
        self.lock_seconds = lock_minutes * 60
        self._hasher = PasswordHasher()
        self._attempts: dict[str, _Attempts] = {}

    # ------------------------------------------------------------ şifre
    def is_password_set(self) -> bool:
        return self.db.get_password_hash() is not None

    def set_password(self, password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise AuthError(f"Şifre en az {MIN_PASSWORD_LENGTH} karakter olmalı.")
        self.db.set_password_hash(self._hasher.hash(password))
        self.db.delete_all_sessions()

    def _verify_password(self, password: str) -> bool:
        stored = self.db.get_password_hash()
        if stored is None:
            raise PasswordNotSetError("Şifre henüz ayarlanmamış.")
        try:
            self._hasher.verify(stored, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
        if self._hasher.check_needs_rehash(stored):
            self.db.set_password_hash(self._hasher.hash(password))
        return True

    # ------------------------------------------------------------ giriş / çıkış
    def login(self, password: str, client_key: str) -> tuple[str, float]:
        attempts = self._attempts.setdefault(client_key, _Attempts())
        now = time.time()
        if attempts.locked_until > now:
            raise LockedError(int(attempts.locked_until - now) + 1)

        if not self._verify_password(password):
            attempts.failures += 1
            if attempts.failures >= self.max_attempts:
                attempts.failures = 0
                attempts.locked_until = now + self.lock_seconds
                raise LockedError(self.lock_seconds)
            raise AuthError("Şifre hatalı.")

        self._attempts.pop(client_key, None)
        self.db.purge_expired_sessions()
        token = secrets.token_urlsafe(32)
        expires_at = now + self.ttl_seconds
        self.db.add_session(_hash_token(token), expires_at)
        return token, expires_at

    def validate(self, token: str) -> bool:
        if not token:
            return False
        expires_at = self.db.get_session_expiry(_hash_token(token))
        if expires_at is None:
            return False
        if expires_at < time.time():
            self.db.delete_session(_hash_token(token))
            return False
        return True

    def logout(self, token: str) -> None:
        self.db.delete_session(_hash_token(token))

    def change_password(self, old_password: str, new_password: str) -> None:
        if not self._verify_password(old_password):
            raise AuthError("Mevcut şifre hatalı.")
        self.set_password(new_password)  # tüm oturumları da düşürür
