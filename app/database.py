from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH, now_th_str

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_number INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL,
    qr_token TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL DEFAULT 4,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'has_order', 'cooking', 'awaiting_payment')),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL CHECK (price >= 0),
    price_prefix TEXT NOT NULL DEFAULT '',
    image_emoji TEXT NOT NULL DEFAULT '🍽️',
    is_available INTEGER NOT NULL DEFAULT 1,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS addon_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    selection_type TEXT NOT NULL DEFAULT 'multiple'
        CHECK (selection_type IN ('single', 'multiple')),
    is_required INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS addons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES addon_groups(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    price REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
    is_available INTEGER NOT NULL DEFAULT 1,
    is_active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS menu_item_addon_groups (
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id) ON DELETE CASCADE,
    addon_group_id INTEGER NOT NULL REFERENCES addon_groups(id) ON DELETE CASCADE,
    PRIMARY KEY (menu_item_id, addon_group_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_number TEXT NOT NULL UNIQUE,
    table_id INTEGER NOT NULL REFERENCES tables(id) ON DELETE RESTRICT,
    amount REAL NOT NULL CHECK (amount >= 0),
    method TEXT NOT NULL CHECK (method IN ('cash', 'transfer')),
    received_amount REAL,
    change_amount REAL NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    paid_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT NOT NULL UNIQUE,
    table_id INTEGER NOT NULL REFERENCES tables(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'cooking', 'served', 'cancelled')),
    payment_status TEXT NOT NULL DEFAULT 'unpaid'
        CHECK (payment_status IN ('unpaid', 'paid')),
    payment_id INTEGER REFERENCES payments(id) ON DELETE SET NULL,
    source TEXT NOT NULL DEFAULT 'qr' CHECK (source IN ('qr', 'pos')),
    customer_note TEXT NOT NULL DEFAULT '',
    total_amount REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    paid_at TEXT
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    menu_item_id INTEGER NOT NULL REFERENCES menu_items(id) ON DELETE RESTRICT,
    menu_item_name TEXT NOT NULL,
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    addons_unit_total REAL NOT NULL DEFAULT 0 CHECK (addons_unit_total >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total REAL NOT NULL CHECK (line_total >= 0),
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS order_item_addons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_item_id INTEGER NOT NULL REFERENCES order_items(id) ON DELETE CASCADE,
    addon_id INTEGER NOT NULL REFERENCES addons(id) ON DELETE RESTRICT,
    addon_name TEXT NOT NULL,
    addon_price REAL NOT NULL CHECK (addon_price >= 0)
);

CREATE INDEX IF NOT EXISTS idx_orders_table_id ON orders(table_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_payment_status ON orders(payment_status);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_payments_paid_at ON payments(paid_at);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_menu_item_id ON order_items(menu_item_id);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Create tables if needed and seed initial restaurant data once."""
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _seed_initial_data(conn)


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    now = now_th_str()

    # 1. Seed 8 tables if empty
    table_count = conn.execute("SELECT COUNT(*) FROM tables").fetchone()[0]
    if table_count == 0:
        for num in range(1, 9):
            conn.execute(
                """
                INSERT INTO tables (table_number, name, qr_token, seats, status, updated_at)
                VALUES (?, ?, ?, ?, 'available', ?)
                """,
                (num, f"โต๊ะ {num}", f"table-{num}", 4, now),
            )

    # 2. Seed categories & default menu items if empty
    cat_count = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    if cat_count == 0:
        categories = [
            ("ส้มตำ", 1),
            ("อาหารย่าง & อีสาน", 2),
            ("ข้าว & เครื่องเคียง", 3),
        ]
        cat_ids: dict[str, int] = {}
        for name, sort_order in categories:
            cur = conn.execute(
                "INSERT INTO categories (name, sort_order, is_active) VALUES (?, ?, 1)",
                (name, sort_order),
            )
            cat_ids[name] = int(cur.lastrowid)

        menu_seed = [
            # ส้มตำ
            (cat_ids["ส้มตำ"], "ตำไทย", "เปรี้ยวหวานกลมกล่อม ถั่วลิสงคั่วใหม่ กุ้งแห้ง", 45, "", "🥗", 1),
            (cat_ids["ส้มตำ"], "ตำปูปลาร้า", "ปลาร้าต้มสุกสูตรนัวร์เวอร์ หอมแซ่บนัว", 45, "", "🦀", 2),
            (cat_ids["ส้มตำ"], "ตำซั่ว", "ขนมจีนเส้นนุ่มคลุกเคล้าน้ำปลาร้านัวร์", 45, "", "🍜", 3),
            (cat_ids["ส้มตำ"], "ตำแตง", "แตงกวาสดกรอบ ตำรสจัดจ้าน", 45, "", "🥒", 4),
            (cat_ids["ส้มตำ"], "ตำข้าวโพด", "ข้าวโพดหวานกรอบ คลุกน้ำส้มตำสามรส", 60, "", "🌽", 5),
            (cat_ids["ส้มตำ"], "ตำข้าวโพดไข่เค็ม", "ข้าวโพดหวานมันเข้ากันกับไข่เค็มแดงมัน", 70, "", "🥚", 6),
            (cat_ids["ส้มตำ"], "ตำปูม้า-กุ้งสด", "ปูม้าสดและกุ้งสดเด้งๆ น้ำยำปลาร้าสุดแซ่บ", 199, "", "🦐", 7),
            (cat_ids["ส้มตำ"], "ตำถาด", "ส้มตำถาดใหญ่พร้อมเครื่องเคียงครบชุด", 199, "", "🍲", 8),
            # อาหารอื่น
            (cat_ids["อาหารย่าง & อีสาน"], "ไก่ย่าง", "ไก่ย่างสมุนไพรหนังกรอบ เนื้อนุ่มฉ่ำ", 20, "เริ่มต้น ", "🍗", 1),
            (cat_ids["อาหารย่าง & อีสาน"], "ลาบหมู", "หมูสับรวนสุก หอมข้าวคั่ว พริกป่น ผักชีฝรั่ง", 79, "", "🍖", 2),
            (cat_ids["ข้าว & เครื่องเคียง"], "ข้าวเหนียว", "ข้าวเหนียวนึ่งร้อนๆ นุ่มหนึบ", 10, "", "🍚", 1),
        ]

        item_ids: dict[str, int] = {}
        for cat_id, name, desc, price, prefix, emoji, sort_order in menu_seed:
            cur = conn.execute(
                """
                INSERT INTO menu_items (
                    category_id, name, description, price, price_prefix,
                    image_emoji, is_available, is_active, sort_order, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?)
                """,
                (cat_id, name, desc, price, prefix, emoji, sort_order, now, now),
            )
            item_ids[name] = int(cur.lastrowid)

        # 3. Seed add-on groups & add-ons
        grp_toppings = int(
            conn.execute(
                "INSERT INTO addon_groups (name, selection_type, is_required, sort_order) VALUES (?, 'multiple', 0, 1)",
                ("เพิ่มเครื่อง / ท็อปปิ้ง",),
            ).lastrowid
        )
        toppings = [
            ("ไข่เค็ม", 15, 1),
            ("ไก่ย่าง", 20, 2),
            ("ปูม้า", 80, 3),
            ("กุ้งสด", 80, 4),
        ]
        for t_name, t_price, t_sort in toppings:
            conn.execute(
                "INSERT INTO addons (group_id, name, price, is_available, is_active, sort_order) VALUES (?, ?, ?, 1, 1, ?)",
                (grp_toppings, t_name, t_price, t_sort),
            )

        grp_spice = int(
            conn.execute(
                "INSERT INTO addon_groups (name, selection_type, is_required, sort_order) VALUES (?, 'single', 0, 2)",
                ("ระดับความเผ็ด",),
            ).lastrowid
        )
        spices = [
            ("เผ็ดปกติ", 0, 1),
            ("เผ็ดน้อย", 0, 2),
            ("ไม่ใส่พริก", 0, 3),
            ("เผ็ดมาก", 0, 4),
        ]
        for s_name, s_price, s_sort in spices:
            conn.execute(
                "INSERT INTO addons (group_id, name, price, is_available, is_active, sort_order) VALUES (?, ?, ?, 1, 1, ?)",
                (grp_spice, s_name, s_price, s_sort),
            )

        grp_chicken = int(
            conn.execute(
                "INSERT INTO addon_groups (name, selection_type, is_required, sort_order) VALUES (?, 'single', 0, 3)",
                ("เลือกส่วน / ขนาดไก่ย่าง",),
            ).lastrowid
        )
        chicken_sizes = [
            ("ไม้มาตรฐาน (20.-)", 0, 1),
            ("น่องติดสะโพก (+25.-)", 25, 2),
            ("ครึ่งตัว (+70.-)", 70, 3),
            ("ทั้งตัว (+150.-)", 150, 4),
        ]
        for c_name, c_price, c_sort in chicken_sizes:
            conn.execute(
                "INSERT INTO addons (group_id, name, price, is_available, is_active, sort_order) VALUES (?, ?, ?, 1, 1, ?)",
                (grp_chicken, c_name, c_price, c_sort),
            )

        somtum_names = [
            "ตำไทย", "ตำปูปลาร้า", "ตำซั่ว", "ตำแตง",
            "ตำข้าวโพด", "ตำข้าวโพดไข่เค็ม", "ตำปูม้า-กุ้งสด", "ตำถาด",
        ]
        for s_name in somtum_names:
            mid = item_ids[s_name]
            conn.execute(
                "INSERT INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
                (mid, grp_toppings),
            )
            conn.execute(
                "INSERT INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
                (mid, grp_spice),
            )

        conn.execute(
            "INSERT INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
            (item_ids["ลาบหมู"], grp_spice),
        )
        conn.execute(
            "INSERT INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
            (item_ids["ไก่ย่าง"], grp_chicken),
        )
