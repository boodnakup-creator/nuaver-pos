from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app import services
from app.config import STORE_NAME, STORE_SUBTITLE
from app.database import db_session
from app.events import broker
from app.schemas import CustomerOrderCreate

router = APIRouter(prefix="/api/customer", tags=["customer"])


@router.get("/table/{table_token}")
def get_customer_table_context(table_token: str):
    with db_session() as conn:
        table = conn.execute(
            "SELECT id, table_number, name, qr_token, seats, status FROM tables WHERE qr_token = ?",
            (table_token,),
        ).fetchone()
        if table is None:
            raise HTTPException(status_code=404, detail="ไม่พบข้อมูลโต๊ะสำหรับ QR Code นี้")

        menu = services.get_menu_catalog(conn, include_unavailable=False)
        active_orders = [
            o
            for o in services.list_orders(conn, table_id=table["id"], payment_status="unpaid", limit=30)
            if o["status"] != "cancelled"
        ]
        # Return read-only summary of current table orders for the customer
        customer_orders = [
            {
                "id": o["id"],
                "order_number": o["order_number"],
                "status": o["status"],
                "status_label": o["status_label"],
                "total_amount": o["total_amount"],
                "created_at": o["created_at"],
                "customer_note": o["customer_note"],
                "items": o["items"],
            }
            for o in active_orders
        ]
        return {
            "store": {"name": STORE_NAME, "subtitle": STORE_SUBTITLE},
            "table": {
                "id": table["id"],
                "table_number": table["table_number"],
                "name": table["name"],
                "qr_token": table["qr_token"],
                "status": table["status"],
                "status_label": services.TABLE_STATUS_LABELS.get(table["status"], table["status"]),
            },
            "menu": menu,
            "active_orders": customer_orders,
            "unpaid_total": round(sum(o["total_amount"] for o in customer_orders), 2),
        }


@router.post("/orders", status_code=201)
async def submit_customer_order(payload: CustomerOrderCreate):
    with db_session() as conn:
        table = conn.execute(
            "SELECT id FROM tables WHERE qr_token = ?",
            (payload.table_token,),
        ).fetchone()
        if table is None:
            raise HTTPException(status_code=404, detail="ไม่พบข้อมูลโต๊ะสำหรับ QR Code นี้")

        order = services.create_order(
            conn,
            table_id=table["id"],
            items=payload.items,
            customer_note=payload.customer_note,
            source="qr",
        )

    await broker.publish(
        "order_created",
        {
            "order_id": order["id"],
            "order_number": order["order_number"],
            "table_id": order["table_id"],
            "table_name": order["table_name"],
            "total_amount": order["total_amount"],
        },
    )
    return order
