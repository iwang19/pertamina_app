document.addEventListener("DOMContentLoaded", () => {
  PTK.initTabs();
  const canManage = (window.CURRENT_USER.permissions || []).includes("users:manage");

  async function loadUsers() {
    const res = await PTK.api("/api/users");
    const roleSel = document.getElementById("u-role");
    if (roleSel) {
      roleSel.innerHTML = res.roles.map((r) => `<option value="${r.code}">${PTK.esc(r.name)}</option>`).join("");
    }
    const tbody = document.getElementById("users-tbody");
    tbody.innerHTML = res.users
      .map(
        (u) => `
        <tr>
          <td class="mono">${PTK.esc(u.employee_id)}</td>
          <td><b>${PTK.esc(u.full_name)}</b></td>
          <td class="mono" style="font-size:12px;">${PTK.esc(u.email)}</td>
          <td><span class="badge badge-info">${PTK.esc(u.role_name)}</span></td>
          <td>${PTK.esc(u.unit_kerja)}</td>
          <td>${u.is_active ? '<span class="badge badge-ok">Aktif</span>' : `<span class="badge badge-warn">Pending (${PTK.esc(u.activation_token || "-")})</span>`}</td>
          <td>
            ${
              canManage
                ? `<button class="btn btn-outline btn-sm" onclick="window.toggleUserActive(${u.id}, ${!u.is_active})">${u.is_active ? "Nonaktifkan" : "Aktifkan"}</button>`
                : '<span style="color:var(--text-muted);font-size:12px;">Read-only</span>'
            }
          </td>
        </tr>`
      )
      .join("");
  }

  window.toggleUserActive = async (id, nextActive) => {
    try {
      await PTK.api(`/api/users/${id}/status`, { method: "PATCH", body: { is_active: nextActive } });
      PTK.toast(`Status akun berhasil diubah menjadi ${nextActive ? "Aktif" : "Nonaktif"}.`);
      loadUsers();
      loadAudit();
    } catch (err) {
      PTK.toast(err.message, "error");
    }
  };

  const formNewUser = document.getElementById("form-new-user");
  if (formNewUser) {
    formNewUser.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await PTK.api("/api/users", {
          method: "POST",
          body: {
            employee_id: document.getElementById("u-emp").value,
            full_name: document.getElementById("u-name").value,
            email: document.getElementById("u-email").value,
            password: document.getElementById("u-pw").value,
            role_code: document.getElementById("u-role").value,
            unit_kerja: document.getElementById("u-unit").value,
            is_active: document.getElementById("u-active").checked,
          },
        });
        PTK.toast(res.activation_token ? `Pengguna ditambahkan. Token aktivasi: ${res.activation_token}` : "Pengguna baru aktif ditambahkan.");
        formNewUser.reset();
        loadUsers();
        loadAudit();
      } catch (err) {
        PTK.toast(err.message, "error");
      }
    });
  }

  async function loadRbac() {
    const res = await PTK.api("/api/rbac/matrix");
    document.getElementById("rbac-thead").innerHTML =
      `<tr><th>Modul &amp; Izin</th>${res.roles.map((r) => `<th style="text-align:center;">${PTK.esc(r.name)}</th>`).join("")}</tr>`;
    document.getElementById("rbac-tbody").innerHTML = res.permissions
      .map(
        (p) => `
        <tr>
          <td><span class="badge badge-neutral mono">${PTK.esc(p.module)}:${PTK.esc(p.action)}</span> ${PTK.esc(p.label)}</td>
          ${res.roles
            .map((r) => {
              const checked = res.matrix[`${r.id}:${p.id}`] ? "checked" : "";
              const dis = canManage ? "" : "disabled";
              return `<td style="text-align:center;"><input type="checkbox" ${checked} ${dis} onchange="window.updateRbac(${r.id}, ${p.id}, this.checked)"></td>`;
            })
            .join("")}
        </tr>`
      )
      .join("");
  }

  window.updateRbac = async (roleId, permId, allowed) => {
    try {
      await PTK.api("/api/rbac/matrix", { method: "PUT", body: { role_id: roleId, permission_id: permId, allowed } });
      PTK.toast("Matriks izin RBAC diperbarui & tercatat di Audit Trail.");
      loadAudit();
    } catch (err) {
      PTK.toast(err.message, "error");
      loadRbac();
    }
  };

  async function loadAudit() {
    const mod = document.getElementById("audit-filter").value;
    const res = await PTK.api(`/api/audit-logs?module=${mod}`);
    document.getElementById("audit-tbody").innerHTML = res.logs
      .map(
        (l) => `
        <tr>
          <td class="mono" style="font-size:12px;white-space:nowrap;">${PTK.esc(l.created_at)}</td>
          <td><b>${PTK.esc(l.user_name)}</b><div style="font-size:11px;color:var(--text-muted);">${PTK.esc(l.role_code)}</div></td>
          <td><span class="badge badge-info">${PTK.esc(l.module)}</span> <span class="mono" style="font-size:11.5px;">${PTK.esc(l.action)}</span></td>
          <td class="mono" style="font-size:12px;">${PTK.esc(l.entity_type)}:${PTK.esc(l.entity_id)}</td>
          <td>${PTK.esc(l.summary)}</td>
          <td style="font-size:11.5px;max-width:280px;">
            ${l.before_json ? `<div><b style="color:#B42318;">Sebelum:</b> <span class="mono">${PTK.esc(l.before_json)}</span></div>` : ""}
            ${l.after_json ? `<div><b style="color:#027A48;">Sesudah:</b> <span class="mono">${PTK.esc(l.after_json)}</span></div>` : ""}
          </td>
        </tr>`
      )
      .join("");
  }

  document.getElementById("audit-filter").addEventListener("change", loadAudit);
  loadUsers().catch(() => {});
  loadRbac().catch(() => {});
  loadAudit().catch(() => {});
});
