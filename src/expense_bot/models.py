from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Expense:
    date: str
    name: str
    amount: Decimal
    commission: Decimal
    direction: str
    payment_method: str
    comment: str
    added_by: str
    created_at: datetime

    def __post_init__(self) -> None:
        try:
            datetime.strptime(self.date, "%d.%m.%Y")
        except ValueError as exc:
            raise ValueError("Дата должна иметь формат ДД.ММ.ГГГГ") from exc
        for field in ("amount", "commission"):
            value = getattr(self, field)
            if not isinstance(value, Decimal):
                raise TypeError(f"{field} должен быть Decimal")
            if not value.is_finite():
                raise ValueError(f"{field} должен быть конечным числом")
            if value < 0:
                raise ValueError(f"{field} не может быть отрицательной величиной")
        if not self.name.strip():
            raise ValueError("Наименование обязательно")

    @property
    def total(self) -> Decimal:
        return self.amount + self.commission

    @classmethod
    def create(cls, date: str, name: str, amount: Decimal, commission: Decimal,
               direction: str, payment_method: str, comment: str, added_by: str) -> "Expense":
        return cls(date, name, amount, commission, direction, payment_method,
                   comment, added_by, datetime.now().astimezone())
