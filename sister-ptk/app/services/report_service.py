import io
from datetime import datetime, timedelta
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


PERTAMINA_BLUE = colors.HexColor("#003B73")
PERTAMINA_RED = colors.HexColor("#ED1C24")
PERTAMINA_GREEN = colors.HexColor("#00A651")
SLATE_BG = colors.HexColor("#F1F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")


def _fmt_idr(val: float) -> str:
    return f"Rp {val:,.0f}".replace(",", ".")


def get_inventory_valuation(conn, method: str = "FIFO") -> dict:
    method_norm = "AVERAGE" if method.upper() == "AVERAGE" else "FIFO"
    items = conn.execute(
        """
        SELECT i.id, i.sku, i.name, i.category, i.unit, i.avg_cost, i.standard_price, i.rop_qty,
               COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS total_qty,
               COALESCE((SELECT SUM(qty_remaining * unit_cost) FROM fifo_layers fl WHERE fl.item_id = i.id AND fl.qty_remaining > 0), 0) AS fifo_value
        FROM items i
        WHERE i.is_active = 1
        ORDER BY i.sku ASC
        """
    ).fetchall()

    rows = []
    total_fifo = 0.0
    total_avg = 0.0
    for it in items:
        qty = float(it["total_qty"])
        avg_cost = float(it["avg_cost"] or it["standard_price"] or 0)
        avg_val = round(qty * avg_cost, 2)
        fifo_val = round(float(it["fifo_value"]), 2)
        total_fifo += fifo_val
        total_avg += avg_val
        chosen_val = fifo_val if method_norm == "FIFO" else avg_val
        effective_unit = round(chosen_val / qty, 2) if qty > 0 else avg_cost
        rows.append(
            {
                "item_id": it["id"],
                "sku": it["sku"],
                "name": it["name"],
                "category": it["category"],
                "unit": it["unit"],
                "qty": qty,
                "fifo_value": fifo_val,
                "avg_value": avg_val,
                "selected_value": chosen_val,
                "unit_cost": effective_unit,
                "rop_qty": float(it["rop_qty"]),
            }
        )

    return {
        "method": method_norm,
        "total_fifo_value": round(total_fifo, 2),
        "total_avg_value": round(total_avg, 2),
        "selected_total_value": round(total_fifo if method_norm == "FIFO" else total_avg, 2),
        "items": rows,
    }


def build_report_data(conn, report_type: str, method: str = "FIFO") -> dict:
    rt = report_type.lower()
    if rt == "kartu_stok":
        rows = conn.execute(
            """
            SELECT sl.created_at, sl.trx_no, sl.trx_type, i.sku, i.name AS item_name,
                   w.code AS warehouse_code, r.code AS rack_code,
                   sl.qty_in, sl.qty_out, sl.balance_before, sl.balance_after,
                   sl.unit_cost, sl.total_cost, sl.ref_no, COALESCE(sl.target_code, '-') AS target_code
            FROM stock_ledger sl
            JOIN items i ON i.id = sl.item_id
            JOIN warehouses w ON w.id = sl.warehouse_id
            JOIN racks r ON r.id = sl.rack_id
            ORDER BY sl.created_at DESC, sl.id DESC
            LIMIT 250
            """
        ).fetchall()
        return {
            "title": "Laporan Kartu Stok (Stock Card) — Saldo Berjalan",
            "columns": ["Tanggal", "No. Transaksi", "Tipe", "SKU", "Nama Barang", "Gudang/Rak", "Masuk", "Keluar", "Saldo Akhir", "Nilai (Rp)", "Ref / Tujuan"],
            "rows": [
                [
                    r["created_at"][:16], r["trx_no"], r["trx_type"], r["sku"], r["item_name"],
                    f"{r['warehouse_code']} / {r['rack_code']}",
                    r["qty_in"], r["qty_out"], r["balance_after"], round(r["total_cost"], 0),
                    f"{r['ref_no']} ({r['target_code']})",
                ]
                for r in rows
            ],
        }

    if rt == "dead_stock":
        cutoff_90 = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d %H:%M:%S")
        val = get_inventory_valuation(conn, method)
        val_map = {x["item_id"]: x for x in val["items"]}
        rows = conn.execute(
            """
            SELECT i.id, i.sku, i.name, i.category, i.unit,
                   COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS qty,
                   (SELECT MAX(created_at) FROM stock_ledger sl WHERE sl.item_id = i.id AND sl.trx_type = 'OUTBOUND') AS last_out
            FROM items i
            WHERE i.is_active = 1
            ORDER BY last_out ASC
            """
        ).fetchall()
        out = []
        for r in rows:
            if float(r["qty"]) > 0 and (r["last_out"] is None or r["last_out"] < cutoff_90):
                v = val_map.get(r["id"], {})
                days_idle = 120 if r["last_out"] is None else (datetime.now() - datetime.strptime(r["last_out"][:19], "%Y-%m-%d %H:%M:%S")).days
                out.append([
                    r["sku"], r["name"], r["category"], r["qty"], r["unit"],
                    r["last_out"][:10] if r["last_out"] else "Belum pernah keluar",
                    days_idle, round(v.get("selected_value", 0), 0),
                ])
        return {
            "title": f"Laporan Dead Stock (Tidak Bergerak >= 90 Hari) — Metode {method.upper()}",
            "columns": ["SKU", "Nama Barang", "Kategori", "Stok", "Satuan", "Terakhir Keluar", "Hari Diam", f"Nilai {method.upper()} (Rp)"],
            "rows": out,
        }

    if rt == "fast_moving":
        cutoff_90 = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d %H:%M:%S")
        rows = conn.execute(
            """
            SELECT i.sku, i.name, i.category, i.unit,
                   COUNT(sl.id) AS freq_out,
                   COALESCE(SUM(sl.qty_out), 0) AS total_out,
                   COALESCE(SUM(sl.total_cost), 0) AS total_cogs,
                   COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS curr_stock
            FROM items i
            JOIN stock_ledger sl ON sl.item_id = i.id AND sl.trx_type = 'OUTBOUND' AND sl.created_at >= ?
            GROUP BY i.id
            ORDER BY total_out DESC, freq_out DESC
            """,
            (cutoff_90,),
        ).fetchall()
        return {
            "title": "Laporan Fast Moving (90 Hari Terakhir)",
            "columns": ["SKU", "Nama Barang", "Kategori", "Frekuensi Keluar", "Total Keluar", "Satuan", "Stok Saat Ini", "Nilai Keluar (Rp)"],
            "rows": [
                [r["sku"], r["name"], r["category"], r["freq_out"], r["total_out"], r["unit"], r["curr_stock"], round(r["total_cogs"], 0)]
                for r in rows
            ],
        }

    if rt == "perputaran":
        val = get_inventory_valuation(conn, method)
        cutoff_180 = (datetime.now() - timedelta(days=180)).strftime("%Y-%m-%d %H:%M:%S")
        out = []
        for it in val["items"]:
            cogs = conn.execute(
                """
                SELECT COALESCE(SUM(total_cost), 0) AS c
                FROM stock_ledger
                WHERE item_id = ? AND trx_type = 'OUTBOUND' AND created_at >= ?
                """,
                (it["item_id"], cutoff_180),
            ).fetchone()["c"]
            annualized_cogs = float(cogs) * 2.0
            inv_val = float(it["selected_value"])
            turnover = round(annualized_cogs / inv_val, 2) if inv_val > 0 else 0.0
            dio = round(365.0 / turnover, 1) if turnover > 0 else 999.0
            out.append([
                it["sku"], it["name"], it["category"], it["qty"],
                round(inv_val, 0), round(annualized_cogs, 0), turnover, dio,
            ])
        out.sort(key=lambda x: x[6], reverse=True)
        return {
            "title": f"Laporan Perputaran Persediaan (Inventory Turnover) — Metode {method.upper()}",
            "columns": ["SKU", "Nama Barang", "Kategori", "Stok", f"Nilai Stok {method.upper()} (Rp)", "COGS Tahunan (Rp)", "Turnover (x/thn)", "DIO (Hari)"],
            "rows": out,
        }

    if rt == "mutasi":
        rows = conn.execute(
            """
            SELECT st.transfer_no, st.shipped_at, i.sku, i.name AS item_name,
                   w1.name AS from_wh, r1.code AS from_rack,
                   w2.name AS to_wh, r2.code AS to_rack,
                   st.qty, st.status, COALESCE(st.received_at, '-') AS received_at
            FROM stock_transfers st
            JOIN items i ON i.id = st.item_id
            JOIN warehouses w1 ON w1.id = st.from_warehouse_id
            JOIN racks r1 ON r1.id = st.from_rack_id
            JOIN warehouses w2 ON w2.id = st.to_warehouse_id
            JOIN racks r2 ON r2.id = st.to_rack_id
            ORDER BY st.shipped_at DESC
            """
        ).fetchall()
        return {
            "title": "Laporan Mutasi Antar-Gudang & Rak",
            "columns": ["No. Mutasi", "Tgl Kirim", "SKU", "Nama Barang", "Asal", "Tujuan", "Qty", "Status", "Tgl Diterima"],
            "rows": [
                [
                    r["transfer_no"], r["shipped_at"][:16], r["sku"], r["item_name"],
                    f"{r['from_wh']} ({r['from_rack']})", f"{r['to_wh']} ({r['to_rack']})",
                    r["qty"], r["status"], r["received_at"][:16],
                ]
                for r in rows
            ],
        }

    if rt == "opname":
        rows = conn.execute(
            """
            SELECT so.opname_no, so.scheduled_date, so.scope_label, so.status,
                   i.sku, i.name AS item_name, r.code AS rack_code,
                   soi.system_qty, soi.counted_qty, soi.variance, COALESCE(soi.adjustment_reason, '-') AS reason
            FROM stock_opnames so
            JOIN stock_opname_items soi ON soi.opname_id = so.id
            JOIN items i ON i.id = soi.item_id
            JOIN racks r ON r.id = soi.rack_id
            ORDER BY so.created_at DESC, i.sku ASC
            """
        ).fetchall()
        return {
            "title": "Laporan Stock Opname & Selisih Persediaan",
            "columns": ["No. Opname", "Tanggal", "Cakupan", "Status", "SKU", "Rak", "Sistem", "Fisik", "Selisih", "Alasan Penyesuaian"],
            "rows": [
                [
                    r["opname_no"], r["scheduled_date"], r["scope_label"], r["status"],
                    r["sku"], r["rack_code"], r["system_qty"],
                    r["counted_qty"] if r["counted_qty"] is not None else "-",
                    r["variance"] if r["variance"] is not None else "-",
                    r["reason"],
                ]
                for r in rows
            ],
        }

    # default: pengadaan
    rows = conn.execute(
        """
        SELECT po.po_no, pr.pr_no, po.created_at, v.name AS vendor_name, v.rating,
               w.name AS warehouse_name, po.total_amount, po.expected_delivery_date, po.status
        FROM purchase_orders po
        JOIN purchase_requisitions pr ON pr.id = po.pr_id
        JOIN vendors v ON v.id = po.vendor_id
        JOIN warehouses w ON w.id = po.warehouse_id
        ORDER BY po.created_at DESC
        """
    ).fetchall()
    return {
        "title": "Laporan Pengadaan (PO) & Performa Vendor",
        "columns": ["No. PO", "No. PR", "Tanggal PO", "Vendor", "Rating", "Gudang Tujuan", "Total Nilai (Rp)", "Target Kirim", "Status"],
        "rows": [
            [
                r["po_no"], r["pr_no"], r["created_at"][:10], r["vendor_name"], r["rating"],
                r["warehouse_name"], round(r["total_amount"], 0), r["expected_delivery_date"], r["status"],
            ]
            for r in rows
        ],
    }


def export_report_excel(report: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Laporan SISTER-PTK"

    navy_fill = PatternFill("solid", fgColor="003B73")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    white_bold = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="003B73")
    sub_font = Font(name="Calibri", size=9, italic=True, color="475569")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    ws["A1"] = f"SISTER-PTK — {report['title']}"
    ws["A1"].font = title_font
    ws["A2"] = f"PT Pertamina Trans Kontinental · Area Pilot Tanjung Emas · Dicetak {datetime.now().strftime('%d-%m-%Y %H:%M')}"
    ws["A2"].font = sub_font

    start_row = 4
    cols = report["columns"]
    for c_idx, col_name in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=c_idx, value=col_name)
        cell.fill = navy_fill
        cell.font = white_bold
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
    ws.row_dimensions[start_row].height = 24

    for r_idx, row_vals in enumerate(report["rows"], start=start_row + 1):
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = thin_border
            if r_idx % 2 == 1:
                cell.fill = zebra_fill
            if isinstance(val, (int, float)):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if "(Rp)" in cols[c_idx - 1]:
                    cell.number_format = '#,##0'
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    for c_idx, col_name in enumerate(cols, start=1):
        max_len = max(
            [len(str(col_name))] + [len(str(r[c_idx - 1])) for r in report["rows"][:60]]
        )
        ws.column_dimensions[get_column_letter(c_idx)].width = min(40, max(12, max_len + 3))

    ws.freeze_panes = f"A{start_row + 1}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_report_pdf(report: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_st = ParagraphStyle("RTitle", parent=styles["Heading1"], fontSize=13, textColor=PERTAMINA_BLUE, spaceAfter=2)
    sub_st = ParagraphStyle("RSub", parent=styles["Normal"], fontSize=8, textColor=colors.HexColor("#475569"), spaceAfter=8)
    cell_st = ParagraphStyle("RCell", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    hdr_st = ParagraphStyle("RHdr", parent=styles["Normal"], fontSize=7.5, leading=9.5, textColor=colors.white, fontName="Helvetica-Bold")

    elements = []
    ribbon = Table([["", "", ""]], colWidths=[89 * mm, 89 * mm, 89 * mm], rowHeights=[3])
    ribbon.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), PERTAMINA_RED),
                ("BACKGROUND", (1, 0), (1, 0), PERTAMINA_BLUE),
                ("BACKGROUND", (2, 0), (2, 0), PERTAMINA_GREEN),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(ribbon)
    elements.append(Spacer(1, 5))
    elements.append(Paragraph(f"SISTER-PTK — {report['title']}", title_st))
    elements.append(
        Paragraph(
            f"PT Pertamina Trans Kontinental · Area Pilot Pelabuhan Tanjung Emas · Dicetak {datetime.now().strftime('%d-%m-%Y %H:%M')}",
            sub_st,
        )
    )

    cols = report["columns"]
    data = [[Paragraph(str(c), hdr_st) for c in cols]]
    for row in report["rows"][:120]:
        formatted = []
        for idx, val in enumerate(row):
            if isinstance(val, (int, float)) and "(Rp)" in cols[idx]:
                formatted.append(Paragraph(_fmt_idr(val), cell_st))
            else:
                formatted.append(Paragraph(str(val), cell_st))
        data.append(formatted)

    usable_w = 267 * mm
    col_w = [usable_w / len(cols)] * len(cols)
    t = Table(data, colWidths=col_w, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PERTAMINA_BLUE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_BG]),
                ("GRID", (0, 0), (-1, -1), 0.35, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(t)
    doc.build(elements)
    return buf.getvalue()
