document.addEventListener("DOMContentLoaded", () => {
  let stream = null;
  let scanTimer = null;
  let labelCache = null;

  async function doLookup(query) {
    const box = document.getElementById("scan-result-box");
    try {
      const res = await PTK.api(`/api/scan/lookup?q=${encodeURIComponent(query)}`);
      const d = res.data;
      if (res.entity_type === "ITEM") {
        const locs = (d.locations || [])
          .map((l) => `<li>${PTK.esc(l.warehouse_name)} — <span class="mono"><b>${PTK.esc(l.rack_code)}</b></span> (${PTK.num(l.qty)} ${PTK.esc(d.unit)})</li>`)
          .join("");
        box.innerHTML = `
          <div style="display:flex;gap:14px;align-items:flex-start;">
            <img src="/api/scan/qr.svg?payload=${encodeURIComponent(d.qr_payload)}&size=110" alt="QR" style="width:96px;height:96px;border:1px solid #CBD5E1;border-radius:6px;background:#fff;">
            <div style="flex:1;">
              <span class="badge badge-info">BARANG / SKU</span>
              <div class="mono" style="font-weight:700;font-size:15px;margin-top:4px;">${PTK.esc(d.sku)}</div>
              <div style="font-weight:600;">${PTK.esc(d.name)}</div>
              <div style="font-size:12.5px;color:var(--text-secondary);margin-top:4px;">
                Total Stok: <b>${PTK.num(d.total_stock)} ${PTK.esc(d.unit)}</b> · ROP: ${PTK.num(d.rop_qty)} · Avg Cost: ${PTK.idr(d.avg_cost)}
              </div>
              <ul style="margin:6px 0 0;padding-left:18px;font-size:12.5px;">${locs || "<li>Stok kosong</li>"}</ul>
            </div>
          </div>`;
      } else if (res.entity_type === "RACK") {
        const items = (d.contents || [])
          .map((c) => `<li><span class="mono">${PTK.esc(c.sku)}</span> ${PTK.esc(c.item_name)} — <b>${PTK.num(c.qty)} ${PTK.esc(c.unit)}</b></li>`)
          .join("");
        box.innerHTML = `
          <div style="display:flex;gap:14px;align-items:flex-start;">
            <img src="/api/scan/qr.svg?payload=${encodeURIComponent(d.qr_payload)}&size=110" alt="QR" style="width:96px;height:96px;border:1px solid #CBD5E1;border-radius:6px;background:#fff;">
            <div style="flex:1;">
              <span class="badge badge-ok">LOKASI RAK</span>
              <div class="mono" style="font-weight:700;font-size:15px;margin-top:4px;">${PTK.esc(d.code)} — ${PTK.esc(d.label)}</div>
              <div style="font-size:12.5px;color:var(--text-secondary);">${PTK.esc(d.warehouse_name)} · Blok ${PTK.esc(d.block_code)}</div>
              <ul style="margin:6px 0 0;padding-left:18px;font-size:12.5px;">${items || "<li>Rak kosong</li>"}</ul>
            </div>
          </div>`;
      } else {
        box.innerHTML = `
          <div style="display:flex;gap:14px;align-items:flex-start;">
            <img src="/api/scan/qr.svg?payload=${encodeURIComponent(d.qr_payload)}&size=110" alt="QR" style="width:96px;height:96px;border:1px solid #CBD5E1;border-radius:6px;background:#fff;">
            <div style="flex:1;">
              <span class="badge badge-warn">UNIT NOMOR SERI</span> ${PTK.statusBadge(d.status)}
              <div class="mono" style="font-weight:700;font-size:15px;margin-top:4px;">${PTK.esc(d.serial_number)}</div>
              <div>${PTK.esc(d.sku)} — ${PTK.esc(d.item_name)}</div>
              <div style="font-size:12.5px;color:var(--text-secondary);margin-top:4px;">
                Lokasi: <b>${PTK.esc(d.warehouse_name || "-")} (${PTK.esc(d.rack_code || "-")})</b><br>
                Asal PO: <span class="mono">${PTK.esc(d.source_po_no || "-")}</span> · Tujuan: <b>${PTK.esc(d.assigned_target || "Belum dipasang")}</b>
              </div>
            </div>
          </div>`;
      }
      PTK.toast(`Data ${res.entity_type} ditemukan.`);
    } catch (err) {
      box.innerHTML = `<div style="color:#B42318;font-size:13px;">${PTK.esc(err.message)}</div>`;
    }
  }

  document.getElementById("form-scan-lookup").addEventListener("submit", (e) => {
    e.preventDefault();
    doLookup(document.getElementById("scan-query").value);
  });

  document.querySelectorAll("[data-quick-scan]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("scan-query").value = btn.dataset.quickScan;
      doLookup(btn.dataset.quickScan);
    });
  });

  document.getElementById("btn-sim-scan").addEventListener("click", () => {
    const samples = ["SKU:PTK-OIL-001", "RACK:TEM-A1-01", "SER:PMP-2026-003", "SKU:PTK-FLT-002"];
    const pick = samples[Math.floor(Math.random() * samples.length)];
    document.getElementById("scan-query").value = pick;
    doLookup(pick);
  });

  const video = document.getElementById("qr-video");
  const placeholder = document.getElementById("qr-camera-placeholder");
  const camStatus = document.getElementById("cam-status");
  const btnStart = document.getElementById("btn-start-cam");
  const btnStop = document.getElementById("btn-stop-cam");

  btnStart.addEventListener("click", async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      camStatus.textContent = "Browser/perangkat tidak menyediakan akses kamera. Gunakan Pencarian SKU di sebelah kanan.";
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      video.srcObject = stream;
      video.style.display = "block";
      placeholder.style.display = "none";
      btnStart.disabled = true;
      btnStop.disabled = false;

      if ("BarcodeDetector" in window) {
        const detector = new BarcodeDetector({ formats: ["qr_code"] });
        camStatus.textContent = "Kamera aktif — arahkan ke label QR SISTER-PTK...";
        scanTimer = setInterval(async () => {
          try {
            const codes = await detector.detect(video);
            if (codes.length > 0 && codes[0].rawValue) {
              document.getElementById("scan-query").value = codes[0].rawValue;
              doLookup(codes[0].rawValue);
            }
          } catch (_) {}
        }, 700);
      } else {
        camStatus.textContent = "Kamera aktif (BarcodeDetector belum tersedia di browser ini; gunakan pencarian SKU untuk verifikasi manual).";
      }
    } catch (err) {
      camStatus.textContent = `Gagal membuka kamera (${err.message}). Gunakan Pencarian SKU di sebelah kanan.`;
    }
  });

  btnStop.addEventListener("click", () => {
    if (scanTimer) clearInterval(scanTimer);
    if (stream) stream.getTracks().forEach((t) => t.stop());
    video.style.display = "none";
    placeholder.style.display = "block";
    btnStart.disabled = false;
    btnStop.disabled = true;
    camStatus.textContent = "Kamera dimatikan.";
  });

  async function loadLabels() {
    labelCache = await PTK.api("/api/scan/labels");
    renderLabels();
  }

  function renderLabels() {
    if (!labelCache) return;
    const type = document.getElementById("label-type-filter").value;
    const list = labelCache[type] || [];
    const grid = document.getElementById("qr-labels-grid");
    grid.innerHTML = list
      .map((x) => {
        const title = type === "items" ? x.sku : type === "racks" ? x.code : x.serial_number;
        const sub = type === "items" ? x.name : type === "racks" ? `${x.warehouse_name} (${x.label})` : `${x.sku} — ${x.item_name}`;
        return `
          <div class="qr-label-card">
            <div style="font-size:10px;font-weight:700;color:#00529B;letter-spacing:0.6px;">SISTER-PTK · TANJUNG EMAS</div>
            <img src="/api/scan/qr.svg?payload=${encodeURIComponent(x.qr_payload)}&size=140" alt="${PTK.esc(x.qr_payload)}">
            <div class="mono" style="font-weight:700;font-size:13px;">${PTK.esc(title)}</div>
            <div style="font-size:11.5px;color:#475569;margin-top:2px;">${PTK.esc(sub)}</div>
          </div>`;
      })
      .join("");
  }

  document.getElementById("label-type-filter").addEventListener("change", renderLabels);
  loadLabels();
});
