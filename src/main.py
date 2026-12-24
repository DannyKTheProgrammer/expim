from contextlib import closing, asynccontextmanager, contextmanager
from typing import Literal
from datetime import date
import sqlite3
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import analytics, inventory, sales, finance, catalog, settings
from .money import Expense, Price
from .report_models import Dashboard, InventoryRow, Overview, Product, SaleRow, SaleSummary, Stock


def stamp(d):
    return (d - date(1970, 1, 1)).days * settings.DAY_MS


def connect():
    db = sqlite3.connect(settings.DB, timeout=settings.DB_TIMEOUT)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


class Receipt(BaseModel):
    day: date
    product: int = Field(gt=0)
    qty: int = Field(gt=0, le=settings.MAX_QTY, strict=True)
    price: Price


class Sale(Receipt):
    market: settings.Market
    commission: Expense = Field(default_factory=int)
    logistics: Expense = Field(default_factory=int)
    advertising: Expense = Field(default_factory=int)


def apply(db, op):
    p, at = op.product, stamp(op.day)
    if isinstance(op, Sale):
        listing = catalog.listing_for(db, p, op.market)
        key = sales.sell(db, listing, p, at, op.qty, op.price)
        finance.register(
            db,
            key,
            at,
            op.model_dump(include={"commission", "logistics", "advertising"}),
        )
    else:
        key = inventory.receive(db, p, at, op.qty, op.price)
    inventory.rebuild(db, p, sales.history(db, p))
    return {"id": key}


def init():
    with closing(connect()) as db, db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='catalog_products'"
        ).fetchone():
            db.executescript(settings.SCHEMA.read_text(encoding="utf8"))
        db.execute("BEGIN IMMEDIATE")
        if not settings.SEED_DEMO or db.execute("SELECT 1 FROM catalog_products").fetchone():
            return
        db.executemany(
            "INSERT INTO catalog_products VALUES(?,?,?)",
            [(1, "A", "Товар А"), (2, "B", "Товар Б")],
        )
        db.executemany(
            "INSERT INTO catalog_listings VALUES(?,?,?,?)",
            [
                (1, 1, "Ozon", "OA"),
                (2, 1, "WB", "WA"),
                (3, 2, "Ozon", "OB"),
                (4, 2, "WB", "WB-B"),
            ],
        )
        for d, p, q, v in [(1, 1, 1, 800), (3, 1, 3, 1000), (4, 2, 5, 600)]:
            apply(db, Receipt(day=date(2026, 12, d), product=p, qty=q, price=str(v)))
        for d, p, q, v, m, c, l, a in [
            (5, 1, 2, 1500, "Ozon", 300, 100, 150),
            (6, 1, 1, 1500, "WB", 150, 50, 100),
            (7, 2, 2, 1200, "Ozon", 240, 120, 80),
        ]:
            apply(
                db,
                Sale(
                    day=date(2026, 12, d),
                    product=p,
                    qty=q,
                    price=str(v),
                    market=m,
                    commission=str(c),
                    logistics=str(l),
                    advertising=str(a),
                ),
            )


@asynccontextmanager
async def lifespan(app):
    init()
    yield


app = FastAPI(title=settings.TITLE, lifespan=lifespan)


def period(start, end):
    if end < start:
        raise HTTPException(422, "Проверьте даты периода")
    return stamp(start), stamp(end) + settings.DAY_MS


@contextmanager
def snapshot():
    with closing(connect()) as db, db:
        db.execute("BEGIN")
        yield db


@app.get("/api/dashboard", response_model=Dashboard)
def dashboard(start: date, end: date, market: settings.MarketFilter = "all"):
    with snapshot() as db:
        return analytics.report(db, *period(start, end), market)


@app.get("/api/overview", response_model=Overview)
def overview(start: date, end: date, market: settings.MarketFilter = "all",
             sort: Literal["at", "product_name", "market", "qty", "revenue", "cost",
                           "expense", "profit", "margin"] = "at",
             descending: bool = False, limit: int = Query(5, ge=1, le=100)):
    with snapshot() as db:
        data = analytics.report(db, *period(start, end), market, overview=True)
    data["sales"] = analytics.first_sales(data["sales"], sort, descending, limit)
    return data


@app.get("/api/sales", response_model=list[SaleSummary])
def sales_page(start: date, end: date, market: settings.MarketFilter = "all"):
    with snapshot() as db:
        return analytics.sales_list(db, *period(start, end), market)


@app.get("/api/sales/{sale_id}", response_model=SaleRow)
def sale_detail(sale_id: int, start: date, end: date):
    bounds = period(start, end)
    with snapshot() as db:
        items = analytics.sales_list(db, *bounds, "all", sale_id)
        if not items:
            raise HTTPException(404, "Продажа не найдена")
        analytics.add_details(db, items, *bounds, sale_id)
        return items[0]


@app.get("/api/receipts", response_model=list[InventoryRow])
def receipts_page(start: date, end: date):
    with snapshot() as db:
        return analytics.receipts(db, *period(start, end))


@app.get("/api/stock", response_model=Stock)
def stock_page(end: date):
    with snapshot() as db:
        stock = analytics.stock_rows(analytics.lots_at(db, stamp(end) + settings.DAY_MS))
        return dict(stock=stock, value=sum(row["value"] for row in stock))


@app.get("/api/products", response_model=list[Product])
def product_options():
    with snapshot() as db:
        return analytics.products(db)


def save(op):
    try:
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return apply(db, op)
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(
            409, str(exc) if isinstance(exc, ValueError) else "Проверьте товар"
        ) from exc


@app.post("/api/receipts", status_code=201)
def receipt(op: Receipt):
    return save(op)


@app.post("/api/sales", status_code=201)
def sale(op: Sale):
    return save(op)


app.mount("/", StaticFiles(directory=settings.STATIC_DIR, html=True))
