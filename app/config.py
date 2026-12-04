from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

DB_PATH = Path(os.environ.get("NUAVER_DB_PATH", str(DATA_DIR / "nuaver.db")))
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")

STORE_NAME = "นัวร์เวอร์ ยางเอน"
STORE_SUBTITLE = "ส้มตำรสเด็ด & อาหารตามสั่ง"
STORE_ADDRESS = "สาขายางเอน"

TH_TZ = timezone(timedelta(hours=7))


def now_th() -> datetime:
    """Return current datetime in Asia/Bangkok (UTC+7)."""
    return datetime.now(TH_TZ)


def now_th_str() -> str:
    """Return formatted local timestamp YYYY-MM-DD HH:MM:SS in UTC+7."""
    return now_th().strftime("%Y-%m-%d %H:%M:%S")


def today_th_str() -> str:
    """Return local date YYYY-MM-DD in UTC+7."""
    return now_th().strftime("%Y-%m-%d")
