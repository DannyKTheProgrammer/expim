def register(db, sale, at, fees):
    db.executemany(
        "INSERT INTO finance_expenses(sale_id,occurred_at,category,amount) VALUES(?,?,?,?)",
        [(sale, at, name, value) for name, value in fees.items() if value],
    )
