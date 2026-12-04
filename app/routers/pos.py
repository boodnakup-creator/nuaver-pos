from __future__ import annotations

import io
import socket

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Query, Request
from fastapi.responses import Response, StreamingResponse

from app import services
from app.config import PUBLIC_BASE_URL
from app.database import db_session
from app.events import broker
from app.schemas import (
    AddonCreate,
    AddonGroupCreate,
    AddonUpdate,
    CategoryCreate,
    MenuItemCreate,
    MenuItemUpdate,
    OrderStatusUpdate,
    PaymentCreate,
    PosOrderCreate,
)

router = APIRouter(prefix="/api", tags=["pos"])


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


@router.get("/events")
async def sse_events():
    queue = broker.subscribe()
    return StreamingResponse(
        broker.stream(queue),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/tables")
def get_tables():
    with db_session() as conn:
        return {"tables": services.list_tables_with_summary(conn)}


def _resolve_base_url(request: Request) -> str:
    """Resolve the public base URL, respecting optional overrides and proxy headers."""
    if PUBLIC_BASE_URL:
        return PUBLIC_BASE_URL
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    forwarded_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    host = forwarded_host or request.headers.get("host", "").strip()
    if host:
        scheme = forwarded_proto or request.url.scheme
        return f"{scheme}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


@router.get("/tables/{table_id}/qr.svg")
def get_table_qr_svg(table_id: int, request: Request, host_mode: str = Query(default="auto")):
    with db_session() as conn:
        table = conn.execute("SELECT qr_token FROM tables WHERE id = ?", (table_id,)).fetchone()
        if table is None:
            return Response(status_code=404)
        token = table["qr_token"]

    scheme = request.url.scheme
    port = request.url.port
    if host_mode == "lan":
        lan_ip = _get_lan_ip()
        netloc = f"{lan_ip}:{port}" if port else lan_ip
        target_url = f"{scheme}://{netloc}/t/{token}"
    else:
        target_url = f"{_resolve_base_url(request)}/t/{token}"

    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(target_url, image_factory=factory, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(content=buf.getvalue(), media_type="image/svg+xml")


@router.get("/server-info")
def get_server_info(request: Request):
    lan_ip = _get_lan_ip()
    port = request.url.port or 8000
    return {
        "base_url": _resolve_base_url(request),
        "lan_url": f"{request.url.scheme}://{lan_ip}:{port}",
    }


@router.get("/orders")
def get_orders(
    table_id: int | None = None,
    status: str | None = None,
    payment_status: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
):
    with db_session() as conn:
        orders = services.list_orders(
            conn,
            table_id=table_id,
            status=status,
            payment_status=payment_status,
            search=search,
            date_from=date_from,
            date_to=date_to,
        )
        return {"orders": orders}


@router.get("/orders/{order_id}")
def get_order(order_id: int):
    with db_session() as conn:
        return services.get_order_by_id(conn, order_id)


@router.post("/orders", status_code=201)
async def create_pos_order(payload: PosOrderCreate):
    with db_session() as conn:
        order = services.create_order(
            conn,
            table_id=payload.table_id,
            items=payload.items,
            customer_note=payload.customer_note,
            source="pos",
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


@router.patch("/orders/{order_id}/status")
async def patch_order_status(order_id: int, payload: OrderStatusUpdate):
    with db_session() as conn:
        order = services.update_order_status(conn, order_id, payload.status)
    await broker.publish(
        "order_updated",
        {
            "order_id": order["id"],
            "table_id": order["table_id"],
            "status": order["status"],
        },
    )
    return order


@router.post("/payments", status_code=201)
async def create_payment(payload: PaymentCreate):
    with db_session() as conn:
        result = services.process_payment(conn, payload)
    await broker.publish(
        "payment_completed",
        {
            "payment_id": result["payment_id"],
            "receipt_number": result["receipt_number"],
            "table_id": result["table_id"],
            "table_status": result["table_status"],
        },
    )
    return result


@router.get("/payments/{payment_id}/receipt")
def get_receipt(payment_id: int):
    with db_session() as conn:
        return services.get_receipt_data(conn, payment_id)


@router.get("/dashboard")
def get_dashboard(date_from: str | None = None, date_to: str | None = None):
    with db_session() as conn:
        return services.get_dashboard_report(conn, date_from=date_from, date_to=date_to)


@router.get("/menu")
def get_full_menu():
    with db_session() as conn:
        return services.get_menu_catalog(conn, include_unavailable=True)


@router.post("/menu/categories", status_code=201)
async def add_category(payload: CategoryCreate):
    with db_session() as conn:
        cat = services.create_category(conn, payload)
    await broker.publish("menu_updated", {})
    return cat


@router.post("/menu/items", status_code=201)
async def add_menu_item(payload: MenuItemCreate):
    with db_session() as conn:
        res = services.create_menu_item(conn, payload)
    await broker.publish("menu_updated", {})
    return res


@router.patch("/menu/items/{item_id}")
async def edit_menu_item(item_id: int, payload: MenuItemUpdate):
    with db_session() as conn:
        res = services.update_menu_item(conn, item_id, payload)
    await broker.publish("menu_updated", {})
    return res


@router.post("/menu/addon-groups", status_code=201)
async def add_addon_group(payload: AddonGroupCreate):
    with db_session() as conn:
        res = services.create_addon_group(conn, payload)
    await broker.publish("menu_updated", {})
    return res


@router.post("/menu/addons", status_code=201)
async def add_addon(payload: AddonCreate):
    with db_session() as conn:
        res = services.create_addon(conn, payload)
    await broker.publish("menu_updated", {})
    return res


@router.patch("/menu/addons/{addon_id}")
async def edit_addon(addon_id: int, payload: AddonUpdate):
    with db_session() as conn:
        res = services.update_addon(conn, addon_id, payload)
    await broker.publish("menu_updated", {})
    return res
