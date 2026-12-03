document.addEventListener("DOMContentLoaded", () => {
  PTK.initTabs();
  const perms = window.CURRENT_USER.permissions || [];
  const canTransact = perms.includes("inventory:transact");
  let masterData = null;

  async function loadAll() {
    masterData = await PTK.api("/api/inventory/master");
    renderBalances();
    renderRacks();
    renderInboundPOs();
    renderOutboundSelect();
    renderTransferControls();
    renderTransfers();
    renderSerials();
    renderStockCardFilter();
    await loadStockCard();
  }

  function renderBalances() {
    document.getElementById("inv-balances-tbody").innerHTML = masterData.balances
      .map(
        (b) => `
        <tr>
          <td class="mono"><b>${PTK.esc(b.sku)}</b></td>
          <td>${PTK.esc(b.item_name)}</td>
          <td>${PTK.esc(b.warehouse_name)}</td>
          <td class="mono">${PTK.esc(b.rack_code)}</td>
          <td class="num mono"><b>${PTK.num(b.qty)}</b></td>
          <td>${PTK.esc(b.unit)}</td>
          <td>${b.is_serialized ? '<span class="badge badge-info">Bernomor Seri</span>' : '<span class="badge badge-neutral">Reguler</span>'}</td>
        </tr>`
      )
      .join("");
  }

  function renderRacks() {
    document.getElementById("inv-racks-tbody").innerHTML = masterData.racks
      .map(
        (r) => `
        <tr>
          <td>${PTK.esc(r.warehouse_name)}</td>
          <td>Blok ${PTK.esc(r.block_code)} — ${PTK.esc(r.block_name)}</td>
          <td class="mono"><b>${PTK.esc(r.code)}</b></td>
          <td>${PTK.esc(r.label)}</td>
          <td class="num mono">${PTK.num(r.occupied_qty)} / ${PTK.num(r.capacity_units)}</td>
          <td class="mono" style="font-size:12px;">${PTK.esc(r.qr_payload)}</td>
        </tr>`
      )
      .join("");
  }

  function renderInboundPOs() {
    const box = document.getElementById("inbound-po-container");
    if (!masterData.open_pos.length) {
      box.innerHTML = '<div style="color:var(--text-muted);text-align:center;padding:20px;">Tidak ada PO berstatus SENT/PARTIAL yang menunggu verifikasi Inbound.</div>';
      return;
    }
    const rackOpts = masterData.racks.map((r) => `<option value="${r.id}">${PTK.esc(r.warehouse_code)} / ${PTK.esc(r.code)}</option>`).join("");
    box.innerHTML = masterData.open_pos
      .map(
        (po) => `
        <div style="border:1px solid var(--border-subtle);border-radius:10px;padding:14px 16px;margin-bottom:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
            <div>
              <span class="mono" style="font-weight:700;font-size:14px;">${PTK.esc(po.po_no)}</span>
              ${PTK.statusBadge(po.status)}
              <span style="font-size:12.5px;color:var(--text-secondary);margin-left:8px;">Vendor: <b>${PTK.esc(po.vendor_name)}</b> · Target: ${PTK.esc(po.expected_delivery_date)}</span>
            </div>
            ${canTransact ? `<button class="btn btn-success btn-sm" onclick="window.submitInbound(${po.id})">Verifikasi &amp; Terima ke Stok</button>` : ""}
          </div>
          <table class="data-table">
            <thead><tr><th>SKU</th><th>Barang</th><th class="num">Sisa PO</th><th>Qty Diterima</th><th>Rak Tujuan</th><th>Nomor Seri (jika wajib)</th></tr></thead>
            <tbody>
              ${po.items
                .map((it) => {
                  const rem = it.qty_ordered - it.qty_received;
                  return `
                    <tr data-inb-po="${po.id}" data-po-item="${it.id}">
                      <td class="mono">${PTK.esc(it.sku)}</td>
                      <td>${PTK.esc(it.item_name)}</td>
                      <td class="num mono">${PTK.num(rem)} ${PTK.esc(it.unit)}</td>
                      <td><input type="number" class="form-control inb-qty" min="0" max="${rem}" value="${rem}" style="width:90px;"></td>
                      <td><select class="form-control inb-rack">${rackOpts}</select></td>
                      <td><input class="form-control mono inb-serials" placeholder="${it.is_serialized ? "Wajib (pisahkan koma)" : "Opsional"}" ${it.is_serialized ? "" : "disabled"}></td>
                    </tr>`;
                })
                .join("")}
            </tbody>
          </table>
        </div>`
      )
      .join("");
  }

  window.submitInbound = async (poId) => {
    const rows = document.querySelectorAll(`tr[data-inb-po="${poId}"]`);
    const lines = [];
    rows.forEach((tr) => {
      const qty = Number(tr.querySelector(".inb-qty").value || 0);
      if (qty > 0) {
        const serRaw = tr.querySelector(".inb-serials").value || "";
        lines.push({
          po_item_id: Number(tr.dataset.poItem),
          rack_id: Number(tr.querySelector(".inb-rack").value),
          qty_received: qty,
          serial_numbers: serRaw ? serRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
        });
      }
    });
    try {
      const res = await PTK.api("/api/inventory/inbound", { method: "POST", body: { po_id: poId, lines } });
      PTK.toast(`Inbound berhasil diverifikasi! Status PO: ${res.po_status}. Saldo stok & rating vendor diperbarui.`);
      loadAll();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  function renderOutboundSelect() {
    const sel = document.getElementById("out-balance");
    sel.innerHTML = masterData.balances
      .map(
        (b, idx) =>
          `<option value="${idx}">${PTK.esc(b.sku)} — ${PTK.esc(b.item_name)} | ${PTK.esc(b.rack_code)} (Saldo: ${PTK.num(b.qty)} ${PTK.esc(b.unit)})</option>`
      )
      .join("");
    sel.onchange = updateSerialHint;
    updateSerialHint();
  }

  function updateSerialHint() {
    const idx = Number(document.getElementById("out-balance").value || 0);
    const bal = masterData.balances[idx];
    const grp = document.getElementById("out-serial-group");
    if (bal && bal.is_serialized) {
      grp.style.display = "flex";
      const avail = masterData.serials.filter((s) => s.item_id === bal.item_id && s.status === "IN_STOCK").map((s) => s.serial_number);
      document.getElementById("out-serial-hint").textContent = "Tersedia IN_STOCK: " + (avail.join(", ") || "Tidak ada");
    } else {
      grp.style.display = "none";
    }
  }

  document.getElementById("form-outbound").addEventListener("submit", async (e) => {
    e.preventDefault();
    const bal = masterData.balances[Number(document.getElementById("out-balance").value)];
    if (!bal) return;
    const serRaw = document.getElementById("out-serials").value || "";
    try {
      const res = await PTK.api("/api/inventory/outbound", {
        method: "POST",
        body: {
          item_id: bal.item_id,
          warehouse_id: bal.warehouse_id,
          rack_id: bal.rack_id,
          qty: Number(document.getElementById("out-qty").value),
          target_type: document.getElementById("out-target-type").value,
          target_code: document.getElementById("out-target-code").value,
          serial_numbers: serRaw ? serRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
          notes: document.getElementById("out-notes").value,
        },
      });
      PTK.toast(`Outbound ${res.ref_no} dicatat! Saldo akhir: ${PTK.num(res.transaction.balance_after)}.`);
      document.getElementById("out-serials").value = "";
      loadAll();
    } catch (err) { PTK.toast(err.message, "error"); }
  });

  function renderTransferControls() {
    document.getElementById("tr-from").innerHTML = masterData.balances
      .map((b, idx) => `<option value="${idx}">${PTK.esc(b.sku)} (${PTK.esc(b.warehouse_code)} / ${PTK.esc(b.rack_code)} · Saldo: ${PTK.num(b.qty)})</option>`)
      .join("");
    document.getElementById("tr-to-rack").innerHTML = masterData.racks
      .map((r) => `<option value="${r.id}" data-wh="${r.warehouse_id}">${PTK.esc(r.warehouse_name)} — ${PTK.esc(r.code)}</option>`)
      .join("");
  }

  document.getElementById("form-transfer").addEventListener("submit", async (e) => {
    e.preventDefault();
    const bal = masterData.balances[Number(document.getElementById("tr-from").value)];
    const toSel = document.getElementById("tr-to-rack");
    const toOpt = toSel.options[toSel.selectedIndex];
    try {
      const res = await PTK.api("/api/inventory/transfers", {
        method: "POST",
        body: {
          item_id: bal.item_id,
          from_warehouse_id: bal.warehouse_id,
          from_rack_id: bal.rack_id,
          to_warehouse_id: Number(toOpt.dataset.wh),
          to_rack_id: Number(toSel.value),
          qty: Number(document.getElementById("tr-qty").value),
          notes: document.getElementById("tr-notes").value,
        },
      });
      PTK.toast(`Mutasi ${res.transfer_no} dikirim dengan status IN_TRANSIT.`);
      loadAll();
    } catch (err) { PTK.toast(err.message, "error"); }
  });

  function renderTransfers() {
    document.getElementById("inv-transfers-tbody").innerHTML = masterData.transfers
      .map(
        (t) => `
        <tr>
          <td class="mono"><b>${PTK.esc(t.transfer_no)}</b></td>
          <td><span class="mono">${PTK.esc(t.sku)}</span> ${PTK.esc(t.item_name)}</td>
          <td>${PTK.esc(t.from_wh_name)} <span class="mono">(${PTK.esc(t.from_rack_code)})</span></td>
          <td>${PTK.esc(t.to_wh_name)} <span class="mono">(${PTK.esc(t.to_rack_code)})</span></td>
          <td class="num mono">${PTK.num(t.qty)} ${PTK.esc(t.unit)}</td>
          <td>${PTK.statusBadge(t.status)}</td>
          <td>
            ${
              t.status === "IN_TRANSIT" && canTransact
                ? `<button class="btn btn-success btn-sm" onclick="window.receiveTransfer(${t.id})">Terima (Received)</button>`
                : t.received_at
                ? `<span style="font-size:12px;color:var(--text-muted);">${PTK.esc(t.received_at.slice(0, 16))}</span>`
                : "-"
            }
          </td>
        </tr>`
      )
      .join("");
  }

  window.receiveTransfer = async (id) => {
    try {
      await PTK.api(`/api/inventory/transfers/${id}/receive`, { method: "POST" });
      PTK.toast("Mutasi berhasil dikonfirmasi RECEIVED. Saldo gudang tujuan bertambah.");
      loadAll();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  function renderStockCardFilter() {
    const sel = document.getElementById("card-item-filter");
    sel.innerHTML =
      `<option value="">Semua Barang</option>` +
      masterData.items.map((i) => `<option value="${i.id}">${PTK.esc(i.sku)} — ${PTK.esc(i.name)}</option>`).join("");
    sel.onchange = loadStockCard;
  }

  async function loadStockCard() {
    const itemId = document.getElementById("card-item-filter").value;
    const url = itemId ? `/api/inventory/stock-card?item_id=${itemId}` : "/api/inventory/stock-card";
    const res = await PTK.api(url);
    document.getElementById("inv-card-tbody").innerHTML = res.ledger
      .map(
        (l) => `
        <tr>
          <td class="mono" style="font-size:12px;">${PTK.esc(l.created_at.slice(0, 16))}</td>
          <td class="mono">${PTK.esc(l.trx_no)}</td>
          <td><span class="badge ${l.qty_in > 0 ? "badge-ok" : "badge-warn"}">${PTK.esc(l.trx_type)}</span></td>
          <td class="mono">${PTK.esc(l.sku)}</td>
          <td class="mono">${PTK.esc(l.rack_code)}</td>
          <td class="num mono">${l.qty_in > 0 ? "+" + PTK.num(l.qty_in) : "-"}</td>
          <td class="num mono">${l.qty_out > 0 ? "-" + PTK.num(l.qty_out) : "-"}</td>
          <td class="num mono"><b>${PTK.num(l.balance_after)}</b></td>
          <td style="font-size:12px;">${PTK.esc(l.ref_no)} ${l.target_code ? `&rarr; <b>${PTK.esc(l.target_code)}</b>` : ""}</td>
        </tr>`
      )
      .join("");
  }

  function renderSerials() {
    document.getElementById("inv-serial-tbody").innerHTML = masterData.serials
      .map(
        (s) => `
        <tr>
          <td class="mono"><b>${PTK.esc(s.serial_number)}</b></td>
          <td class="mono">${PTK.esc(s.sku)}</td>
          <td>${PTK.esc(s.item_name)}</td>
          <td>${PTK.statusBadge(s.status)}</td>
          <td class="mono">${PTK.esc(s.warehouse_code || "-")} / ${PTK.esc(s.rack_code || "-")}</td>
          <td class="mono">${PTK.esc(s.source_po_no || "-")}</td>
          <td><b>${PTK.esc(s.assigned_target || "-")}</b></td>
        </tr>`
      )
      .join("");
  }

  loadAll();
});
