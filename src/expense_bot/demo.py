from datetime import datetime
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path

from .models import Expense
from .storage import JsonExpenseRepository


def main() -> None:
    with TemporaryDirectory() as directory:
        repo = JsonExpenseRepository(Path(directory) / "expenses.json")
        for name, amount, commission in (("Домен", "700", "0"), ("Хостинг", "1200", "50")):
            repo.add(Expense("02.07.2026", name, Decimal(amount), Decimal(commission), "Проект", "СБП", "Демо", "demo", datetime(2026, 7, 2, 12, 0)))
        total = sum((item.total for item in repo.list_all()), Decimal())
        formatted = f"{total:,.2f}".replace(",", " ").replace(".", ",")
        print(f"Итого за июль 2026: {formatted} ₽")


if __name__ == "__main__": main()
