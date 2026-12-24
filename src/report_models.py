"""Контракт отчёта. Деньги в копейках, маржа в процентах."""
from pydantic import BaseModel


class Product(BaseModel):
    id: int
    name: str


class Line(BaseModel):
    id: int
    at: int
    price: int
    qty: int


class Allocation(Line):
    sale_id: int
    value: int


class ProductLine(Line):
    product_id: int


class Lot(ProductLine):
    remaining: int


class InventoryRow(ProductLine):
    product_name: str
    value: int


class Financials(BaseModel):
    revenue: int
    cost: int
    expense: int
    profit: int


class Totals(Financials):
    stock: int


class SaleSummary(ProductLine, Financials):
    sale_id: int
    product_name: str
    market: str
    margin: float | None


class SaleRow(SaleSummary):
    fifo: list[Allocation]
    fees: dict[str, int]


class Group(Financials):
    name: str
    qty: int
    margin: float | None
    relative_profit_pct: float


class Expense(BaseModel):
    category: str
    amount: int
    start_pct: float
    end_pct: float


class Dashboard(BaseModel):
    products: list[Product]
    lots: list[Lot]
    sales: list[SaleRow]
    totals: Totals
    sold_qty: int
    margin: float | None
    receipts: list[InventoryRow]
    stock: list[InventoryRow]
    by_product: list[Group]
    by_market: list[Group]
    expenses: list[Expense]


class Overview(BaseModel):
    sales: list[SaleSummary]
    totals: Totals
    sold_qty: int
    margin: float | None
    by_product: list[Group]
    by_market: list[Group]
    expenses: list[Expense]


class Stock(BaseModel):
    stock: list[InventoryRow]
    value: int
