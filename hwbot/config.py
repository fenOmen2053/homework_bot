"""Settings, read from the .env file in the project folder."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_MODEL = "claude-sonnet-5-5"  # cheaper alternative: claude-haiku-5-5


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    anthropic_api_key: str
    unsplash_key: str  # empty string = pictures switched off
    allowed_user_ids: frozenset[int]
    model: str
    max_output_tokens: int
    data_dir: Path
    examples_dir: Path
    fonts_dir: Path


def _ids(raw: str) -> frozenset[int]:
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part:
            out.add(int(part))
    return frozenset(out)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")

    missing = [k for k in ("TELEGRAM_BOT_TOKEN", "ANTHROPIC_API_KEY") if not os.getenv(k, "").strip()]
    if missing:
        raise SystemExit(
            "Missing in .env: " + ", ".join(missing) + "\n"
            "Copy .env.example to .env and fill it in (see README.md, step 4)."
        )
    try:
        allowed = _ids(os.getenv("ALLOWED_USER_IDS", ""))
    except ValueError:
        raise SystemExit("ALLOWED_USER_IDS in .env must be numbers separated by commas, e.g. 123456789")

    return Settings(
        telegram_token=os.environ["TELEGRAM_BOT_TOKEN"].strip(),
        anthropic_api_key=os.environ["ANTHROPIC_API_KEY"].strip(),
        unsplash_key=os.getenv("UNSPLASH_ACCESS_KEY", "").strip(),
        allowed_user_ids=allowed,
        model=os.getenv("CLAUDE_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        max_output_tokens=int(os.getenv("MAX_OUTPUT_TOKENS", "16000")),
        data_dir=ROOT / "data",
        examples_dir=ROOT / "examples",
        fonts_dir=ROOT / "fonts",
    )
