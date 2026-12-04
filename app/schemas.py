from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


OrderStatus = Literal["pending", "cooking", "served", "cancelled"]
PaymentStatus = Literal["unpaid", "paid"]
PaymentMethod = Literal["cash", "transfer"]
TableStatus = Literal["available", "has_order", "cooking", "awaiting_payment"]


class OrderItemCreate(BaseModel):
    menu_item_id: int
    quantity: int = Field(ge=1, le=99)
    addon_ids: list[int] = Field(default_factory=list)
    note: str = Field(default="", max_length=250)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        return v.strip()


class CustomerOrderCreate(BaseModel):
    table_token: str = Field(min_length=1, max_length=64)
    customer_note: str = Field(default="", max_length=300)
    items: list[OrderItemCreate] = Field(min_length=1)

    @field_validator("customer_note")
    @classmethod
    def clean_customer_note(cls, v: str) -> str:
        return v.strip()


class PosOrderCreate(BaseModel):
    table_id: int
    customer_note: str = Field(default="", max_length=300)
    items: list[OrderItemCreate] = Field(min_length=1)


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class PaymentCreate(BaseModel):
    table_id: int | None = None
    order_ids: list[int] = Field(default_factory=list)
    method: PaymentMethod
    received_amount: float | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=250)


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    sort_order: int = 0


class MenuItemCreate(BaseModel):
    category_id: int
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    price: float = Field(ge=0)
    price_prefix: str = Field(default="", max_length=40)
    image_emoji: str = Field(default="🍽️", max_length=16)
    is_available: bool = True
    addon_group_ids: list[int] = Field(default_factory=list)


class MenuItemUpdate(BaseModel):
    category_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    price: float | None = Field(default=None, ge=0)
    price_prefix: str | None = Field(default=None, max_length=40)
    image_emoji: str | None = Field(default=None, max_length=16)
    is_available: bool | None = None
    addon_group_ids: list[int] | None = None


class AddonGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    selection_type: Literal["single", "multiple"] = "multiple"
    is_required: bool = False


class AddonCreate(BaseModel):
    group_id: int
    name: str = Field(min_length=1, max_length=100)
    price: float = Field(default=0, ge=0)
    is_available: bool = True


class AddonUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    price: float | None = Field(default=None, ge=0)
    is_available: bool | None = None
