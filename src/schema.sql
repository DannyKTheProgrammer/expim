-- EXPIM | SQLite. Включать foreign_keys на каждом подключении.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE catalog_products (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);
CREATE TABLE catalog_listings (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES catalog_products(id),
    marketplace TEXT NOT NULL,
    external_sku TEXT NOT NULL,
    UNIQUE (marketplace, external_sku),
    UNIQUE (id, product_id)
);
CREATE INDEX ix_listing_product ON catalog_listings(product_id);

-- Одна строка поступления = одна партия. Время в миллисекундах Unix, деньги в копейках.
CREATE TABLE inventory_lots (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES catalog_products(id),
    received_at BIGINT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_cost BIGINT NOT NULL CHECK (unit_cost >= 0),
    UNIQUE (id, product_id)
);
CREATE INDEX ix_lot_fifo ON inventory_lots(product_id, received_at, id);

CREATE TABLE sales_items (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    sold_at BIGINT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_price BIGINT NOT NULL CHECK (unit_price >= 0),
    FOREIGN KEY (listing_id, product_id) REFERENCES catalog_listings(id, product_id),
    UNIQUE (id, product_id)
);
CREATE INDEX ix_sales_fifo ON sales_items(product_id, sold_at, id);
CREATE INDEX ix_sales_period ON sales_items(sold_at, listing_id);

CREATE TABLE inventory_allocations (
    sale_id INTEGER NOT NULL,
    lot_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    PRIMARY KEY (sale_id, lot_id),
    FOREIGN KEY (sale_id, product_id) REFERENCES sales_items(id, product_id),
    FOREIGN KEY (lot_id, product_id) REFERENCES inventory_lots(id, product_id)
);
CREATE INDEX ix_alloc_lot ON inventory_allocations(lot_id);

CREATE TABLE sales_returns (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales_items(id),
    returned_at BIGINT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    refund BIGINT NOT NULL CHECK (refund >= 0),
    UNIQUE (id, sale_id)
);
CREATE INDEX ix_return_sale ON sales_returns(sale_id, returned_at);

-- Разбивка частичного возврата по исходным списаниям.
CREATE TABLE inventory_reversals (
    return_id INTEGER NOT NULL,
    sale_id INTEGER NOT NULL,
    lot_id INTEGER NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    PRIMARY KEY (return_id, lot_id),
    FOREIGN KEY (return_id, sale_id) REFERENCES sales_returns(id, sale_id),
    FOREIGN KEY (sale_id, lot_id) REFERENCES inventory_allocations(sale_id, lot_id)
);

CREATE TABLE finance_expenses (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales_items(id),
    occurred_at BIGINT NOT NULL,
    category TEXT NOT NULL,
    amount BIGINT NOT NULL CHECK (amount <> 0) -- минус для сторно
);
CREATE INDEX ix_expense_sale ON finance_expenses(sale_id, occurred_at);

-- Текущее состояние импорта. local_id указывает на запись типа kind.
CREATE TABLE integration_operations (
    marketplace TEXT NOT NULL,
    kind TEXT NOT NULL,
    external_id TEXT NOT NULL,
    source_updated_at BIGINT,
    payload_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    local_id INTEGER,
    status TEXT NOT NULL CHECK (status IN ('pending','applied','failed','cancelled')),
    PRIMARY KEY (marketplace, kind, external_id)
);

-- Независимые потоки позволяют избежать перемножения расходов и партий.
CREATE VIEW analytics_movements AS
SELECT id AS sale_id, sold_at AS occurred_at, qty * unit_price AS revenue,
       0 AS cogs, 0 AS expense FROM sales_items
UNION ALL
SELECT a.sale_id, s.sold_at, 0, a.qty * l.unit_cost, 0
FROM inventory_allocations a JOIN inventory_lots l ON l.id = a.lot_id
JOIN sales_items s ON s.id = a.sale_id
UNION ALL
SELECT sale_id, returned_at, -refund, 0, 0 FROM sales_returns
UNION ALL
SELECT v.sale_id, r.returned_at, 0, -v.qty * l.unit_cost, 0
FROM inventory_reversals v JOIN sales_returns r ON r.id = v.return_id
JOIN inventory_lots l ON l.id = v.lot_id
UNION ALL
SELECT sale_id, occurred_at, 0, 0, amount FROM finance_expenses;

CREATE VIEW analytics_stock AS
WITH changes AS (
    SELECT id AS lot_id, qty AS delta FROM inventory_lots
    UNION ALL SELECT lot_id, -qty FROM inventory_allocations
    UNION ALL SELECT lot_id, qty FROM inventory_reversals
)
SELECT l.product_id, l.id AS lot_id, SUM(c.delta) AS qty,
       SUM(c.delta) * l.unit_cost AS stock_value
FROM changes c JOIN inventory_lots l ON l.id = c.lot_id
GROUP BY l.product_id, l.id, l.unit_cost;
COMMIT;

-- Отчёт по товарам и площадкам. Для периода раскомментировать WHERE и передать границы.
SELECT p.sku, m.marketplace, SUM(f.revenue) AS revenue, SUM(f.cogs) AS cogs,
       SUM(f.expense) AS expenses, SUM(f.revenue-f.cogs-f.expense) AS profit
FROM analytics_movements f
JOIN sales_items s ON s.id = f.sale_id
JOIN catalog_products p ON p.id = s.product_id
JOIN catalog_listings m ON m.id = s.listing_id
-- WHERE f.occurred_at >= :start_at AND f.occurred_at < :end_at
GROUP BY p.sku, m.marketplace;
