"""Настройки сервера. SQLite принимает путь к файлу базы."""
import os
from pathlib import Path
import tomllib
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
with (ROOT / "config/settings.toml").open("rb") as file:
    config = tomllib.load(file)

DB = ROOT / os.environ.get("EXPIM_DB", config["database"]["path"])
DB_TIMEOUT = config["database"]["timeout_seconds"]
STATIC_DIR = ROOT / config["app"]["static_dir"]
SCHEMA = ROOT / config["app"]["schema"]
TITLE = config["app"]["title"]
SEED_DEMO = config["app"]["seed_demo"]
MAX_QTY = config["limits"]["max_quantity"]
MAX_PRICE = config["limits"]["max_unit_price"]
MAX_EXPENSE = config["limits"]["max_expense"]

# Единицы и типы действующего контракта API
DAY_MS = 86_400_000
KOPECKS_PER_RUBLE = 100
Market = Literal["Ozon", "WB"]
MarketFilter = Literal["all", "Ozon", "WB"]
