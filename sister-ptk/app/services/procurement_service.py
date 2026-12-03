import io
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle


PERTAMINA_BLUE = colors.HexColor("#003B73")
PERTAMINA_RED = colors.HexColor("#ED1C24")
PERTAMINA_GREEN = colors.HexColor("#00A651")
SLATE_BG = colors.HexColor("#F1F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")


def _fmt_idr(val: float) -> str:
    return f"Rp {val:,.0f}".replace(",", ".")


def generate_po_pdf(conn, po_id: int) -> tuple[bytes, str]:
    po = conn.execute(
        """
        SELECT po.*, pr.pr_no, pr.justification, pr.priority,
               v.name AS vendor_name, v.code AS vendor_code, v.email AS vendor_email,
               v.phone AS vendor_phone, v.address AS vendor_address, v.email_verified,
               w.name AS warehouse_name, w.location AS warehouse_location,
               u.full_name AS creator_name
        FROM purchase_orders po
        JOIN purchase_requisitions pr ON pr.id = po.pr_id
        JOIN vendors v ON v.id = po.vendor_id
        JOIN warehouses w ON w.id = po.warehouse_id
        JOIN users u ON u.id = po.created_by
        WHERE po.id = ?
        """,
        (po_id,),
    ).fetchone()
    if not po:
        raise ValueError("PO tidak ditemukan")

    items = conn.execute(
        """
        SELECT pi.*, i.sku, i.name AS item_name, i.unit
        FROM po_items pi
        JOIN items i ON i.id = pi.item_id
        WHERE pi.po_id = ?
        """,
        (po_id,),
    ).fetchall()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PTKTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=PERTAMINA_BLUE,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "PTKSub",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=6,
    )
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=8.5, leading=11)

    elements = []

    # Pertamina tricolor accent bar
    ribbon = Table([["", "", ""]], colWidths=[58 * mm, 58 * mm, 58 * mm], rowHeights=[3])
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
    elements.append(Spacer(1, 6))

    elements.append(Paragraph("PT PERTAMINA TRANS KONTINENTAL — SISTER-PTK", title_style))
    elements.append(
        Paragraph(
            "PURCHASE ORDER (PO) RESMI · Area Pilot Operasional Pelabuhan Tanjung Emas, Semarang",
            sub_style,
        )
    )

    meta_data = [
        [
            Paragraph(f"<b>No. PO:</b> {po['po_no']}<br/><b>Ref. PR:</b> {po['pr_no']}<br/><b>Tanggal:</b> {po['created_at'][:10]}<br/><b>Target Kirim:</b> {po['expected_delivery_date']}", cell_style),
            Paragraph(
                f"<b>Kepada Vendor:</b> {po['vendor_name']} ({po['vendor_code']})<br/>"
                f"<b>Email:</b> {po['vendor_email']} {'(Terverifikasi)' if po['email_verified'] else '(Belum Verifikasi)'}<br/>"
                f"<b>Telp:</b> {po['vendor_phone']}<br/>"
                f"<b>Alamat:</b> {po['vendor_address']}",
                cell_style,
            ),
        ],
        [
            Paragraph(f"<b>Tujuan Pengiriman:</b><br/>{po['warehouse_name']}<br/>{po['warehouse_location']}", cell_style),
            Paragraph(f"<b>Prioritas:</b> {po['priority']}<br/><b>Status PO:</b> {po['status']}<br/><b>Catatan:</b> {po['justification']}", cell_style),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[85 * mm, 89 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 10))

    table_rows = [["No", "SKU", "Nama Barang", "Qty", "Satuan", "Harga Satuan", "Subtotal"]]
    grand_total = 0.0
    for idx, it in enumerate(items, start=1):
        sub = float(it["qty_ordered"]) * float(it["unit_price"])
        grand_total += sub
        table_rows.append(
            [
                str(idx),
                it["sku"],
                Paragraph(it["item_name"], cell_style),
                f"{it['qty_ordered']:g}",
                it["unit"],
                _fmt_idr(it["unit_price"]),
                _fmt_idr(sub),
            ]
        )
    table_rows.append(["", "", "", "", "", "TOTAL PO", _fmt_idr(grand_total)])

    item_table = Table(table_rows, colWidths=[10 * mm, 26 * mm, 58 * mm, 14 * mm, 16 * mm, 24 * mm, 26 * mm])
    item_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PERTAMINA_BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("ALIGN", (3, 1), (3, -1), "RIGHT"),
                ("ALIGN", (5, 1), (6, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -2), 0.4, BORDER_GRAY),
                ("LINEABOVE", (5, -1), (6, -1), 1.0, PERTAMINA_BLUE),
                ("FONTNAME", (5, -1), (6, -1), "Helvetica-Bold"),
                ("BACKGROUND", (5, -1), (6, -1), SLATE_BG),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(item_table)
    elements.append(Spacer(1, 14))

    note_text = (
        "<b>Ketentuan Penting:</b><br/>"
        "1. PO ini adalah dokumen pengadaan resmi dan <i>belum</i> menambah saldo inventaris.<br/>"
        "2. Saldo stok gudang hanya bertambah setelah barang diterima &amp; diverifikasi fisik pada modul Inbound SISTER-PTK.<br/>"
        "3. Keterlambatan atau ketidaksesuaian kuantitas akan mempengaruhi skor rating vendor secara otomatis."
    )
    elements.append(Paragraph(note_text, cell_style))
    elements.append(Spacer(1, 18))

    sign_table = Table(
        [
            ["Diterbitkan Oleh (Procurement)", "Disetujui Oleh (Manajer Logistik)", "Konfirmasi Vendor"],
            ["\n\n(Digital Verified)", "\n\n(Digital Approved)", "\n\n(Tanda Tangan & Stempel)"],
            [po["creator_name"], "Manajer Logistik PTK", po["vendor_name"]],
        ],
        colWidths=[58 * mm, 58 * mm, 58 * mm],
    )
    sign_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
                ("BOX", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(sign_table)

    doc.build(elements)
    return buf.getvalue(), f"{po['po_no']}.pdf"
