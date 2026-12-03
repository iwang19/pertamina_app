PRAGMA foreign_keys = ON;

-- =========================================================
-- MODUL 2.1: PENGGUNA, PERAN, RBAC & AUDIT TRAIL
-- =========================================================
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module TEXT NOT NULL,
    action TEXT NOT NULL,
    label TEXT NOT NULL,
    UNIQUE(module, action)
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id INTEGER NOT NULL,
    permission_id INTEGER NOT NULL,
    allowed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    PRIMARY KEY (role_id, permission_id),
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
    FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role_id INTEGER NOT NULL,
    unit_kerja TEXT NOT NULL DEFAULT 'Operasional Tanjung Emas',
    is_active INTEGER NOT NULL DEFAULT 1,
    activation_token TEXT,
    reset_token TEXT,
    reset_expires_at TEXT,
    last_login_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (role_id) REFERENCES roles(id)
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    user_name TEXT NOT NULL,
    role_code TEXT NOT NULL,
    module TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- =========================================================
-- MODUL 2.3: MASTER GUDANG, BLOK, RAK & BARANG
-- =========================================================
CREATE TABLE IF NOT EXISTS warehouses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    location TEXT NOT NULL,
    is_pilot INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS warehouse_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    warehouse_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    category_focus TEXT NOT NULL DEFAULT 'Umum',
    UNIQUE(warehouse_id, code),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS racks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    block_id INTEGER NOT NULL,
    code TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    capacity_units INTEGER NOT NULL DEFAULT 500,
    qr_payload TEXT UNIQUE NOT NULL,
    FOREIGN KEY (block_id) REFERENCES warehouse_blocks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit TEXT NOT NULL,
    is_serialized INTEGER NOT NULL DEFAULT 0,
    rop_qty REAL NOT NULL DEFAULT 10,
    safety_stock REAL NOT NULL DEFAULT 5,
    lead_time_days INTEGER NOT NULL DEFAULT 7,
    docking_sensitivity REAL NOT NULL DEFAULT 1.35,
    standard_price REAL NOT NULL DEFAULT 0,
    avg_cost REAL NOT NULL DEFAULT 0,
    qr_payload TEXT UNIQUE NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS stock_balances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    warehouse_id INTEGER NOT NULL,
    rack_id INTEGER NOT NULL,
    qty REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE(item_id, warehouse_id, rack_id),
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (rack_id) REFERENCES racks(id)
);

CREATE TABLE IF NOT EXISTS fifo_layers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    warehouse_id INTEGER NOT NULL,
    rack_id INTEGER NOT NULL,
    source_ref TEXT NOT NULL,
    received_at TEXT NOT NULL,
    unit_cost REAL NOT NULL,
    qty_initial REAL NOT NULL,
    qty_remaining REAL NOT NULL,
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (rack_id) REFERENCES racks(id)
);

CREATE TABLE IF NOT EXISTS serial_units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    serial_number TEXT UNIQUE NOT NULL,
    qr_payload TEXT UNIQUE NOT NULL,
    warehouse_id INTEGER,
    rack_id INTEGER,
    status TEXT NOT NULL DEFAULT 'IN_STOCK', -- IN_STOCK, IN_TRANSIT, ISSUED
    source_po_no TEXT,
    assigned_target TEXT, -- Nomor lambung kapal atau ID proyek
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (rack_id) REFERENCES racks(id)
);

CREATE TABLE IF NOT EXISTS stock_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trx_no TEXT UNIQUE NOT NULL,
    trx_type TEXT NOT NULL, -- INBOUND_PO, OUTBOUND, TRANSFER_OUT, TRANSFER_IN, OPNAME_ADJ
    item_id INTEGER NOT NULL,
    warehouse_id INTEGER NOT NULL,
    rack_id INTEGER NOT NULL,
    qty_in REAL NOT NULL DEFAULT 0,
    qty_out REAL NOT NULL DEFAULT 0,
    balance_before REAL NOT NULL,
    balance_after REAL NOT NULL,
    unit_cost REAL NOT NULL DEFAULT 0,
    total_cost REAL NOT NULL DEFAULT 0,
    ref_type TEXT NOT NULL,
    ref_no TEXT NOT NULL,
    target_type TEXT, -- VESSEL, PROJECT, WAREHOUSE
    target_code TEXT, -- Nomor lambung / ID proyek
    serial_numbers TEXT,
    notes TEXT,
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (rack_id) REFERENCES racks(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS stock_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transfer_no TEXT UNIQUE NOT NULL,
    item_id INTEGER NOT NULL,
    from_warehouse_id INTEGER NOT NULL,
    from_rack_id INTEGER NOT NULL,
    to_warehouse_id INTEGER NOT NULL,
    to_rack_id INTEGER NOT NULL,
    qty REAL NOT NULL,
    serial_numbers TEXT,
    status TEXT NOT NULL DEFAULT 'IN_TRANSIT', -- IN_TRANSIT, RECEIVED
    notes TEXT,
    shipped_by INTEGER NOT NULL,
    shipped_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    received_by INTEGER,
    received_at TEXT,
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (from_warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (from_rack_id) REFERENCES racks(id),
    FOREIGN KEY (to_warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (to_rack_id) REFERENCES racks(id),
    FOREIGN KEY (shipped_by) REFERENCES users(id),
    FOREIGN KEY (received_by) REFERENCES users(id)
);

-- =========================================================
-- MODUL 2.2: PENGADAAN DAN VENDOR
-- =========================================================
CREATE TABLE IF NOT EXISTS vendors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    email_verified INTEGER NOT NULL DEFAULT 0,
    phone TEXT NOT NULL,
    address TEXT NOT NULL,
    category TEXT NOT NULL,
    rating REAL NOT NULL DEFAULT 4.5,
    on_time_rate REAL NOT NULL DEFAULT 95.0,
    quality_rate REAL NOT NULL DEFAULT 98.0,
    total_deliveries INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS purchase_requisitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pr_no TEXT UNIQUE NOT NULL,
    warehouse_id INTEGER NOT NULL,
    requested_by INTEGER NOT NULL,
    priority TEXT NOT NULL DEFAULT 'NORMAL', -- NORMAL, URGENT, DOCKING
    justification TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_WH', -- PENDING_WH, APPROVED_WH, APPROVED_MGR, REJECTED, PO_ISSUED
    wh_approved_by INTEGER,
    wh_approved_at TEXT,
    mgr_approved_by INTEGER,
    mgr_approved_at TEXT,
    rejection_reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (requested_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS pr_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pr_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    qty_requested REAL NOT NULL,
    est_unit_price REAL NOT NULL,
    notes TEXT,
    FOREIGN KEY (pr_id) REFERENCES purchase_requisitions(id) ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES items(id)
);

CREATE TABLE IF NOT EXISTS vendor_quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pr_id INTEGER NOT NULL,
    vendor_id INTEGER NOT NULL,
    total_price REAL NOT NULL,
    lead_time_days INTEGER NOT NULL,
    warranty_months INTEGER NOT NULL DEFAULT 6,
    payment_terms TEXT NOT NULL DEFAULT 'NET 30',
    notes TEXT,
    is_selected INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (pr_id) REFERENCES purchase_requisitions(id) ON DELETE CASCADE,
    FOREIGN KEY (vendor_id) REFERENCES vendors(id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_no TEXT UNIQUE NOT NULL,
    pr_id INTEGER NOT NULL,
    vendor_id INTEGER NOT NULL,
    warehouse_id INTEGER NOT NULL,
    total_amount REAL NOT NULL,
    expected_delivery_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'DRAFT', -- DRAFT, SENT, PARTIAL, RECEIVED
    email_sent_at TEXT,
    email_sent_to TEXT,
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (pr_id) REFERENCES purchase_requisitions(id),
    FOREIGN KEY (vendor_id) REFERENCES vendors(id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS po_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    qty_ordered REAL NOT NULL,
    qty_received REAL NOT NULL DEFAULT 0,
    unit_price REAL NOT NULL,
    FOREIGN KEY (po_id) REFERENCES purchase_orders(id) ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES items(id)
);

-- =========================================================
-- MODUL 2.4: STOCK OPNAME
-- =========================================================
CREATE TABLE IF NOT EXISTS stock_opnames (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opname_no TEXT UNIQUE NOT NULL,
    warehouse_id INTEGER NOT NULL,
    block_id INTEGER, -- NULL berarti seluruh gudang
    scope_label TEXT NOT NULL,
    scheduled_date TEXT NOT NULL,
    freeze_until TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'IN_PROGRESS', -- IN_PROGRESS (freeze + blind count), REVIEW (variance & alasan), APPROVED, REJECTED
    created_by INTEGER NOT NULL,
    submitted_by INTEGER,
    submitted_at TEXT,
    approved_by INTEGER,
    approved_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses(id),
    FOREIGN KEY (block_id) REFERENCES warehouse_blocks(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS stock_opname_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opname_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    rack_id INTEGER NOT NULL,
    system_qty REAL NOT NULL,
    counted_qty REAL,
    variance REAL,
    adjustment_reason TEXT,
    FOREIGN KEY (opname_id) REFERENCES stock_opnames(id) ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (rack_id) REFERENCES racks(id)
);

-- =========================================================
-- MODUL 2.6: PERINGATAN ROP, EMAIL OUTBOX & JADWAL DOCKING
-- =========================================================
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL, -- ROP_ALERT, PR_APPROVAL, OPNAME_APPROVAL, TRANSFER_IN
    severity TEXT NOT NULL DEFAULT 'WARNING', -- INFO, WARNING, CRITICAL
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    ref_url TEXT,
    target_role TEXT, -- NULL untuk semua
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS email_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attachment_name TEXT,
    category TEXT NOT NULL, -- PO_DISPATCH, ROP_ALERT, ACCOUNT_ACTIVATION, PASSWORD_RESET
    status TEXT NOT NULL DEFAULT 'SENT_VERIFIED',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS docking_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vessel_code TEXT NOT NULL,
    vessel_name TEXT NOT NULL,
    dock_start TEXT NOT NULL,
    dock_end TEXT NOT NULL,
    demand_multiplier REAL NOT NULL DEFAULT 1.45,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_ledger_item_date ON stock_ledger(item_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ledger_wh ON stock_ledger(warehouse_id, trx_type);
CREATE INDEX IF NOT EXISTS idx_fifo_item ON fifo_layers(item_id, warehouse_id, qty_remaining);
CREATE INDEX IF NOT EXISTS idx_audit_module ON audit_logs(module, created_at);
