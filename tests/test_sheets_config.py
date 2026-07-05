from decimal import Decimal
import pytest

from expense_bot.config import Config, ConfigError
from expense_bot.models import Expense
from expense_bot.sheets import (EXPENSE_HEADERS, GoogleSheetsExpenseWriter, SheetWriteError,
                                get_or_create_expense_worksheet)


def sample():
    return Expense.create("02.07.2026", "API", Decimal("1200.50"), Decimal("12.50"), "Проект", "СБП", "июль", "demo")


def test_sheet_adapter_maps_row_and_wraps_errors():
    class Sheet:
        def __init__(self): self.row = None
        def append_row(self, row, value_input_option=None): self.row = (row, value_input_option)
    sheet = Sheet()
    GoogleSheetsExpenseWriter(sheet).write(sample())
    assert sheet.row[0][:7] == ["02.07.2026", "API", "1200.50", "12.50", "1213.00", "Проект", "СБП"]
    assert sheet.row[1] == "USER_ENTERED"

    class Broken:
        def append_row(self, *args, **kwargs): raise RuntimeError("network")
    with pytest.raises(SheetWriteError, match="Не удалось"):
        GoogleSheetsExpenseWriter(Broken()).write(sample())


def test_sheet_adapter_escapes_formula_text_but_keeps_numeric_cells():
    class Sheet:
        def append_row(self, row, value_input_option=None): self.row = row; self.option = value_input_option
    sheet = Sheet()
    unsafe = Expense.create("02.07.2026", "=IMPORTXML(A1)", Decimal("12.50"), Decimal("0.50"),
                            "+Проект", "@СБП", "-cmd", "=user")
    GoogleSheetsExpenseWriter(sheet).write(unsafe)
    assert sheet.row[1] == "'=IMPORTXML(A1)"
    assert sheet.row[2:5] == ["12.50", "0.50", "13.00"]
    assert sheet.row[5:9] == ["'+Проект", "'@СБП", "'-cmd", "'=user"]
    assert sheet.option == "USER_ENTERED"


def test_selects_named_worksheet_and_ensures_exact_header():
    class Worksheet:
        def __init__(self): self.updated = None
        def row_values(self, row): return ["старое"]
        def update(self, range_name, values): self.updated = (range_name, values)
    class Spreadsheet:
        def __init__(self): self.requested = None; self.sheet = Worksheet()
        def worksheet(self, title): self.requested = title; return self.sheet
    spreadsheet = Spreadsheet()
    sheet = get_or_create_expense_worksheet(spreadsheet)
    assert spreadsheet.requested == "Расходы"
    assert sheet.updated == ("A1:J1", [list(EXPENSE_HEADERS)])


def test_creates_missing_expense_worksheet():
    class Spreadsheet:
        def worksheet(self, title): raise LookupError(title)
        def add_worksheet(self, **kwargs): self.created = kwargs; return Worksheet()
    class Worksheet:
        def row_values(self, row): return []
        def update(self, range_name, values): self.header = values
    spreadsheet = Spreadsheet()
    sheet = get_or_create_expense_worksheet(spreadsheet)
    assert spreadsheet.created == {"title": "Расходы", "rows": 1000, "cols": 10}
    assert sheet.header == [list(EXPENSE_HEADERS)]


def test_config_reports_missing_and_placeholder_values():
    with pytest.raises(ConfigError, match="TELEGRAM_BOT_TOKEN"):
        Config.from_env({})
    env = {"TELEGRAM_BOT_TOKEN": "change-me", "GOOGLE_SPREADSHEET_ID": "sheet", "GOOGLE_CREDENTIALS_JSON": "{}"}
    with pytest.raises(ConfigError, match="заполнитель"):
        Config.from_env(env)


def test_config_rejects_malformed_credentials_json_without_echoing_secret():
    marker = "do-" + "not-echo"
    secret = '{"opaque_field":"' + marker + '"'
    env = {"TELEGRAM_BOT_TOKEN": "123:real", "GOOGLE_SPREADSHEET_ID": "sheet",
           "GOOGLE_CREDENTIALS_JSON": secret}
    with pytest.raises(ConfigError, match="некорректный JSON") as caught:
        Config.from_env(env)
    assert marker not in str(caught.value)
    env = {"TELEGRAM_BOT_TOKEN": "123:real", "GOOGLE_SPREADSHEET_ID": "sheet",
           "GOOGLE_APPLICATION_CREDENTIALS": "replace-me"}
    with pytest.raises(ConfigError, match="заполнитель"):
        Config.from_env(env)


def test_categories_are_configurable():
    env = {"TELEGRAM_BOT_TOKEN": "123:real", "GOOGLE_SPREADSHEET_ID": "sheet", "GOOGLE_CREDENTIALS_JSON": "{}",
           "EXPENSE_DIRECTIONS": "Маркетинг,Офис", "PAYMENT_METHODS": "СБП,Счёт"}
    config = Config.from_env(env)
    assert config.directions == ("Маркетинг", "Офис")
    assert config.payment_methods == ("СБП", "Счёт")


@pytest.mark.parametrize("key", ["EXPENSE_DIRECTIONS", "PAYMENT_METHODS"])
def test_config_rejects_empty_choice_lists(key):
    env = {"TELEGRAM_BOT_TOKEN": "123:real", "GOOGLE_SPREADSHEET_ID": "sheet",
           "GOOGLE_CREDENTIALS_JSON": "{}", key: " , "}
    with pytest.raises(ConfigError, match="список"):
        Config.from_env(env)
