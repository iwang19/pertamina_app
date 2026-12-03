from datetime import datetime
from typing import Optional
from fastapi import HTTPException
from app.core.audit import log_audit


def _gen_trx_no(conn, prefix: str) -> str:
    today = datetime.now().strftime("%Y%m%d")
    cnt = conn.execute(
        "SELECT COUNT(*) AS c FROM stock_ledger WHERE trx_no LIKE ?",
        (f"{prefix}-{today}-%",),
    ).fetchone()["c"]
    return f"{prefix}-{today}-{cnt + 1:04d}"


def assert_not_frozen(conn, warehouse_id: int, rack_id: int):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rack_row = conn.execute("SELECT block_id FROM racks WHERE id = ?", (rack_id,)).fetchone()
    block_id = rack_row["block_id"] if rack_row else None
    frozen = conn.execute(
        """
        SELECT opname_no, scope_label, freeze_until
        FROM stock_opnames
        WHERE warehouse_id = ?
          AND status = 'IN_PROGRESS'
          AND freeze_until >= ?
          AND (block_id IS NULL OR block_id = ?)
        LIMIT 1
        """,
        (warehouse_id, now_str, block_id),
    ).fetchone()
    if frozen:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Transaksi dibekukan karena Stock Opname {frozen['opname_no']} "
                f"({frozen['scope_label']}) aktif hingga {frozen['freeze_until']}."
            ),
        )


def get_item_total_qty(conn, item_id: int, warehouse_id: Optional[int] = None) -> float:
    if warehouse_id is not None:
        row = conn.execute(
            "SELECT COALESCE(SUM(qty), 0) AS total FROM stock_balances WHERE item_id = ? AND warehouse_id = ?",
            (item_id, warehouse_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COALESCE(SUM(qty), 0) AS total FROM stock_balances WHERE item_id = ?",
            (item_id,),
        ).fetchone()
    return float(row["total"])


def get_rack_balance(conn, item_id: int, warehouse_id: int, rack_id: int) -> float:
    row = conn.execute(
        "SELECT qty FROM stock_balances WHERE item_id = ? AND warehouse_id = ? AND rack_id = ?",
        (item_id, warehouse_id, rack_id),
    ).fetchone()
    return float(row["qty"]) if row else 0.0


def _check_and_trigger_rop(conn, item_id: int):
    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        return
    total_qty = get_item_total_qty(conn, item_id)
    if total_qty <= float(item["rop_qty"]):
        existing = conn.execute(
            """
            SELECT id FROM notifications
            WHERE type = 'ROP_ALERT' AND is_read = 0 AND message LIKE ?
            """,
            (f"%{item['sku']}%",),
        ).fetchone()
        if not existing:
            severity = "CRITICAL" if total_qty <= float(item["safety_stock"]) else "WARNING"
            msg = (
                f"Stok {item['sku']} ({item['name']}) tersisa {total_qty:g} {item['unit']} "
                f"(ROP: {item['rop_qty']:g} {item['unit']}). Segera buat PR pengadaan."
            )
            conn.execute(
                """
                INSERT INTO notifications (type, severity, title, message, ref_url, target_role)
                VALUES ('ROP_ALERT', ?, ?, ?, '/alerts', 'MANAJER_LOGISTIK')
                """,
                (severity, f"Peringatan ROP: {item['sku']}", msg),
            )
            conn.execute(
                """
                INSERT INTO email_outbox (recipient, subject, body, category, status)
                VALUES (?, ?, ?, 'ROP_ALERT', 'SENT_VERIFIED')
                """,
                (
                    "manajer.logistik@ptk-pertamina.co.id",
                    f"[SISTER-PTK] Peringatan ROP — {item['sku']} {item['name']}",
                    msg,
                ),
            )


def record_stock_movement(
    conn,
    *,
    trx_type: str,
    item_id: int,
    warehouse_id: int,
    rack_id: int,
    qty_delta: float,
    unit_cost: Optional[float],
    ref_type: str,
    ref_no: str,
    user: dict,
    target_type: Optional[str] = None,
    target_code: Optional[str] = None,
    serial_numbers: Optional[list[str]] = None,
    notes: str = "",
    bypass_freeze: bool = False,
    created_at_override: Optional[str] = None,
) -> dict:
    """
    Satu-satunya pintu perubahan saldo stok SISTER-PTK.
    Menjamin aturan bisnis:
    1. Pengadaan (PR/PO) tidak pernah memanggil fungsi ini; hanya Inbound terverifikasi.
    2. Menghormati pembekuan Stock Opname kecuali untuk penyesuaian resmi OPNAME_ADJ.
    3. Memelihara saldo berjalan (Kartu Stok), lapisan FIFO, dan rata-rata tertimbang (Average Cost).
    """
    if not bypass_freeze:
        assert_not_frozen(conn, warehouse_id, rack_id)

    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        raise HTTPException(status_code=404, detail="Barang tidak ditemukan.")

    rack_before = get_rack_balance(conn, item_id, warehouse_id, rack_id)
    total_before = get_item_total_qty(conn, item_id)

    if qty_delta < 0 and rack_before + qty_delta < -1e-9:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Stok di rak tidak mencukupi untuk {item['sku']} "
                f"(tersedia {rack_before:g}, diminta {abs(qty_delta):g})."
            ),
        )

    rack_after = round(rack_before + qty_delta, 4)
    total_after = round(total_before + qty_delta, 4)
    ts = created_at_override or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Update stock_balances
    conn.execute(
        """
        INSERT INTO stock_balances (item_id, warehouse_id, rack_id, qty, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(item_id, warehouse_id, rack_id)
        DO UPDATE SET qty = excluded.qty, updated_at = excluded.updated_at
        """,
        (item_id, warehouse_id, rack_id, rack_after, ts),
    )

    current_avg = float(item["avg_cost"] or item["standard_price"] or 0)
    effective_unit_cost = float(unit_cost) if unit_cost is not None else current_avg
    total_cost = 0.0

    if qty_delta > 0:
        # Inbound / Transfer In / Opname Plus -> Tambah lapisan FIFO & hitung Moving Weighted Average baru
        conn.execute(
            """
            INSERT INTO fifo_layers (item_id, warehouse_id, rack_id, source_ref, received_at, unit_cost, qty_initial, qty_remaining)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, warehouse_id, rack_id, ref_no, ts, effective_unit_cost, qty_delta, qty_delta),
        )
        new_avg = (
            ((total_before * current_avg) + (qty_delta * effective_unit_cost)) / total_after
            if total_after > 0
            else effective_unit_cost
        )
        conn.execute("UPDATE items SET avg_cost = ? WHERE id = ?", (round(new_avg, 2), item_id))
        total_cost = round(qty_delta * effective_unit_cost, 2)
    elif qty_delta < 0:
        # Outbound / Transfer Out / Opname Minus -> Konsumsi lapisan FIFO tertua
        remaining_to_consume = abs(qty_delta)
        fifo_cost_accum = 0.0
        layers = conn.execute(
            """
            SELECT id, unit_cost, qty_remaining
            FROM fifo_layers
            WHERE item_id = ? AND warehouse_id = ? AND rack_id = ? AND qty_remaining > 0
            ORDER BY received_at ASC, id ASC
            """,
            (item_id, warehouse_id, rack_id),
        ).fetchall()
        for layer in layers:
            if remaining_to_consume <= 1e-9:
                break
            take = min(float(layer["qty_remaining"]), remaining_to_consume)
            fifo_cost_accum += take * float(layer["unit_cost"])
            conn.execute(
                "UPDATE fifo_layers SET qty_remaining = ROUND(qty_remaining - ?, 4) WHERE id = ?",
                (take, layer["id"]),
            )
            remaining_to_consume -= take
        if remaining_to_consume > 1e-9:
            fifo_cost_accum += remaining_to_consume * current_avg
        total_cost = round(fifo_cost_accum, 2)
        effective_unit_cost = round(fifo_cost_accum / abs(qty_delta), 2)

    prefix_map = {
        "INBOUND_PO": "INB",
        "OUTBOUND": "OUT",
        "TRANSFER_OUT": "MTO",
        "TRANSFER_IN": "MTI",
        "OPNAME_ADJ": "OPN",
    }
    trx_no = _gen_trx_no(conn, prefix_map.get(trx_type, "STK"))
    qty_in = qty_delta if qty_delta > 0 else 0.0
    qty_out = abs(qty_delta) if qty_delta < 0 else 0.0
    serial_str = ", ".join(serial_numbers) if serial_numbers else None

    conn.execute(
        """
        INSERT INTO stock_ledger (
            trx_no, trx_type, item_id, warehouse_id, rack_id,
            qty_in, qty_out, balance_before, balance_after,
            unit_cost, total_cost, ref_type, ref_no,
            target_type, target_code, serial_numbers, notes,
            created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trx_no,
            trx_type,
            item_id,
            warehouse_id,
            rack_id,
            qty_in,
            qty_out,
            total_before,
            total_after,
            effective_unit_cost,
            total_cost,
            ref_type,
            ref_no,
            target_type,
            target_code,
            serial_str,
            notes,
            user["id"],
            ts,
        ),
    )

    log_audit(
        conn,
        user,
        module="STOK",
        action=trx_type,
        entity_type="ITEM_STOCK",
        entity_id=item["sku"],
        summary=f"{trx_no} ({trx_type}) {item['sku']} delta {qty_delta:+g} ref {ref_no}",
        before_data={"sku": item["sku"], "total_saldo": total_before, "rack_saldo": rack_before},
        after_data={"sku": item["sku"], "total_saldo": total_after, "rack_saldo": rack_after, "ref": ref_no},
    )

    if qty_delta < 0:
        _check_and_trigger_rop(conn, item_id)

    return {
        "trx_no": trx_no,
        "balance_before": total_before,
        "balance_after": total_after,
        "unit_cost": effective_unit_cost,
        "total_cost": total_cost,
    }


def update_vendor_rating_after_inbound(conn, po_id: int, ordered_qty: float, received_qty: float):
    po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
    if not po:
        return
    vendor = conn.execute("SELECT * FROM vendors WHERE id = ?", (po["vendor_id"],)).fetchone()
    if not vendor:
        return

    today_str = datetime.now().strftime("%Y-%m-%d")
    is_on_time = 100.0 if today_str <= po["expected_delivery_date"] else 75.0
    quality_score = min(100.0, (received_qty / ordered_qty) * 100.0) if ordered_qty > 0 else 100.0

    prev_n = int(vendor["total_deliveries"])
    new_n = prev_n + 1
    new_on_time = round(((float(vendor["on_time_rate"]) * prev_n) + is_on_time) / new_n, 1)
    new_quality = round(((float(vendor["quality_rate"]) * prev_n) + quality_score) / new_n, 1)
    # Rating 1.0 - 5.0 berbobot 50% ketepatan waktu + 50% akurasi kualitas/qty
    new_rating = round(max(1.0, min(5.0, ((new_on_time * 0.5 + new_quality * 0.5) / 20.0))), 2)

    conn.execute(
        """
        UPDATE vendors
        SET rating = ?, on_time_rate = ?, quality_rate = ?, total_deliveries = ?
        WHERE id = ?
        """,
        (new_rating, new_on_time, new_quality, new_n, vendor["id"]),
    )
