from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_nuaver.db"
    monkeypatch.setenv("NUAVER_DB_PATH", str(db_file))
    import app.config as cfg
    import app.database as db

    monkeypatch.setattr(cfg, "DB_PATH", db_file)
    monkeypatch.setattr(db, "DB_PATH", db_file)
    init_db(db_file)

    with TestClient(app) as c:
        yield c


def test_seed_data_and_html_pages(client: TestClient):
    # Verify pages load
    assert client.get("/").status_code == 200
    assert client.get("/pos").status_code == 200
    assert client.get("/t/table-1").status_code == 200

    # Verify 8 tables initially available
    tables_res = client.get("/api/tables")
    assert tables_res.status_code == 200
    tables = tables_res.json()["tables"]
    assert len(tables) == 8
    assert all(t["status"] == "available" and t["status_label"] == "ว่าง" for t in tables)

    # Verify default 11 menu items & prices
    menu_res = client.get("/api/menu").json()
    items_by_name = {it["name"]: it for it in menu_res["items"]}
    expected_prices = {
        "ตำไทย": 45,
        "ตำปูปลาร้า": 45,
        "ตำซั่ว": 45,
        "ตำแตง": 45,
        "ตำข้าวโพด": 60,
        "ตำข้าวโพดไข่เค็ม": 70,
        "ตำปูม้า-กุ้งสด": 199,
        "ตำถาด": 199,
        "ไก่ย่าง": 20,
        "ลาบหมู": 79,
        "ข้าวเหนียว": 10,
    }
    for name, price in expected_prices.items():
        assert name in items_by_name
        assert items_by_name[name]["price"] == price


def test_full_end_to_end_qr_order_to_pos_payment_receipt_and_dashboard(client: TestClient):
    # 1. Customer scans QR for Table 3
    ctx = client.get("/api/customer/table/table-3").json()
    assert ctx["table"]["name"] == "โต๊ะ 3"

    items_by_name = {it["name"]: it for it in ctx["menu"]["items"]}
    somtum_thai = items_by_name["ตำไทย"]
    sticky_rice = items_by_name["ข้าวเหนียว"]

    # Find add-ons on ตำไทย: ไข่เค็ม (+15), กุ้งสด (+80), เผ็ดน้อย (+0)
    addons_map = {}
    for grp in somtum_thai["addon_groups"]:
        for ad in grp["addons"]:
            addons_map[ad["name"]] = ad

    # 2. Customer submits order
    order_res = client.post(
        "/api/customer/orders",
        json={
            "table_token": "table-3",
            "customer_note": "ขอผักสดเพิ่ม",
            "items": [
                {
                    "menu_item_id": somtum_thai["id"],
                    "quantity": 2,
                    "addon_ids": [
                        addons_map["ไข่เค็ม"]["id"],
                        addons_map["กุ้งสด"]["id"],
                        addons_map["เผ็ดน้อย"]["id"],
                    ],
                    "note": "ไม่ใส่ผงชูรส",
                },
                {
                    "menu_item_id": sticky_rice["id"],
                    "quantity": 2,
                    "addon_ids": [],
                    "note": "",
                },
            ],
        },
    )
    assert order_res.status_code == 201
    order = order_res.json()
    # (45 + 15 + 80) * 2 + (10 * 2) = 280 + 20 = 300
    assert order["total_amount"] == 300.0
    assert order["status"] == "pending"
    assert order["payment_status"] == "unpaid"

    # 3. POS sees Table 3 status as "has_order"
    tables = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables[3]["status"] == "has_order"
    assert tables[3]["unpaid_total"] == 300.0

    # 4. POS searches order by note & item name
    search_hit = client.get("/api/orders", params={"search": "ไม่ใส่ผงชูรส"}).json()["orders"]
    assert len(search_hit) == 1
    assert search_hit[0]["id"] == order["id"]

    # 5. POS transitions order: pending -> cooking -> served
    r_cook = client.patch(f"/api/orders/{order['id']}/status", json={"status": "cooking"})
    assert r_cook.status_code == 200
    tables = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables[3]["status"] == "cooking"

    r_served = client.patch(f"/api/orders/{order['id']}/status", json={"status": "served"})
    assert r_served.status_code == 200
    tables = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables[3]["status"] == "awaiting_payment"

    # Dashboard before payment shows 1 unpaid order
    dash_before = client.get("/api/dashboard").json()
    assert dash_before["summary"]["unpaid_orders_count"] == 1
    assert dash_before["summary"]["today_sales"] == 0.0

    # 6. Process Cash Payment (500 THB -> 200 THB change)
    pay_res = client.post(
        "/api/payments",
        json={
            "table_id": tables[3]["id"],
            "order_ids": [order["id"]],
            "method": "cash",
            "received_amount": 500,
            "note": "จ่ายเงินสด",
        },
    )
    assert pay_res.status_code == 201
    pay_data = pay_res.json()
    assert pay_data["table_status"] == "available"
    assert pay_data["receipt"]["total_amount"] == 300.0
    assert pay_data["receipt"]["change_amount"] == 200.0
    assert pay_data["receipt"]["method_label"] == "เงินสด"

    # 7. Table 3 is back to available
    tables_after = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables_after[3]["status"] == "available"
    assert tables_after[3]["unpaid_total"] == 0.0

    # 8. Receipt HTML & API work
    receipt_api = client.get(f"/api/payments/{pay_data['payment_id']}/receipt")
    assert receipt_api.status_code == 200
    assert receipt_api.json()["store_name"] == "นัวร์เวอร์ ยางเอน"
    assert client.get(f"/receipt/{pay_data['payment_id']}").status_code == 200

    # 9. Dashboard & Menu Sales Report reflect paid sales
    dash_after = client.get("/api/dashboard").json()
    assert dash_after["summary"]["today_sales"] == 300.0
    assert dash_after["summary"]["range_sales"] == 300.0
    assert dash_after["summary"]["paid_orders_count"] == 1
    assert dash_after["summary"]["unpaid_orders_count"] == 0
    assert dash_after["summary"]["items_sold_count"] == 4

    menu_sales = {m["menu_item_name"]: m for m in dash_after["menu_sales"]}
    assert menu_sales["ตำไทย"]["quantity_sold"] == 2
    assert menu_sales["ตำไทย"]["revenue"] == 280.0
    assert menu_sales["ข้าวเหนียว"]["quantity_sold"] == 2
    assert menu_sales["ข้าวเหนียว"]["revenue"] == 20.0


def test_combined_table_checkout_cancellation_and_dynamic_addons(client: TestClient):
    # Create two orders for Table 5 and combine into 1 transfer payment
    menu = client.get("/api/menu").json()
    items_by_name = {it["name"]: it for it in menu["items"]}
    larb = items_by_name["ลาบหมู"]
    rice = items_by_name["ข้าวเหนียว"]

    o1 = client.post(
        "/api/customer/orders",
        json={"table_token": "table-5", "items": [{"menu_item_id": larb["id"], "quantity": 1}]},
    ).json()
    o2 = client.post(
        "/api/customer/orders",
        json={"table_token": "table-5", "items": [{"menu_item_id": rice["id"], "quantity": 2}]},
    ).json()

    tables = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables[5]["active_order_count"] == 2
    assert tables[5]["unpaid_total"] == 99.0  # 79 + 20

    # Insufficient cash rejected
    bad_pay = client.post(
        "/api/payments",
        json={"table_id": tables[5]["id"], "method": "cash", "received_amount": 50},
    )
    assert bad_pay.status_code == 400

    # Combined table payment via transfer
    ok_pay = client.post(
        "/api/payments",
        json={"table_id": tables[5]["id"], "method": "transfer"},
    )
    assert ok_pay.status_code == 201
    receipt = ok_pay.json()["receipt"]
    assert receipt["total_amount"] == 99.0
    assert len(receipt["order_numbers"]) == 2
    assert ok_pay.json()["table_status"] == "available"

    # Cannot cancel a paid order
    cancel_paid = client.patch(f"/api/orders/{o1['id']}/status", json={"status": "cancelled"})
    assert cancel_paid.status_code == 400

    # Cancel an unpaid order returns table to available
    o3 = client.post(
        "/api/customer/orders",
        json={"table_token": "table-6", "items": [{"menu_item_id": rice["id"], "quantity": 1}]},
    ).json()
    assert client.patch(f"/api/orders/{o3['id']}/status", json={"status": "cancelled"}).status_code == 200
    tables_after_cancel = {t["table_number"]: t for t in client.get("/api/tables").json()["tables"]}
    assert tables_after_cancel[6]["status"] == "available"

    # Dynamically add a new add-on to existing group and use it in an order
    toppings_group = next(g for g in menu["addon_groups"] if "ท็อปปิ้ง" in g["name"])
    new_ad = client.post(
        "/api/menu/addons",
        json={"group_id": toppings_group["id"], "name": "หมูยออุบล", "price": 25},
    )
    assert new_ad.status_code == 201
    addon_id = new_ad.json()["id"]

    somtum = items_by_name["ตำปูปลาร้า"]
    o4 = client.post(
        "/api/customer/orders",
        json={
            "table_token": "table-7",
            "items": [{"menu_item_id": somtum["id"], "quantity": 1, "addon_ids": [addon_id]}],
        },
    )
    assert o4.status_code == 201
    assert o4.json()["total_amount"] == 70.0  # 45 + 25

    # Verify QR SVG endpoint works
    qr_res = client.get(f"/api/tables/{tables[5]['id']}/qr.svg")
    assert qr_res.status_code == 200
    assert "svg" in qr_res.headers["content-type"]


def test_health_and_forwarded_proxy_headers(client: TestClient):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    info = client.get(
        "/api/server-info",
        headers={
            "x-forwarded-proto": "https",
            "x-forwarded-host": "nuaver-demo.onrender.com",
        },
    )
    assert info.status_code == 200
    assert info.json()["base_url"] == "https://nuaver-demo.onrender.com"
