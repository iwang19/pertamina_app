/**
 * SISTER-PTK Lightweight SVG Chart Engine (100% offline, crisp corporate style)
 */
window.PTKCharts = {
  renderGroupedBar(containerId, data) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!data || !data.length) {
      el.innerHTML = '<div style="padding:36px;text-align:center;color:#64748B;">Belum ada data tren transaksi.</div>';
      return;
    }
    const w = 520, h = 230, padL = 42, padR = 16, padT = 20, padB = 34;
    const maxVal = Math.max(10, ...data.flatMap((d) => [Number(d.qty_in || 0), Number(d.qty_out || 0)]));
    const chartW = w - padL - padR;
    const chartH = h - padT - padB;
    const step = chartW / data.length;
    const barW = Math.min(24, step * 0.32);

    let grid = "";
    for (let i = 0; i <= 4; i++) {
      const y = padT + (chartH * i) / 4;
      const lbl = Math.round(maxVal * (1 - i / 4));
      grid += `<line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="#E2E8F0" stroke-dasharray="3,3"/>`;
      grid += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="10.5" fill="#64748B">${lbl}</text>`;
    }

    let bars = "";
    data.forEach((d, idx) => {
      const cx = padL + step * idx + step / 2;
      const inH = (Number(d.qty_in || 0) / maxVal) * chartH;
      const outH = (Number(d.qty_out || 0) / maxVal) * chartH;
      bars += `
        <rect x="${cx - barW - 2}" y="${padT + chartH - inH}" width="${barW}" height="${inH}" rx="3" fill="#00529B">
          <title>${d.ym} — Inbound: ${d.qty_in}</title>
        </rect>
        <rect x="${cx + 2}" y="${padT + chartH - outH}" width="${barW}" height="${outH}" rx="3" fill="#ED1C24">
          <title>${d.ym} — Outbound: ${d.qty_out}</title>
        </rect>
        <text x="${cx}" y="${h - 10}" text-anchor="middle" font-size="11" fill="#475569">${d.ym}</text>
      `;
    });

    el.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;">
        ${grid}
        ${bars}
      </svg>
      <div style="display:flex;gap:18px;justify-content:center;font-size:12px;color:#475569;margin-top:6px;">
        <span><span style="display:inline-block;width:10px;height:10px;background:#00529B;border-radius:2px;margin-right:5px;"></span>Inbound (Verifikasi PO)</span>
        <span><span style="display:inline-block;width:10px;height:10px;background:#ED1C24;border-radius:2px;margin-right:5px;"></span>Outbound (Kapal & Proyek)</span>
      </div>
    `;
  },

  renderHorizontalBars(containerId, items) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!items || !items.length) {
      el.innerHTML = '<div style="padding:36px;text-align:center;color:#64748B;">Belum ada data kategori.</div>';
      return;
    }
    const maxV = Math.max(1, ...items.map((x) => Number(x.value || 0)));
    const palette = ["#00529B", "#00A651", "#0B2545", "#D97706", "#ED1C24", "#475569"];
    el.innerHTML = items
      .map((item, idx) => {
        const pct = Math.max(4, Math.round((Number(item.value || 0) / maxV) * 100));
        const color = palette[idx % palette.length];
        return `
          <div style="margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px;">
              <span style="font-weight:600;color:#0F172A;">${PTK.esc(item.category)}</span>
              <span class="mono" style="color:#475569;">${PTK.idr(item.value)}</span>
            </div>
            <div style="background:#EEF2F6;height:10px;border-radius:99px;overflow:hidden;">
              <div style="width:${pct}%;height:100%;background:${color};border-radius:99px;"></div>
            </div>
          </div>
        `;
      })
      .join("");
  },
};
