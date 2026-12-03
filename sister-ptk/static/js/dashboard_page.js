document.addEventListener("DOMContentLoaded", () => {
  const methodSel = document.getElementById("dash-method");

  async function loadDashboard() {
    const method = methodSel.value;
    try {
      const data = await PTK.api(`/api/reports/dashboard?method=${method}`);
      const k = data.kpis;
      document.getElementById("kpi-val").textContent = PTK.idr(k.total_value);
      document.getElementById("kpi-val-sub").textContent = `FIFO: ${PTK.idr(k.total_fifo_value)} · Avg: ${PTK.idr(k.total_avg_value)}`;
      document.getElementById("kpi-rop").textContent = `${k.rop_alert_count} SKU`;
      document.getElementById("kpi-proc").textContent = `${k.pending_pr_count} PR / ${k.open_po_count} PO`;
      document.getElementById("kpi-ops").textContent = `${k.in_transit_count} Transit / ${k.active_opname_count} Opname`;
      document.getElementById("cat-subtitle").textContent = `Berdasarkan valuasi ${method}`;

      PTKCharts.renderGroupedBar("chart-monthly", data.monthly_trend);
      PTKCharts.renderHorizontalBars("chart-category", data.category_breakdown);

      const ropBody = document.getElementById("dash-rop-body");
      ropBody.innerHTML = data.rop_breaches.length
        ? data.rop_breaches
            .map(
              (r) => `
              <tr>
                <td class="mono">${PTK.esc(r.sku)}</td>
                <td>${PTK.esc(r.name)}</td>
                <td class="num mono">${PTK.num(r.qty)}</td>
                <td class="num mono">${PTK.num(r.rop_qty)}</td>
                <td><span class="badge badge-err">Di Bawah ROP</span></td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:18px;">Semua item berada di atas batas ROP.</td></tr>`;

      const ledBody = document.getElementById("dash-ledger-body");
      ledBody.innerHTML = data.recent_ledger
        .map((l) => {
          const delta = l.qty_in > 0 ? `+${PTK.num(l.qty_in)}` : `-${PTK.num(l.qty_out)}`;
          const cls = l.qty_in > 0 ? "badge-ok" : "badge-warn";
          return `
            <tr>
              <td class="mono">${PTK.esc(l.trx_no)}</td>
              <td><span class="badge ${cls}">${PTK.esc(l.trx_type)}</span></td>
              <td class="mono">${PTK.esc(l.sku)}</td>
              <td class="num mono">${delta}</td>
              <td class="num mono">${PTK.num(l.balance_after)}</td>
            </tr>`;
        })
        .join("");
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  }

  methodSel.addEventListener("change", loadDashboard);
  loadDashboard();
});
