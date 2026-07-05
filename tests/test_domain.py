from dataclasses import FrozenInstanceError
from datetime import datetime
from decimal import Decimal
import pytest

from expense_bot.models import Expense


def valid(**changes):
    data = dict(date="02.07.2026", name="Хостинг", amount=Decimal("1000.10"),
                commission=Decimal("49.90"), direction="Проект", payment_method="СБП",
                comment="", added_by="demo", created_at=datetime(2026, 7, 2, 10, 0))
    data.update(changes)
    return Expense(**data)


def test_expense_is_immutable_and_computes_decimal_total():
    expense = valid()
    assert expense.total == Decimal("1050.00")
    with pytest.raises(FrozenInstanceError):
        expense.name = "другое"


@pytest.mark.parametrize("field", ["amount", "commission"])
def test_expense_rejects_negative_money(field):
    with pytest.raises(ValueError, match="не может быть отрицательной"):
        valid(**{field: Decimal("-0.01")})


def test_expense_requires_rf_date():
    with pytest.raises(ValueError, match="ДД.ММ.ГГГГ"):
        valid(date="2026-07-02")


def test_expense_rejects_float_money():
    with pytest.raises(TypeError, match="Decimal"):
        valid(amount=1.1)


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity")])
def test_expense_rejects_non_finite_money(value):
    with pytest.raises(ValueError, match="конечн"):
        valid(amount=value)
