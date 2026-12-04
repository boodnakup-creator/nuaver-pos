from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import HTTPException

from app.config import STORE_ADDRESS, STORE_NAME, STORE_SUBTITLE, now_th, now_th_str, today_th_str
from app.schemas import (
    AddonCreate,
    AddonGroupCreate,
    AddonUpdate,
    CategoryCreate,
    MenuItemCreate,
    MenuItemUpdate,
    OrderItemCreate,
    PaymentCreate,
)

TABLE_STATUS_LABELS = {
    "available": "ว่าง",
    "has_order": "มีออเดอร์",
    "cooking": "กำลังทำอาหาร",
    "awaiting_payment": "รอชำระเงิน",
}

ORDER_STATUS_LABELS = {
    "pending": "รอทำอาหาร",
    "cooking": "กำลังทำอาหาร",
    "served": "เสิร์ฟแล้ว",
    "cancelled": "ยกเลิก",
}

PAYMENT_STATUS_LABELS = {
    "unpaid": "ยังไม่ชำระ",
    "paid": "ชำระแล้ว",
}

PAYMENT_METHOD_LABELS = {
    "cash": "เงินสด",
    "transfer": "โอนเงิน / QR Payment",
}


def _next_sequence_code(conn: sqlite3.Connection, table: str, column: str, prefix: str) -> str:
    date_part = now_th().strftime("%Y%m%d")
    full_prefix = f"{prefix}-{date_part}-"
    row = conn.execute(
        f"SELECT {column} FROM {table} WHERE {column} LIKE ? ORDER BY id DESC LIMIT 1",
        (f"{full_prefix}%",),
    ).fetchone()
    if row is None:
        seq = 1
    else:
        last_code = str(row[0])
        try:
            seq = int(last_code.rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    return f"{full_prefix}{seq:04d}"


def sync_table_status(conn: sqlite3.Connection, table_id: int) -> str:
    """Recompute and persist table status from active unpaid orders."""
    rows = conn.execute(
        """
        SELECT status FROM orders
        WHERE table_id = ? AND payment_status = 'unpaid' AND status != 'cancelled'
        """,
        (table_id,),
    ).fetchall()

    statuses = {r["status"] for r in rows}
    if not statuses:
        new_status = "available"
    elif "cooking" in statuses:
        new_status = "cooking"
    elif "pending" in statuses:
        new_status = "has_order"
    else:
        new_status = "awaiting_payment"

    conn.execute(
        "UPDATE tables SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now_th_str(), table_id),
    )
    return new_status


def get_menu_catalog(conn: sqlite3.Connection, include_unavailable: bool = False) -> dict[str, Any]:
    """Return categories, menu items, and attached addon groups/addons."""
    cat_rows = conn.execute(
        "SELECT id, name, sort_order FROM categories WHERE is_active = 1 ORDER BY sort_order, id"
    ).fetchall()

    avail_filter = "" if include_unavailable else "AND m.is_available = 1"
    item_rows = conn.execute(
        f"""
        SELECT m.id, m.category_id, c.name AS category_name, m.name, m.description,
               m.price, m.price_prefix, m.image_emoji, m.is_available, m.sort_order
        FROM menu_items m
        JOIN categories c ON c.id = m.category_id
        WHERE m.is_active = 1 AND c.is_active = 1 {avail_filter}
        ORDER BY c.sort_order, m.sort_order, m.id
        """
    ).fetchall()

    group_rows = conn.execute(
        """
        SELECT id, name, selection_type, is_required, sort_order
        FROM addon_groups
        WHERE is_active = 1
        ORDER BY sort_order, id
        """
    ).fetchall()

    addon_rows = conn.execute(
        """
        SELECT id, group_id, name, price, is_available, sort_order
        FROM addons
        WHERE is_active = 1
        ORDER BY sort_order, id
        """
    ).fetchall()

    link_rows = conn.execute(
        "SELECT menu_item_id, addon_group_id FROM menu_item_addon_groups"
    ).fetchall()

    addons_by_group: dict[int, list[dict[str, Any]]] = {}
    for a in addon_rows:
        if not include_unavailable and not a["is_available"]:
            continue
        addons_by_group.setdefault(a["group_id"], []).append(
            {
                "id": a["id"],
                "group_id": a["group_id"],
                "name": a["name"],
                "price": float(a["price"]),
                "is_available": bool(a["is_available"]),
            }
        )

    groups_by_id: dict[int, dict[str, Any]] = {}
    for g in group_rows:
        groups_by_id[g["id"]] = {
            "id": g["id"],
            "name": g["name"],
            "selection_type": g["selection_type"],
            "is_required": bool(g["is_required"]),
            "addons": addons_by_group.get(g["id"], []),
        }

    group_ids_by_item: dict[int, list[int]] = {}
    for lk in link_rows:
        group_ids_by_item.setdefault(lk["menu_item_id"], []).append(lk["addon_group_id"])

    items = []
    for it in item_rows:
        attached_groups = [
            groups_by_id[gid]
            for gid in group_ids_by_item.get(it["id"], [])
            if gid in groups_by_id and (include_unavailable or groups_by_id[gid]["addons"])
        ]
        items.append(
            {
                "id": it["id"],
                "category_id": it["category_id"],
                "category_name": it["category_name"],
                "name": it["name"],
                "description": it["description"],
                "price": float(it["price"]),
                "price_prefix": it["price_prefix"],
                "image_emoji": it["image_emoji"],
                "is_available": bool(it["is_available"]),
                "addon_groups": attached_groups,
                "addon_group_ids": group_ids_by_item.get(it["id"], []),
            }
        )

    return {
        "categories": [dict(c) for c in cat_rows],
        "items": items,
        "addon_groups": list(groups_by_id.values()),
    }


def _hydrate_orders(conn: sqlite3.Connection, order_rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    if not order_rows:
        return []

    order_ids = [r["id"] for r in order_rows]
    placeholders = ",".join("?" for _ in order_ids)

    item_rows = conn.execute(
        f"""
        SELECT id, order_id, menu_item_id, menu_item_name, unit_price,
               addons_unit_total, quantity, line_total, note
        FROM order_items
        WHERE order_id IN ({placeholders})
        ORDER BY id
        """,
        order_ids,
    ).fetchall()

    item_ids = [r["id"] for r in item_rows]
    addons_by_item: dict[int, list[dict[str, Any]]] = {}
    if item_ids:
        item_placeholders = ",".join("?" for _ in item_ids)
        addon_rows = conn.execute(
            f"""
            SELECT id, order_item_id, addon_id, addon_name, addon_price
            FROM order_item_addons
            WHERE order_item_id IN ({item_placeholders})
            ORDER BY id
            """,
            item_ids,
        ).fetchall()
        for a in addon_rows:
            addons_by_item.setdefault(a["order_item_id"], []).append(
                {
                    "id": a["id"],
                    "addon_id": a["addon_id"],
                    "name": a["addon_name"],
                    "price": float(a["addon_price"]),
                }
            )

    items_by_order: dict[int, list[dict[str, Any]]] = {}
    for it in item_rows:
        items_by_order.setdefault(it["order_id"], []).append(
            {
                "id": it["id"],
                "menu_item_id": it["menu_item_id"],
                "menu_item_name": it["menu_item_name"],
                "unit_price": float(it["unit_price"]),
                "addons_unit_total": float(it["addons_unit_total"]),
                "quantity": it["quantity"],
                "line_total": float(it["line_total"]),
                "note": it["note"],
                "addons": addons_by_item.get(it["id"], []),
            }
        )

    result: list[dict[str, Any]] = []
    for o in order_rows:
        order_items = items_by_order.get(o["id"], [])
        result.append(
            {
                "id": o["id"],
                "order_number": o["order_number"],
                "table_id": o["table_id"],
                "table_number": o["table_number"],
                "table_name": o["table_name"],
                "status": o["status"],
                "status_label": ORDER_STATUS_LABELS.get(o["status"], o["status"]),
                "payment_status": o["payment_status"],
                "payment_status_label": PAYMENT_STATUS_LABELS.get(o["payment_status"], o["payment_status"]),
                "payment_id": o["payment_id"],
                "receipt_number": o["receipt_number"],
                "payment_method": o["payment_method"],
                "payment_method_label": PAYMENT_METHOD_LABELS.get(o["payment_method"], "") if o["payment_method"] else "",
                "source": o["source"],
                "customer_note": o["customer_note"],
                "total_amount": float(o["total_amount"]),
                "item_count": sum(i["quantity"] for i in order_items),
                "created_at": o["created_at"],
                "updated_at": o["updated_at"],
                "paid_at": o["paid_at"],
                "items": order_items,
            }
        )
    return result


def list_orders(
    conn: sqlite3.Connection,
    *,
    table_id: int | None = None,
    status: str | None = None,
    payment_status: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    where = ["1=1"]
    params: list[Any] = []

    if table_id is not None:
        where.append("o.table_id = ?")
        params.append(table_id)
    if status and status != "all":
        where.append("o.status = ?")
        params.append(status)
    if payment_status and payment_status != "all":
        where.append("o.payment_status = ?")
        params.append(payment_status)
    if date_from:
        where.append("substr(o.created_at, 1, 10) >= ?")
        params.append(date_from)
    if date_to:
        where.append("substr(o.created_at, 1, 10) <= ?")
        params.append(date_to)
    if search and search.strip():
        q = f"%{search.strip()}%"
        where.append(
            """
            (
                o.order_number LIKE ?
                OR t.name LIKE ?
                OR o.customer_note LIKE ?
                OR EXISTS (
                    SELECT 1 FROM order_items oi
                    WHERE oi.order_id = o.id
                      AND (oi.menu_item_name LIKE ? OR oi.note LIKE ?)
                )
            )
            """
        )
        params.extend([q, q, q, q, q])

    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT o.*, t.table_number, t.name AS table_name,
               p.receipt_number, p.method AS payment_method
        FROM orders o
        JOIN tables t ON t.id = o.table_id
        LEFT JOIN payments p ON p.id = o.payment_id
        WHERE {' AND '.join(where)}
        ORDER BY o.id DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return _hydrate_orders(conn, rows)


def get_order_by_id(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT o.*, t.table_number, t.name AS table_name,
               p.receipt_number, p.method AS payment_method
        FROM orders o
        JOIN tables t ON t.id = o.table_id
        LEFT JOIN payments p ON p.id = o.payment_id
        WHERE o.id = ?
        """,
        (order_id,),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="ไม่พบออเดอร์ที่ระบุ")
    return _hydrate_orders(conn, rows)[0]


def list_tables_with_summary(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    tables = conn.execute(
        "SELECT id, table_number, name, qr_token, seats, status, updated_at FROM tables ORDER BY table_number"
    ).fetchall()

    unpaid_orders = list_orders(conn, payment_status="unpaid")
    orders_by_table: dict[int, list[dict[str, Any]]] = {}
    for o in unpaid_orders:
        if o["status"] != "cancelled":
            orders_by_table.setdefault(o["table_id"], []).append(o)

    out = []
    for t in tables:
        active_orders = orders_by_table.get(t["id"], [])
        unpaid_total = round(sum(o["total_amount"] for o in active_orders), 2)
        out.append(
            {
                "id": t["id"],
                "table_number": t["table_number"],
                "name": t["name"],
                "qr_token": t["qr_token"],
                "seats": t["seats"],
                "status": t["status"],
                "status_label": TABLE_STATUS_LABELS.get(t["status"], t["status"]),
                "active_order_count": len(active_orders),
                "unpaid_total": unpaid_total,
                "active_orders": active_orders,
                "updated_at": t["updated_at"],
            }
        )
    return out


def create_order(
    conn: sqlite3.Connection,
    *,
    table_id: int,
    items: list[OrderItemCreate],
    customer_note: str = "",
    source: str = "qr",
) -> dict[str, Any]:
    table_row = conn.execute("SELECT id, name FROM tables WHERE id = ?", (table_id,)).fetchone()
    if table_row is None:
        raise HTTPException(status_code=404, detail="ไม่พบข้อมูลโต๊ะ")

    now = now_th_str()
    order_number = _next_sequence_code(conn, "orders", "order_number", "NV")

    prepared_items: list[dict[str, Any]] = []
    order_total = 0.0

    for req_item in items:
        menu_row = conn.execute(
            """
            SELECT id, name, price, is_available, is_active
            FROM menu_items
            WHERE id = ?
            """,
            (req_item.menu_item_id,),
        ).fetchone()
        if menu_row is None or not menu_row["is_active"]:
            raise HTTPException(status_code=404, detail=f"ไม่พบรายการอาหาร (ID {req_item.menu_item_id})")
        if not menu_row["is_available"]:
            raise HTTPException(status_code=400, detail=f"เมนู '{menu_row['name']}' หมดชั่วคราว")

        allowed_groups = {
            r["addon_group_id"]
            for r in conn.execute(
                "SELECT addon_group_id FROM menu_item_addon_groups WHERE menu_item_id = ?",
                (req_item.menu_item_id,),
            ).fetchall()
        }

        unique_addon_ids = list(dict.fromkeys(req_item.addon_ids))
        chosen_addons: list[dict[str, Any]] = []
        single_group_counts: dict[int, int] = {}

        if unique_addon_ids:
            placeholders = ",".join("?" for _ in unique_addon_ids)
            addon_rows = conn.execute(
                f"""
                SELECT a.id, a.group_id, a.name, a.price, a.is_available, a.is_active,
                       g.selection_type, g.name AS group_name, g.is_active AS group_active
                FROM addons a
                JOIN addon_groups g ON g.id = a.group_id
                WHERE a.id IN ({placeholders})
                """,
                unique_addon_ids,
            ).fetchall()
            addon_map = {r["id"]: r for r in addon_rows}

            for aid in unique_addon_ids:
                a_row = addon_map.get(aid)
                if a_row is None or not a_row["is_active"] or not a_row["group_active"]:
                    raise HTTPException(status_code=400, detail=f"ไม่พบตัวเลือกเสริม (ID {aid})")
                if not a_row["is_available"]:
                    raise HTTPException(status_code=400, detail=f"ตัวเลือก '{a_row['name']}' หมดชั่วคราว")
                if a_row["group_id"] not in allowed_groups:
                    raise HTTPException(
                        status_code=400,
                        detail=f"ตัวเลือก '{a_row['name']}' ไม่ได้เปิดใช้กับเมนู '{menu_row['name']}'",
                    )
                if a_row["selection_type"] == "single":
                    single_group_counts[a_row["group_id"]] = single_group_counts.get(a_row["group_id"], 0) + 1
                    if single_group_counts[a_row["group_id"]] > 1:
                        raise HTTPException(
                            status_code=400,
                            detail=f"กลุ่ม '{a_row['group_name']}' เลือกได้เพียง 1 รายการ",
                        )
                chosen_addons.append(
                    {
                        "addon_id": a_row["id"],
                        "addon_name": a_row["name"],
                        "addon_price": float(a_row["price"]),
                    }
                )

        unit_price = float(menu_row["price"])
        addons_unit_total = round(sum(a["addon_price"] for a in chosen_addons), 2)
        line_total = round((unit_price + addons_unit_total) * req_item.quantity, 2)
        order_total = round(order_total + line_total, 2)

        prepared_items.append(
            {
                "menu_item_id": menu_row["id"],
                "menu_item_name": menu_row["name"],
                "unit_price": unit_price,
                "addons_unit_total": addons_unit_total,
                "quantity": req_item.quantity,
                "line_total": line_total,
                "note": req_item.note,
                "addons": chosen_addons,
            }
        )

    cur = conn.execute(
        """
        INSERT INTO orders (
            order_number, table_id, status, payment_status, source,
            customer_note, total_amount, created_at, updated_at
        ) VALUES (?, ?, 'pending', 'unpaid', ?, ?, ?, ?, ?)
        """,
        (order_number, table_id, source, customer_note, order_total, now, now),
    )
    order_id = int(cur.lastrowid)

    for it in prepared_items:
        item_cur = conn.execute(
            """
            INSERT INTO order_items (
                order_id, menu_item_id, menu_item_name, unit_price,
                addons_unit_total, quantity, line_total, note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                it["menu_item_id"],
                it["menu_item_name"],
                it["unit_price"],
                it["addons_unit_total"],
                it["quantity"],
                it["line_total"],
                it["note"],
            ),
        )
        order_item_id = int(item_cur.lastrowid)
        for ad in it["addons"]:
            conn.execute(
                """
                INSERT INTO order_item_addons (order_item_id, addon_id, addon_name, addon_price)
                VALUES (?, ?, ?, ?)
                """,
                (order_item_id, ad["addon_id"], ad["addon_name"], ad["addon_price"]),
            )

    sync_table_status(conn, table_id)
    return get_order_by_id(conn, order_id)


def update_order_status(conn: sqlite3.Connection, order_id: int, new_status: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, table_id, status, payment_status FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="ไม่พบออเดอร์ที่ระบุ")

    if row["payment_status"] == "paid" and new_status == "cancelled":
        raise HTTPException(status_code=400, detail="ไม่สามารถยกเลิกออเดอร์ที่ชำระเงินแล้วได้")

    conn.execute(
        "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now_th_str(), order_id),
    )
    sync_table_status(conn, row["table_id"])
    return get_order_by_id(conn, order_id)


def process_payment(conn: sqlite3.Connection, payload: PaymentCreate) -> dict[str, Any]:
    if payload.order_ids:
        placeholders = ",".join("?" for _ in payload.order_ids)
        rows = conn.execute(
            f"SELECT * FROM orders WHERE id IN ({placeholders})",
            payload.order_ids,
        ).fetchall()
        if len(rows) != len(set(payload.order_ids)):
            raise HTTPException(status_code=404, detail="มีออเดอร์บางรายการไม่พบในระบบ")
    elif payload.table_id is not None:
        rows = conn.execute(
            """
            SELECT * FROM orders
            WHERE table_id = ? AND payment_status = 'unpaid' AND status != 'cancelled'
            ORDER BY id
            """,
            (payload.table_id,),
        ).fetchall()
        if not rows:
            raise HTTPException(status_code=400, detail="ไม่มีออเดอร์ที่รอชำระเงินสำหรับโต๊ะนี้")
    else:
        raise HTTPException(status_code=400, detail="กรุณาระบุโต๊ะหรือรายการออเดอร์ที่ต้องการชำระ")

    table_ids = {r["table_id"] for r in rows}
    if len(table_ids) > 1:
        raise HTTPException(status_code=400, detail="ไม่สามารถรวมชำระออเดอร์ข้ามโต๊ะในใบเสร็จเดียวกันได้")
    target_table_id = next(iter(table_ids))

    for r in rows:
        if r["status"] == "cancelled":
            raise HTTPException(status_code=400, detail=f"ออเดอร์ {r['order_number']} ถูกยกเลิกแล้ว")
        if r["payment_status"] == "paid":
            raise HTTPException(status_code=400, detail=f"ออเดอร์ {r['order_number']} ชำระเงินไปแล้ว")

    total_amount = round(sum(float(r["total_amount"]) for r in rows), 2)
    received = payload.received_amount
    if payload.method == "cash":
        if received is None:
            received = total_amount
        if received < total_amount:
            raise HTTPException(status_code=400, detail="ยอดเงินที่รับมาน้อยกว่ายอดที่ต้องชำระ")
        change_amount = round(received - total_amount, 2)
    else:
        received = total_amount
        change_amount = 0.0

    now = now_th_str()
    receipt_number = _next_sequence_code(conn, "payments", "receipt_number", "RC")

    pay_cur = conn.execute(
        """
        INSERT INTO payments (
            receipt_number, table_id, amount, method,
            received_amount, change_amount, note, paid_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            receipt_number,
            target_table_id,
            total_amount,
            payload.method,
            received,
            change_amount,
            payload.note.strip(),
            now,
            now,
        ),
    )
    payment_id = int(pay_cur.lastrowid)

    order_ids = [r["id"] for r in rows]
    placeholders = ",".join("?" for _ in order_ids)
    conn.execute(
        f"""
        UPDATE orders
        SET payment_status = 'paid', payment_id = ?, paid_at = ?, updated_at = ?
        WHERE id IN ({placeholders})
        """,
        [payment_id, now, now, *order_ids],
    )

    new_table_status = sync_table_status(conn, target_table_id)
    receipt = get_receipt_data(conn, payment_id)
    return {
        "payment_id": payment_id,
        "receipt_number": receipt_number,
        "table_id": target_table_id,
        "table_status": new_table_status,
        "table_status_label": TABLE_STATUS_LABELS[new_table_status],
        "receipt": receipt,
    }


def get_receipt_data(conn: sqlite3.Connection, payment_id: int) -> dict[str, Any]:
    pay = conn.execute(
        """
        SELECT p.*, t.table_number, t.name AS table_name
        FROM payments p
        JOIN tables t ON t.id = p.table_id
        WHERE p.id = ?
        """,
        (payment_id,),
    ).fetchone()
    if pay is None:
        raise HTTPException(status_code=404, detail="ไม่พบข้อมูลใบเสร็จ")

    order_rows = conn.execute(
        """
        SELECT o.*, t.table_number, t.name AS table_name,
               p.receipt_number, p.method AS payment_method
        FROM orders o
        JOIN tables t ON t.id = o.table_id
        LEFT JOIN payments p ON p.id = o.payment_id
        WHERE o.payment_id = ?
        ORDER BY o.id
        """,
        (payment_id,),
    ).fetchall()
    orders = _hydrate_orders(conn, order_rows)

    flat_items: list[dict[str, Any]] = []
    for o in orders:
        for it in o["items"]:
            effective_unit_price = round(it["unit_price"] + it["addons_unit_total"], 2)
            flat_items.append(
                {
                    "order_number": o["order_number"],
                    "menu_item_name": it["menu_item_name"],
                    "base_unit_price": it["unit_price"],
                    "addons_unit_total": it["addons_unit_total"],
                    "unit_price": effective_unit_price,
                    "quantity": it["quantity"],
                    "line_total": it["line_total"],
                    "note": it["note"],
                    "addons": it["addons"],
                }
            )

    return {
        "payment_id": pay["id"],
        "receipt_number": pay["receipt_number"],
        "store_name": STORE_NAME,
        "store_subtitle": STORE_SUBTITLE,
        "store_address": STORE_ADDRESS,
        "table_id": pay["table_id"],
        "table_number": pay["table_number"],
        "table_name": pay["table_name"],
        "order_numbers": [o["order_number"] for o in orders],
        "paid_at": pay["paid_at"],
        "method": pay["method"],
        "method_label": PAYMENT_METHOD_LABELS.get(pay["method"], pay["method"]),
        "total_amount": float(pay["amount"]),
        "received_amount": float(pay["received_amount"]) if pay["received_amount"] is not None else float(pay["amount"]),
        "change_amount": float(pay["change_amount"]),
        "note": pay["note"],
        "items": flat_items,
    }


def get_dashboard_report(
    conn: sqlite3.Connection,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    today = today_th_str()
    d_from = date_from or today
    d_to = date_to or today

    today_sales = float(
        conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE substr(paid_at, 1, 10) = ?",
            (today,),
        ).fetchone()[0]
    )
    all_time_sales = float(
        conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments").fetchone()[0]
    )
    range_sales = float(
        conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM payments
            WHERE substr(paid_at, 1, 10) >= ? AND substr(paid_at, 1, 10) <= ?
            """,
            (d_from, d_to),
        ).fetchone()[0]
    )

    order_counts = conn.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE status != 'cancelled') AS total_orders,
            COUNT(*) FILTER (WHERE payment_status = 'paid' AND status != 'cancelled') AS paid_orders,
            COUNT(*) FILTER (WHERE payment_status = 'unpaid' AND status != 'cancelled') AS unpaid_orders_in_range
        FROM orders
        WHERE substr(created_at, 1, 10) >= ? AND substr(created_at, 1, 10) <= ?
        """,
        (d_from, d_to),
    ).fetchone()

    active_unpaid_count = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE payment_status = 'unpaid' AND status != 'cancelled'"
    ).fetchone()[0]

    paid_items_sold = int(
        conn.execute(
            """
            SELECT COALESCE(SUM(oi.quantity), 0)
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE o.payment_status = 'paid'
              AND o.status != 'cancelled'
              AND substr(o.paid_at, 1, 10) >= ?
              AND substr(o.paid_at, 1, 10) <= ?
            """,
            (d_from, d_to),
        ).fetchone()[0]
    )

    # Menu sales report (all active menu items + any archived historical items sold in range)
    menu_sales_rows = conn.execute(
        """
        SELECT
            m.id AS menu_item_id,
            m.name AS menu_item_name,
            c.name AS category_name,
            m.price AS current_price,
            COALESCE(SUM(CASE WHEN o.id IS NOT NULL THEN oi.quantity ELSE 0 END), 0) AS quantity_sold,
            COALESCE(SUM(CASE WHEN o.id IS NOT NULL THEN oi.line_total ELSE 0 END), 0) AS revenue
        FROM menu_items m
        JOIN categories c ON c.id = m.category_id
        LEFT JOIN order_items oi ON oi.menu_item_id = m.id
        LEFT JOIN orders o ON o.id = oi.order_id
            AND o.payment_status = 'paid'
            AND o.status != 'cancelled'
            AND substr(o.paid_at, 1, 10) >= ?
            AND substr(o.paid_at, 1, 10) <= ?
        WHERE m.is_active = 1
        GROUP BY m.id, m.name, c.name, m.price
        ORDER BY quantity_sold DESC, revenue DESC, m.id ASC
        """,
        (d_from, d_to),
    ).fetchall()

    menu_sales = [
        {
            "menu_item_id": r["menu_item_id"],
            "menu_item_name": r["menu_item_name"],
            "category_name": r["category_name"],
            "current_price": float(r["current_price"]),
            "quantity_sold": int(r["quantity_sold"]),
            "revenue": round(float(r["revenue"]), 2),
        }
        for r in menu_sales_rows
    ]
    top_selling = [m for m in menu_sales if m["quantity_sold"] > 0][:5]

    daily_rows = conn.execute(
        """
        SELECT
            substr(paid_at, 1, 10) AS sale_date,
            COUNT(*) AS payment_count,
            COALESCE(SUM(amount), 0) AS total_amount,
            COALESCE(SUM(CASE WHEN method = 'cash' THEN amount ELSE 0 END), 0) AS cash_amount,
            COALESCE(SUM(CASE WHEN method = 'transfer' THEN amount ELSE 0 END), 0) AS transfer_amount
        FROM payments
        WHERE substr(paid_at, 1, 10) >= ? AND substr(paid_at, 1, 10) <= ?
        GROUP BY substr(paid_at, 1, 10)
        ORDER BY sale_date DESC
        """,
        (d_from, d_to),
    ).fetchall()

    daily_sales = [
        {
            "date": r["sale_date"],
            "payment_count": int(r["payment_count"]),
            "total_amount": round(float(r["total_amount"]), 2),
            "cash_amount": round(float(r["cash_amount"]), 2),
            "transfer_amount": round(float(r["transfer_amount"]), 2),
        }
        for r in daily_rows
    ]

    unpaid_orders = [
        o for o in list_orders(conn, payment_status="unpaid", limit=100) if o["status"] != "cancelled"
    ]
    paid_orders = list_orders(
        conn,
        payment_status="paid",
        date_from=d_from,
        date_to=d_to,
        limit=100,
    )

    return {
        "date_from": d_from,
        "date_to": d_to,
        "today": today,
        "summary": {
            "today_sales": round(today_sales, 2),
            "range_sales": round(range_sales, 2),
            "all_time_sales": round(all_time_sales, 2),
            "total_orders": int(order_counts["total_orders"]),
            "paid_orders_count": int(order_counts["paid_orders"]),
            "unpaid_orders_count": int(active_unpaid_count),
            "items_sold_count": paid_items_sold,
        },
        "top_selling": top_selling,
        "menu_sales": menu_sales,
        "daily_sales": daily_sales,
        "unpaid_orders": unpaid_orders,
        "paid_orders": paid_orders,
    }


def create_category(conn: sqlite3.Connection, payload: CategoryCreate) -> dict[str, Any]:
    name = payload.name.strip()
    existing = conn.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
    if existing:
        raise HTTPException(status_code=400, detail="มีหมวดหมู่นี้อยู่แล้ว")
    cur = conn.execute(
        "INSERT INTO categories (name, sort_order, is_active) VALUES (?, ?, 1)",
        (name, payload.sort_order),
    )
    return {"id": int(cur.lastrowid), "name": name, "sort_order": payload.sort_order}


def create_menu_item(conn: sqlite3.Connection, payload: MenuItemCreate) -> dict[str, Any]:
    cat = conn.execute("SELECT id FROM categories WHERE id = ? AND is_active = 1", (payload.category_id,)).fetchone()
    if cat is None:
        raise HTTPException(status_code=404, detail="ไม่พบหมวดหมู่ที่เลือก")

    now = now_th_str()
    cur = conn.execute(
        """
        INSERT INTO menu_items (
            category_id, name, description, price, price_prefix,
            image_emoji, is_available, is_active, sort_order, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 99, ?, ?)
        """,
        (
            payload.category_id,
            payload.name.strip(),
            payload.description.strip(),
            payload.price,
            payload.price_prefix,
            payload.image_emoji.strip() or "🍽️",
            1 if payload.is_available else 0,
            now,
            now,
        ),
    )
    item_id = int(cur.lastrowid)
    for gid in dict.fromkeys(payload.addon_group_ids):
        conn.execute(
            "INSERT OR IGNORE INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
            (item_id, gid),
        )
    return {"id": item_id}


def update_menu_item(conn: sqlite3.Connection, item_id: int, payload: MenuItemUpdate) -> dict[str, Any]:
    existing = conn.execute("SELECT * FROM menu_items WHERE id = ? AND is_active = 1", (item_id,)).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="ไม่พบเมนูที่ระบุ")

    fields: list[str] = []
    values: list[Any] = []
    if payload.category_id is not None:
        fields.append("category_id = ?")
        values.append(payload.category_id)
    if payload.name is not None:
        fields.append("name = ?")
        values.append(payload.name.strip())
    if payload.description is not None:
        fields.append("description = ?")
        values.append(payload.description.strip())
    if payload.price is not None:
        fields.append("price = ?")
        values.append(payload.price)
    if payload.price_prefix is not None:
        fields.append("price_prefix = ?")
        values.append(payload.price_prefix)
    if payload.image_emoji is not None:
        fields.append("image_emoji = ?")
        values.append(payload.image_emoji.strip() or "🍽️")
    if payload.is_available is not None:
        fields.append("is_available = ?")
        values.append(1 if payload.is_available else 0)

    if fields:
        fields.append("updated_at = ?")
        values.append(now_th_str())
        values.append(item_id)
        conn.execute(f"UPDATE menu_items SET {', '.join(fields)} WHERE id = ?", values)

    if payload.addon_group_ids is not None:
        conn.execute("DELETE FROM menu_item_addon_groups WHERE menu_item_id = ?", (item_id,))
        for gid in dict.fromkeys(payload.addon_group_ids):
            conn.execute(
                "INSERT OR IGNORE INTO menu_item_addon_groups (menu_item_id, addon_group_id) VALUES (?, ?)",
                (item_id, gid),
            )

    return {"id": item_id, "updated": True}


def create_addon_group(conn: sqlite3.Connection, payload: AddonGroupCreate) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO addon_groups (name, selection_type, is_required, is_active, sort_order)
        VALUES (?, ?, ?, 1, 99)
        """,
        (payload.name.strip(), payload.selection_type, 1 if payload.is_required else 0),
    )
    return {"id": int(cur.lastrowid), "name": payload.name.strip(), "selection_type": payload.selection_type}


def create_addon(conn: sqlite3.Connection, payload: AddonCreate) -> dict[str, Any]:
    grp = conn.execute("SELECT id FROM addon_groups WHERE id = ? AND is_active = 1", (payload.group_id,)).fetchone()
    if grp is None:
        raise HTTPException(status_code=404, detail="ไม่พบกลุ่ม Add-on ที่ระบุ")
    cur = conn.execute(
        """
        INSERT INTO addons (group_id, name, price, is_available, is_active, sort_order)
        VALUES (?, ?, ?, ?, 1, 99)
        """,
        (payload.group_id, payload.name.strip(), payload.price, 1 if payload.is_available else 0),
    )
    return {"id": int(cur.lastrowid), "group_id": payload.group_id, "name": payload.name.strip(), "price": payload.price}


def update_addon(conn: sqlite3.Connection, addon_id: int, payload: AddonUpdate) -> dict[str, Any]:
    existing = conn.execute("SELECT id FROM addons WHERE id = ? AND is_active = 1", (addon_id,)).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="ไม่พบ Add-on ที่ระบุ")
    fields: list[str] = []
    values: list[Any] = []
    if payload.name is not None:
        fields.append("name = ?")
        values.append(payload.name.strip())
    if payload.price is not None:
        fields.append("price = ?")
        values.append(payload.price)
    if payload.is_available is not None:
        fields.append("is_available = ?")
        values.append(1 if payload.is_available else 0)
    if fields:
        values.append(addon_id)
        conn.execute(f"UPDATE addons SET {', '.join(fields)} WHERE id = ?", values)
    return {"id": addon_id, "updated": True}
