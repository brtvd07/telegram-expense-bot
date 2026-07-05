from decimal import Decimal
import pytest

from expense_bot.handlers import ExpenseDraft, FlowError, parse_callback, safe_callback


def test_seven_step_draft_validates_and_builds_expense():
    draft = ExpenseDraft()
    assert draft.accept("date", "31.07.2026") == "name"
    assert draft.accept("name", "Хостинг") == "amount"
    assert draft.accept("amount", "1 200,50") == "commission"
    assert draft.accept("commission", "10") == "direction"
    assert draft.accept("direction", "Проект") == "payment_method"
    assert draft.accept("payment_method", "СБП") == "comment"
    assert draft.accept("comment", "июль") == "confirm"
    assert draft.build("demo").total == Decimal("1210.50")


def test_back_and_cancel_do_not_create_record():
    draft = ExpenseDraft()
    draft.accept("date", "01.07.2026")
    assert draft.back() == "date"
    draft.cancel()
    with pytest.raises(FlowError, match="отменено"):
        draft.build("demo")


def test_safe_callback_is_short_and_contains_no_user_text():
    value = safe_callback("direction", 4)
    assert value == "direction:4"
    assert len(value.encode()) <= 64


def test_callback_parser_rejects_tampering():
    assert parse_callback("payment_method:2", "payment_method", 3) == 2
    with pytest.raises(FlowError, match="кнопка"):
        parse_callback("payment_method:9", "payment_method", 3)


def test_configured_choices_are_injected_and_validated():
    draft = ExpenseDraft(directions=("Офис",), payment_methods=("Счёт",))
    draft.accept("date", "01.07.2026")
    draft.accept("name", "Бумага")
    draft.accept("amount", "100")
    draft.accept("commission", "0")
    with pytest.raises(FlowError, match="направлен"):
        draft.accept("direction", "Личное")
    assert draft.accept_choice("direction", 0) == "payment_method"
    with pytest.raises(FlowError, match="способ"):
        draft.accept_choice("payment_method", 1)
    assert draft.accept_choice("payment_method", 0) == "comment"


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "not-a-number"])
def test_conversation_rejects_non_finite_or_invalid_money_as_flow_error(value):
    draft = ExpenseDraft()
    draft.accept("date", "01.07.2026")
    draft.accept("name", "API")
    with pytest.raises(FlowError, match="сумм"):
        draft.accept("amount", value)
