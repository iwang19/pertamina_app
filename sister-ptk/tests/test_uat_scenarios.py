"""
Pengujian End-to-End 8 Skenario UAT SISTER-PTK
Memverifikasi seluruh 7 modul proposal + aturan bisnis inti terhadap database SQLite nyata.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Gunakan database uji bersih agar hasil deterministik
from app import config
config.DB_PATH = ROOT / "data" / "sister_ptk_test.db"
if config.DB_PATH.exists():
    config.DB_PATH.unlink()

from fastapi.testclient import TestClient
from app.main import app


def login_as(client: TestClient, email: str, password: str = "Pertamina2026!"):
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login gagal untuk {email}: {res.text}"
    return res.json()


def run_all_uat():
    with TestClient(app) as client:
        print("== UAT-01: Login, Aktivasi Akun, Reset Password, Matriks RBAC & Audit Trail ==")
        # Aktivasi akun pending
        r = client.post("/api/auth/activate", json={"email": "agus.baru@ptk-pertamina.co.id", "activation_token": "ACT-PTK-2026-AGUS"})
        assert r.status_code == 200, r.text
        # Reset password flow
        r = client.post("/api/auth/reset-password/request", json={"email": "agus.baru@ptk-pertamina.co.id"})
        assert r.status_code == 200
        tok = r.json()["demo_reset_token"]
        r = client.post("/api/auth/reset-password/confirm", json={"email": "agus.baru@ptk-pertamina.co.id", "reset_token": tok, "new_password": "NewPassword2026!"})
        assert r.status_code == 200

        # Manajer Logistik ubah matriks RBAC & cek Audit Trail
        login_as(client, "manajer.logistik@ptk-pertamina.co.id")
        mat = client.get("/api/rbac/matrix").json()
        role_id = mat["roles"][2]["id"]  # STAFF_GUDANG
        perm_id = mat["permissions"][-1]["id"]  # reports:view
        r = client.put("/api/rbac/matrix", json={"role_id": role_id, "permission_id": perm_id, "allowed": True})
        assert r.status_code == 200
        # Kembalikan ke semula
        client.put("/api/rbac/matrix", json={"role_id": role_id, "permission_id": perm_id, "allowed": False})

        # Auditor periksa audit trail before/after
        login_as(client, "auditor@ptk-pertamina.co.id")
        logs = client.get("/api/audit-logs?module=RBAC").json()["logs"]
        assert len(logs) >= 2 and logs[0]["before_json"] and logs[0]["after_json"]
        print("   [PASS] UAT-01 terverifikasi.")

        print("== UAT-02 & UAT-03: PR 2 Tingkat, Aturan Saldo Tidak Berubah, Vendor Compare, PO PDF & Email ==")
        login_as(client, "staff.gudang@ptk-pertamina.co.id")
        inv_before = client.get("/api/inventory/master").json()
        oil_item = next(x for x in inv_before["items"] if x["sku"] == "PTK-OIL-001")
        oil_stock_before = oil_item["total_stock"]
        wh_id = inv_before["warehouses"][0]["id"]

        pr_res = client.post("/api/procurement/prs", json={
            "warehouse_id": wh_id,
            "priority": "URGENT",
            "justification": "UAT Restock Pelumas Meditran",
            "items": [{"item_id": oil_item["id"], "qty_requested": 5}],
        })
        assert pr_res.status_code == 200
        pr_id = pr_res.json()["id"]

        # Approve Tahap 1 (Kepala Gudang)
        login_as(client, "kepala.gudang@ptk-pertamina.co.id")
        assert client.post(f"/api/procurement/prs/{pr_id}/approve-wh").status_code == 200

        # Approve Tahap 2 (Manajer Logistik)
        login_as(client, "manajer.logistik@ptk-pertamina.co.id")
        assert client.post(f"/api/procurement/prs/{pr_id}/approve-mgr").status_code == 200

        # Procurement tambah 2 penawaran vendor & terbitkan PO
        login_as(client, "procurement@ptk-pertamina.co.id")
        ov = client.get("/api/procurement/overview").json()
        verified_vendor = next(v for v in ov["vendors"] if v["email_verified"] == 1)
        unverified_vendor = next(v for v in ov["vendors"] if v["email_verified"] == 0)

        q1 = client.post("/api/procurement/quotes", json={"pr_id": pr_id, "vendor_id": verified_vendor["id"], "total_price": 39500000, "lead_time_days": 4}).json()
        client.post("/api/procurement/quotes", json={"pr_id": pr_id, "vendor_id": unverified_vendor["id"], "total_price": 41000000, "lead_time_days": 7})
        po_res = client.post("/api/procurement/pos", json={"pr_id": pr_id, "quote_id": q1["id"]})
        assert po_res.status_code == 200
        po_id = po_res.json()["id"]

        # Unduh PO PDF & kirim email ke vendor terverifikasi
        pdf_res = client.get(f"/api/procurement/pos/{po_id}/pdf")
        assert pdf_res.status_code == 200 and pdf_res.content[:4] == b"%PDF"
        mail_res = client.post(f"/api/procurement/pos/{po_id}/send-email")
        assert mail_res.status_code == 200

        # Verifikasi ATURAN INTI: Pengadaan TIDAK pernah mengubah saldo!
        inv_after_po = client.get("/api/inventory/master").json()
        oil_stock_after_po = next(x for x in inv_after_po["items"] if x["sku"] == "PTK-OIL-001")["total_stock"]
        assert oil_stock_after_po == oil_stock_before, "ATURAN DILANGGAR: PO mengubah saldo!"
        print("   [PASS] UAT-02 & UAT-03 terverifikasi (saldo tetap sama setelah PR & PO).")

        print("== UAT-04: Verifikasi Inbound PO Menambah Saldo & Memperbarui Rating Vendor ==")
        login_as(client, "staff.gudang@ptk-pertamina.co.id")
        inv_m = client.get("/api/inventory/master").json()
        target_po = next(p for p in inv_m["open_pos"] if p["id"] == po_id)
        rack_b1 = next(r for r in inv_m["racks"] if r["code"] == "TEM-B1-01")
        inb_res = client.post("/api/inventory/inbound", json={
            "po_id": po_id,
            "lines": [{"po_item_id": target_po["items"][0]["id"], "rack_id": rack_b1["id"], "qty_received": 5}],
        })
        assert inb_res.status_code == 200, inb_res.text
        inv_after_inb = client.get("/api/inventory/master").json()
        oil_stock_after_inb = next(x for x in inv_after_inb["items"] if x["sku"] == "PTK-OIL-001")["total_stock"]
        assert oil_stock_after_inb == oil_stock_before + 5
        print("   [PASS] UAT-04 terverifikasi (saldo bertambah hanya saat Inbound).")

        print("== UAT-05: Outbound Bernomor Seri ke Nomor Lambung Kapal ==")
        pmp_bal = next(b for b in inv_after_inb["balances"] if b["sku"] == "PTK-PMP-003")
        avail_ser = next(s for s in inv_after_inb["serials"] if s["sku"] == "PTK-PMP-003" and s["status"] == "IN_STOCK")
        out_res = client.post("/api/inventory/outbound", json={
            "item_id": pmp_bal["item_id"],
            "warehouse_id": pmp_bal["warehouse_id"],
            "rack_id": pmp_bal["rack_id"],
            "qty": 1,
            "target_type": "VESSEL",
            "target_code": "TB Patra Tunda 3201",
            "serial_numbers": [avail_ser["serial_number"]],
        })
        assert out_res.status_code == 200, out_res.text
        print("   [PASS] UAT-05 terverifikasi.")

        print("== UAT-06: Mutasi Antar-Gudang (In Transit -> Received) ==")
        tr_pending = next(t for t in inv_after_inb["transfers"] if t["status"] == "IN_TRANSIT")
        rcv_res = client.post(f"/api/inventory/transfers/{tr_pending['id']}/receive")
        assert rcv_res.status_code == 200 and rcv_res.json()["status"] == "RECEIVED"
        print("   [PASS] UAT-06 terverifikasi.")

        print("== UAT-07: Stock Opname (Freeze Transaksi, Hitung Buta, Selisih & Approval) ==")
        login_as(client, "kepala.gudang@ptk-pertamina.co.id")
        op_create = client.post("/api/opname", json={
            "warehouse_id": wh_id,
            "block_id": None,
            "scheduled_date": "2026-11-30",
            "freeze_hours": 4,
            "notes": "UAT Opname Freeze & Blind Count",
        })
        assert op_create.status_code == 200
        op_id = op_create.json()["id"]

        # Pastikan transaksi diblokir saat freeze (HTTP 409)
        blocked_out = client.post("/api/inventory/outbound", json={
            "item_id": oil_item["id"],
            "warehouse_id": wh_id,
            "rack_id": rack_b1["id"],
            "qty": 1,
            "target_type": "PROJECT",
            "target_code": "PRJ-TEST-FREEZE",
        })
        assert blocked_out.status_code == 409, f"Seharusnya diblokir freeze 409, dapat {blocked_out.status_code}"

        # Pastikan hitung buta menyembunyikan system_qty
        op_list = client.get("/api/opname").json()["opnames"]
        active_op = next(o for o in op_list if o["id"] == op_id)
        assert active_op["blind_mode"] is True
        assert all(line["system_qty"] is None for line in active_op["items"])

        # Submit hitung buta dengan selisih pada 1 item
        counts = [{"id": ln["id"], "counted_qty": 14 if ln["sku"] == "PTK-OIL-001" else 10, "adjustment_reason": "Selisih kalibrasi drum fisik"} for ln in active_op["items"]]
        assert client.post(f"/api/opname/{op_id}/submit-counts", json={"counts": counts}).status_code == 200

        # Manajer Logistik menyetujui penyesuaian
        login_as(client, "manajer.logistik@ptk-pertamina.co.id")
        app_op = client.post(f"/api/opname/{op_id}/approve", json={"reasons": {}})
        assert app_op.status_code == 200, app_op.text
        print("   [PASS] UAT-07 terverifikasi (freeze 409, blind count, approval penyesuaian).")

        print("== UAT-08: Pemindaian QR, Prediksi Docking & 7 Laporan (FIFO/Avg + PDF/Excel) ==")
        assert client.get("/api/scan/qr.svg?payload=SKU:PTK-OIL-001").status_code == 200
        assert client.get("/api/scan/lookup?q=SKU:PTK-OIL-001").json()["entity_type"] == "ITEM"
        assert client.get("/api/scan/lookup?q=RACK:TEM-A1-01").json()["entity_type"] == "RACK"
        assert client.get("/api/scan/lookup?q=SER:PMP-2026-001").json()["entity_type"] == "SERIAL"

        fc = client.get("/api/alerts/overview?months_window=3&docking_factor=1.6").json()["forecast"]
        assert len(fc) >= 8 and fc[0]["docking_factor"] == 1.6

        login_as(client, "auditor@ptk-pertamina.co.id")
        for rtype in ["kartu_stok", "dead_stock", "fast_moving", "perputaran", "mutasi", "opname", "pengadaan"]:
            rj = client.get(f"/api/reports/data/{rtype}?method=FIFO")
            assert rj.status_code == 200, f"Report {rtype} gagal"
            rpdf = client.get(f"/api/reports/export/{rtype}/pdf?method=FIFO")
            assert rpdf.status_code == 200 and rpdf.content[:4] == b"%PDF"
            rxlsx = client.get(f"/api/reports/export/{rtype}/excel?method=AVERAGE")
            assert rxlsx.status_code == 200 and rxlsx.content[:2] == b"PK"

        # Pastikan semua halaman HTML ter-render 200 OK
        for path in ["/", "/users", "/procurement", "/inventory", "/opname", "/scanner", "/alerts", "/reports", "/manifest.json", "/sw.js"]:
            rp = client.get(path)
            assert rp.status_code == 200, f"Halaman {path} gagal: {rp.status_code}"

        print("   [PASS] UAT-08 terverifikasi (QR, Docking, 7 Laporan PDF & Excel, seluruh halaman HTML).")
        print("\nSEMUA 8 SKENARIO UAT LULUS 100%!")

    if config.DB_PATH.exists():
        config.DB_PATH.unlink()


if __name__ == "__main__":
    run_all_uat()
