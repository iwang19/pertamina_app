document.addEventListener("DOMContentLoaded", () => {
  const perms = window.CURRENT_USER.permissions || [];
  let invMaster = null;

  async function initForm() {
    const whSel = document.getElementById("op-wh");
    if (!whSel) return;
    invMaster = await PTK.api("/api/inventory/master");
    whSel.innerHTML = invMaster.warehouses.map((w) => `<option value="${w.id}">${PTK.esc(w.code)} — ${PTK.esc(w.name)}</option>`).join("");
    document.getElementById("op-date").value = new Date().toISOString().slice(0, 10);

    function syncBlocks() {
      const wid = Number(whSel.value);
      const blks = invMaster.blocks.filter((b) => b.warehouse_id === wid);
      document.getElementById("op-block").innerHTML =
        `<option value="">Seluruh Blok Gudang</option>` +
        blks.map((b) => `<option value="${b.id}">Blok ${PTK.esc(b.code)} — ${PTK.esc(b.name)}</option>`).join("");
    }
    whSel.addEventListener("change", syncBlocks);
    syncBlocks();

    document.getElementById("form-opname").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const blkVal = document.getElementById("op-block").value;
        const res = await PTK.api("/api/opname", {
          method: "POST",
          body: {
            warehouse_id: Number(whSel.value),
            block_id: blkVal ? Number(blkVal) : null,
            scheduled_date: document.getElementById("op-date").value,
            freeze_hours: Number(document.getElementById("op-freeze").value),
            notes: document.getElementById("op-notes").value,
          },
        });
        PTK.toast(`Stock Opname ${res.opname_no} dibuka! Transaksi dibekukan hingga ${res.freeze_until}.`);
        loadOpnames();
      } catch (err) {
        PTK.toast(err.message, "error");
      }
    });
  }

  async function loadOpnames() {
    const res = await PTK.api("/api/opname");
    const box = document.getElementById("opname-list-container");
    if (!res.opnames.length) {
      box.innerHTML = '<div class="card"><div class="card-body" style="text-align:center;color:var(--text-muted);">Belum ada sesi Stock Opname. Buat jadwal baru di atas untuk memulai hitung buta dan pembekuan transaksi.</div></div>';
      return;
    }

    box.innerHTML = res.opnames
      .map((op) => {
        const isBlind = op.status === "IN_PROGRESS";
        const isReview = op.status === "REVIEW";
        const rowsHtml = op.items
          .map((ln) => {
            const sysCell = isBlind
              ? '<span class="badge badge-neutral">Disembunyikan (Blind)</span>'
              : `<span class="mono">${PTK.num(ln.system_qty)}</span>`;
            const countCell =
              isBlind && perms.includes("opname:execute")
                ? `<input type="number" step="1" class="form-control op-count-input" data-op="${op.id}" data-line="${ln.id}" value="${ln.counted_qty ?? ""}" placeholder="Hitung fisik" style="width:110px;">`
                : `<span class="mono">${ln.counted_qty !== null ? PTK.num(ln.counted_qty) : "-"}</span>`;
            const varCell = isBlind
              ? "-"
              : `<span class="mono" style="font-weight:700;color:${ln.variance === 0 ? "#027A48" : "#B42318"};">${ln.variance > 0 ? "+" : ""}${PTK.num(ln.variance)}</span>`;
            const reasonCell =
              (isReview && perms.includes("opname:approve") && ln.variance !== 0) || (isBlind && perms.includes("opname:execute"))
                ? `<input class="form-control op-reason-input" data-op="${op.id}" data-line="${ln.id}" value="${PTK.esc(ln.adjustment_reason || "")}" placeholder="${ln.variance ? "Alasan tertulis wajib diisi" : "Opsional"}">`
                : PTK.esc(ln.adjustment_reason || "-");

            return `
              <tr>
                <td class="mono"><b>${PTK.esc(ln.sku)}</b></td>
                <td>${PTK.esc(ln.item_name)}</td>
                <td class="mono">${PTK.esc(ln.rack_code)}</td>
                <td class="num">${sysCell}</td>
                <td class="num">${countCell}</td>
                <td class="num">${varCell}</td>
                <td>${reasonCell}</td>
              </tr>`;
          })
          .join("");

        let actionBtn = "";
        if (isBlind && perms.includes("opname:execute")) {
          actionBtn = `<button class="btn btn-primary btn-sm" onclick="window.submitOpnameCounts(${op.id})">Selesaikan Hitung Buta &amp; Buka Selisih</button>`;
        } else if (isReview && perms.includes("opname:approve")) {
          actionBtn = `<button class="btn btn-success btn-sm" onclick="window.approveOpname(${op.id})">Setujui Penyesuaian &amp; Cairkan Freeze</button>`;
        }

        return `
          <div class="card">
            <div class="card-header">
              <div>
                <span class="mono" style="font-weight:700;font-size:15px;">${PTK.esc(op.opname_no)}</span>
                ${PTK.statusBadge(op.status)}
                <div class="card-subtitle">${PTK.esc(op.scope_label)} · Freeze s/d <span class="mono">${PTK.esc(op.freeze_until)}</span></div>
              </div>
              <div>${actionBtn}</div>
            </div>
            <div class="card-body" style="padding:0;">
              <div class="table-wrap">
                <table class="data-table">
                  <thead>
                    <tr><th>SKU</th><th>Barang</th><th>Rak</th><th class="num">Saldo Sistem</th><th class="num">Hitung Fisik</th><th class="num">Selisih</th><th>Alasan Penyesuaian</th></tr>
                  </thead>
                  <tbody>${rowsHtml}</tbody>
                </table>
              </div>
            </div>
          </div>`;
      })
      .join("");
  }

  window.submitOpnameCounts = async (opId) => {
    const inputs = document.querySelectorAll(`.op-count-input[data-op="${opId}"]`);
    const counts = [];
    for (const inp of inputs) {
      if (inp.value === "") {
        PTK.toast("Harap lengkapi semua kolom hitung fisik terlebih dahulu.", "warn");
        return;
      }
      const reasonInp = document.querySelector(`.op-reason-input[data-op="${opId}"][data-line="${inp.dataset.line}"]`);
      counts.push({
        id: Number(inp.dataset.line),
        counted_qty: Number(inp.value),
        adjustment_reason: reasonInp ? reasonInp.value : "",
      });
    }
    try {
      await PTK.api(`/api/opname/${opId}/submit-counts`, { method: "POST", body: { counts } });
      PTK.toast("Hitung buta selesai! Selisih kini terbuka untuk persetujuan Manajer Logistik.");
      loadOpnames();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  window.approveOpname = async (opId) => {
    const reasons = {};
    document.querySelectorAll(`.op-reason-input[data-op="${opId}"]`).forEach((inp) => {
      if (inp.value.trim()) reasons[Number(inp.dataset.line)] = inp.value.trim();
    });
    try {
      const res = await PTK.api(`/api/opname/${opId}/approve`, { method: "POST", body: { reasons } });
      PTK.toast(`Stock Opname disetujui! ${res.adjustments_made} jurnal penyesuaian dicatat & pembekuan dicairkan.`);
      loadOpnames();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  initForm();
  loadOpnames();
});
