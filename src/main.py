from contextlib import closing, asynccontextmanager
from datetime import date
import sqlite3
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import analytics, inventory, sales, finance, catalog, settings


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
    price: int = Field(ge=0, le=settings.MAX_PRICE, strict=True)


class Sale(Receipt):
    market: settings.Market
    commission: int = Field(default=0, ge=0, le=settings.MAX_EXPENSE, strict=True)
    logistics: int = Field(default=0, ge=0, le=settings.MAX_EXPENSE, strict=True)
    advertising: int = Field(default=0, ge=0, le=settings.MAX_EXPENSE, strict=True)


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
            apply(db, Receipt(day=date(2026, 12, d), product=p, qty=q, price=v * 100))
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
                    price=v * 100,
                    market=m,
                    commission=c * 100,
                    logistics=l * 100,
                    advertising=a * 100,
                ),
            )


@asynccontextmanager
async def lifespan(app):
    init()
    yield


app = FastAPI(title=settings.TITLE, lifespan=lifespan)


@app.get("/api/dashboard")
def dashboard(start: date, end: date, market: settings.MarketFilter = "all"):
    if end < start:
        raise HTTPException(422, "Проверьте даты периода")
    with closing(connect()) as db, db:
        db.execute("BEGIN")
        return analytics.report(db, stamp(start), stamp(end) + settings.DAY_MS, market)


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
