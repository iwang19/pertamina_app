import secrets
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from app.config import SESSION_COOKIE_NAME, SESSION_TTL_HOURS
from app.core.audit import log_audit
from app.core.security import (
    create_session,
    hash_password,
    require_permission,
    require_user,
    verify_password,
)
from app.database import db_session

router = APIRouter(prefix="/api", tags=["2.1 Pengguna & RBAC"])


class LoginRequest(BaseModel):
    email: str
    password: str


class ResetRequestBody(BaseModel):
    email: str


class ResetConfirmBody(BaseModel):
    email: str
    reset_token: str
    new_password: str


class ActivateBody(BaseModel):
    email: str
    activation_token: str


class CreateUserBody(BaseModel):
    employee_id: str
    full_name: str
    email: str
    password: str
    role_code: str
    unit_kerja: str = "Operasional Tanjung Emas"
    is_active: bool = False


class ToggleUserBody(BaseModel):
    is_active: bool


class UpdateMatrixBody(BaseModel):
    role_id: int
    permission_id: int
    allowed: bool


@router.post("/auth/login")
def login(body: LoginRequest, response: Response):
    with db_session() as conn:
        user = conn.execute(
            """
            SELECT u.*, r.code AS role_code, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE lower(u.email) = lower(?)
            """,
            (body.email.strip(),),
        ).fetchone()
        if not user or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Email atau kata sandi tidak sesuai.")
        if not user["is_active"]:
            raise HTTPException(
                status_code=403,
                detail="Akun belum diaktifkan. Gunakan menu Aktivasi Akun atau hubungi Manajer Logistik.",
            )
        token = create_session(conn, user["id"])
        log_audit(
            conn,
            {"id": user["id"], "full_name": user["full_name"], "role_code": user["role_code"]},
            module="AUTH",
            action="LOGIN",
            entity_type="USER",
            entity_id=user["employee_id"],
            summary=f"Login berhasil: {user['full_name']} ({user['role_name']})",
        )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_HOURS * 3600,
    )
    return {
        "ok": True,
        "token": token,
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "role_code": user["role_code"],
            "role_name": user["role_name"],
        },
    }


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        with db_session() as conn:
            conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
    response.delete_cookie(SESSION_COOKIE_NAME)
    return {"ok": True}


@router.get("/auth/me")
def get_me(user: dict = Depends(require_user)):
    return {"user": user}


@router.post("/auth/reset-password/request")
def request_password_reset(body: ResetRequestBody):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (body.email.strip(),)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="Email pengguna tidak ditemukan.")
        token = f"RST-{secrets.token_hex(4).upper()}"
        exp = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE users SET reset_token = ?, reset_expires_at = ? WHERE id = ?",
            (token, exp, user["id"]),
        )
        conn.execute(
            """
            INSERT INTO email_outbox (recipient, subject, body, category, status)
            VALUES (?, ?, ?, 'PASSWORD_RESET', 'SENT_VERIFIED')
            """,
            (
                user["email"],
                "[SISTER-PTK] Token Reset Kata Sandi",
                f"Halo {user['full_name']}, gunakan token reset berikut dalam 2 jam: {token}",
            ),
        )
        return {"ok": True, "message": "Token reset kata sandi telah dikirim ke email terdaftar.", "demo_reset_token": token}


@router.post("/auth/reset-password/confirm")
def confirm_password_reset(body: ResetConfirmBody):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Kata sandi baru minimal 8 karakter.")
    with db_session() as conn:
        user = conn.execute(
            "SELECT u.*, r.code AS role_code FROM users u JOIN roles r ON r.id = u.role_id WHERE lower(u.email) = lower(?)",
            (body.email.strip(),),
        ).fetchone()
        if not user or user["reset_token"] != body.reset_token.strip():
            raise HTTPException(status_code=400, detail="Token reset tidak valid.")
        if user["reset_expires_at"] and user["reset_expires_at"] < datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
            raise HTTPException(status_code=400, detail="Token reset sudah kedaluwarsa.")
        conn.execute(
            "UPDATE users SET password_hash = ?, reset_token = NULL, reset_expires_at = NULL WHERE id = ?",
            (hash_password(body.new_password), user["id"]),
        )
        log_audit(
            conn,
            {"id": user["id"], "full_name": user["full_name"], "role_code": user["role_code"]},
            module="AUTH",
            action="RESET_PASSWORD",
            entity_type="USER",
            entity_id=user["employee_id"],
            summary=f"Kata sandi {user['email']} berhasil direset",
            before_data={"password_status": "old_hash"},
            after_data={"password_status": "updated_pbkdf2"},
        )
        return {"ok": True, "message": "Kata sandi berhasil diperbarui. Silakan login."}


@router.post("/auth/activate")
def activate_account(body: ActivateBody):
    with db_session() as conn:
        user = conn.execute(
            "SELECT u.*, r.code AS role_code FROM users u JOIN roles r ON r.id = u.role_id WHERE lower(u.email) = lower(?)",
            (body.email.strip(),),
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="Akun tidak ditemukan.")
        if user["is_active"]:
            return {"ok": True, "message": "Akun sudah aktif."}
        if user["activation_token"] != body.activation_token.strip():
            raise HTTPException(status_code=400, detail="Token aktivasi tidak sesuai.")
        conn.execute("UPDATE users SET is_active = 1, activation_token = NULL WHERE id = ?", (user["id"],))
        log_audit(
            conn,
            {"id": user["id"], "full_name": user["full_name"], "role_code": user["role_code"]},
            module="USERS",
            action="ACTIVATE_ACCOUNT",
            entity_type="USER",
            entity_id=user["employee_id"],
            summary=f"Aktivasi mandiri akun {user['email']}",
            before_data={"is_active": 0},
            after_data={"is_active": 1},
        )
        return {"ok": True, "message": "Akun berhasil diaktifkan. Anda sekarang dapat login."}


@router.get("/users")
def list_users(user: dict = Depends(require_user)):
    require_permission(user, "users:view")
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.employee_id, u.full_name, u.email, u.unit_kerja,
                   u.is_active, u.activation_token, u.last_login_at, u.created_at,
                   r.code AS role_code, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            ORDER BY u.id ASC
            """
        ).fetchall()
        roles = conn.execute("SELECT * FROM roles ORDER BY id ASC").fetchall()
        return {"users": [dict(r) for r in rows], "roles": [dict(r) for r in roles]}


@router.post("/users")
def create_user(body: CreateUserBody, user: dict = Depends(require_user)):
    require_permission(user, "users:manage")
    with db_session() as conn:
        role = conn.execute("SELECT * FROM roles WHERE code = ?", (body.role_code,)).fetchone()
        if not role:
            raise HTTPException(status_code=400, detail="Peran tidak valid.")
        act_token = None if body.is_active else f"ACT-PTK-{secrets.token_hex(3).upper()}"
        try:
            cur = conn.execute(
                """
                INSERT INTO users (employee_id, full_name, email, password_hash, role_id, unit_kerja, is_active, activation_token)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    body.employee_id.strip(),
                    body.full_name.strip(),
                    body.email.strip().lower(),
                    hash_password(body.password),
                    role["id"],
                    body.unit_kerja.strip(),
                    1 if body.is_active else 0,
                    act_token,
                ),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Gagal membuat pengguna (NIP/Email mungkin sudah terdaftar): {exc}")

        if act_token:
            conn.execute(
                """
                INSERT INTO email_outbox (recipient, subject, body, category, status)
                VALUES (?, ?, ?, 'ACCOUNT_ACTIVATION', 'SENT_VERIFIED')
                """,
                (
                    body.email.strip().lower(),
                    "[SISTER-PTK] Aktivasi Akun Pengguna Baru",
                    f"Akun Anda telah dibuat. Token aktivasi: {act_token}",
                ),
            )
        log_audit(
            conn,
            user,
            module="USERS",
            action="CREATE_USER",
            entity_type="USER",
            entity_id=body.employee_id,
            summary=f"Menambah pengguna baru {body.full_name} ({role['name']})",
            before_data=None,
            after_data={"employee_id": body.employee_id, "email": body.email, "role": role["code"], "is_active": body.is_active},
        )
        return {"ok": True, "id": cur.lastrowid, "activation_token": act_token}


@router.patch("/users/{target_user_id}/status")
def toggle_user_status(target_user_id: int, body: ToggleUserBody, user: dict = Depends(require_user)):
    require_permission(user, "users:manage")
    with db_session() as conn:
        target = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan.")
        before = {"is_active": target["is_active"]}
        new_val = 1 if body.is_active else 0
        conn.execute(
            "UPDATE users SET is_active = ?, activation_token = CASE WHEN ? = 1 THEN NULL ELSE activation_token END WHERE id = ?",
            (new_val, new_val, target_user_id),
        )
        log_audit(
            conn,
            user,
            module="USERS",
            action="TOGGLE_ACTIVE",
            entity_type="USER",
            entity_id=target["employee_id"],
            summary=f"Mengubah status aktif {target['full_name']} menjadi {'Aktif' if new_val else 'Nonaktif'}",
            before_data=before,
            after_data={"is_active": new_val},
        )
        return {"ok": True}


@router.get("/rbac/matrix")
def get_rbac_matrix(user: dict = Depends(require_user)):
    require_permission(user, "users:view")
    with db_session() as conn:
        roles = [dict(r) for r in conn.execute("SELECT * FROM roles ORDER BY id ASC").fetchall()]
        perms = [dict(p) for p in conn.execute("SELECT * FROM permissions ORDER BY id ASC").fetchall()]
        mappings = conn.execute("SELECT role_id, permission_id, allowed FROM role_permissions").fetchall()
        matrix = {f"{m['role_id']}:{m['permission_id']}": bool(m["allowed"]) for m in mappings}
        return {"roles": roles, "permissions": perms, "matrix": matrix}


@router.put("/rbac/matrix")
def update_rbac_matrix(body: UpdateMatrixBody, user: dict = Depends(require_user)):
    require_permission(user, "users:manage")
    with db_session() as conn:
        role = conn.execute("SELECT * FROM roles WHERE id = ?", (body.role_id,)).fetchone()
        perm = conn.execute("SELECT * FROM permissions WHERE id = ?", (body.permission_id,)).fetchone()
        if not role or not perm:
            raise HTTPException(status_code=404, detail="Peran atau izin tidak ditemukan.")
        prev = conn.execute(
            "SELECT allowed FROM role_permissions WHERE role_id = ? AND permission_id = ?",
            (body.role_id, body.permission_id),
        ).fetchone()
        before_val = bool(prev["allowed"]) if prev else False
        conn.execute(
            """
            INSERT INTO role_permissions (role_id, permission_id, allowed, updated_at)
            VALUES (?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(role_id, permission_id)
            DO UPDATE SET allowed = excluded.allowed, updated_at = excluded.updated_at
            """,
            (body.role_id, body.permission_id, 1 if body.allowed else 0),
        )
        log_audit(
            conn,
            user,
            module="RBAC",
            action="UPDATE_PERMISSION",
            entity_type="ROLE_PERMISSION",
            entity_id=f"{role['code']}:{perm['module']}:{perm['action']}",
            summary=f"Izin {perm['module']}:{perm['action']} untuk {role['name']} diubah {before_val} -> {body.allowed}",
            before_data={"role": role["code"], "permission": f"{perm['module']}:{perm['action']}", "allowed": before_val},
            after_data={"role": role["code"], "permission": f"{perm['module']}:{perm['action']}", "allowed": body.allowed},
        )
        return {"ok": True}


@router.get("/audit-logs")
def get_audit_logs(module: Optional[str] = None, limit: int = 120, user: dict = Depends(require_user)):
    require_permission(user, "audit:view")
    with db_session() as conn:
        if module and module != "ALL":
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE module = ? ORDER BY id DESC LIMIT ?",
                (module.upper(), min(300, limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                (min(300, limit),),
            ).fetchall()
        return {"logs": [dict(r) for r in rows]}
