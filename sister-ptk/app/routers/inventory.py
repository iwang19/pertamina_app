from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.core.audit import log_audit
from app.core.security import require_permission, require_user
from app.database import db_session
from app.services.inventory_service import record_stock_movement, update_vendor_rating_after_inbound

router = APIRouter(prefix="/api/inventory", tags=["2.3 Stok Gudang"])


class InboundLineIn(BaseModel):
    po_item_id: int
    rack_id: int
    qty_received: float
    serial_numbers: list[str] = []


class InboundVerifyBody(BaseModel):
    po_id: int
    notes: str = ""
    lines: list[InboundLineIn]


class OutboundBody(BaseModel):
    item_id: int
    warehouse_id: int
    rack_id: int
    qty: float
    target_type: str  # VESSEL or PROJECT
    target_code: str  # Nomor lambung kapal atau ID proyek
    serial_numbers: list[str] = []
    notes: str = ""


class TransferCreateBody(BaseModel):
    item_id: int
    from_warehouse_id: int
    from_rack_id: int
    to_warehouse_id: int
    to_rack_id: int
    qty: float
    serial_numbers: list[str] = []
    notes: str = ""


class CreateRackBody(BaseModel):
    block_id: int
    code: str
    label: str
    capacity_units: int = 300


@router.get("/master")
def get_inventory_master(user: dict = Depends(require_user)):
    require_permission(user, "inventory:view")
    with db_session() as conn:
        warehouses = [dict(w) for w in conn.execute("SELECT * FROM warehouses ORDER BY id ASC").fetchall()]
        blocks = [
            dict(b)
            for b in conn.execute(
                """
                SELECT wb.*, w.code AS warehouse_code, w.name AS warehouse_name
                FROM warehouse_blocks wb JOIN warehouses w ON w.id = wb.warehouse_id
                ORDER BY wb.warehouse_id, wb.code
                """
            ).fetchall()
        ]
        racks = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.*, wb.code AS block_code, wb.name AS block_name,
                       w.id AS warehouse_id, w.code AS warehouse_code, w.name AS warehouse_name,
                       COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.rack_id = r.id), 0) AS occupied_qty
                FROM racks r
                JOIN warehouse_blocks wb ON wb.id = r.block_id
                JOIN warehouses w ON w.id = wb.warehouse_id
                ORDER BY w.id, wb.code, r.code
                """
            ).fetchall()
        ]
        items = [
            dict(it)
            for it in conn.execute(
                """
                SELECT i.*,
                       COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS total_stock
                FROM items i
                WHERE i.is_active = 1
                ORDER BY i.sku ASC
                """
            ).fetchall()
        ]
        balances = [
            dict(b)
            for b in conn.execute(
                """
                SELECT sb.*, i.sku, i.name AS item_name, i.unit, i.is_serialized,
                       w.code AS warehouse_code, w.name AS warehouse_name,
                       r.code AS rack_code, r.label AS rack_label
                FROM stock_balances sb
                JOIN items i ON i.id = sb.item_id
                JOIN warehouses w ON w.id = sb.warehouse_id
                JOIN racks r ON r.id = sb.rack_id
                WHERE sb.qty > 0
                ORDER BY i.sku, w.code, r.code
                """
            ).fetchall()
        ]
        serials = [
            dict(s)
            for s in conn.execute(
                """
                SELECT su.*, i.sku, i.name AS item_name,
                       w.code AS warehouse_code, r.code AS rack_code
                FROM serial_units su
                JOIN items i ON i.id = su.item_id
                LEFT JOIN warehouses w ON w.id = su.warehouse_id
                LEFT JOIN racks r ON r.id = su.rack_id
                ORDER BY su.id DESC
                """
            ).fetchall()
        ]
        transfers = [
            dict(t)
            for t in conn.execute(
                """
                SELECT st.*, i.sku, i.name AS item_name, i.unit,
                       w1.name AS from_wh_name, r1.code AS from_rack_code,
                       w2.name AS to_wh_name, r2.code AS to_rack_code,
                       u1.full_name AS shipper_name, u2.full_name AS receiver_name
                FROM stock_transfers st
                JOIN items i ON i.id = st.item_id
                JOIN warehouses w1 ON w1.id = st.from_warehouse_id
                JOIN racks r1 ON r1.id = st.from_rack_id
                JOIN warehouses w2 ON w2.id = st.to_warehouse_id
                JOIN racks r2 ON r2.id = st.to_rack_id
                JOIN users u1 ON u1.id = st.shipped_by
                LEFT JOIN users u2 ON u2.id = st.received_by
                ORDER BY st.id DESC
                """
            ).fetchall()
        ]
        open_pos = []
        for po in conn.execute(
            """
            SELECT po.*, v.name AS vendor_name, w.name AS warehouse_name
            FROM purchase_orders po
            JOIN vendors v ON v.id = po.vendor_id
            JOIN warehouses w ON w.id = po.warehouse_id
            WHERE po.status IN ('SENT', 'PARTIAL')
            ORDER BY po.id DESC
            """
        ).fetchall():
            d = dict(po)
            d["items"] = [
                dict(pi)
                for pi in conn.execute(
                    """
                    SELECT pi.*, i.sku, i.name AS item_name, i.unit, i.is_serialized
                    FROM po_items pi JOIN items i ON i.id = pi.item_id
                    WHERE pi.po_id = ? AND pi.qty_received < pi.qty_ordered
                    """,
                    (po["id"],),
                ).fetchall()
            ]
            open_pos.append(d)

        return {
            "warehouses": warehouses,
            "blocks": blocks,
            "racks": racks,
            "items": items,
            "balances": balances,
            "serials": serials,
            "transfers": transfers,
            "open_pos": open_pos,
        }


@router.get("/stock-card")
def get_stock_card(item_id: Optional[int] = None, warehouse_id: Optional[int] = None, user: dict = Depends(require_user)):
    require_permission(user, "inventory:view")
    with db_session() as conn:
        sql = """
            SELECT sl.*, i.sku, i.name AS item_name, i.unit,
                   w.code AS warehouse_code, w.name AS warehouse_name,
                   r.code AS rack_code, u.full_name AS actor_name
            FROM stock_ledger sl
            JOIN items i ON i.id = sl.item_id
            JOIN warehouses w ON w.id = sl.warehouse_id
            JOIN racks r ON r.id = sl.rack_id
            JOIN users u ON u.id = sl.created_by
            WHERE 1=1
        """
        params = []
        if item_id:
            sql += " AND sl.item_id = ?"
            params.append(item_id)
        if warehouse_id:
            sql += " AND sl.warehouse_id = ?"
            params.append(warehouse_id)
        sql += " ORDER BY sl.created_at DESC, sl.id DESC LIMIT 200"
        rows = conn.execute(sql, params).fetchall()
        return {"ledger": [dict(r) for r in rows]}


@router.post("/racks")
def create_rack(body: CreateRackBody, user: dict = Depends(require_user)):
    require_permission(user, "inventory:transact")
    code = body.code.strip().upper()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO racks (block_id, code, label, capacity_units, qr_payload) VALUES (?, ?, ?, ?, ?)",
            (body.block_id, code, body.label.strip(), body.capacity_units, f"RACK:{code}"),
        )
        log_audit(conn, user, "STOK", "CREATE_RACK", "RACK", code, f"Menambah rak baru {code} ({body.label})")
        return {"ok": True, "id": cur.lastrowid, "qr_payload": f"RACK:{code}"}


@router.post("/inbound")
def verify_inbound_po(body: InboundVerifyBody, user: dict = Depends(require_user)):
    """
    Satu-satunya alur penambahan stok dari pengadaan: verifikasi fisik Inbound berdasarkan PO.
    Otomatis memperbarui saldo, kartu stok, lapisan FIFO, nomor seri, dan rating vendor.
    """
    require_permission(user, "inventory:transact")
    if not body.lines:
        raise HTTPException(status_code=400, detail="Minimal 1 baris barang harus diverifikasi.")
    with db_session() as conn:
        po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (body.po_id,)).fetchone()
        if not po:
            raise HTTPException(status_code=404, detail="PO tidak ditemukan.")
        if po["status"] not in ("SENT", "PARTIAL"):
            raise HTTPException(status_code=400, detail="Inbound hanya diperbolehkan untuk PO berstatus SENT atau PARTIAL.")

        total_ordered_batch = 0.0
        total_received_batch = 0.0
        trx_results = []

        for line in body.lines:
            if line.qty_received <= 0:
                continue
            po_item = conn.execute(
                """
                SELECT pi.*, i.sku, i.is_serialized
                FROM po_items pi JOIN items i ON i.id = pi.item_id
                WHERE pi.id = ? AND pi.po_id = ?
                """,
                (line.po_item_id, po["id"]),
            ).fetchone()
            if not po_item:
                raise HTTPException(status_code=404, detail=f"Baris PO {line.po_item_id} tidak ditemukan.")

            remaining = float(po_item["qty_ordered"]) - float(po_item["qty_received"])
            if line.qty_received > remaining + 1e-9:
                raise HTTPException(
                    status_code=400,
                    detail=f"Qty diterima ({line.qty_received:g}) melebihi sisa PO ({remaining:g}) untuk {po_item['sku']}.",
                )

            clean_serials = [s.strip().upper() for s in line.serial_numbers if s.strip()]
            if po_item["is_serialized"] and len(clean_serials) != int(line.qty_received):
                raise HTTPException(
                    status_code=400,
                    detail=f"Barang bernomor seri {po_item['sku']} wajib mengisi {int(line.qty_received)} nomor seri unik.",
                )

            rack = conn.execute(
                "SELECT r.id, wb.warehouse_id FROM racks r JOIN warehouse_blocks wb ON wb.id = r.block_id WHERE r.id = ?",
                (line.rack_id,),
            ).fetchone()
            if not rack:
                raise HTTPException(status_code=404, detail="Rak tujuan tidak ditemukan.")

            res = record_stock_movement(
                conn,
                trx_type="INBOUND_PO",
                item_id=po_item["item_id"],
                warehouse_id=rack["warehouse_id"],
                rack_id=rack["id"],
                qty_delta=line.qty_received,
                unit_cost=float(po_item["unit_price"]),
                ref_type="PO",
                ref_no=po["po_no"],
                user=user,
                serial_numbers=clean_serials or None,
                notes=body.notes or f"Verifikasi fisik Inbound {po['po_no']}",
            )
            trx_results.append(res)

            for sn in clean_serials:
                conn.execute(
                    """
                    INSERT INTO serial_units (item_id, serial_number, qr_payload, warehouse_id, rack_id, status, source_po_no)
                    VALUES (?, ?, ?, ?, ?, 'IN_STOCK', ?)
                    """,
                    (po_item["item_id"], sn, f"SER:{sn}", rack["warehouse_id"], rack["id"], po["po_no"]),
                )

            conn.execute(
                "UPDATE po_items SET qty_received = ROUND(qty_received + ?, 4) WHERE id = ?",
                (line.qty_received, po_item["id"]),
            )
            total_ordered_batch += remaining
            total_received_batch += line.qty_received

        unreceived = conn.execute(
            "SELECT COUNT(*) AS c FROM po_items WHERE po_id = ? AND qty_received < qty_ordered",
            (po["id"],),
        ).fetchone()["c"]
        new_po_status = "RECEIVED" if unreceived == 0 else "PARTIAL"
        conn.execute("UPDATE purchase_orders SET status = ? WHERE id = ?", (new_po_status, po["id"]))
        update_vendor_rating_after_inbound(conn, po["id"], total_ordered_batch, total_received_batch)

        return {"ok": True, "po_status": new_po_status, "transactions": trx_results}


@router.post("/outbound")
def create_outbound(body: OutboundBody, user: dict = Depends(require_user)):
    require_permission(user, "inventory:transact")
    if body.qty <= 0:
        raise HTTPException(status_code=400, detail="Kuantitas outbound harus lebih dari 0.")
    if not body.target_code.strip():
        raise HTTPException(status_code=400, detail="Nomor lambung kapal atau ID proyek wajib diisi.")

    with db_session() as conn:
        item = conn.execute("SELECT * FROM items WHERE id = ?", (body.item_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Barang tidak ditemukan.")

        clean_serials = [s.strip().upper() for s in body.serial_numbers if s.strip()]
        if item["is_serialized"]:
            if len(clean_serials) != int(body.qty):
                raise HTTPException(
                    status_code=400,
                    detail=f"Pilih tepat {int(body.qty)} nomor seri untuk outbound {item['sku']}.",
                )
            for sn in clean_serials:
                row = conn.execute(
                    "SELECT * FROM serial_units WHERE serial_number = ? AND item_id = ? AND status = 'IN_STOCK'",
                    (sn, body.item_id),
                ).fetchone()
                if not row:
                    raise HTTPException(status_code=400, detail=f"Nomor seri {sn} tidak tersedia (IN_STOCK).")

        today = datetime.now().strftime("%Y%m%d")
        cnt = conn.execute("SELECT COUNT(*) AS c FROM stock_ledger WHERE trx_type = 'OUTBOUND'").fetchone()["c"]
        ref_no = f"OUT-REQ-{today}-{cnt + 1:03d}"

        res = record_stock_movement(
            conn,
            trx_type="OUTBOUND",
            item_id=body.item_id,
            warehouse_id=body.warehouse_id,
            rack_id=body.rack_id,
            qty_delta=-body.qty,
            unit_cost=None,
            ref_type="ISSUE",
            ref_no=ref_no,
            user=user,
            target_type=body.target_type.upper(),
            target_code=body.target_code.strip(),
            serial_numbers=clean_serials or None,
            notes=body.notes or f"Outbound ke {body.target_type}: {body.target_code}",
        )

        for sn in clean_serials:
            conn.execute(
                "UPDATE serial_units SET status = 'ISSUED', assigned_target = ?, updated_at = datetime('now', 'localtime') WHERE serial_number = ?",
                (body.target_code.strip(), sn),
            )
        return {"ok": True, "transaction": res, "ref_no": ref_no}


@router.post("/transfers")
def create_transfer(body: TransferCreateBody, user: dict = Depends(require_user)):
    require_permission(user, "inventory:transact")
    if body.qty <= 0:
        raise HTTPException(status_code=400, detail="Kuantitas mutasi harus > 0.")
    if body.from_rack_id == body.to_rack_id:
        raise HTTPException(status_code=400, detail="Rak asal dan rak tujuan tidak boleh sama.")

    with db_session() as conn:
        today = datetime.now().strftime("%Y%m%d")
        cnt = conn.execute("SELECT COUNT(*) AS c FROM stock_transfers WHERE transfer_no LIKE ?", (f"MUT-{today}-%",)).fetchone()["c"]
        transfer_no = f"MUT-{today}-{cnt + 1:03d}"

        clean_serials = [s.strip().upper() for s in body.serial_numbers if s.strip()]
        record_stock_movement(
            conn,
            trx_type="TRANSFER_OUT",
            item_id=body.item_id,
            warehouse_id=body.from_warehouse_id,
            rack_id=body.from_rack_id,
            qty_delta=-body.qty,
            unit_cost=None,
            ref_type="TRANSFER",
            ref_no=transfer_no,
            user=user,
            target_type="WAREHOUSE",
            target_code=f"WH-{body.to_warehouse_id}",
            serial_numbers=clean_serials or None,
            notes=body.notes or f"Mutasi keluar {transfer_no} (In Transit)",
        )
        for sn in clean_serials:
            conn.execute("UPDATE serial_units SET status = 'IN_TRANSIT' WHERE serial_number = ?", (sn,))

        cur = conn.execute(
            """
            INSERT INTO stock_transfers (
                transfer_no, item_id, from_warehouse_id, from_rack_id,
                to_warehouse_id, to_rack_id, qty, serial_numbers, status, notes, shipped_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'IN_TRANSIT', ?, ?)
            """,
            (
                transfer_no, body.item_id, body.from_warehouse_id, body.from_rack_id,
                body.to_warehouse_id, body.to_rack_id, body.qty,
                ", ".join(clean_serials) if clean_serials else None,
                body.notes, user["id"],
            ),
        )
        return {"ok": True, "id": cur.lastrowid, "transfer_no": transfer_no, "status": "IN_TRANSIT"}


@router.post("/transfers/{transfer_id}/receive")
def receive_transfer(transfer_id: int, user: dict = Depends(require_user)):
    require_permission(user, "inventory:transact")
    with db_session() as conn:
        tr = conn.execute("SELECT * FROM stock_transfers WHERE id = ?", (transfer_id,)).fetchone()
        if not tr:
            raise HTTPException(status_code=404, detail="Dokumen mutasi tidak ditemukan.")
        if tr["status"] != "IN_TRANSIT":
            raise HTTPException(status_code=400, detail="Mutasi ini sudah diterima sebelumnya.")

        serials = [s.strip() for s in (tr["serial_numbers"] or "").split(",") if s.strip()]
        record_stock_movement(
            conn,
            trx_type="TRANSFER_IN",
            item_id=tr["item_id"],
            warehouse_id=tr["to_warehouse_id"],
            rack_id=tr["to_rack_id"],
            qty_delta=float(tr["qty"]),
            unit_cost=None,
            ref_type="TRANSFER",
            ref_no=tr["transfer_no"],
            user=user,
            serial_numbers=serials or None,
            notes=f"Penerimaan mutasi {tr['transfer_no']}",
        )
        for sn in serials:
            conn.execute(
                "UPDATE serial_units SET status = 'IN_STOCK', warehouse_id = ?, rack_id = ? WHERE serial_number = ?",
                (tr["to_warehouse_id"], tr["to_rack_id"], sn),
            )
        conn.execute(
            """
            UPDATE stock_transfers
            SET status = 'RECEIVED', received_by = ?, received_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (user["id"], transfer_id),
        )
        return {"ok": True, "status": "RECEIVED"}
