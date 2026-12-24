def report(db, start, end, market):
    def rows(sql, *args):
        return [dict(row) for row in db.execute(sql, args)]

    products = rows("SELECT id,name FROM catalog_products ORDER BY id")
    lots = rows(
        """SELECT l.id,l.product_id,l.received_at AS at,l.qty,l.unit_cost AS price,
                l.qty-COALESCE(SUM(s.qty),0) AS remaining FROM inventory_lots l
                LEFT JOIN (SELECT a.lot_id,a.qty FROM inventory_allocations a
                JOIN sales_items t ON t.id=a.sale_id WHERE t.sold_at < ?) s ON s.lot_id=l.id
                WHERE l.received_at < ? GROUP BY l.id ORDER BY l.received_at,l.id""",
        end,
        end,
    )
    sales = rows(
        """WITH totals AS (
        SELECT sale_id,SUM(revenue) revenue,SUM(cogs) cost,SUM(expense) expense,
        SUM(revenue-cogs-expense) profit FROM analytics_movements
        WHERE occurred_at>=? AND occurred_at<? GROUP BY sale_id)
        SELECT s.id,s.product_id,s.qty,s.unit_price price,s.sold_at AS at,m.marketplace market,t.*
        FROM totals t JOIN sales_items s ON s.id=t.sale_id JOIN catalog_listings m ON m.id=s.listing_id
        WHERE (?='all' OR m.marketplace=?) ORDER BY s.sold_at DESC,s.id DESC""",
        start,
        end,
        market,
        market,
    )
    lookup = {s["id"]: s for s in sales}
    for s in sales:
        s.update(fifo=[], fees={})
    for a in rows(
        """SELECT a.sale_id,a.qty,l.id,l.unit_cost price,l.received_at AS at
        FROM inventory_allocations a JOIN inventory_lots l ON a.lot_id=l.id
        JOIN sales_items s ON s.id=a.sale_id WHERE s.sold_at>=? AND s.sold_at<?
        ORDER BY l.received_at,l.id""",
        start,
        end,
    ):
        if a["sale_id"] in lookup:
            lookup[a["sale_id"]]["fifo"].append(a)
    for sid, category, amount in db.execute(
        """SELECT sale_id,category,SUM(amount) FROM finance_expenses
        WHERE occurred_at>=? AND occurred_at<? GROUP BY sale_id,category""",
        (start, end),
    ):
        if sid in lookup:
            lookup[sid]["fees"][category] = amount
    totals = {
        k: sum(s[k] for s in sales) for k in ("profit", "revenue", "cost", "expense")
    }
    totals["stock"] = sum(l["remaining"] * l["price"] for l in lots)
    return dict(products=products, sales=sales, lots=lots, totals=totals)
