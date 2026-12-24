"""На входе API — строки в рублях, внутри приложения — целые копейки."""
from decimal import Decimal
import re
from typing import Annotated

from pydantic import BeforeValidator, Field

from . import settings


RUBLE_PATTERN = r"^[0-9]{1,20}([.,][0-9]{1,2})?$"
Rubles = Annotated[str, Field(pattern=RUBLE_PATTERN, examples=["1234.56"])]


def to_kopecks(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch(RUBLE_PATTERN, value):
        raise ValueError("Укажите сумму в рублях строкой с точностью до двух знаков")
    return int(Decimal(value.replace(",", ".")) * settings.KOPECKS_PER_RUBLE)


from_rubles = BeforeValidator(to_kopecks, json_schema_input_type=Rubles)
Price = Annotated[int, Field(ge=0, le=settings.MAX_PRICE), from_rubles]
Expense = Annotated[int, Field(ge=0, le=settings.MAX_EXPENSE), from_rubles]
