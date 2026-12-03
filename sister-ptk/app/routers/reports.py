from fastapi import APIRouter, Depends, Response
from app.core.security import require_permission, require_user
from app.database import db_session
from app.services.report_service import (
    build_report_data,
    export_report_excel,
    export_report_pdf,
    get_inventory_valuation,
)

router = APIRouter(prefix="/api/reports", tags=["2.7 Laporan & Dasbor Eksekutif"])


@router.get("/dashboard")
def executive_dashboard(method: str = "FIFO", user: dict = Depends(require_user)):
    with db_session() as conn:
        val = get_inventory_valuation(conn, method=method)
        rop_breaches = [x for x in val["items"] if x["qty"] <= x["rop_qty"]]

        pending_prs = conn.execute(
            "SELECT COUNT(*) AS c FROM purchase_requisitions WHERE status IN ('PENDING_WH', 'APPROVED_WH')"
        ).fetchone()["c"]
        open_pos = conn.execute(
            "SELECT COUNT(*) AS c FROM purchase_orders WHERE status IN ('DRAFT', 'SENT', 'PARTIAL')"
        ).fetchone()["c"]
        in_transit = conn.execute(
            "SELECT COUNT(*) AS c FROM stock_transfers WHERE status = 'IN_TRANSIT'"
        ).fetchone()["c"]
        active_opnames = conn.execute(
            "SELECT COUNT(*) AS c FROM stock_opnames WHERE status IN ('IN_PROGRESS', 'REVIEW')"
        ).fetchone()["c"]

        # Tren bulanan Inbound vs Outbound (6 bulan terakhir)
        monthly = conn.execute(
            """
            SELECT strftime('%Y-%m', created_at) AS ym,
                   SUM(CASE WHEN trx_type = 'INBOUND_PO' THEN qty_in ELSE 0 END) AS qty_in,
                   SUM(CASE WHEN trx_type = 'OUTBOUND' THEN qty_out ELSE 0 END) AS qty_out
            FROM stock_ledger
            GROUP BY ym
            ORDER BY ym ASC
            LIMIT 6
            """
        ).fetchall()

        # Komposisi nilai persediaan per kategori
        cat_map = {}
        for it in val["items"]:
            cat_map[it["category"]] = cat_map.get(it["category"], 0.0) + float(it["selected_value"])
        category_breakdown = [
            {"category": k, "value": round(v, 0)}
            for k, v in sorted(cat_map.items(), key=lambda kv: kv[1], reverse=True)
        ]

        recent_ledger = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sl.created_at, sl.trx_no, sl.trx_type, i.sku, i.name AS item_name,
                       sl.qty_in, sl.qty_out, sl.balance_after, sl.ref_no, sl.target_code
                FROM stock_ledger sl JOIN items i ON i.id = sl.item_id
                ORDER BY sl.id DESC LIMIT 8
                """
            ).fetchall()
        ]

        return {
            "valuation": val,
            "kpis": {
                "total_value": val["selected_total_value"],
                "total_fifo_value": val["total_fifo_value"],
                "total_avg_value": val["total_avg_value"],
                "total_skus": len(val["items"]),
                "rop_alert_count": len(rop_breaches),
                "pending_pr_count": pending_prs,
                "open_po_count": open_pos,
                "in_transit_count": in_transit,
                "active_opname_count": active_opnames,
            },
            "rop_breaches": rop_breaches,
            "monthly_trend": [dict(m) for m in monthly],
            "category_breakdown": category_breakdown,
            "recent_ledger": recent_ledger,
        }


@router.get("/data/{report_type}")
def get_report_json(report_type: str, method: str = "FIFO", user: dict = Depends(require_user)):
    require_permission(user, "reports:view")
    with db_session() as conn:
        data = build_report_data(conn, report_type, method=method)
        valuation = get_inventory_valuation(conn, method=method)
        return {"report": data, "valuation_summary": {
            "method": valuation["method"],
            "total_fifo_value": valuation["total_fifo_value"],
            "total_avg_value": valuation["total_avg_value"],
        }}


@router.get("/export/{report_type}/excel")
def download_report_excel(report_type: str, method: str = "FIFO", user: dict = Depends(require_user)):
    require_permission(user, "reports:view")
    with db_session() as conn:
        data = build_report_data(conn, report_type, method=method)
    xlsx_bytes = export_report_excel(data)
    fname = f"SISTER-PTK_{report_type}_{method.upper()}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/export/{report_type}/pdf")
def download_report_pdf(report_type: str, method: str = "FIFO", user: dict = Depends(require_user)):
    require_permission(user, "reports:view")
    with db_session() as conn:
        data = build_report_data(conn, report_type, method=method)
    pdf_bytes = export_report_pdf(data)
    fname = f"SISTER-PTK_{report_type}_{method.upper()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
