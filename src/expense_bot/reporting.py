from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from .models import Expense

MONTHS = ("", "январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")


def format_money(value: Decimal) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def build_monthly_report(records: list[Expense], now: datetime) -> str:
    selected = [record for record in records
                if datetime.strptime(record.date, "%d.%m.%Y").date().replace(day=1) == now.date().replace(day=1)]
    amount = sum((record.amount for record in selected), Decimal())
    commission = sum((record.commission for record in selected), Decimal())
    by_direction: dict[str, Decimal] = defaultdict(Decimal)
    by_payment: dict[str, Decimal] = defaultdict(Decimal)
    for record in selected:
        by_direction[record.direction] += record.total
        by_payment[record.payment_method] += record.total

    lines = [
        f"Отчёт за {MONTHS[now.month]} {now.year}",
        f"Записей: {len(selected)}",
        f"Сумма: {format_money(amount)} ₽",
        f"Комиссия: {format_money(commission)} ₽",
        f"Итого: {format_money(amount + commission)} ₽",
    ]
    if not selected:
        return "\n".join((*lines, "", "Записей за месяц нет."))
    lines.extend(("", "По направлениям:"))
    lines.extend(f"• {name}: {format_money(total)} ₽" for name, total in sorted(by_direction.items()))
    lines.extend(("", "По формам оплаты:"))
    lines.extend(f"• {name}: {format_money(total)} ₽" for name, total in sorted(by_payment.items()))
    lines.extend(("", "Записи:"))
    for record in selected:
        detail = (f"• {record.date} · {record.name} · {format_money(record.total)} ₽ · "
                  f"{record.direction} · {record.payment_method}")
        if record.comment:
            detail += f" · {record.comment}"
        lines.append(detail)
    return "\n".join(lines)


def chunk_report(report: str, max_length: int = 4000) -> list[str]:
    if max_length < 100:
        raise ValueError("Лимит части слишком мал")
    if len(report) <= max_length:
        return [report]
    lines = report.splitlines()
    context = lines[0]
    continuation = f"{context}\n(продолжение)"
    chunks: list[str] = []
    current = context
    for line in lines[1:]:
        pending = line
        while len(current) + 1 + len(pending) > max_length:
            available = max_length - len(current) - 1
            if available > 0:
                current += "\n" + pending[:available]
                pending = pending[available:]
            chunks.append(current)
            current = continuation
        current += "\n" + pending
    chunks.append(current)
    return chunks
