document.addEventListener("DOMContentLoaded", () => {
  const typeSel = document.getElementById("rep-type");
  const methodSel = document.getElementById("rep-method");
  const btnPdf = document.getElementById("btn-export-pdf");
  const btnXlsx = document.getElementById("btn-export-xlsx");

  async function loadReport() {
    const rt = typeSel.value;
    const method = methodSel.value;
    btnPdf.href = `/api/reports/export/${rt}/pdf?method=${method}`;
    btnXlsx.href = `/api/reports/export/${rt}/excel?method=${method}`;

    try {
      const res = await PTK.api(`/api/reports/data/${rt}?method=${method}`);
      const v = res.valuation_summary;
      document.getElementById("rep-val-fifo").textContent = PTK.idr(v.total_fifo_value);
      document.getElementById("rep-val-avg").textContent = PTK.idr(v.total_avg_value);
      const diff = v.total_fifo_value - v.total_avg_value;
      document.getElementById("rep-val-diff").textContent = (diff >= 0 ? "+" : "-") + PTK.idr(Math.abs(diff));

      const rep = res.report;
      document.getElementById("rep-title").textContent = rep.title;
      document.getElementById("rep-thead").innerHTML =
        `<tr>${rep.columns.map((c) => `<th class="${c.includes("(Rp)") || c.includes("Qty") || c.includes("Saldo") ? "num" : ""}">${PTK.esc(c)}</th>`).join("")}</tr>`;

      const tbody = document.getElementById("rep-tbody");
      if (!rep.rows.length) {
        tbody.innerHTML = `<tr><td colspan="${rep.columns.length}" style="text-align:center;color:var(--text-muted);padding:20px;">Tidak ada data pada laporan ini.</td></tr>`;
        return;
      }
      tbody.innerHTML = rep.rows
        .map(
          (row) =>
            `<tr>${row
              .map((val, idx) => {
                const col = rep.columns[idx] || "";
                if (typeof val === "number") {
                  return `<td class="num mono">${col.includes("(Rp)") ? PTK.idr(val) : PTK.num(val)}</td>`;
                }
                return `<td>${PTK.esc(val)}</td>`;
              })
              .join("")}</tr>`
        )
        .join("");
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  }

  typeSel.addEventListener("change", loadReport);
  methodSel.addEventListener("change", loadReport);
  loadReport();
});
