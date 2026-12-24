"""Запуск отдельно от API-тестов: python -m unittest -v tests.browser."""
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from src import main, settings


class DashboardUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = cls.enterClassContext(sync_playwright())
        channel = os.getenv("EXPIM_BROWSER", "msedge" if os.name == "nt" else "chromium")
        cls.browser = pw.chromium.launch(channel=channel)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "DB", Path(tmp) / "browser.db"))
        self.enterContext(patch.object(settings, "SEED_DEMO", True))
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(main.app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(setattr, server, "should_exit", True)
        deadline = time.monotonic() + 5
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                self.fail("Не удалось запустить тестовый сервер")
            time.sleep(0.01)
        self.page = self.browser.new_page(locale="ru-RU")
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(5000)
        self.rows = self.page.locator("tbody tr")
        self.metrics = self.page.locator(".metrics .total")

    def click(self, name):
        self.page.get_by_role("button", name=name, exact=True).click()

    def test_overview_groups_and_detail(self):
        self.page.goto(self.url)
        expect(self.metrics).to_have_text(["1 610 ₽", "6 900 ₽", "4 000 ₽", "1 290 ₽", "2 800 ₽"])
        expect(self.page.locator(".metrics")).to_contain_text("Маржа 23,33 %")
        expect(self.page.locator(".group b")).to_have_text(["850 ₽", "760 ₽"])
        self.click("По площадкам")
        expect(self.page.locator(".group b")).to_have_text(["1 410 ₽", "200 ₽"])
        expect(self.page.locator(".legend b")).to_have_text(["690 ₽", "270 ₽", "330 ₽"])
        self.click("Продажи")
        expect(self.rows).to_have_count(3)
        self.rows.filter(has_text="05.12.2026").get_by_role("button").click()
        expect(self.page.locator(".shade b")).to_have_text(
            ["3 000 ₽", "800 ₽", "1 000 ₽", "300 ₽", "100 ₽", "150 ₽", "650 ₽"])

    def test_period_inventory_and_market(self):
        self.page.goto(self.url)
        self.click("Поступления")
        expect(self.rows).to_have_count(3)
        self.page.get_by_label("Начало").fill("2026-12-04")
        expect(self.rows).to_have_count(1)
        expect(self.rows.locator("td").last).to_have_text("3 000 ₽")
        self.click("Остатки")
        expect(self.rows.locator("td:last-child")).to_have_text(["1 000 ₽", "1 800 ₽"])
        self.click("Обзор")
        self.page.get_by_label("Конец").fill("2026-12-05")
        expect(self.metrics.first).to_have_text("650 ₽")
        expect(self.metrics.last).to_have_text("5 000 ₽")
        self.page.get_by_label("Конец").fill("2026-12-07")
        self.page.get_by_label("Площадка", exact=True).select_option("WB")
        expect(self.metrics.first).to_have_text("200 ₽")
        expect(self.metrics.last).to_have_text("2 800 ₽")
        expect(self.rows).to_have_count(1)

    def test_add_receipt_and_sale_without_reload(self):
        self.page.goto(self.url)
        self.click("Поступления")
        self.click("＋ Добавить")
        self.page.locator('[name="day"]').fill("2026-11-30")
        self.page.locator('[name="price"]').fill("500")
        self.click("Сохранить")
        expect(self.rows).to_have_count(4)
        self.click("Обзор")
        expect(self.metrics.first).to_have_text("2 110 ₽")
        expect(self.metrics.last).to_have_text("3 800 ₽")
        self.click("＋ Добавить")
        self.page.locator('[name="market"]').select_option("WB")
        self.page.locator('[name="price"]').fill("1500,25")
        self.page.locator('[name="commission"]').fill("150")
        self.click("Сохранить")
        expect(self.rows).to_have_count(4)
        expect(self.rows.last).to_contain_text("350,25 ₽")
        self.click("Обзор")
        expect(self.metrics.first).to_have_text("2 460,25 ₽")
        expect(self.metrics.last).to_have_text("2 800 ₽")

    def test_sort_before_overview_limit(self):
        for price in ["100", "200", "300"]:
            response = self.page.request.post(self.url + "/api/sales", data=dict(
                product=2, market="WB", day="2026-12-07", qty=1, price=price))
            self.assertEqual(response.status, 201)
        self.page.goto(self.url)
        expect(self.rows).to_have_count(5)
        header = self.page.get_by_role("columnheader", name="Выручка")
        self.click("Выручка")
        expect(header).to_have_attribute("aria-sort", "descending")
        expect(self.rows.last.locator("td").nth(4)).to_have_text("200 ₽")
        expect(self.rows.first.locator("td").nth(4)).to_have_text("3 000 ₽")
        expect(header.get_by_role("button")).to_be_focused()
        self.click("Выручка")
        expect(header).to_have_attribute("aria-sort", "ascending")
        expect(self.rows.first.locator("td").nth(4)).to_have_text("100 ₽")
        self.click("Продажи")
        expect(self.rows).to_have_count(6)

    def test_ui_uses_server_values(self):
        # Отличаем отображение ответа от повторного расчёта на клиенте.
        def override(route):
            data = route.fetch().json()
            if "/overview?" in route.request.url:
                data.update(margin=None, sold_qty=77)
                data["by_product"][0].update(profit=12345, margin=12.34)
                data["expenses"][0]["amount"] = 4567
                data["sales"][0]["margin"] = None
            elif "/sales/" in route.request.url:
                data["fifo"][0]["value"] = 9876
            elif "/stock?" in route.request.url:
                data["stock"][0]["value"] = 54321
            elif "/receipts?" in route.request.url:
                data[0]["value"] = 1234
            route.fulfill(json=data)

        self.page.route("**/api/**", override)
        self.page.goto(self.url)
        expect(self.page.locator(".metrics")).to_contain_text("Маржа —")
        expect(self.page.locator(".metrics")).to_contain_text("Продано, шт. · 77")
        expect(self.page.locator(".group b").first).to_have_text("123,45 ₽")
        expect(self.page.locator(".group small").first).to_have_text("Маржа 12,34 %")
        expect(self.page.locator(".legend b").first).to_have_text("45,67 ₽")
        expect(self.rows.first.locator("td").nth(8)).to_have_text("—")
        self.rows.first.get_by_role("button").click()
        expect(self.page.locator(".shade b").nth(1)).to_have_text("98,76 ₽")
        self.click("Закрыть")
        self.click("Остатки")
        expect(self.rows.first.locator("td").last).to_have_text("543,21 ₽")
        self.click("Поступления")
        expect(self.rows.first.locator("td").last).to_have_text("12,34 ₽")
