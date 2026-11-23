"""The Claude models you can pick in the bot (/model), and what they cost."""
from __future__ import annotations

from dataclasses import dataclass

from .models import Usage


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    blurb: str
    input: float  # USD per million input tokens
    output: float  # USD per million output tokens
    cache_read: float  # USD per million cached input tokens


MODELS: dict[str, ModelInfo] = {
    m.id: m
    for m in (
        ModelInfo("claude-haiku-5-5", "Haiku 5.5", "cheapest, well under 1 cent per homework", 0.10, 0.50, 0.01),
        ModelInfo("claude-sonnet-5-5", "Sonnet 5.5", "better with handwriting and tricky grammar, about 5 cents", 2.00, 10.00, 0.10),
        ModelInfo("claude-opus-5-5", "Opus 5.5", "most careful, about 10 cents", 4.00, 20.00, 0.20),
    )
}

# Haiku 5.5 costs more once a single request is over 100K input tokens (e.g. a very long PDF).
_HAIKU_LONG = (100_000, 0.50, 2.50, 0.05)

CACHE_WRITE_FACTOR = 1.25  # writing the 5-minute prompt cache costs 1.25x the input price


def label(model: str) -> str:
    info = MODELS.get(model)
    return info.label if info else model


def cost_usd(model: str, usage: Usage) -> float | None:
    """Estimated price of a request in US dollars, or None for a model we have no price for."""
    info = MODELS.get(model)
    if info is None:
        return None
    p_in, p_out, p_cache = info.input, info.output, info.cache_read
    total_in = usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens
    if model == "claude-haiku-5-5" and total_in > _HAIKU_LONG[0]:
        _, p_in, p_out, p_cache = _HAIKU_LONG
    return (
        usage.input_tokens * p_in
        + usage.cache_write_tokens * p_in * CACHE_WRITE_FACTOR
        + usage.cache_read_tokens * p_cache
        + usage.output_tokens * p_out
    ) / 1e6


def format_cost(model: str, usage: Usage) -> str:
    """One line for the tutor, e.g. 'Haiku 5.5 · 14,200 tokens in, 2,100 out · about 0.3 cents'."""
    tin = usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens
    line = f"{label(model)} · {tin:,} tokens in, {usage.output_tokens:,} out"
    usd = cost_usd(model, usage)
    if usd is None:
        return line + " · cost unknown (check console.anthropic.com)"
    cents = usd * 100
    shown = f"{cents:.2f}" if cents < 1 else f"{cents:.1f}"
    return line + f" · about {shown} cents"
