from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from app.core.audit import log_audit
from app.core.security import require_permission, require_user
from app.database import db_session
from app.services.procurement_service import generate_po_pdf

router = APIRouter(prefix="/api/procurement", tags=["2.2 Pengadaan & Vendor"])


class PRItemIn(BaseModel):
    item_id: int
    qty_requested: float
    est_unit_price: Optional[float] = None
    notes: str = ""


class CreatePRBody(BaseModel):
    warehouse_id: int
    priority: str = "NORMAL"
    justification: str
    items: list[PRItemIn]


class RejectBody(BaseModel):
    reason: str


class QuoteBody(BaseModel):
    pr_id: int
    vendor_id: int
    total_price: float
    lead_time_days: int
    warranty_months: int = 6
    payment_terms: str = "NET 30"
    notes: str = ""


class CreatePOBody(BaseModel):
    pr_id: int
    quote_id: int
    expected_delivery_date: Optional[str] = None


class CreateVendorBody(BaseModel):
    code: str
    name: str
    email: str
    email_verified: bool = True
    phone: str
    address: str
    category: str = "Suku Cadang Mesin"


@router.get("/overview")
def procurement_overview(user: dict = Depends(require_user)):
    require_permission(user, "procurement:view")
    with db_session() as conn:
        prs = conn.execute(
            """
            SELECT pr.*, w.name AS warehouse_name, u.full_name AS requester_name,
                   u_wh.full_name AS wh_approver_name, u_mgr.full_name AS mgr_approver_name
            FROM purchase_requisitions pr
            JOIN warehouses w ON w.id = pr.warehouse_id
            JOIN users u ON u.id = pr.requested_by
            LEFT JOIN users u_wh ON u_wh.id = pr.wh_approved_by
            LEFT JOIN users u_mgr ON u_mgr.id = pr.mgr_approved_by
            ORDER BY pr.id DESC
            """
        ).fetchall()
        pr_list = []
        for pr in prs:
            d = dict(pr)
            d["items"] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT pri.*, i.sku, i.name AS item_name, i.unit
                    FROM pr_items pri JOIN items i ON i.id = pri.item_id
                    WHERE pri.pr_id = ?
                    """,
                    (pr["id"],),
                ).fetchall()
            ]
            d["quotes"] = [
                dict(q)
                for q in conn.execute(
                    """
                    SELECT vq.*, v.name AS vendor_name, v.code AS vendor_code, v.email AS vendor_email,
                           v.email_verified, v.rating
                    FROM vendor_quotes vq JOIN vendors v ON v.id = vq.vendor_id
                    WHERE vq.pr_id = ?
                    ORDER BY vq.total_price ASC
                    """,
                    (pr["id"],),
                ).fetchall()
            ]
            pr_list.append(d)

        pos = conn.execute(
            """
            SELECT po.*, pr.pr_no, v.name AS vendor_name, v.email AS vendor_email,
                   v.email_verified, v.rating AS vendor_rating, w.name AS warehouse_name
            FROM purchase_orders po
            JOIN purchase_requisitions pr ON pr.id = po.pr_id
            JOIN vendors v ON v.id = po.vendor_id
            JOIN warehouses w ON w.id = po.warehouse_id
            ORDER BY po.id DESC
            """
        ).fetchall()
        po_list = []
        for po in pos:
            d = dict(po)
            d["items"] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT pi.*, i.sku, i.name AS item_name, i.unit, i.is_serialized
                    FROM po_items pi JOIN items i ON i.id = pi.item_id
                    WHERE pi.po_id = ?
                    """,
                    (po["id"],),
                ).fetchall()
            ]
            po_list.append(d)

        vendors = [dict(v) for v in conn.execute("SELECT * FROM vendors ORDER BY rating DESC, name ASC").fetchall()]
        return {"prs": pr_list, "pos": po_list, "vendors": vendors}


@router.post("/prs")
def create_pr(body: CreatePRBody, user: dict = Depends(require_user)):
    require_permission(user, "procurement:create_pr")
    if not body.items:
        raise HTTPException(status_code=400, detail="Minimal 1 barang harus dipilih untuk PR.")
    with db_session() as conn:
        today = datetime.now().strftime("%Y%m%d")
        cnt = conn.execute("SELECT COUNT(*) AS c FROM purchase_requisitions WHERE pr_no LIKE ?", (f"PR-{today}-%",)).fetchone()["c"]
        pr_no = f"PR-{today}-{cnt + 1:03d}"
        cur = conn.execute(
            """
            INSERT INTO purchase_requisitions (pr_no, warehouse_id, requested_by, priority, justification, status)
            VALUES (?, ?, ?, ?, ?, 'PENDING_WH')
            """,
            (pr_no, body.warehouse_id, user["id"], body.priority, body.justification.strip()),
        )
        pr_id = cur.lastrowid
        for it in body.items:
            item_row = conn.execute("SELECT standard_price FROM items WHERE id = ?", (it.item_id,)).fetchone()
            if not item_row:
                raise HTTPException(status_code=404, detail=f"Barang ID {it.item_id} tidak ditemukan.")
            price = it.est_unit_price if it.est_unit_price is not None else float(item_row["standard_price"])
            conn.execute(
                "INSERT INTO pr_items (pr_id, item_id, qty_requested, est_unit_price, notes) VALUES (?, ?, ?, ?, ?)",
                (pr_id, it.item_id, it.qty_requested, price, it.notes),
            )
        conn.execute(
            """
            INSERT INTO notifications (type, severity, title, message, ref_url, target_role)
            VALUES ('PR_APPROVAL', 'INFO', ?, ?, '/procurement', 'KEPALA_GUDANG')
            """,
            (f"PR Baru Menunggu Persetujuan: {pr_no}", f"{user['full_name']} mengajukan {pr_no}: {body.justification}"),
        )
        log_audit(
            conn, user, "PENGADAAN", "CREATE_PR", "PR", pr_no,
            f"Membuat PR {pr_no} (tidak mengubah saldo stok)",
            before_data=None,
            after_data={"pr_no": pr_no, "status": "PENDING_WH", "items": len(body.items)},
        )
        return {"ok": True, "id": pr_id, "pr_no": pr_no}


@router.post("/prs/{pr_id}/approve-wh")
def approve_pr_wh(pr_id: int, user: dict = Depends(require_user)):
    require_permission(user, "procurement:approve_wh")
    with db_session() as conn:
        pr = conn.execute("SELECT * FROM purchase_requisitions WHERE id = ?", (pr_id,)).fetchone()
        if not pr:
            raise HTTPException(status_code=404, detail="PR tidak ditemukan.")
        if pr["status"] != "PENDING_WH":
            raise HTTPException(status_code=400, detail="PR tidak dalam status menunggu persetujuan Kepala Gudang.")
        conn.execute(
            """
            UPDATE purchase_requisitions
            SET status = 'APPROVED_WH', wh_approved_by = ?, wh_approved_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (user["id"], pr_id),
        )
        conn.execute(
            """
            INSERT INTO notifications (type, severity, title, message, ref_url, target_role)
            VALUES ('PR_APPROVAL', 'INFO', ?, ?, '/procurement', 'MANAJER_LOGISTIK')
            """,
            (f"Persetujuan Tahap 2 PR: {pr['pr_no']}", f"{pr['pr_no']} telah disetujui Kepala Gudang dan menunggu persetujuan Manajer Logistik."),
        )
        log_audit(
            conn, user, "PENGADAAN", "APPROVE_PR_WH", "PR", pr["pr_no"],
            f"Kepala Gudang menyetujui {pr['pr_no']}",
            before_data={"status": "PENDING_WH"},
            after_data={"status": "APPROVED_WH"},
        )
        return {"ok": True, "status": "APPROVED_WH"}


@router.post("/prs/{pr_id}/approve-mgr")
def approve_pr_mgr(pr_id: int, user: dict = Depends(require_user)):
    require_permission(user, "procurement:approve_mgr")
    with db_session() as conn:
        pr = conn.execute("SELECT * FROM purchase_requisitions WHERE id = ?", (pr_id,)).fetchone()
        if not pr:
            raise HTTPException(status_code=404, detail="PR tidak ditemukan.")
        if pr["status"] != "APPROVED_WH":
            raise HTTPException(status_code=400, detail="PR harus disetujui Kepala Gudang terlebih dahulu.")
        conn.execute(
            """
            UPDATE purchase_requisitions
            SET status = 'APPROVED_MGR', mgr_approved_by = ?, mgr_approved_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (user["id"], pr_id),
        )
        log_audit(
            conn, user, "PENGADAAN", "APPROVE_PR_MGR", "PR", pr["pr_no"],
            f"Manajer Logistik menyetujui {pr['pr_no']} — siap pembanding vendor & PO",
            before_data={"status": "APPROVED_WH"},
            after_data={"status": "APPROVED_MGR"},
        )
        return {"ok": True, "status": "APPROVED_MGR"}


@router.post("/prs/{pr_id}/reject")
def reject_pr(pr_id: int, body: RejectBody, user: dict = Depends(require_user)):
    if "procurement:approve_wh" not in user["permissions"] and "procurement:approve_mgr" not in user["permissions"]:
        raise HTTPException(status_code=403, detail="Anda tidak memiliki izin menolak PR.")
    with db_session() as conn:
        pr = conn.execute("SELECT * FROM purchase_requisitions WHERE id = ?", (pr_id,)).fetchone()
        if not pr:
            raise HTTPException(status_code=404, detail="PR tidak ditemukan.")
        prev = pr["status"]
        conn.execute(
            "UPDATE purchase_requisitions SET status = 'REJECTED', rejection_reason = ? WHERE id = ?",
            (body.reason.strip(), pr_id),
        )
        log_audit(
            conn, user, "PENGADAAN", "REJECT_PR", "PR", pr["pr_no"],
            f"Menolak {pr['pr_no']}: {body.reason}",
            before_data={"status": prev},
            after_data={"status": "REJECTED", "reason": body.reason},
        )
        return {"ok": True}


@router.post("/quotes")
def add_vendor_quote(body: QuoteBody, user: dict = Depends(require_user)):
    require_permission(user, "procurement:manage_po")
    with db_session() as conn:
        pr = conn.execute("SELECT * FROM purchase_requisitions WHERE id = ?", (body.pr_id,)).fetchone()
        if not pr or pr["status"] not in ("APPROVED_MGR", "APPROVED_WH"):
            raise HTTPException(status_code=400, detail="Penawaran vendor hanya dapat dicatat pada PR yang telah disetujui.")
        cur = conn.execute(
            """
            INSERT INTO vendor_quotes (pr_id, vendor_id, total_price, lead_time_days, warranty_months, payment_terms, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (body.pr_id, body.vendor_id, body.total_price, body.lead_time_days, body.warranty_months, body.payment_terms, body.notes),
        )
        log_audit(
            conn, user, "PENGADAAN", "ADD_VENDOR_QUOTE", "PR", pr["pr_no"],
            f"Menambahkan penawaran pembanding vendor ID {body.vendor_id} senilai Rp {body.total_price:,.0f}",
            after_data={"quote_id": cur.lastrowid, "total_price": body.total_price, "lead_time_days": body.lead_time_days},
        )
        return {"ok": True, "id": cur.lastrowid}


@router.post("/pos")
def create_po(body: CreatePOBody, user: dict = Depends(require_user)):
    """
    Menerbitkan PO dari PR berstatus APPROVED_MGR dan vendor quote terpilih.
    CATATAN ATURAN BISNIS: Endpoint ini TIDAK PERNAH memodifikasi stock_balances atau stock_ledger.
    """
    require_permission(user, "procurement:manage_po")
    with db_session() as conn:
        pr = conn.execute("SELECT * FROM purchase_requisitions WHERE id = ?", (body.pr_id,)).fetchone()
        if not pr:
            raise HTTPException(status_code=404, detail="PR tidak ditemukan.")
        if pr["status"] != "APPROVED_MGR":
            raise HTTPException(status_code=400, detail="PO hanya dapat diterbitkan setelah PR disetujui Kepala Gudang dan Manajer Logistik.")
        quote = conn.execute("SELECT * FROM vendor_quotes WHERE id = ? AND pr_id = ?", (body.quote_id, body.pr_id)).fetchone()
        if not quote:
            raise HTTPException(status_code=404, detail="Penawaran vendor tidak ditemukan.")

        conn.execute("UPDATE vendor_quotes SET is_selected = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE pr_id = ?", (body.quote_id, body.pr_id))
        today = datetime.now().strftime("%Y%m%d")
        cnt = conn.execute("SELECT COUNT(*) AS c FROM purchase_orders WHERE po_no LIKE ?", (f"PO-{today}-%",)).fetchone()["c"]
        po_no = f"PO-{today}-{cnt + 1:03d}"
        exp_date = body.expected_delivery_date or (datetime.now() + timedelta(days=int(quote["lead_time_days"]))).strftime("%Y-%m-%d")

        cur = conn.execute(
            """
            INSERT INTO purchase_orders (po_no, pr_id, vendor_id, warehouse_id, total_amount, expected_delivery_date, status, created_by)
            VALUES (?, ?, ?, ?, ?, ?, 'DRAFT', ?)
            """,
            (po_no, pr["id"], quote["vendor_id"], pr["warehouse_id"], quote["total_price"], exp_date, user["id"]),
        )
        po_id = cur.lastrowid
        pr_items = conn.execute("SELECT * FROM pr_items WHERE pr_id = ?", (pr["id"],)).fetchall()
        est_sum = sum(float(x["qty_requested"]) * float(x["est_unit_price"]) for x in pr_items) or 1.0
        ratio = float(quote["total_price"]) / est_sum
        for pit in pr_items:
            unit_p = round(float(pit["est_unit_price"]) * ratio, 2)
            conn.execute(
                "INSERT INTO po_items (po_id, item_id, qty_ordered, qty_received, unit_price) VALUES (?, ?, ?, 0, ?)",
                (po_id, pit["item_id"], pit["qty_requested"], unit_p),
            )
        conn.execute("UPDATE purchase_requisitions SET status = 'PO_ISSUED' WHERE id = ?", (pr["id"],))
        log_audit(
            conn, user, "PENGADAAN", "CREATE_PO", "PO", po_no,
            f"Menerbitkan {po_no} dari {pr['pr_no']} (saldo stok tetap tidak berubah hingga verifikasi Inbound)",
            before_data={"pr_status": "APPROVED_MGR"},
            after_data={"po_no": po_no, "po_status": "DRAFT", "total_amount": quote["total_price"]},
        )
        return {"ok": True, "id": po_id, "po_no": po_no}


@router.post("/pos/{po_id}/send-email")
def send_po_email(po_id: int, user: dict = Depends(require_user)):
    require_permission(user, "procurement:manage_po")
    with db_session() as conn:
        po = conn.execute(
            """
            SELECT po.*, v.name AS vendor_name, v.email AS vendor_email, v.email_verified
            FROM purchase_orders po JOIN vendors v ON v.id = po.vendor_id
            WHERE po.id = ?
            """,
            (po_id,),
        ).fetchone()
        if not po:
            raise HTTPException(status_code=404, detail="PO tidak ditemukan.")
        if not po["email_verified"]:
            raise HTTPException(
                status_code=400,
                detail=f"Pengiriman ditolak: email vendor '{po['vendor_email']}' belum terverifikasi.",
            )
        prev_status = po["status"]
        conn.execute(
            """
            UPDATE purchase_orders
            SET status = CASE WHEN status = 'DRAFT' THEN 'SENT' ELSE status END,
                email_sent_at = datetime('now', 'localtime'),
                email_sent_to = ?
            WHERE id = ?
            """,
            (po["vendor_email"], po_id),
        )
        conn.execute(
            """
            INSERT INTO email_outbox (recipient, subject, body, attachment_name, category, status)
            VALUES (?, ?, ?, ?, 'PO_DISPATCH', 'SENT_VERIFIED')
            """,
            (
                po["vendor_email"],
                f"[SISTER-PTK] Purchase Order {po['po_no']} — PT Pertamina Trans Kontinental",
                f"Yth. {po['vendor_name']}, terlampir PO resmi {po['po_no']} dengan target kirim {po['expected_delivery_date']}.",
                f"{po['po_no']}.pdf",
            ),
        )
        log_audit(
            conn, user, "PENGADAAN", "SEND_PO_EMAIL", "PO", po["po_no"],
            f"Mengirim PDF {po['po_no']} ke email terverifikasi {po['vendor_email']}",
            before_data={"status": prev_status},
            after_data={"status": "SENT", "email_sent_to": po["vendor_email"]},
        )
        return {"ok": True, "sent_to": po["vendor_email"], "attachment": f"{po['po_no']}.pdf"}


@router.get("/pos/{po_id}/pdf")
def download_po_pdf(po_id: int, user: dict = Depends(require_user)):
    require_permission(user, "procurement:view")
    with db_session() as conn:
        try:
            pdf_bytes, filename = generate_po_pdf(conn, po_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="PO tidak ditemukan.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/vendors")
def create_vendor(body: CreateVendorBody, user: dict = Depends(require_user)):
    require_permission(user, "procurement:manage_po")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO vendors (code, name, email, email_verified, phone, address, category)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (body.code.strip().upper(), body.name.strip(), body.email.strip().lower(), 1 if body.email_verified else 0, body.phone, body.address, body.category),
        )
        log_audit(
            conn, user, "PENGADAAN", "CREATE_VENDOR", "VENDOR", body.code.upper(),
            f"Menambahkan vendor {body.name} (verifikasi email: {body.email_verified})",
            after_data={"code": body.code.upper(), "email": body.email, "email_verified": body.email_verified},
        )
        return {"ok": True, "id": cur.lastrowid}


@router.patch("/vendors/{vendor_id}/verify-email")
def verify_vendor_email(vendor_id: int, user: dict = Depends(require_user)):
    require_permission(user, "procurement:manage_po")
    with db_session() as conn:
        v = conn.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,)).fetchone()
        if not v:
            raise HTTPException(status_code=404, detail="Vendor tidak ditemukan.")
        conn.execute("UPDATE vendors SET email_verified = 1 WHERE id = ?", (vendor_id,))
        log_audit(
            conn, user, "PENGADAAN", "VERIFY_VENDOR_EMAIL", "VENDOR", v["code"],
            f"Memverifikasi email vendor {v['name']} ({v['email']})",
            before_data={"email_verified": v["email_verified"]},
            after_data={"email_verified": 1},
        )
        return {"ok": True}
