# SISTER-PTK — Sistem Informasi Inventaris & Logistik Maritim

Aplikasi web terintegrasi berbasis **FastAPI + SQLite + Jinja2 + ReportLab + OpenPyXL** untuk **PT Pertamina Trans Kontinental (Area Pilot Pelabuhan Tanjung Emas, Semarang)**. Seluruh kode dipisahkan secara modular berdasarkan tanggung jawab (arsitektur berlapis: `routers`, `services`, `core`, `db`, `templates`, `static/css`, `static/js`).

## Aturan Bisnis Inti
> **Pengadaan tidak pernah mengubah saldo.** Pembuatan PR, persetujuan 2 tingkat, maupun penerbitan PO tidak pernah memodifikasi tabel saldo stok. Stok hanya bertambah melalui verifikasi fisik di modul **Inbound**, dan seluruh mutasi stok melewati satu mesin transaksi atomik (`app/services/inventory_service.py`) yang menjaga saldo berjalan (Kartu Stok), lapisan FIFO, Moving Weighted Average, pembekuan Stock Opname, serta Audit Trail before/after.

## Cara Menjalankan di Komputer Lokal
```bash
# 1. Masuk ke folder proyek
cd sister-ptk

# 2. (Opsional) Buat virtual environment
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# 3. Instal dependensi
pip install -r requirements.txt

# 4. Jalankan aplikasi (database SQLite & data pilot otomatis dibuat di data/sister_ptk.db)
python3 run.py
```
Buka browser ke **http://127.0.0.1:8000**.

## Akun Demo (Sandi: `Pertamina2026!`)
| Peran | Email | Kewenangan Utama |
|---|---|---|
| Manajer Logistik | `manajer.logistik@ptk-pertamina.co.id` | Kelola pengguna & matriks RBAC, setujui PR tahap 2, setujui selisih Stock Opname, kelola ROP & docking |
| Kepala Gudang | `kepala.gudang@ptk-pertamina.co.id` | Setujui PR tahap 1, transaksi gudang, buka jadwal & hitung buta Stock Opname |
| Staff Gudang | `staff.gudang@ptk-pertamina.co.id` | Buat PR digital, verifikasi Inbound PO, Outbound kapal/proyek, Mutasi, Scan QR |
| Procurement | `procurement@ptk-pertamina.co.id` | Pembanding vendor, terbit PO PDF, kirim PO ke email vendor terverifikasi |
| Direksi / Auditor | `auditor@ptk-pertamina.co.id` | Read-only Dasbor Eksekutif, Audit Trail before/after, 7 laporan & ekspor PDF/Excel |
| Akun Pending Aktivasi | `agus.baru@ptk-pertamina.co.id` | Token aktivasi: `ACT-PTK-2026-AGUS` |

## Cakupan 7 Modul Proposal
1. **2.1 Pengguna dan RBAC** — Login, reset sandi bertoken, aktivasi akun, matriks izin per peran yang bisa diubah live, Audit Trail nilai sebelum & sesudah.
2. **2.2 Pengadaan dan Vendor** — PR digital, persetujuan 2 tingkat (Kepala Gudang → Manajer Logistik), pembanding vendor, PO berformat PDF, pengiriman ke email vendor terverifikasi, rating vendor otomatis.
3. **2.3 Stok Gudang** — Hirarki Gudang → Blok → Rak, Inbound berdasarkan PO, Outbound ke nomor lambung kapal / ID proyek, Mutasi `In Transit` → `Received`, Kartu Stok saldo berjalan, pelacakan nomor seri.
4. **2.4 Stock Opname** — Jadwal & cakupan, pembekuan transaksi dengan batas waktu (`freeze_until`), hitung buta (saldo sistem disembunyikan di API & UI), selisih, penyesuaian dengan alasan tertulis & persetujuan.
5. **2.5 Pemindaian** — QR unik SVG offline (`SKU:`, `RACK:`, `SER:`), cetak label siap print, pemindaian kamera PWA (`manifest.json` + `sw.js`), pencarian SKU fallback bila kamera tidak tersedia.
6. **2.6 Peringatan dan Prediksi** — ROP per barang, notifikasi dasbor & email outbox, Moving Average dengan faktor penyesuaian docking.
7. **2.7 Laporan dan Dasbor** — Valuasi FIFO vs Rata-rata, dasbor eksekutif, 7 laporan (Kartu Stok, Dead Stock, Fast Moving, Perputaran, Mutasi, Opname, Pengadaan), ekspor PDF dan Excel (`.xlsx`).

## Menjalankan Uji Otomatis 8 Skenario UAT
```bash
python3 tests/test_uat_scenarios.py
```
