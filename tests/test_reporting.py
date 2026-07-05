from datetime import datetime
from decimal import Decimal

from expense_bot.models import Expense
from expense_bot.reporting import build_monthly_report, chunk_report


NOW = datetime(2026, 7, 15, 12, 0)


def expense(date, name, amount, commission, direction, payment, comment=""):
    return Expense(date, name, Decimal(amount), Decimal(commission), direction, payment,
                   comment, "demo", NOW)


def test_empty_month_report_has_zero_totals_and_no_details():
    report = build_monthly_report([], NOW)
    assert "Отчёт за июль 2026" in report
    assert "Записей: 0" in report
    assert "Сумма: 0,00 ₽" in report
    assert "Записей за месяц нет." in report


def test_report_has_totals_breakdowns_and_matching_details():
    records = [
        expense("01.07.2026", "API", "100", "5", "Проект", "СБП", "июль"),
        expense("02.07.2026", "Бумага", "50", "2", "Офис", "Счёт"),
        expense("01.06.2026", "Старое", "999", "1", "Офис", "СБП"),
    ]
    report = build_monthly_report(records, NOW)
    for text in ("Записей: 2", "Сумма: 150,00 ₽", "Комиссия: 7,00 ₽", "Итого: 157,00 ₽",
                 "Проект: 105,00 ₽", "Офис: 52,00 ₽", "СБП: 105,00 ₽", "Счёт: 52,00 ₽",
                 "01.07.2026 · API · 105,00 ₽", "02.07.2026 · Бумага · 52,00 ₽"):
        assert text in report
    assert "Старое" not in report


def test_chunking_is_telegram_safe_and_repeats_report_context():
    records = [expense("01.07.2026", f"Деталь {index} " + "я" * 180, "1", "0", "Проект", "СБП")
               for index in range(80)]
    report = build_monthly_report(records, NOW)
    chunks = chunk_report(report, max_length=4000)
    assert len(chunks) > 1
    assert all(len(chunk) <= 4000 for chunk in chunks)
    assert all(chunk.startswith("Отчёт за июль 2026") for chunk in chunks)
    assert "Деталь 79" in "\n".join(chunks)
