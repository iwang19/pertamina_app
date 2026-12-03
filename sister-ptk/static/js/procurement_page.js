document.addEventListener("DOMContentLoaded", () => {
  PTK.initTabs();
  const perms = window.CURRENT_USER.permissions || [];
  let cachedVendors = [];

  async function loadMasterOptions() {
    const inv = await PTK.api("/api/inventory/master");
    const whSel = document.getElementById("pr-wh");
    const itSel = document.getElementById("pr-item");
    if (whSel) {
      whSel.innerHTML = inv.warehouses.map((w) => `<option value="${w.id}">${PTK.esc(w.code)} — ${PTK.esc(w.name)}</option>`).join("");
    }
    if (itSel) {
      itSel.innerHTML = inv.items.map((i) => `<option value="${i.id}">${PTK.esc(i.sku)} — ${PTK.esc(i.name)} (Stok: ${PTK.num(i.total_stock)})</option>`).join("");
    }
  }

  async function loadProcurement() {
    const data = await PTK.api("/api/procurement/overview");
    cachedVendors = data.vendors;

    const qVendorSel = document.getElementById("q-vendor");
    if (qVendorSel) {
      qVendorSel.innerHTML = cachedVendors
        .map((v) => `<option value="${v.id}">${PTK.esc(v.name)} (${v.email_verified ? "Terverifikasi" : "Belum Verifikasi"} · ★${v.rating})</option>`)
        .join("");
    }

    // Render PRs + Vendor Comparison
    const prBox = document.getElementById("pr-list-container");
    prBox.innerHTML = data.prs
      .map((pr) => {
        const itemsHtml = pr.items
          .map((it) => `<li><span class="mono">${PTK.esc(it.sku)}</span> ${PTK.esc(it.item_name)} — <b>${PTK.num(it.qty_requested)} ${PTK.esc(it.unit)}</b> (Est. ${PTK.idr(it.est_unit_price)})</li>`)
          .join("");

        let actions = "";
        if (pr.status === "PENDING_WH" && perms.includes("procurement:approve_wh")) {
          actions += `<button class="btn btn-success btn-sm" onclick="window.approvePrWh(${pr.id})">Setujui Tahap 1 (Kepala Gudang)</button>`;
        }
        if (pr.status === "APPROVED_WH" && perms.includes("procurement:approve_mgr")) {
          actions += `<button class="btn btn-success btn-sm" onclick="window.approvePrMgr(${pr.id})">Setujui Tahap 2 (Manajer Logistik)</button>`;
        }
        if (pr.status === "APPROVED_MGR" && perms.includes("procurement:manage_po")) {
          actions += `<button class="btn btn-outline btn-sm" onclick="window.openQuoteModal(${pr.id})">+ Penawaran Vendor</button>`;
        }

        const quotesHtml = pr.quotes.length
          ? `
            <div style="margin-top:10px;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:10px;">
              <div style="font-size:12px;font-weight:700;color:#475569;margin-bottom:6px;">Pembanding Penawaran Vendor (${pr.quotes.length})</div>
              <table class="data-table" style="font-size:12.5px;">
                <thead><tr><th>Vendor</th><th class="num">Total Harga</th><th class="num">Lead Time</th><th>Garansi</th><th>Rating</th><th>Aksi</th></tr></thead>
                <tbody>
                  ${pr.quotes
                    .map(
                      (q) => `
                    <tr>
                      <td><b>${PTK.esc(q.vendor_name)}</b> ${q.email_verified ? '<span class="badge badge-ok">Verified</span>' : '<span class="badge badge-err">Unverified</span>'}</td>
                      <td class="num mono">${PTK.idr(q.total_price)}</td>
                      <td class="num">${q.lead_time_days} hari</td>
                      <td>${q.warranty_months} bln · ${PTK.esc(q.payment_terms)}</td>
                      <td class="mono">★ ${q.rating}</td>
                      <td>
                        ${
                          pr.status === "APPROVED_MGR" && perms.includes("procurement:manage_po")
                            ? `<button class="btn btn-primary btn-sm" onclick="window.issuePo(${pr.id}, ${q.id})">Pilih &amp; Terbitkan PO</button>`
                            : q.is_selected
                            ? '<span class="badge badge-ok">Terpilih</span>'
                            : "-"
                        }
                      </td>
                    </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
          : "";

        return `
          <div style="border:1px solid var(--border-subtle);border-radius:10px;padding:14px 16px;margin-bottom:14px;">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
              <div>
                <span class="mono" style="font-weight:700;font-size:14px;color:var(--ptm-navy);">${PTK.esc(pr.pr_no)}</span>
                ${PTK.statusBadge(pr.status)}
                <span class="badge badge-neutral">${PTK.esc(pr.priority)}</span>
                <div style="font-size:12.5px;color:var(--text-secondary);margin-top:4px;">
                  Diajukan oleh <b>${PTK.esc(pr.requester_name)}</b> · Tujuan: ${PTK.esc(pr.warehouse_name)} · ${PTK.esc(pr.justification)}
                </div>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">${actions}</div>
            </div>
            <ul style="margin:10px 0 0;padding-left:18px;font-size:13px;">${itemsHtml}</ul>
            ${quotesHtml}
          </div>`;
      })
      .join("");

    // Render POs
    document.getElementById("po-tbody").innerHTML = data.pos
      .map(
        (po) => `
        <tr>
          <td class="mono"><b>${PTK.esc(po.po_no)}</b></td>
          <td class="mono">${PTK.esc(po.pr_no)}</td>
          <td>${PTK.esc(po.vendor_name)}<div style="font-size:11.5px;color:var(--text-muted);">${PTK.esc(po.vendor_email)} ${po.email_verified ? "✓" : "⚠ Belum Verifikasi"}</div></td>
          <td class="mono">${PTK.esc(po.expected_delivery_date)}</td>
          <td class="num mono">${PTK.idr(po.total_amount)}</td>
          <td>${PTK.statusBadge(po.status)}</td>
          <td style="display:flex;gap:6px;flex-wrap:wrap;">
            <a class="btn btn-outline btn-sm" href="/api/procurement/pos/${po.id}/pdf" target="_blank">PDF PO</a>
            ${
              perms.includes("procurement:manage_po") && po.status === "DRAFT"
                ? `<button class="btn btn-primary btn-sm" onclick="window.sendPoEmail(${po.id})">Kirim Email Vendor</button>`
                : ""
            }
          </td>
        </tr>`
      )
      .join("");

    // Render Vendors
    document.getElementById("vendor-tbody").innerHTML = data.vendors
      .map(
        (v) => `
        <tr>
          <td class="mono">${PTK.esc(v.code)}</td>
          <td><b>${PTK.esc(v.name)}</b><div style="font-size:11.5px;color:var(--text-muted);">${PTK.esc(v.address)}</div></td>
          <td class="mono" style="font-size:12px;">${PTK.esc(v.email)}</td>
          <td>${v.email_verified ? '<span class="badge badge-ok">Terverifikasi</span>' : '<span class="badge badge-err">Belum Verifikasi</span>'}</td>
          <td class="num mono">${v.on_time_rate}%</td>
          <td class="num mono">${v.quality_rate}%</td>
          <td class="num mono"><b>★ ${v.rating}</b></td>
          <td>
            ${
              !v.email_verified && perms.includes("procurement:manage_po")
                ? `<button class="btn btn-outline btn-sm" onclick="window.verifyVendor(${v.id})">Verifikasi Email</button>`
                : "-"
            }
          </td>
        </tr>`
      )
      .join("");
  }

  window.approvePrWh = async (id) => {
    try {
      await PTK.api(`/api/procurement/prs/${id}/approve-wh`, { method: "POST" });
      PTK.toast("PR disetujui Tahap 1 (Kepala Gudang).");
      loadProcurement();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  window.approvePrMgr = async (id) => {
    try {
      await PTK.api(`/api/procurement/prs/${id}/approve-mgr`, { method: "POST" });
      PTK.toast("PR disetujui Tahap 2 (Manajer Logistik). Siap pembanding vendor & PO.");
      loadProcurement();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  window.openQuoteModal = (prId) => {
    document.getElementById("q-pr-id").value = prId;
    document.getElementById("quote-modal").classList.add("open");
  };

  window.issuePo = async (prId, quoteId) => {
    try {
      const res = await PTK.api("/api/procurement/pos", { method: "POST", body: { pr_id: prId, quote_id: quoteId } });
      PTK.toast(`PO ${res.po_no} diterbitkan (saldo stok tetap tidak berubah sampai Inbound).`);
      loadProcurement();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  window.sendPoEmail = async (poId) => {
    try {
      const res = await PTK.api(`/api/procurement/pos/${poId}/send-email`, { method: "POST" });
      PTK.toast(`PO PDF berhasil dikirim ke email terverifikasi ${res.sent_to}.`);
      loadProcurement();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  window.verifyVendor = async (vId) => {
    try {
      await PTK.api(`/api/procurement/vendors/${vId}/verify-email`, { method: "PATCH" });
      PTK.toast("Email vendor berhasil diverifikasi.");
      loadProcurement();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  const formPr = document.getElementById("form-pr");
  if (formPr) {
    formPr.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await PTK.api("/api/procurement/prs", {
          method: "POST",
          body: {
            warehouse_id: Number(document.getElementById("pr-wh").value),
            priority: document.getElementById("pr-priority").value,
            justification: document.getElementById("pr-just").value,
            items: [{ item_id: Number(document.getElementById("pr-item").value), qty_requested: Number(document.getElementById("pr-qty").value) }],
          },
        });
        PTK.toast(`PR ${res.pr_no} berhasil diajukan ke Kepala Gudang.`);
        formPr.reset();
        loadProcurement();
      } catch (err) { PTK.toast(err.message, "error"); }
    });
  }

  document.getElementById("form-quote").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await PTK.api("/api/procurement/quotes", {
        method: "POST",
        body: {
          pr_id: Number(document.getElementById("q-pr-id").value),
          vendor_id: Number(document.getElementById("q-vendor").value),
          total_price: Number(document.getElementById("q-price").value),
          lead_time_days: Number(document.getElementById("q-lead").value),
          warranty_months: Number(document.getElementById("q-warranty").value),
          payment_terms: document.getElementById("q-terms").value,
        },
      });
      document.getElementById("quote-modal").classList.remove("open");
      PTK.toast("Penawaran pembanding vendor berhasil dicatat.");
      loadProcurement();
    } catch (err) { PTK.toast(err.message, "error"); }
  });

  const formVendor = document.getElementById("form-vendor");
  if (formVendor) {
    formVendor.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await PTK.api("/api/procurement/vendors", {
          method: "POST",
          body: {
            code: document.getElementById("v-code").value,
            name: document.getElementById("v-name").value,
            email: document.getElementById("v-email").value,
            email_verified: document.getElementById("v-ver").checked,
            phone: document.getElementById("v-phone").value,
            address: document.getElementById("v-addr").value,
          },
        });
        formVendor.reset();
        PTK.toast("Vendor baru berhasil ditambahkan.");
        loadProcurement();
      } catch (err) { PTK.toast(err.message, "error"); }
    });
  }

  loadMasterOptions();
  loadProcurement();
});
