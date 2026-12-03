from datetime import datetime, timedelta


def compute_docking_forecast(conn, months_window: int = 3, docking_factor_override: float | None = None) -> list[dict]:
    """
    Menghitung prediksi kebutuhan per barang menggunakan Moving Average (3-6 bulan historis outbound)
    dikalikan Faktor Penyesuaian Docking.
    """
    window = max(2, min(6, months_window))
    cutoff = (datetime.now() - timedelta(days=window * 30)).strftime("%Y-%m-%d 00:00:00")

    # Cek jadwal docking aktif / 45 hari ke depan
    soon = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
    today = datetime.now().strftime("%Y-%m-%d")
    active_dockings = conn.execute(
        """
        SELECT * FROM docking_schedules
        WHERE dock_end >= ? AND dock_start <= ?
        ORDER BY dock_start ASC
        """,
        (today, soon),
    ).fetchall()
    max_schedule_mult = max([float(d["demand_multiplier"]) for d in active_dockings], default=1.0)

    items = conn.execute(
        """
        SELECT i.*,
               COALESCE((SELECT SUM(qty) FROM stock_balances sb WHERE sb.item_id = i.id), 0) AS current_stock
        FROM items i
        WHERE i.is_active = 1
        ORDER BY i.sku ASC
        """
    ).fetchall()

    results = []
    for it in items:
        out_rows = conn.execute(
            """
            SELECT strftime('%Y-%m', created_at) AS ym, SUM(qty_out) AS qty
            FROM stock_ledger
            WHERE item_id = ? AND trx_type = 'OUTBOUND' AND created_at >= ?
            GROUP BY ym
            ORDER BY ym ASC
            """,
            (it["id"], cutoff),
        ).fetchall()

        total_out = sum(float(r["qty"] or 0) for r in out_rows)
        monthly_ma = round(total_out / window, 2)
        item_sens = float(it["docking_sensitivity"] or 1.25)

        if docking_factor_override is not None:
            applied_factor = round(float(docking_factor_override), 2)
        elif active_dockings:
            applied_factor = round(max(item_sens, max_schedule_mult), 2)
        else:
            applied_factor = 1.0

        adjusted_monthly_demand = round(monthly_ma * applied_factor, 2)
        daily_demand = adjusted_monthly_demand / 30.0 if adjusted_monthly_demand > 0 else 0.0
        current_stock = float(it["current_stock"])
        days_of_supply = round(current_stock / daily_demand, 1) if daily_demand > 0 else 999.0

        lead_time_demand = daily_demand * int(it["lead_time_days"])
        suggested_rop = round(lead_time_demand + float(it["safety_stock"]), 1)
        recommended_order = max(0, round((adjusted_monthly_demand * 1.2) - current_stock))

        status = "AMAN"
        if current_stock <= float(it["safety_stock"]):
            status = "KRITIS"
        elif current_stock <= float(it["rop_qty"]) or days_of_supply <= int(it["lead_time_days"]) + 5:
            status = "PERLU_ORDER"

        results.append(
            {
                "item_id": it["id"],
                "sku": it["sku"],
                "name": it["name"],
                "category": it["category"],
                "unit": it["unit"],
                "current_stock": current_stock,
                "rop_qty": float(it["rop_qty"]),
                "safety_stock": float(it["safety_stock"]),
                "lead_time_days": int(it["lead_time_days"]),
                "monthly_ma": monthly_ma,
                "docking_factor": applied_factor,
                "adjusted_monthly_demand": adjusted_monthly_demand,
                "days_of_supply": days_of_supply,
                "suggested_rop": suggested_rop,
                "recommended_order_qty": int(recommended_order),
                "status": status,
                "history_points": [{"month": r["ym"], "qty": float(r["qty"])} for r in out_rows],
            }
        )
    return results
