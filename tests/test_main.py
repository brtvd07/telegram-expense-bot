import asyncio
from datetime import datetime
from decimal import Decimal
import threading
from types import SimpleNamespace

from expense_bot.config import Config
from expense_bot.main import build_application, format_expense_summary
from expense_bot.models import Expense
from expense_bot.sheets import SheetWriteError


class Message:
    def __init__(self, text=""): self.text = text; self.replies = []
    async def reply_text(self, text, **kwargs): self.replies.append((text, kwargs))


class Query:
    def __init__(self, data, message): self.data = data; self.message = message; self.answered = False; self.invalidated = False
    async def answer(self): self.answered = True
    async def edit_message_reply_markup(self, reply_markup=None): self.invalidated = reply_markup is None


class Handler:
    def __init__(self, *args, **kwargs):
        self.command = args[0] if len(args) == 2 else None
        self.callback = args[-1]
        self.pattern = kwargs.get("pattern")


class Conversation(Handler):
    END = -1
    def __init__(self, **kwargs): self.__dict__.update(kwargs)


class App:
    def __init__(self): self.handlers = []
    def add_handler(self, handler): self.handlers.append(handler)


class Builder:
    def token(self, token): return self
    def build(self): return App()


class Button:
    def __init__(self, text, callback_data): self.text = text; self.callback_data = callback_data


class Markup:
    def __init__(self, keyboard): self.inline_keyboard = keyboard


class Repo:
    def __init__(self, records=()): self.records = list(records); self.clear_calls = 0
    def add(self, expense): self.records.append(expense)
    def list_all(self): return list(self.records)
    def clear(self): self.clear_calls += 1; self.records.clear()


class Writer:
    def __init__(self): self.records = []; self.thread = None
    def write(self, expense): self.thread = threading.current_thread(); self.records.append(expense)


API = SimpleNamespace(
    InlineKeyboardButton=Button, InlineKeyboardMarkup=Markup,
    Application=SimpleNamespace(builder=lambda: Builder()),
    CallbackQueryHandler=Handler, CommandHandler=Handler,
    ConversationHandler=Conversation, MessageHandler=Handler,
    filters=SimpleNamespace(TEXT=1, COMMAND=2),
)


def config():
    return Config("token", "sheet", "{}", None, ("Офис",), ("Счёт",), "unused")


def expense():
    return Expense("04.07.2026", "Хостинг", Decimal("100"), Decimal("5"), "Офис", "Счёт",
                   "июль", "42", datetime(2026, 7, 4, 12, 0))


def prepared_draft():
    from expense_bot.handlers import ExpenseDraft
    draft = ExpenseDraft(("Офис",), ("Счёт",))
    for step, value in zip(("date", "name", "amount", "commission", "direction", "payment_method", "comment"),
                           ("04.07.2026", "Хостинг", "100", "5", "Офис", "Счёт", "июль")):
        draft.accept(step, value)
    return draft


def callback_handler(app, pattern):
    return next(h for h in app.handlers if getattr(h, "pattern", None) == pattern)


def test_summary_contains_all_entered_fields():
    text = format_expense_summary(expense())
    for value in ("04.07.2026", "Хостинг", "100", "5", "105", "Офис", "Счёт", "июль"):
        assert value in text


def test_start_menu_monthly_total_and_guarded_clear_callbacks():
    repo = Repo([expense()]); app = build_application(config(), repo, Writer(), telegram_api=API,
                                                       monotonic=lambda: 100, nonce_factory=lambda: "nonce1")
    start = next(h for h in app.handlers if h.command == "start")
    message = Message(); update = SimpleNamespace(effective_message=message)
    asyncio.run(start.callback(update, SimpleNamespace(user_data={})))
    callbacks = [button.callback_data for row in message.replies[-1][1]["reply_markup"].inline_keyboard for button in row]
    assert callbacks == ["add_expense", "month_total", "clear_all"]

    month = callback_handler(app, "^month_total$")
    query = Query("month_total", message)
    asyncio.run(month.callback(SimpleNamespace(callback_query=query), SimpleNamespace(user_data={})))
    assert "105,00 ₽" in message.replies[-1][0]

    clear = callback_handler(app, "^clear_all$"); context = SimpleNamespace(user_data={})
    asyncio.run(clear.callback(SimpleNamespace(callback_query=Query("clear_all", message)), context))
    assert repo.clear_calls == 0
    assert message.replies[-1][1]["reply_markup"].inline_keyboard[0][0].callback_data == "confirm_clear_all:nonce1"
    confirm = callback_handler(app, "^confirm_clear_all:[A-Za-z0-9_-]+$")
    query = Query("confirm_clear_all:nonce1", message)
    asyncio.run(confirm.callback(SimpleNamespace(callback_query=query), context))
    assert repo.clear_calls == 1
    assert query.invalidated
    repo.records.append(expense())
    asyncio.run(confirm.callback(SimpleNamespace(callback_query=Query("confirm_clear_all:nonce1", message)), context))
    assert len(repo.records) == 1


def test_step_seven_shows_summary_and_save_cancel_callbacks_then_saves():
    repo = Repo(); writer = Writer(); app = build_application(config(), repo, writer, telegram_api=API)
    conv = next(h for h in app.handlers if isinstance(h, Conversation))
    draft = SimpleNamespace(position=6)
    real_draft_data = {"draft": draft}
    # Exercise the actual text callback with a fully prepared domain draft.
    from expense_bot.handlers import ExpenseDraft
    prepared = ExpenseDraft(("Офис",), ("Счёт",))
    for step, value in zip(("date", "name", "amount", "commission", "direction", "payment_method"),
                           ("04.07.2026", "Хостинг", "100", "5", "Офис", "Счёт")):
        prepared.accept(step, value)
    context = SimpleNamespace(user_data={"draft": prepared})
    message = Message("июль")
    asyncio.run(conv.states[6][0].callback(SimpleNamespace(message=message), context))
    markup = message.replies[-1][1]["reply_markup"]
    assert [b.callback_data for row in markup.inline_keyboard for b in row] == ["save", "cancel_entry"]
    assert "Хостинг" in message.replies[-1][0]

    save_handler = next(h for h in conv.states[7] if h.pattern == "^save$")
    update = SimpleNamespace(callback_query=Query("save", message), effective_user=SimpleNamespace(id=42))
    asyncio.run(save_handler.callback(update, context))
    assert len(repo.records) == len(writer.records) == 1
    assert writer.thread is not threading.current_thread()
    assert update.callback_query.invalidated
    asyncio.run(save_handler.callback(update, context))
    assert len(repo.records) == len(writer.records) == 1
    assert "уже обработано" in message.replies[-1][0]


def test_expired_clear_nonce_and_remote_sheet_error_are_safe():
    clock = [100.0]; repo = Repo([expense()])
    app = build_application(config(), repo, Writer(), telegram_api=API,
                            monotonic=lambda: clock[0], nonce_factory=lambda: "short")
    context = SimpleNamespace(user_data={}); message = Message()
    clear = callback_handler(app, "^clear_all$")
    asyncio.run(clear.callback(SimpleNamespace(callback_query=Query("clear_all", message)), context))
    clock[0] = 401.0
    confirm = callback_handler(app, "^confirm_clear_all:[A-Za-z0-9_-]+$")
    asyncio.run(confirm.callback(SimpleNamespace(callback_query=Query("confirm_clear_all:short", message)), context))
    assert repo.clear_calls == 0 and len(repo.records) == 1

    class BrokenWriter:
        def write(self, expense): raise SheetWriteError("offline")
    app = build_application(config(), repo, BrokenWriter(), telegram_api=API)
    conv = next(h for h in app.handlers if isinstance(h, Conversation))
    save = next(h for h in conv.states[7] if h.pattern == "^save$")
    context = SimpleNamespace(user_data={"draft": prepared_draft()})
    update = SimpleNamespace(callback_query=Query("save", message), effective_user=SimpleNamespace(id=42))
    asyncio.run(save.callback(update, context))
    assert len(repo.records) == 2
    assert "Сохранено локально" in message.replies[-1][0]
