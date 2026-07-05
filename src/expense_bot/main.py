"""Telegram transport. Domain modules remain importable without optional dependencies."""
import asyncio
import json
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import Config
from .handlers import ExpenseDraft, FlowError, STEPS, parse_callback, safe_callback
from .reporting import build_monthly_report, chunk_report, format_money
from .sheets import GoogleSheetsExpenseWriter, SheetWriteError, get_or_create_expense_worksheet
from .storage import JsonExpenseRepository

PROMPTS = {
    "date": "Шаг 1/7 — дата (ДД.ММ.ГГГГ)", "name": "Шаг 2/7 — наименование",
    "amount": "Шаг 3/7 — сумма", "commission": "Шаг 4/7 — комиссия (0, если нет)",
    "direction": "Шаг 5/7 — направление", "payment_method": "Шаг 6/7 — способ оплаты",
    "comment": "Шаг 7/7 — комментарий (можно отправить -)",
}


def format_expense_summary(expense) -> str:
    return (
        "Проверьте данные:\n"
        f"Дата: {expense.date}\nНаименование: {expense.name}\n"
        f"Сумма: {format_money(expense.amount)} ₽\nКомиссия: {format_money(expense.commission)} ₽\n"
        f"Итого: {format_money(expense.total)} ₽\nНаправление: {expense.direction}\n"
        f"Форма оплаты: {expense.payment_method}\nКомментарий: {expense.comment or '—'}"
    )


def _load_telegram_api():
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ConversationHandler, MessageHandler, filters
    except ImportError as exc:
        raise RuntimeError("Установите transport-зависимости: pip install 'telegram-expense-bot[telegram]'") from exc
    return type("TelegramApi", (), locals())


def build_application(config: Config, repository, writer, telegram_api=None, monotonic=None, nonce_factory=None):
    api = telegram_api or _load_telegram_api()
    monotonic = monotonic or time.monotonic
    nonce_factory = nonce_factory or (lambda: secrets.token_urlsafe(6))
    Button, Markup = api.InlineKeyboardButton, api.InlineKeyboardMarkup
    states = {name: index for index, name in enumerate((*STEPS, "confirm"))}
    choices = {"direction": config.directions, "payment_method": config.payment_methods}

    def menu():
        return Markup([[Button("+ Добавить расход", callback_data="add_expense")],
                       [Button("Итог за месяц", callback_data="month_total")],
                       [Button("Удалить все данные", callback_data="clear_all")]])

    async def invalidate(query):
        edit = getattr(query, "edit_message_reply_markup", None)
        if edit:
            await edit(reply_markup=None)

    async def prompt(message, step, draft=None):
        if step == "confirm":
            keyboard = Markup([[Button("Сохранить", callback_data="save"),
                                Button("Отменить", callback_data="cancel_entry")]])
            await message.reply_text(format_expense_summary(draft.build("preview")), reply_markup=keyboard)
            return
        keyboard = None
        if step in choices:
            keyboard = Markup([[Button(label, callback_data=safe_callback(step, index))]
                               for index, label in enumerate(choices[step])])
        await message.reply_text(PROMPTS[step], reply_markup=keyboard)

    async def start(update, context):
        await update.effective_message.reply_text("Учёт расходов", reply_markup=menu())

    async def add(update, context):
        if getattr(update, "callback_query", None):
            await update.callback_query.answer()
            message = update.callback_query.message
        else:
            message = update.effective_message
        context.user_data["draft"] = ExpenseDraft(config.directions, config.payment_methods)
        await prompt(message, "date")
        return states["date"]

    async def text_step(update, context):
        draft = context.user_data["draft"]
        step = STEPS[draft.position]
        try:
            next_step = draft.accept(step, "" if step == "comment" and update.message.text == "-" else update.message.text)
        except FlowError as exc:
            await update.message.reply_text(str(exc))
            return states[step]
        await prompt(update.message, next_step, draft)
        return states[next_step]

    async def choice_step(update, context):
        query = update.callback_query
        await query.answer()
        draft = context.user_data["draft"]
        step = STEPS[draft.position]
        try:
            index = parse_callback(query.data, step, len(choices[step]))
            next_step = draft.accept_choice(step, index)
        except (FlowError, KeyError) as exc:
            await query.message.reply_text(str(exc))
            return states[step]
        await prompt(query.message, next_step, draft)
        return states[next_step]

    async def cancel(update, context):
        draft = context.user_data.pop("draft", None)
        if draft:
            draft.cancel()
        query = getattr(update, "callback_query", None)
        if query:
            await query.answer()
            await invalidate(query)
        message = query.message if query else update.effective_message
        await message.reply_text("Добавление отменено.", reply_markup=menu())
        return api.ConversationHandler.END

    async def back(update, context):
        step = context.user_data["draft"].back()
        await prompt(update.effective_message, step)
        return states[step]

    async def confirm(update, context):
        query = getattr(update, "callback_query", None)
        if query:
            await query.answer()
            await invalidate(query)
        draft = context.user_data.pop("draft", None)
        message = query.message if query else update.message
        if draft is None:
            await message.reply_text("Это действие уже обработано.", reply_markup=menu())
            return api.ConversationHandler.END
        expense = draft.build(str(update.effective_user.id))
        repository.add(expense)
        try:
            await asyncio.to_thread(writer.write, expense)
        except SheetWriteError:
            await message.reply_text("Сохранено локально, но Google Sheets временно недоступна.", reply_markup=menu())
            return api.ConversationHandler.END
        await message.reply_text("Расход сохранён.", reply_markup=menu())
        return api.ConversationHandler.END

    async def month_total(update, context):
        query = update.callback_query
        await query.answer()
        now = datetime.now(ZoneInfo(config.timezone))
        report = build_monthly_report(repository.list_all(), now)
        chunks = chunk_report(report)
        for index, chunk in enumerate(chunks):
            await query.message.reply_text(chunk, reply_markup=menu() if index == len(chunks) - 1 else None)

    async def request_clear(update, context):
        query = update.callback_query
        await query.answer()
        nonce = nonce_factory()
        context.user_data["pending_clear"] = {"nonce": nonce, "expires": monotonic() + 300}
        keyboard = Markup([[Button("Да, удалить", callback_data=f"confirm_clear_all:{nonce}"),
                            Button("Отменить", callback_data=f"cancel_clear_all:{nonce}")]])
        await query.message.reply_text("Точно удалить все локальные данные?", reply_markup=keyboard)

    async def confirm_clear(update, context):
        query = update.callback_query
        await query.answer()
        pending = context.user_data.get("pending_clear")
        nonce = query.data.partition(":")[2]
        if not pending or nonce != pending["nonce"] or monotonic() > pending["expires"]:
            if pending and nonce == pending["nonce"]:
                context.user_data.pop("pending_clear", None)
            await invalidate(query)
            await query.message.reply_text("Подтверждение устарело или уже использовано.", reply_markup=menu())
            return
        context.user_data.pop("pending_clear", None)
        repository.clear()
        await invalidate(query)
        await query.message.reply_text("Все локальные данные удалены.", reply_markup=menu())

    async def cancel_clear(update, context):
        query = update.callback_query
        await query.answer()
        pending = context.user_data.get("pending_clear")
        nonce = query.data.partition(":")[2]
        if pending and nonce == pending["nonce"]:
            context.user_data.pop("pending_clear", None)
        await invalidate(query)
        await query.message.reply_text("Удаление отменено.", reply_markup=menu())

    conv = api.ConversationHandler(
        entry_points=[api.CommandHandler("add", add), api.CallbackQueryHandler(add, pattern="^add_expense$")],
        states={**{states[s]: ([api.CallbackQueryHandler(choice_step, pattern=f"^{s}:[0-9]+$")]
                              if s in choices else [api.MessageHandler(api.filters.TEXT & ~api.filters.COMMAND, text_step)])
                   for s in STEPS},
                states["confirm"]: [api.CallbackQueryHandler(confirm, pattern="^save$"),
                                    api.CallbackQueryHandler(cancel, pattern="^cancel_entry$"),
                                    api.CommandHandler("confirm", confirm)]},
        fallbacks=[api.CommandHandler("cancel", cancel), api.CommandHandler("back", back)],
    )
    app = api.Application.builder().token(config.telegram_token).build()
    app.add_handler(api.CommandHandler("start", start))
    app.add_handler(conv)
    for pattern, callback in (("^month_total$", month_total), ("^clear_all$", request_clear),
                              ("^confirm_clear_all:[A-Za-z0-9_-]+$", confirm_clear),
                              ("^cancel_clear_all:[A-Za-z0-9_-]+$", cancel_clear)):
        app.add_handler(api.CallbackQueryHandler(callback, pattern=pattern))
    return app


def main() -> None:
    config = Config.from_env()
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise RuntimeError("Установите Google-зависимости: pip install 'telegram-expense-bot[google]'") from exc
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    info = json.loads(config.credentials_json) if config.credentials_json else None
    creds = (Credentials.from_service_account_info(info, scopes=scopes) if info
             else Credentials.from_service_account_file(config.credentials_path, scopes=scopes))
    spreadsheet = gspread.authorize(creds).open_by_key(config.spreadsheet_id)
    worksheet = get_or_create_expense_worksheet(spreadsheet, (gspread.WorksheetNotFound,))
    build_application(config, JsonExpenseRepository(config.db_path), GoogleSheetsExpenseWriter(worksheet)).run_polling()


if __name__ == "__main__":
    main()
