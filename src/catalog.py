def listing_for(db, product, market):
    item = db.execute(
        "SELECT id FROM catalog_listings WHERE product_id=? AND marketplace=?",
        (product, market),
    ).fetchone()
    if not item:
        raise ValueError("Карточка товара не найдена")
    return item[0]
