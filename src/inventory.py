"""Inventory owns lots, allocations and FIFO. No HTTP dependencies."""


def receive(db, product, at, qty, price):
    return db.execute(
        "INSERT INTO inventory_lots(product_id,received_at,qty,unit_cost) VALUES(?,?,?,?)",
        (product, at, qty, price),
    ).lastrowid


def rebuild(db, product, sales):
    db.execute("DELETE FROM inventory_allocations WHERE product_id=?", (product,))
    lots = [
        list(row)
        for row in db.execute(
            "SELECT id,received_at,qty FROM inventory_lots WHERE product_id=? ORDER BY received_at,id",
            (product,),
        )
    ]
    i = 0
    for sale, at, need in sales:
        while need:
            if i == len(lots) or lots[i][1] > at:
                raise ValueError(
                    f"Недостаточно товара для продажи №{sale}. Не хватает {need} шт. Проверьте даты поступлений."
                )
            lot = lots[i]
            used = min(need, lot[2])
            db.execute(
                "INSERT INTO inventory_allocations VALUES(?,?,?,?)",
                (sale, lot[0], product, used),
            )
            lot[2] -= used
            need -= used
            if not lot[2]:
                i += 1
