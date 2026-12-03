from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.core.audit import log_audit
from app.core.security import require_permission, require_user
from app.database import db_session
from app.services.forecast_service import compute_docking_forecast

router = APIRouter(prefix="/api/alerts", tags=["2.6 Peringatan ROP & Prediksi Docking"])


class UpdateRopBody(BaseModel):
    rop_qty: float
    safety_stock: float
    lead_time_days: int
    docking_sensitivity: float


class CreateDockingBody(BaseModel):
    vessel_code: str
    vessel_name: str
    dock_start: str
    dock_end: str
    demand_multiplier: float = 1.45
    notes: str = ""


@router.get("/overview")
def alerts_overview(
    months_window: int = 3,
    docking_factor: Optional[float] = None,
    user: dict = Depends(require_user),
):
    require_permission(user, "alerts:view")
    with db_session() as conn:
        forecast = compute_docking_forecast(conn, months_window=months_window, docking_factor_override=docking_factor)
        notifs = [
            dict(n)
            for n in conn.execute("SELECT * FROM notifications ORDER BY is_read ASC, id DESC LIMIT 50").fetchall()
        ]
        emails = [
            dict(e)
            for e in conn.execute("SELECT * FROM email_outbox ORDER BY id DESC LIMIT 40").fetchall()
        ]
        dockings = [
            dict(d)
            for d in conn.execute("SELECT * FROM docking_schedules ORDER BY dock_start ASC").fetchall()
        ]
        return {
            "forecast": forecast,
            "notifications": notifs,
            "email_outbox": emails,
            "docking_schedules": dockings,
        }


@router.get("/notifications/unread-count")
def unread_count(user: dict = Depends(require_user)):
    with db_session() as conn:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM notifications WHERE is_read = 0").fetchone()["c"]
        return {"unread": cnt}


@router.post("/notifications/{notif_id}/read")
def mark_notif_read(notif_id: int, user: dict = Depends(require_user)):
    with db_session() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
        return {"ok": True}


@router.put("/rop/{item_id}")
def update_item_rop(item_id: int, body: UpdateRopBody, user: dict = Depends(require_user)):
    require_permission(user, "alerts:manage")
    with db_session() as conn:
        item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Barang tidak ditemukan.")
        before = {
            "rop_qty": item["rop_qty"],
            "safety_stock": item["safety_stock"],
            "lead_time_days": item["lead_time_days"],
            "docking_sensitivity": item["docking_sensitivity"],
        }
        conn.execute(
            """
            UPDATE items
            SET rop_qty = ?, safety_stock = ?, lead_time_days = ?, docking_sensitivity = ?
            WHERE id = ?
            """,
            (body.rop_qty, body.safety_stock, body.lead_time_days, body.docking_sensitivity, item_id),
        )
        log_audit(
            conn, user, "PREDIKSI", "UPDATE_ROP", "ITEM", item["sku"],
            f"Memperbarui parameter ROP {item['sku']} menjadi {body.rop_qty:g} (faktor docking {body.docking_sensitivity}x)",
            before_data=before,
            after_data=(body.model_dump() if hasattr(body, 'model_dump') else body.dict()),
        )
        return {"ok": True}


@router.post("/docking")
def create_docking_schedule(body: CreateDockingBody, user: dict = Depends(require_user)):
    require_permission(user, "alerts:manage")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO docking_schedules (vessel_code, vessel_name, dock_start, dock_end, demand_multiplier, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (body.vessel_code.strip().upper(), body.vessel_name.strip(), body.dock_start, body.dock_end, body.demand_multiplier, body.notes),
        )
        log_audit(
            conn, user, "PREDIKSI", "CREATE_DOCKING", "DOCKING", body.vessel_code.upper(),
            f"Menambah jadwal docking {body.vessel_name} ({body.dock_start} s/d {body.dock_end}, faktor {body.demand_multiplier}x)",
            after_data=(body.model_dump() if hasattr(body, 'model_dump') else body.dict()),
        )
        return {"ok": True, "id": cur.lastrowid}
