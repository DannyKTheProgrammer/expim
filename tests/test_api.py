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

    def report(self, market="all", start="2026-12-01"):
        return self.api.get(
            "/api/dashboard", params=dict(start=start, end="2026-12-07", market=market)
        ).json()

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
            "/api/receipts", json=dict(product=1, qty=1, price=50000, day="2026-11-30")
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(self.report()["totals"]["profit"], 211000)
        self.assertEqual(self.report()["totals"]["stock"], 380000)

    def test_rollback_then_sale(self):
        before = self.report()
        sale = dict(
            product=1,
            qty=2,
            market="WB",
            price=150000,
            day="2026-12-07",
            commission=15000,
        )
        self.assertEqual(self.api.post("/api/sales", json=sale).status_code, 409)
        self.assertEqual(self.report(), before)
        sale["qty"] = 1
        self.assertEqual(self.api.post("/api/sales", json=sale).status_code, 201)
        self.assertEqual(self.report()["totals"]["profit"], 196000)
