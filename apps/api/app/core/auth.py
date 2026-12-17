from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi import Depends, Header, HTTPException, Request, status

from app.core.config import Settings, get_settings


@dataclass
class CurrentUser:
    id: str | None
    role: Literal["admin", "operator"]
    email: str | None = None


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    x_dev_role: str | None = Header(default=None),
    x_dev_user_id: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    """Valida JWT do Supabase ou aceita modo dev local apenas quando explicitamente habilitado."""
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()

    if token and settings.supabase_jwt_secret:
        try:
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Token JWT inválido: {exc}",
            ) from exc

        user_id = payload.get("sub")
        role: str = "operator"
        pool = getattr(request.app.state, "db_pool", None)
        if pool and user_id:
            async with pool.acquire() as conn:
                db_role = await conn.fetchval(
                    "SELECT role FROM profiles WHERE id = $1::uuid", user_id
                )
                if db_role in ("admin", "operator"):
                    role = db_role
        else:
            meta = payload.get("user_metadata") or {}
            if meta.get("role") == "admin":
                role = "admin"

        return CurrentUser(
            id=user_id,
            role="admin" if role == "admin" else "operator",
            email=payload.get("email"),
        )

    if settings.allow_local_dev_auth:
        dev_role: Literal["admin", "operator"] = (
            "operator" if x_dev_role == "operator" else "admin"
        )
        return CurrentUser(id=x_dev_user_id, role=dev_role, email="dev@local")

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Autenticação obrigatória.",
    )


async def require_user(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    return user


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito a administradores.",
        )
    return user
