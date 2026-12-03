from datetime import datetime, timedelta
from fastapi import HTTPException
from app.core.audit import log_audit
from app.services.inventory_service import record_stock_movement


def create_opname_session(
    conn,
    *,
    warehouse_id: int,
    block_id: int | None,
    scheduled_date: str,
    freeze_hours: int,
    notes: str,
    user: dict,
) -> dict:
    wh = conn.execute("SELECT * FROM warehouses WHERE id = ?", (warehouse_id,)).fetchone()
    if not wh:
        raise HTTPException(status_code=404, detail="Gudang tidak ditemukan.")

    scope_label = f"{wh['name']} — Seluruh Blok"
    if block_id:
        blk = conn.execute(
            "SELECT * FROM warehouse_blocks WHERE id = ? AND warehouse_id = ?",
            (block_id, warehouse_id),
        ).fetchone()
        if not blk:
            raise HTTPException(status_code=404, detail="Blok tidak ditemukan pada gudang tersebut.")
        scope_label = f"{wh['name']} — Blok {blk['code']} ({blk['name']})"

    today = datetime.now().strftime("%Y%m%d")
    cnt = conn.execute("SELECT COUNT(*) AS c FROM stock_opnames WHERE opname_no LIKE ?", (f"SO-{today}-%",)).fetchone()["c"]
    opname_no = f"SO-{today}-{cnt + 1:03d}"
    freeze_until = (datetime.now() + timedelta(hours=max(1, min(72, freeze_hours)))).strftime("%Y-%m-%d %H:%M:%S")

    cur = conn.execute(
        """
        INSERT INTO stock_opnames (
            opname_no, warehouse_id, block_id, scope_label,
            scheduled_date, freeze_until, status, created_by, notes
        ) VALUES (?, ?, ?, ?, ?, ?, 'IN_PROGRESS', ?, ?)
        """,
        (opname_no, warehouse_id, block_id, scope_label, scheduled_date, freeze_until, user["id"], notes),
    )
    opname_id = cur.lastrowid

    # Ambil snapshot saldo sistem untuk semua item di cakupan gudang/blok
    if block_id:
        balances = conn.execute(
            """
            SELECT sb.item_id, sb.rack_id, sb.qty
            FROM stock_balances sb
            JOIN racks r ON r.id = sb.rack_id
            WHERE sb.warehouse_id = ? AND r.block_id = ?
            ORDER BY sb.item_id, sb.rack_id
            """,
            (warehouse_id, block_id),
        ).fetchall()
    else:
        balances = conn.execute(
            """
            SELECT sb.item_id, sb.rack_id, sb.qty
            FROM stock_balances sb
            WHERE sb.warehouse_id = ?
            ORDER BY sb.item_id, sb.rack_id
            """,
            (warehouse_id,),
        ).fetchall()

    for b in balances:
        conn.execute(
            """
            INSERT INTO stock_opname_items (opname_id, item_id, rack_id, system_qty)
            VALUES (?, ?, ?, ?)
            """,
            (opname_id, b["item_id"], b["rack_id"], b["qty"]),
        )

    log_audit(
        conn,
        user,
        module="OPNAME",
        action="CREATE_OPNAME",
        entity_type="STOCK_OPNAME",
        entity_id=opname_no,
        summary=f"Membuka Stock Opname {opname_no} ({scope_label}), freeze hingga {freeze_until}",
        before_data=None,
        after_data={"opname_no": opname_no, "scope": scope_label, "freeze_until": freeze_until, "items": len(balances)},
    )
    return {"id": opname_id, "opname_no": opname_no, "freeze_until": freeze_until, "item_count": len(balances)}


def submit_blind_counts(conn, opname_id: int, counts: list[dict], user: dict) -> dict:
    op = conn.execute("SELECT * FROM stock_opnames WHERE id = ?", (opname_id,)).fetchone()
    if not op:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    if op["status"] != "IN_PROGRESS":
        raise HTTPException(status_code=400, detail="Hitung buta hanya bisa diisi saat status IN_PROGRESS.")

    updated = 0
    for c in counts:
        line_id = int(c["id"])
        counted_qty = float(c["counted_qty"])
        reason = (c.get("adjustment_reason") or "").strip()
        row = conn.execute(
            "SELECT system_qty FROM stock_opname_items WHERE id = ? AND opname_id = ?",
            (line_id, opname_id),
        ).fetchone()
        if not row:
            continue
        variance = round(counted_qty - float(row["system_qty"]), 4)
        conn.execute(
            """
            UPDATE stock_opname_items
            SET counted_qty = ?, variance = ?, adjustment_reason = COALESCE(NULLIF(?, ''), adjustment_reason)
            WHERE id = ?
            """,
            (counted_qty, variance, reason, line_id),
        )
        updated += 1

    conn.execute(
        """
        UPDATE stock_opnames
        SET status = 'REVIEW', submitted_by = ?, submitted_at = datetime('now', 'localtime')
        WHERE id = ?
        """,
        (user["id"], opname_id),
    )

    conn.execute(
        """
        INSERT INTO notifications (type, severity, title, message, ref_url, target_role)
        VALUES ('OPNAME_APPROVAL', 'WARNING', ?, ?, '/opname', 'MANAJER_LOGISTIK')
        """,
        (
            f"Persetujuan Stock Opname {op['opname_no']}",
            f"Hasil hitung buta {op['opname_no']} ({op['scope_label']}) telah diajukan untuk tinjauan selisih & penyesuaian.",
        ),
    )

    log_audit(
        conn,
        user,
        module="OPNAME",
        action="SUBMIT_BLIND_COUNT",
        entity_type="STOCK_OPNAME",
        entity_id=op["opname_no"],
        summary=f"Menyelesaikan hitung buta {op['opname_no']} ({updated} baris)",
        before_data={"status": "IN_PROGRESS"},
        after_data={"status": "REVIEW", "updated_lines": updated},
    )
    return {"status": "REVIEW", "updated_lines": updated}


def approve_opname_adjustments(conn, opname_id: int, reasons_override: dict[int, str], user: dict) -> dict:
    op = conn.execute("SELECT * FROM stock_opnames WHERE id = ?", (opname_id,)).fetchone()
    if not op:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    if op["status"] != "REVIEW":
        raise HTTPException(status_code=400, detail="Opname harus berstatus REVIEW sebelum disetujui.")

    lines = conn.execute(
        """
        SELECT soi.*, i.sku
        FROM stock_opname_items soi
        JOIN items i ON i.id = soi.item_id
        WHERE soi.opname_id = ?
        """,
        (opname_id,),
    ).fetchall()

    adjustments_made = 0
    for line in lines:
        reason = (reasons_override.get(line["id"]) or line["adjustment_reason"] or "").strip()
        var = float(line["variance"] or 0)
        if abs(var) > 1e-9:
            if not reason:
                raise HTTPException(
                    status_code=400,
                    detail=f"Alasan tertulis wajib diisi untuk selisih pada {line['sku']} (selisih {var:+g}).",
                )
            conn.execute(
                "UPDATE stock_opname_items SET adjustment_reason = ? WHERE id = ?",
                (reason, line["id"]),
            )
            record_stock_movement(
                conn,
                trx_type="OPNAME_ADJ",
                item_id=line["item_id"],
                warehouse_id=op["warehouse_id"],
                rack_id=line["rack_id"],
                qty_delta=var,
                unit_cost=None,
                ref_type="OPNAME",
                ref_no=op["opname_no"],
                user=user,
                notes=f"Penyesuaian Stock Opname: {reason}",
                bypass_freeze=True,
            )
            adjustments_made += 1

    conn.execute(
        """
        UPDATE stock_opnames
        SET status = 'APPROVED', approved_by = ?, approved_at = datetime('now', 'localtime')
        WHERE id = ?
        """,
        (user["id"], opname_id),
    )

    log_audit(
        conn,
        user,
        module="OPNAME",
        action="APPROVE_OPNAME",
        entity_type="STOCK_OPNAME",
        entity_id=op["opname_no"],
        summary=f"Menyetujui Stock Opname {op['opname_no']} dengan {adjustments_made} jurnal penyesuaian",
        before_data={"status": "REVIEW"},
        after_data={"status": "APPROVED", "adjustments": adjustments_made},
    )
    return {"status": "APPROVED", "adjustments_made": adjustments_made}
