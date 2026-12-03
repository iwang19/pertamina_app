from datetime import datetime, timedelta
from app.core.security import hash_password
from app.database import db_session, init_db
from app.services.inventory_service import record_stock_movement


ROLES = [
    ("MANAJER_LOGISTIK", "Manajer Logistik", "Mengelola pengguna, matriks RBAC, persetujuan PR tahap 2, persetujuan opname, dan ROP."),
    ("KEPALA_GUDANG", "Kepala Gudang", "Persetujuan PR tahap 1, pengawasan inbound/outbound/mutasi, dan pelaksanaan Stock Opname."),
    ("STAFF_GUDANG", "Staff Gudang", "Membuat PR, verifikasi fisik inbound PO, outbound ke kapal/proyek, mutasi, dan scan QR."),
    ("PROCUREMENT", "Procurement", "Membandingkan penawaran vendor, menerbitkan PO PDF, mengirim PO ke vendor terverifikasi."),
    ("DIREKSI_AUDITOR", "Direksi / Auditor", "Memeriksa dasbor eksekutif, audit trail before/after, dan seluruh laporan PDF/Excel (read-only)."),
]

PERMISSIONS = [
    ("users", "view", "Lihat Pengguna & RBAC"),
    ("users", "manage", "Kelola Pengguna, Aktivasi & Matriks RBAC"),
    ("audit", "view", "Periksa Audit Trail Before/After"),
    ("procurement", "view", "Lihat PR, Vendor & PO"),
    ("procurement", "create_pr", "Buat PR Digital"),
    ("procurement", "approve_wh", "Persetujuan PR Tahap 1 (Kepala Gudang)"),
    ("procurement", "approve_mgr", "Persetujuan PR Tahap 2 (Manajer Logistik)"),
    ("procurement", "manage_po", "Pembanding Vendor, Terbit PO PDF & Kirim Email"),
    ("inventory", "view", "Lihat Stok, Rak, Kartu Stok & Nomor Seri"),
    ("inventory", "transact", "Transaksi Inbound, Outbound & Mutasi"),
    ("opname", "view", "Lihat Jadwal & Hasil Stock Opname"),
    ("opname", "execute", "Buat Jadwal Opname & Input Hitung Buta"),
    ("opname", "approve", "Setujui Selisih & Penyesuaian Stock Opname"),
    ("scan", "use", "Pemindaian QR, Cari SKU & Cetak Label"),
    ("alerts", "view", "Lihat Peringatan ROP & Prediksi Docking"),
    ("alerts", "manage", "Atur Parameter ROP & Simulasi Docking"),
    ("reports", "view", "Lihat Dasbor Eksekutif, 7 Laporan & Ekspor PDF/Excel"),
]

ROLE_MATRIX = {
    "MANAJER_LOGISTIK": {
        "users:view", "users:manage", "audit:view",
        "procurement:view", "procurement:approve_mgr",
        "inventory:view", "opname:view", "opname:approve",
        "scan:use", "alerts:view", "alerts:manage", "reports:view",
    },
    "KEPALA_GUDANG": {
        "procurement:view", "procurement:create_pr", "procurement:approve_wh",
        "inventory:view", "inventory:transact",
        "opname:view", "opname:execute",
        "scan:use", "alerts:view", "reports:view",
    },
    "STAFF_GUDANG": {
        "procurement:view", "procurement:create_pr",
        "inventory:view", "inventory:transact",
        "opname:view", "opname:execute",
        "scan:use", "alerts:view",
    },
    "PROCUREMENT": {
        "procurement:view", "procurement:manage_po",
        "inventory:view", "scan:use", "alerts:view", "reports:view",
    },
    "DIREKSI_AUDITOR": {
        "users:view", "audit:view",
        "procurement:view", "inventory:view", "opname:view",
        "scan:use", "alerts:view", "reports:view",
    },
}


def seed_database(force: bool = False):
    init_db()
    with db_session() as conn:
        existing = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if existing > 0 and not force:
            return

        # 1. Roles & Permissions
        role_ids = {}
        for code, name, desc in ROLES:
            conn.execute(
                "INSERT OR IGNORE INTO roles (code, name, description) VALUES (?, ?, ?)",
                (code, name, desc),
            )
            role_ids[code] = conn.execute("SELECT id FROM roles WHERE code = ?", (code,)).fetchone()["id"]

        perm_ids = {}
        for mod, act, lbl in PERMISSIONS:
            conn.execute(
                "INSERT OR IGNORE INTO permissions (module, action, label) VALUES (?, ?, ?)",
                (mod, act, lbl),
            )
            perm_ids[f"{mod}:{act}"] = conn.execute(
                "SELECT id FROM permissions WHERE module = ? AND action = ?", (mod, act)
            ).fetchone()["id"]

        for r_code, r_id in role_ids.items():
            allowed_set = ROLE_MATRIX[r_code]
            for p_key, p_id in perm_ids.items():
                conn.execute(
                    "INSERT OR REPLACE INTO role_permissions (role_id, permission_id, allowed) VALUES (?, ?, ?)",
                    (r_id, p_id, 1 if p_key in allowed_set else 0),
                )

        # 2. Akun Demo (password semua akun demo: Pertamina2026!)
        pw_hash = hash_password("Pertamina2026!")
        demo_users = [
            ("PTK-001", "Hendra Wijaya", "manajer.logistik@ptk-pertamina.co.id", "MANAJER_LOGISTIK", "Manajemen Logistik Area Pilot", 1),
            ("PTK-002", "Budi Santoso", "kepala.gudang@ptk-pertamina.co.id", "KEPALA_GUDANG", "Gudang Utama Tanjung Emas", 1),
            ("PTK-003", "Rina Kusuma", "staff.gudang@ptk-pertamina.co.id", "STAFF_GUDANG", "Gudang Utama Tanjung Emas", 1),
            ("PTK-004", "Dimas Pratama", "procurement@ptk-pertamina.co.id", "PROCUREMENT", "Fungsi Procurement Marine", 1),
            ("PTK-005", "Ir. Sri Mulyani Putri", "auditor@ptk-pertamina.co.id", "DIREKSI_AUDITOR", "Internal Audit & Direksi PTK", 1),
            ("PTK-006", "Agus Setiawan (Pending)", "agus.baru@ptk-pertamina.co.id", "STAFF_GUDANG", "Gudang Dermaga Tanjung Emas", 0),
        ]
        user_ids = {}
        for emp_id, name, email, r_code, unit, active in demo_users:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (employee_id, full_name, email, password_hash, role_id, unit_kerja, is_active, activation_token)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (emp_id, name, email, pw_hash, role_ids[r_code], unit, active, None if active else "ACT-PTK-2026-AGUS"),
            )
            user_ids[r_code if active else "PENDING"] = conn.execute(
                "SELECT id FROM users WHERE email = ?", (email,)
            ).fetchone()["id"]

        staff_user = {"id": user_ids["STAFF_GUDANG"], "full_name": "Rina Kusuma", "role_code": "STAFF_GUDANG"}
        wh_user = {"id": user_ids["KEPALA_GUDANG"], "full_name": "Budi Santoso", "role_code": "KEPALA_GUDANG"}
        mgr_user = {"id": user_ids["MANAJER_LOGISTIK"], "full_name": "Hendra Wijaya", "role_code": "MANAJER_LOGISTIK"}

        # 3. Gudang, Blok & Rak (Area Pilot Tanjung Emas + Gudang Transit + Cilacap)
        warehouses = [
            ("GD-TEM-01", "Gudang Utama Tanjung Emas", "Jl. Coaster No. 10, Pelabuhan Tanjung Emas, Semarang", 1),
            ("GD-TEM-02", "Gudang Dermaga & Transit PTK", "Dermaga Nusantara II, Tanjung Emas, Semarang", 1),
            ("GD-CLP-01", "Gudang Cabang Cilacap", "Pelabuhan Tanjung Intan, Cilacap", 0),
        ]
        wh_ids = {}
        for code, name, loc, pilot in warehouses:
            conn.execute(
                "INSERT OR IGNORE INTO warehouses (code, name, location, is_pilot) VALUES (?, ?, ?, ?)",
                (code, name, loc, pilot),
            )
            wh_ids[code] = conn.execute("SELECT id FROM warehouses WHERE code = ?", (code,)).fetchone()["id"]

        blocks = [
            ("GD-TEM-01", "A", "Blok A — Suku Cadang Mesin Kapal", "Mesin & Propulsi"),
            ("GD-TEM-01", "B", "Blok B — Pelumas & Bahan Kimia Marine", "Pelumas & Kimia"),
            ("GD-TEM-01", "C", "Blok C — Keselamatan & Navigasi (HSSE)", "HSSE & Navigasi"),
            ("GD-TEM-02", "T", "Blok T — Staging Dermaga & Docking", "Staging"),
            ("GD-CLP-01", "A", "Blok A — Operasional Cabang Cilacap", "Umum"),
        ]
        blk_ids = {}
        for w_code, b_code, b_name, focus in blocks:
            conn.execute(
                "INSERT OR IGNORE INTO warehouse_blocks (warehouse_id, code, name, category_focus) VALUES (?, ?, ?, ?)",
                (wh_ids[w_code], b_code, b_name, focus),
            )
            blk_ids[f"{w_code}-{b_code}"] = conn.execute(
                "SELECT id FROM warehouse_blocks WHERE warehouse_id = ? AND code = ?",
                (wh_ids[w_code], b_code),
            ).fetchone()["id"]

        racks = [
            ("GD-TEM-01-A", "TEM-A1-01", "Rak A1-01 (Filter & Pompa)", 300),
            ("GD-TEM-01-A", "TEM-A1-02", "Rak A1-02 (Katup & Seal)", 250),
            ("GD-TEM-01-B", "TEM-B1-01", "Rak B1-01 (Pelumas Meditran)", 400),
            ("GD-TEM-01-C", "TEM-C1-01", "Rak C1-01 (Alat Keselamatan)", 200),
            ("GD-TEM-02-T", "TEM-T1-01", "Rak Transit Dermaga T1", 300),
            ("GD-CLP-01-A", "CLP-A1-01", "Rak Utama Cilacap A1", 300),
        ]
        rack_ids = {}
        for blk_key, r_code, r_lbl, cap in racks:
            conn.execute(
                "INSERT OR IGNORE INTO racks (block_id, code, label, capacity_units, qr_payload) VALUES (?, ?, ?, ?, ?)",
                (blk_ids[blk_key], r_code, r_lbl, cap, f"RACK:{r_code}"),
            )
            rack_ids[r_code] = conn.execute("SELECT id FROM racks WHERE code = ?", (r_code,)).fetchone()["id"]

        # 4. Master Barang Maritim PTK
        items_data = [
            ("PTK-OIL-001", "Pelumas Pertamina Meditran SX 15W-40 (Drum 209L)", "Pelumas Marine", "Drum", 0, 12, 6, 5, 1.50, 7850000),
            ("PTK-FLT-002", "Fuel Filter Separator Racor 1000FH", "Suku Cadang Mesin", "Pcs", 0, 15, 8, 7, 1.45, 920000),
            ("PTK-PMP-003", "Marine Fuel Transfer Pump 24V Heavy Duty", "Suku Cadang Mesin", "Unit", 1, 4, 2, 14, 1.60, 14500000),
            ("PTK-VLV-004", "Bronze Globe Valve JIS 10K DN80", "Perpipaan & Katup", "Unit", 1, 5, 2, 10, 1.40, 4250000),
            ("PTK-HSS-005", "Life Jacket SOLAS Approved + Lampu", "Keselamatan HSSE", "Unit", 0, 20, 10, 5, 1.25, 680000),
            ("PTK-NAV-006", "Marine VHF Radio Transceiver DSC", "Navigasi & Komunikasi", "Unit", 1, 3, 1, 14, 1.30, 8900000),
            ("PTK-RPE-007", "Tali Tambat Polypropylene 64mm (Coil 220m)", "Perlengkapan Geladak", "Coil", 0, 6, 3, 10, 1.55, 6400000),
            ("PTK-SLK-008", "Mechanical Seal Stern Tube 120mm (Cadangan Khusus)", "Suku Cadang Mesin", "Set", 0, 2, 1, 21, 1.20, 18200000),
        ]
        item_ids = {}
        for sku, name, cat, unit, ser, rop, ss, lt, sens, price in items_data:
            conn.execute(
                """
                INSERT OR IGNORE INTO items (
                    sku, name, category, unit, is_serialized, rop_qty, safety_stock,
                    lead_time_days, docking_sensitivity, standard_price, avg_cost, qr_payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sku, name, cat, unit, ser, rop, ss, lt, sens, price, price, f"SKU:{sku}"),
            )
            item_ids[sku] = conn.execute("SELECT id FROM items WHERE sku = ?", (sku,)).fetchone()["id"]

        # 5. Vendor (Terverifikasi & Belum Verifikasi untuk uji UAT)
        vendors_data = [
            ("VND-001", "PT Samudera Teknik Nusantara", "sales@samuderateknik.co.id", 1, "024-3541200", "Kawasan Industri Cipta, Semarang", "Suku Cadang Mesin", 4.8, 96.5, 99.0, 18),
            ("VND-002", "PT Patra Lubricants & Marine Supply", "order@patralube.co.id", 1, "024-7629801", "Jl. Kaligawe Raya KM 5, Semarang", "Pelumas Marine", 4.9, 98.0, 99.5, 24),
            ("VND-003", "CV Bahari Safety Jaya", "cs@baharisafety.id", 1, "031-3294411", "Jl. Perak Timur No. 88, Surabaya", "HSSE & Navigasi", 4.6, 92.0, 97.5, 11),
            ("VND-004", "PT Mitra Maritim Belum Verifikasi", "unverified@mitramaritim.test", 0, "021-4401920", "Tanjung Priok, Jakarta Utara", "Umum", 4.2, 85.0, 94.0, 3),
        ]
        vendor_ids = {}
        for code, name, email, ver, phone, addr, cat, rat, otr, qr, tot in vendors_data:
            conn.execute(
                """
                INSERT OR IGNORE INTO vendors (
                    code, name, email, email_verified, phone, address, category,
                    rating, on_time_rate, quality_rate, total_deliveries
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (code, name, email, ver, phone, addr, cat, rat, otr, qr, tot),
            )
            vendor_ids[code] = conn.execute("SELECT id FROM vendors WHERE code = ?", (code,)).fetchone()["id"]

        # 6. Saldo Awal + Riwayat Transaksi 4 Bulan (untuk Moving Average, Fast Moving, Dead Stock, FIFO vs Average)
        now = datetime.now()
        def ts_days_ago(days: int) -> str:
            return (now - timedelta(days=days)).strftime("%Y-%m-%d 09:30:00")

        # Inbound historis (2 harga berbeda untuk menunjukkan perbedaan nyata FIFO vs Average!)
        hist_inbounds = [
            ("PTK-OIL-001", "GD-TEM-01", "TEM-B1-01", 25, 7600000, "PO-2026-0801", 110, None),
            ("PTK-OIL-001", "GD-TEM-01", "TEM-B1-01", 15, 8100000, "PO-2026-0912", 45, None),
            ("PTK-FLT-002", "GD-TEM-01", "TEM-A1-01", 40, 890000, "PO-2026-0805", 105, None),
            ("PTK-FLT-002", "GD-TEM-01", "TEM-A1-01", 20, 950000, "PO-2026-1002", 35, None),
            ("PTK-PMP-003", "GD-TEM-01", "TEM-A1-01", 6, 14500000, "PO-2026-0810", 95, ["PMP-2026-001", "PMP-2026-002", "PMP-2026-003", "PMP-2026-004", "PMP-2026-005", "PMP-2026-006"]),
            ("PTK-VLV-004", "GD-TEM-01", "TEM-A1-02", 8, 4250000, "PO-2026-0815", 90, ["VLV-2026-101", "VLV-2026-102", "VLV-2026-103", "VLV-2026-104", "VLV-2026-105", "VLV-2026-106", "VLV-2026-107", "VLV-2026-108"]),
            ("PTK-HSS-005", "GD-TEM-01", "TEM-C1-01", 45, 680000, "PO-2026-0820", 88, None),
            ("PTK-NAV-006", "GD-TEM-01", "TEM-C1-01", 4, 8900000, "PO-2026-0825", 85, ["NAV-2026-501", "NAV-2026-502", "NAV-2026-503", "NAV-2026-504"]),
            ("PTK-RPE-007", "GD-TEM-01", "TEM-C1-01", 10, 6400000, "PO-2026-0830", 80, None),
            ("PTK-SLK-008", "GD-TEM-01", "TEM-A1-02", 4, 18200000, "PO-2026-0601", 140, None),  # Dead stock (>90 hari diam)
        ]
        for sku, w_code, r_code, qty, cost, ref_no, days_ago, serials in hist_inbounds:
            record_stock_movement(
                conn,
                trx_type="INBOUND_PO",
                item_id=item_ids[sku],
                warehouse_id=wh_ids[w_code],
                rack_id=rack_ids[r_code],
                qty_delta=qty,
                unit_cost=cost,
                ref_type="PO",
                ref_no=ref_no,
                user=staff_user,
                serial_numbers=serials,
                notes=f"Penerimaan historis {ref_no}",
                bypass_freeze=True,
                created_at_override=ts_days_ago(days_ago),
            )
            if serials:
                for sn in serials:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO serial_units (item_id, serial_number, qr_payload, warehouse_id, rack_id, status, source_po_no)
                        VALUES (?, ?, ?, ?, ?, 'IN_STOCK', ?)
                        """,
                        (item_ids[sku], sn, f"SER:{sn}", wh_ids[w_code], rack_ids[r_code], ref_no),
                    )

        # Outbound historis 3 bulan terakhir (ke nomor lambung kapal PTK & ID proyek)
        hist_outbounds = [
            ("PTK-OIL-001", "GD-TEM-01", "TEM-B1-01", 10, "VESSEL", "TB Patra Tunda 3201", "REQ-VSL-01", 75, None),
            ("PTK-OIL-001", "GD-TEM-01", "TEM-B1-01", 11, "VESSEL", "MT Patra Tanker 04", "REQ-VSL-02", 42, None),
            ("PTK-OIL-001", "GD-TEM-01", "TEM-B1-01", 9, "VESSEL", "AHTS Transko Yudhistira", "REQ-VSL-03", 12, None),  # sisa 10 (<= ROP 12 -> trigger ROP!)
            ("PTK-FLT-002", "GD-TEM-01", "TEM-A1-01", 16, "VESSEL", "TB Patra Tunda 3201", "REQ-VSL-04", 68, None),
            ("PTK-FLT-002", "GD-TEM-01", "TEM-A1-01", 18, "PROJECT", "PRJ-DOCK-2026-01", "REQ-PRJ-01", 34, None),
            ("PTK-FLT-002", "GD-TEM-01", "TEM-A1-01", 14, "VESSEL", "MT Patra Tanker 04", "REQ-VSL-05", 8, None),  # sisa 12 (<= ROP 15 -> trigger ROP!)
            ("PTK-PMP-003", "GD-TEM-01", "TEM-A1-01", 2, "VESSEL", "AHTS Transko Yudhistira", "REQ-VSL-06", 25, ["PMP-2026-001", "PMP-2026-002"]),
            ("PTK-VLV-004", "GD-TEM-01", "TEM-A1-02", 2, "PROJECT", "PRJ-TEM-JETTY-02", "REQ-PRJ-02", 20, ["VLV-2026-101", "VLV-2026-102"]),
            ("PTK-HSS-005", "GD-TEM-01", "TEM-C1-01", 12, "VESSEL", "TB Patra Tunda 3201", "REQ-VSL-07", 30, None),
            ("PTK-HSS-005", "GD-TEM-01", "TEM-C1-01", 8, "VESSEL", "MT Patra Tanker 04", "REQ-VSL-08", 10, None),
            ("PTK-RPE-007", "GD-TEM-01", "TEM-C1-01", 5, "PROJECT", "PRJ-DOCK-2026-01", "REQ-PRJ-03", 15, None),  # sisa 5 (<= ROP 6!)
        ]
        for sku, w_code, r_code, qty, t_type, t_code, ref_no, days_ago, serials in hist_outbounds:
            record_stock_movement(
                conn,
                trx_type="OUTBOUND",
                item_id=item_ids[sku],
                warehouse_id=wh_ids[w_code],
                rack_id=rack_ids[r_code],
                qty_delta=-qty,
                unit_cost=None,
                ref_type="ISSUE",
                ref_no=ref_no,
                user=staff_user,
                target_type=t_type,
                target_code=t_code,
                serial_numbers=serials,
                notes=f"Pemakaian operasional {t_code}",
                bypass_freeze=True,
                created_at_override=ts_days_ago(days_ago),
            )
            if serials:
                for sn in serials:
                    conn.execute(
                        "UPDATE serial_units SET status = 'ISSUED', assigned_target = ? WHERE serial_number = ?",
                        (t_code, sn),
                    )

        # 7. Contoh Mutasi In Transit (siap dikonfirmasi Received di UAT)
        record_stock_movement(
            conn,
            trx_type="TRANSFER_OUT",
            item_id=item_ids["PTK-HSS-005"],
            warehouse_id=wh_ids["GD-TEM-01"],
            rack_id=rack_ids["TEM-C1-01"],
            qty_delta=-5,
            unit_cost=None,
            ref_type="TRANSFER",
            ref_no="MUT-20261128-001",
            user=wh_user,
            target_type="WAREHOUSE",
            target_code="GD-TEM-02",
            notes="Kirim stok keselamatan ke Gudang Dermaga",
            bypass_freeze=True,
            created_at_override=ts_days_ago(2),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO stock_transfers (
                transfer_no, item_id, from_warehouse_id, from_rack_id,
                to_warehouse_id, to_rack_id, qty, status, notes, shipped_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'IN_TRANSIT', ?, ?)
            """,
            (
                "MUT-20261128-001", item_ids["PTK-HSS-005"],
                wh_ids["GD-TEM-01"], rack_ids["TEM-C1-01"],
                wh_ids["GD-TEM-02"], rack_ids["TEM-T1-01"],
                5, "Pengiriman stok life jacket ke Dermaga Nusantara II", wh_user["id"],
            ),
        )

        # 8. Contoh PR & PO siap uji UAT (PO berstatus SENT siap Inbound di Gudang, dan PR berstatus PENDING_WH siap di-approve)
        cur_pr1 = conn.execute(
            """
            INSERT INTO purchase_requisitions (
                pr_no, warehouse_id, requested_by, priority, justification,
                status, wh_approved_by, wh_approved_at, mgr_approved_by, mgr_approved_at
            ) VALUES ('PR-20261125-001', ?, ?, 'DOCKING', 'Persiapan pelumas & filter docking TB Patra Tunda 3201',
                      'PO_ISSUED', ?, datetime('now','-4 days'), ?, datetime('now','-3 days'))
            """,
            (wh_ids["GD-TEM-01"], staff_user["id"], wh_user["id"], mgr_user["id"]),
        )
        pr1_id = cur_pr1.lastrowid
        conn.execute(
            "INSERT INTO pr_items (pr_id, item_id, qty_requested, est_unit_price) VALUES (?, ?, 10, 7950000)",
            (pr1_id, item_ids["PTK-OIL-001"]),
        )
        conn.execute(
            "INSERT INTO pr_items (pr_id, item_id, qty_requested, est_unit_price) VALUES (?, ?, 20, 930000)",
            (pr1_id, item_ids["PTK-FLT-002"]),
        )
        conn.execute(
            "INSERT INTO vendor_quotes (pr_id, vendor_id, total_price, lead_time_days, warranty_months, payment_terms, is_selected) VALUES (?, ?, 98100000, 4, 12, 'NET 30', 1)",
            (pr1_id, vendor_ids["VND-002"]),
        )
        conn.execute(
            "INSERT INTO vendor_quotes (pr_id, vendor_id, total_price, lead_time_days, warranty_months, payment_terms, is_selected) VALUES (?, ?, 101500000, 6, 6, 'NET 14', 0)",
            (pr1_id, vendor_ids["VND-001"]),
        )
        exp_date = (now + timedelta(days=3)).strftime("%Y-%m-%d")
        cur_po1 = conn.execute(
            """
            INSERT INTO purchase_orders (
                po_no, pr_id, vendor_id, warehouse_id, total_amount,
                expected_delivery_date, status, email_sent_at, email_sent_to, created_by
            ) VALUES ('PO-20261127-001', ?, ?, ?, 98100000, ?, 'SENT', datetime('now','-2 days'), 'order@patralube.co.id', ?)
            """,
            (pr1_id, vendor_ids["VND-002"], wh_ids["GD-TEM-01"], exp_date, user_ids["PROCUREMENT"]),
        )
        po1_id = cur_po1.lastrowid
        conn.execute(
            "INSERT INTO po_items (po_id, item_id, qty_ordered, qty_received, unit_price) VALUES (?, ?, 10, 0, 7950000)",
            (po1_id, item_ids["PTK-OIL-001"]),
        )
        conn.execute(
            "INSERT INTO po_items (po_id, item_id, qty_ordered, qty_received, unit_price) VALUES (?, ?, 20, 0, 930000)",
            (po1_id, item_ids["PTK-FLT-002"]),
        )

        # PR kedua menunggu persetujuan Kepala Gudang
        cur_pr2 = conn.execute(
            """
            INSERT INTO purchase_requisitions (
                pr_no, warehouse_id, requested_by, priority, justification, status
            ) VALUES ('PR-20261129-002', ?, ?, 'URGENT', 'Restock pompa bahan bakar & tali tambat dibawah ROP', 'PENDING_WH')
            """,
            (wh_ids["GD-TEM-01"], staff_user["id"]),
        )
        pr2_id = cur_pr2.lastrowid
        conn.execute(
            "INSERT INTO pr_items (pr_id, item_id, qty_requested, est_unit_price) VALUES (?, ?, 2, 14500000)",
            (pr2_id, item_ids["PTK-PMP-003"]),
        )
        conn.execute(
            "INSERT INTO pr_items (pr_id, item_id, qty_requested, est_unit_price) VALUES (?, ?, 4, 6400000)",
            (pr2_id, item_ids["PTK-RPE-007"]),
        )

        # 9. Jadwal Docking Kapal PTK (untuk Modul 2.6 Prediksi Docking)
        dock_start = (now + timedelta(days=10)).strftime("%Y-%m-%d")
        dock_end = (now + timedelta(days=28)).strftime("%Y-%m-%d")
        conn.execute(
            """
            INSERT INTO docking_schedules (vessel_code, vessel_name, dock_start, dock_end, demand_multiplier, notes)
            VALUES ('TB-3201', 'TB Patra Tunda 3201', ?, ?, 1.55, 'Annual Docking & Overhaul Mesin Utama di Galangan Semarang')
            """,
            (dock_start, dock_end),
        )
        conn.execute(
            """
            INSERT INTO docking_schedules (vessel_code, vessel_name, dock_start, dock_end, demand_multiplier, notes)
            VALUES ('MT-04', 'MT Patra Tanker 04', ?, ?, 1.40, 'Intermediate Survey & Perawatan Sistem Katup')
            """,
            ((now + timedelta(days=25)).strftime("%Y-%m-%d"), (now + timedelta(days=40)).strftime("%Y-%m-%d")),
        )
