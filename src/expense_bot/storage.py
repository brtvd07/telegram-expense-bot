import json
import os
import tempfile
import threading
from datetime import datetime
from decimal import Decimal, DecimalException
from pathlib import Path

from .models import Expense


class StorageError(RuntimeError):
    pass


class JsonExpenseRepository:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._lock = threading.RLock()

    def list_all(self) -> list[Expense]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(payload, list):
                    raise ValueError("root is not a list")
                return [self._decode(item) for item in payload]
            except (OSError, ValueError, TypeError, KeyError, DecimalException) as exc:
                raise StorageError("Файл расходов поврежден или содержит недопустимые данные") from exc

    def add(self, expense: Expense) -> None:
        with self._lock:
            records = self.list_all()
            records.append(expense)
            self._write(records)

    def clear(self) -> None:
        with self._lock:
            self._write([])

    def _write(self, records: list[Expense]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=f".{self.path.name}.", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump([self._encode(x) for x in records], stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        except Exception:
            try: os.unlink(name)
            except FileNotFoundError: pass
            raise

    @staticmethod
    def _encode(x: Expense) -> dict[str, str]:
        return {"date": x.date, "name": x.name, "amount": str(x.amount),
                "commission": str(x.commission), "direction": x.direction,
                "payment_method": x.payment_method, "comment": x.comment,
                "added_by": x.added_by, "created_at": x.created_at.isoformat()}

    @staticmethod
    def _decode(x: dict[str, str]) -> Expense:
        return Expense(date=x["date"], name=x["name"], amount=Decimal(x["amount"]),
                       commission=Decimal(x["commission"]), direction=x["direction"],
                       payment_method=x["payment_method"], comment=x["comment"],
                       added_by=x["added_by"], created_at=datetime.fromisoformat(x["created_at"]))
