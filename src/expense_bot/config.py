from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(RuntimeError): pass


@dataclass(frozen=True, slots=True)
class Config:
    telegram_token: str
    spreadsheet_id: str
    credentials_json: str | None
    credentials_path: str | None
    directions: tuple[str, ...]
    payment_methods: tuple[str, ...]
    db_path: Path
    timezone: str = "Europe/Moscow"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        e = os.environ if env is None else env
        required = [key for key in ("TELEGRAM_BOT_TOKEN", "GOOGLE_SPREADSHEET_ID") if not e.get(key)]
        if not e.get("GOOGLE_CREDENTIALS_JSON") and not e.get("GOOGLE_APPLICATION_CREDENTIALS"):
            required.append("GOOGLE_CREDENTIALS_JSON или GOOGLE_APPLICATION_CREDENTIALS")
        if required: raise ConfigError("Не заданы: " + ", ".join(required))
        placeholders = {"change-me", "your-token", "replace-me"}
        if any(e.get(k, "").strip().lower() in placeholders for k in (
            "TELEGRAM_BOT_TOKEN", "GOOGLE_SPREADSHEET_ID", "GOOGLE_CREDENTIALS_JSON",
            "GOOGLE_APPLICATION_CREDENTIALS",
        )):
            raise ConfigError("Конфигурация содержит заполнитель вместо реального значения")
        credentials_json = e.get("GOOGLE_CREDENTIALS_JSON")
        if credentials_json:
            try:
                json.loads(credentials_json)
            except json.JSONDecodeError as exc:
                raise ConfigError("GOOGLE_CREDENTIALS_JSON содержит некорректный JSON") from exc
        split = lambda key, default: tuple(x.strip() for x in e.get(key, default).split(",") if x.strip())
        directions = split("EXPENSE_DIRECTIONS", "Проект,Офис,Маркетинг")
        payment_methods = split("PAYMENT_METHODS", "СБП,Счёт,Наличные")
        if not directions or not payment_methods:
            raise ConfigError("Каждый список вариантов должен содержать хотя бы одно значение")
        timezone = e.get("EXPENSE_TIMEZONE", "Europe/Moscow")
        try:
            ZoneInfo(timezone)
        except ZoneInfoNotFoundError as exc:
            raise ConfigError("EXPENSE_TIMEZONE содержит неизвестную таймзону") from exc
        return cls(e["TELEGRAM_BOT_TOKEN"], e["GOOGLE_SPREADSHEET_ID"], credentials_json,
                   e.get("GOOGLE_APPLICATION_CREDENTIALS"), directions, payment_methods,
                   Path(e.get("EXPENSE_DB_PATH", "data/expenses.json")), timezone)
