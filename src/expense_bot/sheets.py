from .models import Expense

EXPENSE_HEADERS = (
    "Дата", "Наименование", "Сумма", "Комиссия", "Итого", "Направление", "Форма оплаты",
    "Комментарий", "Кто добавил", "Время записи",
)


class SheetWriteError(RuntimeError): pass


def safe_sheet_text(value: str) -> str:
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def get_or_create_expense_worksheet(spreadsheet, not_found_errors=(LookupError,)):
    try:
        worksheet = spreadsheet.worksheet("Расходы")
    except not_found_errors:
        worksheet = spreadsheet.add_worksheet(title="Расходы", rows=1000, cols=10)
    try:
        if worksheet.row_values(1) != list(EXPENSE_HEADERS):
            worksheet.update("A1:J1", [list(EXPENSE_HEADERS)])
    except Exception as exc:
        raise SheetWriteError("Не удалось подготовить лист «Расходы»") from exc
    return worksheet


class GoogleSheetsExpenseWriter:
    def __init__(self, worksheet): self.worksheet = worksheet

    def write(self, x: Expense) -> None:
        row = [safe_sheet_text(x.date), safe_sheet_text(x.name), str(x.amount), str(x.commission), str(x.total),
               safe_sheet_text(x.direction), safe_sheet_text(x.payment_method), safe_sheet_text(x.comment),
               safe_sheet_text(x.added_by), x.created_at.isoformat()]
        try:
            self.worksheet.append_row(row, value_input_option="USER_ENTERED")
        except Exception as exc:
            raise SheetWriteError("Не удалось записать расход в Google Sheets") from exc
