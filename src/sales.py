def sell(db, listing, product, at, qty, price):
    return db.execute(
        "INSERT INTO sales_items(listing_id,product_id,sold_at,qty,unit_price) VALUES(?,?,?,?,?)",
        (listing, product, at, qty, price),
    ).lastrowid


def history(db, product):
    return db.execute(
        "SELECT id,sold_at,qty FROM sales_items WHERE product_id=? ORDER BY sold_at,id",
        (product,),
    )
