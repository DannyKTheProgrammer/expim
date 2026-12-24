import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from src import main, settings


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "DB", Path(tmp) / "test.db"))
        self.enterContext(patch.object(settings, "SEED_DEMO", True))
        self.api = self.enterContext(TestClient(main.app))

    def report(self, market="all", start="2026-12-01", end="2026-12-07"):
        response = self.api.get(
            "/api/dashboard", params=dict(start=start, end=end, market=market)
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_ruble_strings_are_stored_as_integer_kopecks(self):
        body = dict(day="2026-12-07", product=1, qty=1, price="0,29")
        receipt = self.api.post("/api/receipts", json=body)
        self.assertEqual(receipt.status_code, 201)
        body.update(market="WB", price="1234.56", commission="1,2",
                    logistics="0.01", advertising="10")
        sale = self.api.post("/api/sales", json=body)
        self.assertEqual(sale.status_code, 201)
        with main.snapshot() as db:
            for query, key, expected in [
                ("SELECT unit_cost FROM inventory_lots WHERE id=?", receipt.json()["id"], [29]),
                ("SELECT unit_price FROM sales_items WHERE id=?", sale.json()["id"], [123456]),
                ("SELECT amount FROM finance_expenses WHERE sale_id=? ORDER BY amount",
                 sale.json()["id"], [1, 120, 1000]),
            ]:
                values = [row[0] for row in db.execute(query, (key,))]
                self.assertEqual(values, expected)
                self.assertTrue(all(type(v) is int for v in values))

    def test_invalid_money_never_changes_report(self):
        before = self.report()
        body = dict(day="2026-12-07", product=1, qty=1, price="100", market="WB")
        for field in ("price", "commission", "logistics", "advertising"):
            for value in (123456, 1.25, "1.005", "-1", "1e2", "NaN", "", "1000000000.01"):
                with self.subTest(field=field, value=value):
                    response = self.api.post("/api/sales", json={**body, field: value})
                    self.assertEqual(response.status_code, 422)
        self.assertEqual(self.report(), before)

    def test_receipts_and_remaining_stock(self):
        data = self.report()
        self.assertEqual([(r["qty"], r["value"]) for r in data["receipts"]],
                         [(1, 80000), (3, 300000), (5, 300000)])
        self.assertEqual([(r["qty"], r["value"]) for r in data["stock"]],
                         [(1, 100000), (3, 180000)])
        self.assertEqual(
            [(l["product_id"], l["qty"], l["price"], l["remaining"])
             for l in data["lots"]],
            [(1, 1, 80000, 0), (1, 3, 100000, 1), (2, 5, 60000, 3)],
        )
        self.assertEqual(data["totals"]["stock"], 280000)

    def test_dashboard_groups_margins_and_fees(self):
        data = self.report()
        self.assertEqual(data["sold_qty"], 5)
        self.assertAlmostEqual(data["margin"], 23.33333333)
        self.assertEqual([x["amount"] for x in data["expenses"]], [69000, 27000, 33000])
        self.assertEqual(data["expenses"][-1]["end_pct"], 100)
        self.assertAlmostEqual(data["expenses"][1]["start_pct"], 69000 / 1290)
        self.assertEqual([x["value"] for x in data["sales"][-1]["fifo"]], [80000, 100000])
        self.assertAlmostEqual(data["sales"][-1]["margin"], 100 * 650 / 3000)
        for field, expected in [
            ("by_product", [("Товар А", 3, 450000, 85000), ("Товар Б", 2, 240000, 76000)]),
            ("by_market", [("Ozon", 4, 540000, 141000), ("WB", 1, 150000, 20000)]),
        ]:
            groups = data[field]
            self.assertEqual([(g["name"], g["qty"], g["revenue"], g["profit"])
                              for g in groups], expected)
            for group in groups:
                self.assertAlmostEqual(group["margin"], 100 * group["profit"] / group["revenue"])
            self.assertEqual(groups[0]["relative_profit_pct"], 100)
        wb = self.report("WB")
        self.assertEqual(len(wb["by_product"]), 1)
        self.assertEqual([x["amount"] for x in wb["expenses"]], [15000, 5000, 10000])

    def test_zero_revenue_and_empty_period(self):
        day = "2026-12-08"
        empty = self.report(start=day, end=day)
        self.assertIsNone(empty["margin"])
        self.assertEqual(empty["by_market"], [])
        self.assertEqual(empty["receipts"], [])
        self.assertEqual(empty["totals"]["stock"], 280000)
        res = self.api.post("/api/sales", json=dict(
            day=day, product=1, market="WB", qty=1, price="0"))
        self.assertEqual(res.status_code, 201)
        data = self.report(start=day, end=day)
        self.assertEqual(data["totals"]["profit"], -100000)
        self.assertIsNone(data["margin"])
        for key in ("sales", "by_product", "by_market"):
            self.assertIsNone(data[key][0]["margin"])
        self.assertTrue(all(x["end_pct"] == 0 for x in data["expenses"]))

    def test_sale_breakdown(self):
        sales = self.report()["sales"]
        self.assertEqual(
            [(s["product_id"], s["market"], s["qty"], s["revenue"],
              s["cost"], s["expense"], s["profit"]) for s in sales],
            [(2, "Ozon", 2, 240000, 120000, 44000, 76000),
             (1, "WB", 1, 150000, 100000, 30000, 20000),
             (1, "Ozon", 2, 300000, 180000, 55000, 65000)],
        )
        self.assertEqual(sales[-1]["fees"], dict(
            commission=30000, logistics=10000, advertising=15000))
        for sale in sales:
            self.assertEqual(sum(l["qty"] for l in sale["fifo"]), sale["qty"])
            self.assertEqual(sum(l["qty"] * l["price"] for l in sale["fifo"]), sale["cost"])
            self.assertEqual(sum(sale["fees"].values()), sale["expense"])

    def test_single_day_and_historical_stock(self):
        data = self.report(start="2026-12-05", end="2026-12-05")
        self.assertEqual(len(data["sales"]), 1)
        self.assertEqual(data["receipts"], [])
        self.assertEqual([l["value"] for l in data["stock"]], [200000, 300000])
        self.assertEqual(data["totals"], dict(
            revenue=300000, cost=180000, expense=55000, profit=65000, stock=500000))
        early = self.report(end="2026-12-02")
        self.assertEqual(early["sales"], [])
        self.assertEqual(len(early["lots"]), 1)
        self.assertEqual(early["totals"]["stock"], 80000)
        self.assertEqual(self.api.get("/api/dashboard", params=dict(
            start="2026-12-07", end="2026-12-06")).status_code, 422)

    def test_market_filter_keeps_shared_stock(self):
        for market, revenue, profit in [("Ozon", 540000, 141000), ("WB", 150000, 20000)]:
            with self.subTest(market=market):
                data = self.report(market)
                self.assertEqual({s["market"] for s in data["sales"]}, {market})
                self.assertEqual(data["totals"]["revenue"], revenue)
                self.assertEqual(data["totals"]["profit"], profit)
                self.assertEqual(data["lots"], self.report()["lots"])
                self.assertEqual(data["totals"]["stock"], 280000)

    def test_same_day_receipts_follow_id_order(self):
        day = "2026-12-08"
        for price in ("750.01", "420.02"):
            res = self.api.post("/api/receipts", json=dict(
                day=day, product=1, qty=1, price=price))
            self.assertEqual(res.status_code, 201)
        res = self.api.post("/api/sales", json=dict(
            day=day, product=1, market="Ozon", qty=2, price="1100.10", commission="0.99"))
        self.assertEqual(res.status_code, 201)
        data = self.report(start=day, end=day)
        self.assertEqual([l["price"] for l in data["sales"][0]["fifo"]], [100000, 75001])
        self.assertEqual(data["totals"], dict(
            revenue=220020, cost=175001, expense=99, profit=44920, stock=222002))

    def test_future_lot_cannot_cover_intermediate_shortage(self):
        res = self.api.post("/api/receipts", json=dict(
            day="2026-12-07", product=1, qty=10, price="500"))
        self.assertEqual(res.status_code, 201)
        before = self.report()
        # Продажа 04.12 проходит сама, но на существующую продажу WB 06.12 не хватит.
        res = self.api.post("/api/sales", json=dict(
            day="2026-12-04", product=1, qty=2, price="1500", market="Ozon", logistics="1"))
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.report(), before)

    def test_fifo_and_period(self):
        data = self.report()
        self.assertEqual(
            data["totals"],
            dict(
                revenue=690000, cost=400000, expense=129000, profit=161000, stock=280000
            ),
        )
        self.assertEqual(
            [x["price"] for x in data["sales"][-1]["fifo"]], [80000, 100000]
        )
        self.assertEqual(self.report("WB", "2026-12-06")["totals"]["profit"], 20000)

    def test_earlier_lot(self):
        res = self.api.post(
            "/api/receipts", json=dict(product=1, qty=1, price="500", day="2026-11-30")
        )
        self.assertEqual(res.status_code, 201)
        data = self.report()
        self.assertEqual(data["totals"]["profit"], 211000)
        self.assertEqual(data["totals"]["stock"], 380000)
        self.assertEqual(data["totals"]["cost"], 350000)
        first, second = sorted(data["sales"], key=lambda sale: sale["at"])[:2]
        self.assertEqual([lot["price"] for lot in first["fifo"]], [50000, 80000])
        self.assertEqual(second["market"], "WB")
        self.assertEqual(second["cost"], 100000)

    def test_rollback_then_sale(self):
        before = self.report()
        sale = dict(
            product=1,
            qty=2,
            market="WB",
            price="1500",
            day="2026-12-07",
            commission="150",
        )
        self.assertEqual(self.api.post("/api/sales", json=sale).status_code, 409)
        self.assertEqual(self.report(), before)
        sale["qty"] = 1
        self.assertEqual(self.api.post("/api/sales", json=sale).status_code, 201)
        self.assertEqual(self.report()["totals"]["profit"], 196000)
