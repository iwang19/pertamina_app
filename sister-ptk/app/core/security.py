import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Optional
from fastapi import Cookie, HTTPException, Request, status
from app.config import SESSION_COOKIE_NAME, SESSION_TTL_HOURS
from app.database import db_session


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt, hex_digest = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        candidate = hash_password(password, salt)
        return hmac.compare_digest(candidate, stored_hash)
    except ValueError:
        return False


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now() + timedelta(hours=SESSION_TTL_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO user_sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, user_id, expires_at),
    )
    conn.execute(
        "UPDATE users SET last_login_at = datetime('now', 'localtime') WHERE id = ?",
        (user_id,),
    )
    return token


def get_user_by_token(conn, token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.employee_id, u.full_name, u.email, u.unit_kerja, u.is_active,
               r.id AS role_id, r.code AS role_code, r.name AS role_name, s.expires_at
        FROM user_sessions s
        JOIN users u ON u.id = s.user_id
        JOIN roles r ON r.id = u.role_id
        WHERE s.token = ?
        """,
        (token,),
    ).fetchone()
    if not row or not row["is_active"]:
        return None
    if row["expires_at"] < datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
        conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
        return None

    perms = conn.execute(
        """
        SELECT p.module || ':' || p.action AS perm_key
        FROM role_permissions rp
        JOIN permissions p ON p.id = rp.permission_id
        WHERE rp.role_id = ? AND rp.allowed = 1
        """,
        (row["role_id"],),
    ).fetchall()

    user = dict(row)
    user["permissions"] = sorted([p["perm_key"] for p in perms])
    return user


def get_optional_user(request: Request) -> Optional[dict]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not token:
        return None
    with db_session() as conn:
        return get_user_by_token(conn, token)


def require_user(request: Request) -> dict:
    user = get_optional_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesi tidak valid atau telah berakhir. Silakan login kembali.",
        )
    return user


def require_permission(user: dict, permission_key: str):
    if permission_key not in user.get("permissions", []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Akses ditolak: peran '{user['role_name']}' tidak memiliki izin '{permission_key}'.",
        )
