from datetime import datetime
from decimal import Decimal, DecimalException

from .models import Expense

STEPS = ("date", "name", "amount", "commission", "direction", "payment_method", "comment")


class FlowError(ValueError): pass


def parse_decimal(text: str) -> Decimal:
    try:
        value = Decimal(text.replace(" ", "").replace(",", "."))
        if not value.is_finite():
            raise FlowError("Введите конечную сумму числом")
        return value
    except DecimalException as exc:
        raise FlowError("Введите сумму числом") from exc


def safe_callback(kind: str, index: int) -> str:
    value = f"{kind}:{index}"
    if len(value.encode("utf-8")) > 64:
        raise ValueError("callback_data превышает лимит Telegram")
    return value


def parse_callback(value: str, expected_kind: str, choice_count: int) -> int:
    try:
        kind, raw_index = value.split(":", 1)
        index = int(raw_index)
    except (ValueError, AttributeError) as exc:
        raise FlowError("Недопустимая кнопка") from exc
    if kind != expected_kind or index < 0 or index >= choice_count:
        raise FlowError("Недопустимая кнопка")
    return index


class ExpenseDraft:
    def __init__(self, directions: tuple[str, ...] = (), payment_methods: tuple[str, ...] = ()):
        self.values: dict[str, object] = {}
        self.position = 0
        self.cancelled = False
        self.choices = {"direction": directions, "payment_method": payment_methods}

    def accept(self, step: str, text: str) -> str:
        if self.cancelled or step != STEPS[self.position]:
            raise FlowError("Неверный или отменённый шаг")
        value = text.strip()
        if step == "date":
            try: datetime.strptime(value, "%d.%m.%Y")
            except ValueError as exc: raise FlowError("Введите дату в формате ДД.ММ.ГГГГ") from exc
        elif step in {"amount", "commission"}:
            value = parse_decimal(value)
            if value < 0: raise FlowError("Сумма не может быть отрицательной")
        elif self.choices.get(step) and value not in self.choices[step]:
            label = "направление" if step == "direction" else "способ оплаты"
            raise FlowError(f"Выберите {label} из списка")
        elif not value and step != "comment":
            raise FlowError("Значение обязательно")
        self.values[step] = value
        self.position += 1
        return "confirm" if self.position == len(STEPS) else STEPS[self.position]

    def accept_choice(self, step: str, index: int) -> str:
        choices = self.choices.get(step, ())
        if index < 0 or index >= len(choices):
            label = "направление" if step == "direction" else "способ оплаты"
            raise FlowError(f"Недопустимый {label}")
        return self.accept(step, choices[index])

    def back(self) -> str:
        if self.position:
            self.position -= 1
            self.values.pop(STEPS[self.position], None)
        return STEPS[self.position]

    def cancel(self) -> None:
        self.cancelled = True
        self.values.clear()

    def build(self, added_by: str) -> Expense:
        if self.cancelled: raise FlowError("Добавление отменено")
        if self.position != len(STEPS): raise FlowError("Заполнены не все шаги")
        return Expense.create(added_by=added_by, **self.values)
