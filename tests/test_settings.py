"""Choosing the model and the homework size inside the bot, and the cost line after each homework."""
import asyncio

import pytest

from hwbot import handlers
from hwbot.models import Usage
from hwbot.pricing import cost_usd, format_cost
from hwbot.prompts import build_user_text
from hwbot.storage import DEFAULT_STUDENTS
from tests.fakes import Env
from tests.test_flow import PDF

NASTYA = DEFAULT_STUDENTS[0]  # 12 items per exercise


@pytest.fixture(autouse=True)
def fast_panel(monkeypatch):
    monkeypatch.setattr(handlers, "PANEL_DELAY", 0.05)


def test_cost_estimate():
    u = Usage(input_tokens=10_000, output_tokens=2_000)
    assert cost_usd("claude-haiku-5-5", u) == pytest.approx(0.002)  # 10K*0.10 + 2K*0.50 per million
    assert cost_usd("claude-sonnet-5-5", u) == pytest.approx(0.04)
    big = Usage(input_tokens=200_000)  # Haiku's higher price above 100K input tokens
    assert cost_usd("claude-haiku-5-5", big) == pytest.approx(0.10)
    assert cost_usd("some-other-model", u) is None
    line = format_cost("claude-haiku-5-5", Usage(input_tokens=9000, output_tokens=1500, cache_read_tokens=5000))
    assert line.startswith("Haiku 5.5 · 14,000 tokens in, 1,500 out · about ") and line.endswith(" cents")


def test_size_changes_the_prompt():
    common = dict(student=NASTYA, mode="g", history=[], instructions=[], pictures_available=False)
    assert "SHORT" in build_user_text(**common, size="short") and "about 6 items" in build_user_text(**common, size="short")
    assert "12 items" in build_user_text(**common, size="normal")
    assert "LONG" in build_user_text(**common, size="long") and "about 18 items" in build_user_text(**common, size="long")


def test_model_and_size_chosen_in_bot_are_used_and_cost_is_shown(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        assert env.app.model() == "claude-sonnet-5-5"  # from .env

        await env.say("/model")
        assert "model:claude-haiku-5-5" in env.session.last_buttons("model:")
        await env.press("model:claude-haiku-5-5")
        assert env.app.model() == "claude-haiku-5-5"
        assert env.store.prefs()["model"] == "claude-haiku-5-5"  # survives a restart

        await env.send_pdf(PDF)
        await env.settle()
        await env.press("stu:nastya")
        assert env.session.last_buttons("psize:") == ["psize:short", "psize:normal", "psize:long"]
        await env.press("psize:long")
        assert env.app.size() == "long"
        assert env.session.last_buttons("pmodel:") == [
            "pmodel:claude-haiku-5-5", "pmodel:claude-sonnet-5-5", "pmodel:claude-opus-5-5"]
        await env.press("pmodel:claude-opus-5-5")
        assert env.app.model() == "claude-opus-5-5"
        await env.press("pmodel:claude-haiku-5-5")  # switch back on the panel
        await env.press("mode:g")

        call = env.llm.calls[0]
        assert call["model"] == "claude-haiku-5-5" and call["size"] == "long"
        footer = [t for t in env.session.texts() if "tokens in" in t][-1]
        assert "Haiku 5.5" in footer and "cents" in footer and "Long" in footer
        assert any(b.startswith("regen:") for b in env.session.last_buttons())
        assert env.store.usage_this_month()[0]["model"] == "claude-haiku-5-5"

        await env.say("/size")
        await env.press("size:short")
        assert env.app.size() == "short"
    asyncio.run(go())
