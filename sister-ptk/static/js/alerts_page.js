document.addEventListener("DOMContentLoaded", () => {
  const canManage = (window.CURRENT_USER.permissions || []).includes("alerts:manage");
  const maSel = document.getElementById("ma-window");
  const dockSel = document.getElementById("dock-factor");

  async function loadAlerts() {
    const params = new URLSearchParams({ months_window: maSel.value });
    if (dockSel.value) params.set("docking_factor", dockSel.value);
    const data = await PTK.api(`/api/alerts/overview?${params.toString()}`);

    document.getElementById("forecast-tbody").innerHTML = data.forecast
      .map(
        (f) => `
        <tr>
          <td class="mono"><b>${PTK.esc(f.sku)}</b></td>
          <td>${PTK.esc(f.name)}</td>
          <td class="num mono">${PTK.num(f.current_stock)} ${PTK.esc(f.unit)}</td>
          <td class="num mono">${PTK.num(f.rop_qty)}</td>
          <td class="num mono">${PTK.num(f.monthly_ma)}</td>
          <td class="num mono"><b>${f.docking_factor}x</b></td>
          <td class="num mono">${PTK.num(f.adjusted_monthly_demand)}</td>
          <td class="num mono">${f.days_of_supply >= 999 ? "&infin;" : f.days_of_supply + " hr"}</td>
          <td class="num mono"><b>${f.recommended_order_qty > 0 ? f.recommended_order_qty + " " + PTK.esc(f.unit) : "-"}</b></td>
          <td>${PTK.statusBadge(f.status)}</td>
          <td>
            ${
              canManage
                ? `<button class="btn btn-outline btn-sm" onclick="window.editRop(${f.item_id}, '${PTK.esc(f.sku)}', ${f.rop_qty}, ${f.safety_stock}, ${f.lead_time_days}, ${f.docking_factor})">Ubah</button>`
                : "-"
            }
          </td>
        </tr>`
      )
      .join("");

    const nBox = document.getElementById("notif-list");
    nBox.innerHTML = data.notifications.length
      ? data.notifications
          .map(
            (n) => `
            <div style="border:1px solid var(--border-subtle);border-left:4px solid ${n.severity === "CRITICAL" ? "#ED1C24" : "#D97706"};border-radius:8px;padding:10px 12px;margin-bottom:10px;background:${n.is_read ? "#F8FAFC" : "#FFFFFF"};">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong style="font-size:13px;">${PTK.esc(n.title)}</strong>
                ${!n.is_read ? `<button class="btn btn-ghost btn-sm" onclick="window.markRead(${n.id})">Tandai Dibaca</button>` : '<span class="badge badge-neutral">Dibaca</span>'}
              </div>
              <div style="font-size:12.5px;color:var(--text-secondary);margin-top:3px;">${PTK.esc(n.message)}</div>
              <div class="mono" style="font-size:11px;color:var(--text-muted);margin-top:4px;">${PTK.esc(n.created_at)}</div>
            </div>`
          )
          .join("")
      : '<div style="color:var(--text-muted);text-align:center;padding:18px;">Tidak ada notifikasi aktif.</div>';

    document.getElementById("email-outbox-tbody").innerHTML = data.email_outbox
      .map(
        (e) => `
        <tr>
          <td class="mono" style="font-size:11.5px;">${PTK.esc(e.created_at.slice(0, 16))}</td>
          <td><span class="badge badge-info">${PTK.esc(e.category)}</span></td>
          <td class="mono" style="font-size:11.5px;">${PTK.esc(e.recipient)}</td>
          <td style="font-size:12.5px;">${PTK.esc(e.subject)}</td>
        </tr>`
      )
      .join("");

    document.getElementById("docking-tbody").innerHTML = data.docking_schedules
      .map(
        (d) => `
        <tr>
          <td class="mono"><b>${PTK.esc(d.vessel_code)}</b></td>
          <td>${PTK.esc(d.vessel_name)}</td>
          <td class="mono">${PTK.esc(d.dock_start)}</td>
          <td class="mono">${PTK.esc(d.dock_end)}</td>
          <td class="num mono"><b>${d.demand_multiplier}x</b></td>
          <td>${PTK.esc(d.notes || "-")}</td>
        </tr>`
      )
      .join("");
  }

  window.markRead = async (id) => {
    await PTK.api(`/api/alerts/notifications/${id}/read`, { method: "POST" });
    loadAlerts();
  };

  window.editRop = async (itemId, sku, curRop, curSs, curLt, curSens) => {
    const newRop = prompt(`Masukkan nilai ROP baru untuk ${sku}:`, curRop);
    if (newRop === null) return;
    const newSens = prompt(`Faktor sensitivitas docking untuk ${sku} (mis. 1.5):`, curSens);
    if (newSens === null) return;
    try {
      await PTK.api(`/api/alerts/rop/${itemId}`, {
        method: "PUT",
        body: {
          rop_qty: Number(newRop),
          safety_stock: Number(curSs),
          lead_time_days: Number(curLt),
          docking_sensitivity: Number(newSens),
        },
      });
      PTK.toast(`Parameter ROP ${sku} diperbarui & tercatat di Audit Trail.`);
      loadAlerts();
    } catch (e) { PTK.toast(e.message, "error"); }
  };

  const formDock = document.getElementById("form-docking");
  if (formDock) {
    formDock.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await PTK.api("/api/alerts/docking", {
          method: "POST",
          body: {
            vessel_code: document.getElementById("dk-code").value,
            vessel_name: document.getElementById("dk-name").value,
            dock_start: document.getElementById("dk-start").value,
            dock_end: document.getElementById("dk-end").value,
            demand_multiplier: Number(document.getElementById("dk-mult").value),
          },
        });
        formDock.reset();
        PTK.toast("Jadwal docking baru berhasil ditambahkan.");
        loadAlerts();
      } catch (err) { PTK.toast(err.message, "error"); }
    });
  }

  maSel.addEventListener("change", loadAlerts);
  dockSel.addEventListener("change", loadAlerts);
  loadAlerts();
});
