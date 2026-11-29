"""API bağımlılıkları: container'a erişim ve token kontrolü."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from app.container import Container


def get_container(request: Request) -> Container:
    return request.app.state.container


def bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return ""
    return token.strip()


def require_auth(request: Request, container: Container = Depends(get_container)) -> str:
    """Geçerli bir oturum token'ı yoksa isteği 401 ile reddeder."""
    token = bearer_token(request)
    if not container.auth.validate(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Oturum geçersiz veya süresi dolmuş. Lütfen tekrar giriş yapın.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token
