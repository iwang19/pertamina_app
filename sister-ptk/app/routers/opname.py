from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.core.security import require_permission, require_user
from app.database import db_session
from app.services.opname_service import (
    approve_opname_adjustments,
    create_opname_session,
    submit_blind_counts,
)

router = APIRouter(prefix="/api/opname", tags=["2.4 Stock Opname"])


class CreateOpnameBody(BaseModel):
    warehouse_id: int
    block_id: Optional[int] = None
    scheduled_date: str
    freeze_hours: int = 4
    notes: str = ""


class BlindCountLine(BaseModel):
    id: int
    counted_qty: float
    adjustment_reason: str = ""


class SubmitCountsBody(BaseModel):
    counts: list[BlindCountLine]


class ApproveOpnameBody(BaseModel):
    reasons: dict[int, str] = {}


@router.get("")
def list_opnames(user: dict = Depends(require_user)):
    require_permission(user, "opname:view")
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT so.*, w.name AS warehouse_name,
                   u1.full_name AS creator_name,
                   u2.full_name AS submitter_name,
                   u3.full_name AS approver_name
            FROM stock_opnames so
            JOIN warehouses w ON w.id = so.warehouse_id
            JOIN users u1 ON u1.id = so.created_by
            LEFT JOIN users u2 ON u2.id = so.submitted_by
            LEFT JOIN users u3 ON u3.id = so.approved_by
            ORDER BY so.id DESC
            """
        ).fetchall()

        result = []
        for op in rows:
            d = dict(op)
            lines = conn.execute(
                """
                SELECT soi.id, soi.item_id, soi.rack_id, soi.system_qty, soi.counted_qty,
                       soi.variance, soi.adjustment_reason,
                       i.sku, i.name AS item_name, i.unit, r.code AS rack_code
                FROM stock_opname_items soi
                JOIN items i ON i.id = soi.item_id
                JOIN racks r ON r.id = soi.rack_id
                WHERE soi.opname_id = ?
                ORDER BY i.sku, r.code
                """,
                (op["id"],),
            ).fetchall()

            # Hitung Buta (Blind Count): sembunyikan system_qty selama status IN_PROGRESS
            blind_active = op["status"] == "IN_PROGRESS"
            formatted_lines = []
            for ln in lines:
                item_dict = dict(ln)
                if blind_active:
                    item_dict["system_qty"] = None
                    item_dict["variance"] = None
                formatted_lines.append(item_dict)
            d["blind_mode"] = blind_active
            d["items"] = formatted_lines
            result.append(d)
        return {"opnames": result}


@router.post("")
def create_opname(body: CreateOpnameBody, user: dict = Depends(require_user)):
    require_permission(user, "opname:execute")
    with db_session() as conn:
        return create_opname_session(
            conn,
            warehouse_id=body.warehouse_id,
            block_id=body.block_id,
            scheduled_date=body.scheduled_date,
            freeze_hours=body.freeze_hours,
            notes=body.notes,
            user=user,
        )


@router.post("/{opname_id}/submit-counts")
def submit_counts(opname_id: int, body: SubmitCountsBody, user: dict = Depends(require_user)):
    require_permission(user, "opname:execute")
    with db_session() as conn:
        return submit_blind_counts(
            conn,
            opname_id=opname_id,
            counts=[(c.model_dump() if hasattr(c, 'model_dump') else c.dict()) for c in body.counts],
            user=user,
        )


@router.post("/{opname_id}/approve")
def approve_opname(opname_id: int, body: ApproveOpnameBody, user: dict = Depends(require_user)):
    require_permission(user, "opname:approve")
    with db_session() as conn:
        return approve_opname_adjustments(conn, opname_id=opname_id, reasons_override=body.reasons, user=user)
