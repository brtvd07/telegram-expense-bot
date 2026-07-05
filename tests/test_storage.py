import json
from decimal import Decimal
from pathlib import Path
import pytest

from expense_bot.models import Expense
from expense_bot.storage import JsonExpenseRepository, StorageError


def expense():
    return Expense.create("01.07.2026", "Домен", Decimal("700"), Decimal("0"), "Проект", "СБП", "", "demo")


def test_json_roundtrip_uses_strings_not_floats(tmp_path: Path):
    repo = JsonExpenseRepository(tmp_path / "nested" / "expenses.json")
    repo.add(expense())
    assert repo.list_all()[0].amount == Decimal("700")
    raw = json.loads((tmp_path / "nested" / "expenses.json").read_text())
    assert raw[0]["amount"] == "700"


def test_repository_uses_atomic_replace(tmp_path: Path, monkeypatch):
    target = tmp_path / "expenses.json"
    repo = JsonExpenseRepository(target)
    calls = []
    monkeypatch.setattr("expense_bot.storage.os.replace", lambda source, dest: calls.append((Path(source), Path(dest))))
    repo.add(expense())
    assert calls and calls[0][1] == target
    assert calls[0][0].parent == target.parent


def test_corrupted_storage_is_not_silently_lost(tmp_path: Path):
    target = tmp_path / "expenses.json"
    target.write_text("not json")
    with pytest.raises(StorageError, match="поврежден"):
        JsonExpenseRepository(target).list_all()
    assert target.read_text() == "not json"


def test_clear_uses_repository_write_path(tmp_path: Path):
    repo = JsonExpenseRepository(tmp_path / "expenses.json")
    repo.add(expense())
    repo.clear()
    assert repo.list_all() == []


def test_non_finite_numeric_json_is_reported_as_storage_error(tmp_path: Path):
    target = tmp_path / "expenses.json"
    payload = JsonExpenseRepository._encode(expense())
    payload["amount"] = "not-decimal"
    target.write_text(json.dumps([payload]))
    with pytest.raises(StorageError, match="поврежден"):
        JsonExpenseRepository(target).list_all()
