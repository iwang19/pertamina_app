from fastapi import APIRouter, Depends, HTTPException, Response
from app.core.qr_encoder import generate_qr_svg
from app.core.security import require_permission, require_user
from app.database import db_session

router = APIRouter(prefix="/api/scan", tags=["2.5 Pemindaian QR & Label"])


@router.get("/qr.svg")
def get_qr_svg(payload: str, size: int = 180):
    clean = payload.strip()
    if not clean or len(clean) > 120:
        raise HTTPException(status_code=400, detail="Payload QR tidak valid.")
    svg = generate_qr_svg(clean, pixel_size=max(80, min(420, size)))
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/lookup")
def lookup_code(q: str, user: dict = Depends(require_user)):
    """
    Mencari entitas berdasarkan hasil scan QR (SKU:..., RACK:..., SER:...)
    maupun pencarian teks SKU/Nama/Kode Rak/Nomor Seri bila kamera tidak tersedia.
    """
    require_permission(user, "scan:use")
    raw = q.strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Masukkan kode QR, SKU, kode rak, atau nomor seri.")

    upper = raw.upper()
    with db_session() as conn:
        # 1. Cek Serial Unit (SER: atau nomor seri langsung)
        ser_code = upper[4:] if upper.startswith("SER:") else upper
        serial_row = conn.execute(
            """
            SELECT su.*, i.sku, i.name AS item_name, i.unit, i.category,
                   w.code AS warehouse_code, w.name AS warehouse_name,
                   r.code AS rack_code, r.label AS rack_label
            FROM serial_units su
            JOIN items i ON i.id = su.item_id
            LEFT JOIN warehouses w ON w.id = su.warehouse_id
            LEFT JOIN racks r ON r.id = su.rack_id
            WHERE upper(su.serial_number) = ? OR upper(su.qr_payload) = ?
            """,
            (ser_code, upper),
        ).fetchone()
        if serial_row:
            return {"entity_type": "SERIAL", "data": dict(serial_row)}

        # 2. Cek Rak (RACK: atau kode rak langsung)
        rack_code = upper[5:] if upper.startswith("RACK:") else upper
        rack_row = conn.execute(
            """
            SELECT r.*, wb.code AS block_code, wb.name AS block_name,
                   w.code AS warehouse_code, w.name AS warehouse_name
            FROM racks r
            JOIN warehouse_blocks wb ON wb.id = r.block_id
            JOIN warehouses w ON w.id = wb.warehouse_id
            WHERE upper(r.code) = ? OR upper(r.qr_payload) = ?
            """,
            (rack_code, upper),
        ).fetchone()
        if rack_row:
            contents = [
                dict(c)
                for c in conn.execute(
                    """
                    SELECT sb.qty, i.id AS item_id, i.sku, i.name AS item_name, i.unit
                    FROM stock_balances sb JOIN items i ON i.id = sb.item_id
                    WHERE sb.rack_id = ? AND sb.qty > 0
                    ORDER BY i.sku
                    """,
                    (rack_row["id"],),
                ).fetchall()
            ]
            d = dict(rack_row)
            d["contents"] = contents
            return {"entity_type": "RACK", "data": d}

        # 3. Cek Barang / SKU (exact atau partial search)
        sku_code = upper[4:] if upper.startswith("SKU:") else upper
        item_row = conn.execute(
            """
            SELECT i.*,
                   COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS total_stock
            FROM items i
            WHERE upper(i.sku) = ? OR upper(i.qr_payload) = ?
            """,
            (sku_code, upper),
        ).fetchone()
        if not item_row:
            item_row = conn.execute(
                """
                SELECT i.*,
                       COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS total_stock
                FROM items i
                WHERE upper(i.sku) LIKE ? OR upper(i.name) LIKE ?
                ORDER BY i.sku ASC LIMIT 1
                """,
                (f"%{sku_code}%", f"%{upper}%"),
            ).fetchone()

        if item_row:
            locs = [
                dict(l)
                for l in conn.execute(
                    """
                    SELECT sb.qty, w.code AS warehouse_code, w.name AS warehouse_name,
                           r.code AS rack_code, r.label AS rack_label
                    FROM stock_balances sb
                    JOIN warehouses w ON w.id = sb.warehouse_id
                    JOIN racks r ON r.id = sb.rack_id
                    WHERE sb.item_id = ? AND sb.qty > 0
                    """,
                    (item_row["id"],),
                ).fetchall()
            ]
            d = dict(item_row)
            d["locations"] = locs
            return {"entity_type": "ITEM", "data": d}

        raise HTTPException(status_code=404, detail=f"Kode '{raw}' tidak ditemukan pada SKU, Rak, maupun Nomor Seri.")


@router.get("/labels")
def list_printable_labels(user: dict = Depends(require_user)):
    require_permission(user, "scan:use")
    with db_session() as conn:
        items = [dict(r) for r in conn.execute("SELECT id, sku, name, category, unit, qr_payload FROM items ORDER BY sku").fetchall()]
        racks = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.id, r.code, r.label, r.qr_payload, w.name AS warehouse_name, wb.code AS block_code
                FROM racks r
                JOIN warehouse_blocks wb ON wb.id = r.block_id
                JOIN warehouses w ON w.id = wb.warehouse_id
                ORDER BY r.code
                """
            ).fetchall()
        ]
        serials = [
            dict(s)
            for s in conn.execute(
                """
                SELECT su.id, su.serial_number, su.qr_payload, su.status, i.sku, i.name AS item_name
                FROM serial_units su JOIN items i ON i.id = su.item_id
                ORDER BY su.id DESC LIMIT 40
                """
            ).fetchall()
        ]
        return {"items": items, "racks": racks, "serials": serials}
