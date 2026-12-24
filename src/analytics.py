from collections import defaultdict
import re


def margin(profit, revenue):
    return 100 * profit / revenue if revenue else None


def financials(sales):
    return {key: sum(s[key] for s in sales)
            for key in ("profit", "revenue", "cost", "expense")}


def grouped(sales, key, names=None):
    buckets = defaultdict(list)
    for sale in sales:
        buckets[sale[key]].append(sale)
    groups = []
    for code, items in buckets.items():
        totals = financials(items)
        groups.append(dict(
            **totals, name=names[code] if names is not None else code,
            qty=sum(s["qty"] for s in items),
            margin=margin(totals["profit"], totals["revenue"]),
        ))
    peak = max((abs(g["profit"]) for g in groups), default=0)
    for group in groups:
        group["relative_profit_pct"] = 100 * abs(group["profit"]) / peak if peak else 0
    return sorted(groups, key=lambda group: group["profit"], reverse=True)


def expense_breakdown(values, total):
    amounts = dict.fromkeys(("commission", "logistics", "advertising"), 0)
    amounts.update(values)
    result = []
    cumulative = 0
    for category, amount in amounts.items():
        start = cumulative
        cumulative += amount
        result.append(dict(category=category, amount=amount,
                           start_pct=100 * start / total if total else 0,
                           end_pct=100 * cumulative / total if total else 0))
    return result


def rows(db, sql, *args):
    return [dict(row) for row in db.execute(sql, args)]


def products(db):
    return rows(db, "SELECT id,name FROM catalog_products ORDER BY id")


_BALANCES = """WITH balances AS (
    SELECT l.id,l.product_id,l.received_at AS at,l.qty,l.unit_cost AS price,
           l.qty-COALESCE(SUM(s.qty),0) AS remaining
    FROM inventory_lots l
    LEFT JOIN (SELECT a.lot_id,a.qty FROM inventory_allocations a
               JOIN sales_items t ON t.id=a.sale_id WHERE t.sold_at < ?) s ON s.lot_id=l.id
    WHERE l.received_at < ? GROUP BY l.id
) """


def lots_at(db, end):
    return rows(db, _BALANCES + """SELECT b.*,p.name product_name FROM balances b
                JOIN catalog_products p ON p.id=b.product_id ORDER BY b.at,b.id""", end, end)


def stock_value(db, end):
    return db.execute(_BALANCES + "SELECT COALESCE(SUM(remaining*price),0) FROM balances",
                      (end, end)).fetchone()[0]


def sales_list(db, start, end, market, sale_id=None):
    sales = rows(db,
        """WITH totals AS (
        SELECT sale_id,SUM(revenue) revenue,SUM(cogs) cost,SUM(expense) expense,
        SUM(revenue-cogs-expense) profit FROM analytics_movements
        WHERE occurred_at>=? AND occurred_at<? AND (? IS NULL OR sale_id=?) GROUP BY sale_id)
        SELECT s.id,p.name product_name,s.product_id,s.qty,s.unit_price price,s.sold_at AS at,m.marketplace market,t.*
        FROM totals t JOIN sales_items s ON s.id=t.sale_id JOIN catalog_listings m ON m.id=s.listing_id
        JOIN catalog_products p ON p.id=s.product_id
        WHERE (?='all' OR m.marketplace=?) ORDER BY s.sold_at,s.id""",
        start, end, sale_id, sale_id, market, market,
    )
    for sale in sales:
        sale["margin"] = margin(sale["profit"], sale["revenue"])
    return sales


def add_details(db, sales, start, end, sale_id=None):
    lookup = {s["id"]: s for s in sales}
    for s in sales:
        s.update(fifo=[], fees={})
    for a in rows(db,
        """SELECT a.sale_id,a.qty,l.id,l.unit_cost price,l.received_at AS at
        FROM inventory_allocations a JOIN inventory_lots l ON a.lot_id=l.id
        JOIN sales_items s ON s.id=a.sale_id WHERE s.sold_at>=? AND s.sold_at<?
        AND (? IS NULL OR a.sale_id=?) ORDER BY l.received_at,l.id""",
        start,
        end, sale_id, sale_id,
    ):
        if a["sale_id"] in lookup:
            a["value"] = a["qty"] * a["price"]
            lookup[a["sale_id"]]["fifo"].append(a)
    for sid, category, amount in db.execute(
        """SELECT sale_id,category,SUM(amount) FROM finance_expenses
        WHERE occurred_at>=? AND occurred_at<? AND (? IS NULL OR sale_id=?) GROUP BY sale_id,category""",
        (start, end, sale_id, sale_id),
    ):
        if sid in lookup:
            lookup[sid]["fees"][category] = amount


def inventory_row(lot, qty):
    return dict(id=lot["id"], at=lot["at"], product_id=lot["product_id"],
                product_name=lot["product_name"], price=lot["price"],
                qty=qty, value=qty * lot["price"])


def receipts(db, start, end):
    return rows(db, """SELECT l.id,l.product_id,p.name product_name,l.received_at AS at,
                        l.qty,l.unit_cost price,l.qty*l.unit_cost value
                        FROM inventory_lots l JOIN catalog_products p ON p.id=l.product_id
                        WHERE l.received_at>=? AND l.received_at<?
                        ORDER BY l.received_at,l.id""", start, end)


def stock_rows(lots):
    return [inventory_row(l, l["remaining"]) for l in lots if l["remaining"] > 0]


def first_sales(sales, key, descending, limit):
    def sort_key(sale):
        value = sale[key]
        if isinstance(value, str):
            text = value.casefold().replace("ё", "е")
            return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]
        return value

    ordered = sorted((s for s in sales if s[key] is not None),
                     key=sort_key, reverse=descending)
    if len(ordered) < limit:
        ordered.extend(s for s in sales if s[key] is None)
    return ordered[:limit]


def report(db, start, end, market, *, overview=False):
    sales = sales_list(db, start, end, market)
    names = {s["product_id"]: s["product_name"] for s in sales}
    if overview:
        value = stock_value(db, end)
        amounts = dict(db.execute(
            """SELECT f.category,SUM(f.amount) FROM finance_expenses f
               JOIN sales_items s ON s.id=f.sale_id
               JOIN catalog_listings m ON m.id=s.listing_id
               WHERE f.occurred_at>=? AND f.occurred_at<? AND (?='all' OR m.marketplace=?)
               GROUP BY f.category""", (start, end, market, market)))
    else:
        lots = lots_at(db, end)
        value = sum(l["remaining"] * l["price"] for l in lots)
        sales.reverse()
        add_details(db, sales, start, end)
        amounts = defaultdict(int)
        for sale in sales:
            for category, amount in sale["fees"].items():
                amounts[category] += amount
    totals = financials(sales)
    totals["stock"] = value
    result = dict(
        sales=sales, totals=totals, sold_qty=sum(s["qty"] for s in sales),
        margin=margin(totals["profit"], totals["revenue"]),
        by_product=grouped(sales, "product_id", names),
        by_market=grouped(sales, "market"),
        expenses=expense_breakdown(amounts, totals["expense"]),
    )
    if not overview:
        result.update(products=products(db), lots=lots, stock=stock_rows(lots),
                      receipts=[inventory_row(l, l["qty"]) for l in lots if l["at"] >= start])
    return result
