from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import STATIC_DIR, STORE_NAME, TEMPLATES_DIR
from app.database import init_db
from app.routers import customer, pos


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=f"{STORE_NAME} POS & QR Ordering", lifespan=lifespan)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

app.include_router(customer.router)
app.include_router(pos.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home_page(request: Request):
    return templates.TemplateResponse(request, "index.html", {"store_name": STORE_NAME})


@app.get("/pos", response_class=HTMLResponse)
def pos_page(request: Request):
    return templates.TemplateResponse(request, "pos.html", {"store_name": STORE_NAME})


@app.get("/t/{table_token}", response_class=HTMLResponse)
def customer_qr_page(request: Request, table_token: str):
    return templates.TemplateResponse(
        request,
        "customer.html",
        {"store_name": STORE_NAME, "table_token": table_token},
    )


@app.get("/menu")
def customer_menu_redirect(table: int = Query(default=1, ge=1)):
    return RedirectResponse(url=f"/t/table-{table}")


@app.get("/receipt/{payment_id}", response_class=HTMLResponse)
def receipt_page(request: Request, payment_id: int):
    return templates.TemplateResponse(
        request,
        "receipt.html",
        {"store_name": STORE_NAME, "payment_id": payment_id},
    )
