/**
 * SISTER-PTK Core API & UI Utilities
 */
window.PTK = window.PTK || {};

PTK.api = async function (url, options = {}) {
  const opts = {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, opts);
  let data = null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    data = await res.json();
  }
  if (!res.ok) {
    const msg = (data && (data.detail || data.message)) || `Permintaan gagal (${res.status})`;
    if (res.status === 401 && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
    throw new Error(msg);
  }
  return data;
};

PTK.toast = function (message, type = "ok") {
  let box = document.getElementById("toast-container");
  if (!box) {
    box = document.createElement("div");
    box.id = "toast-container";
    box.className = "toast-container";
    document.body.appendChild(box);
  }
  const el = document.createElement("div");
  el.className = `toast ${type === "error" ? "error" : type === "warn" ? "warn" : ""}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4200);
};

PTK.idr = function (val) {
  const n = Number(val || 0);
  return "Rp " + Math.round(n).toLocaleString("id-ID");
};

PTK.num = function (val) {
  const n = Number(val || 0);
  return n.toLocaleString("id-ID", { maximumFractionDigits: 2 });
};

PTK.esc = function (str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
};

PTK.statusBadge = function (status) {
  const s = String(status || "").toUpperCase();
  const map = {
    PENDING_WH: ["badge-warn", "Menunggu Kepala Gudang"],
    APPROVED_WH: ["badge-info", "Disetujui Ka. Gudang"],
    APPROVED_MGR: ["badge-ok", "Disetujui Manajer"],
    PO_ISSUED: ["badge-ok", "PO Terbit"],
    REJECTED: ["badge-err", "Ditolak"],
    DRAFT: ["badge-neutral", "Draft PO"],
    SENT: ["badge-info", "Terkirim ke Vendor"],
    PARTIAL: ["badge-warn", "Diterima Sebagian"],
    RECEIVED: ["badge-ok", "Diterima Penuh"],
    IN_TRANSIT: ["badge-warn", "In Transit"],
    IN_STOCK: ["badge-ok", "Di Gudang"],
    ISSUED: ["badge-neutral", "Terpasang / Keluar"],
    IN_PROGRESS: ["badge-warn", "Hitung Buta (Freeze)"],
    REVIEW: ["badge-info", "Tinjau Selisih"],
    APPROVED: ["badge-ok", "Disetujui"],
    AMAN: ["badge-ok", "Aman"],
    PERLU_ORDER: ["badge-warn", "Perlu Order"],
    KRITIS: ["badge-err", "Kritis"],
  };
  const [cls, label] = map[s] || ["badge-neutral", s];
  return `<span class="badge ${cls}">${PTK.esc(label)}</span>`;
};

PTK.initTabs = function (containerSelector = document) {
  const btns = containerSelector.querySelectorAll(".tab-btn[data-tab]");
  btns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      const group = btn.closest("[data-tab-group]") || document;
      group.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      group.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === target));
    });
  });
};
