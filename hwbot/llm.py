"""Talking to Claude."""
from __future__ import annotations

import base64
import io
import logging

import anthropic
from PIL import Image, ImageOps
from pydantic import ValidationError

from .config import Settings
from .models import Homework, NoteItem, Student, Usage, parse_homework
from .prompts import HOMEWORK_TOOL, build_system_blocks, build_user_text

log = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 4_500_000  # API limit is 5 MB per image


class HomeworkGenerationError(Exception):
    """Something went wrong; the message is safe to show to the tutor."""


def prepare_image(data: bytes) -> tuple[bytes, str]:
    """Fix phone-photo rotation and shrink very large photos. Returns (bytes, media_type)."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((2400, 2400))  # only ever shrinks
    quality = 88
    while True:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality)
        if buf.tell() <= MAX_IMAGE_BYTES or quality <= 50:
            return buf.getvalue(), "image/jpeg"
        quality -= 15


def build_content(notes: list[NoteItem]) -> list[dict]:
    blocks: list[dict] = []
    total = len(notes)
    for n, note in enumerate(notes, 1):
        label = f"Lesson notes, part {n} of {total} ({note.short()}):"
        blocks.append({"type": "text", "text": label})
        if note.kind == "pdf":
            blocks.append({
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(note.data).decode()},
            })
        elif note.kind == "image":
            blocks.append({
                "type": "image",
                "source": {"type": "base64", "media_type": note.media_type, "data": base64.standard_b64encode(note.data).decode()},
            })
        else:
            blocks.append({"type": "text", "text": note.text})
    return blocks


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, HomeworkGenerationError):
        return str(exc)
    if isinstance(exc, anthropic.AuthenticationError):
        return "Claude rejected the API key. Check ANTHROPIC_API_KEY in your .env file."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return "Your Claude API account is not allowed to use this model. Check CLAUDE_MODEL in .env."
    if isinstance(exc, anthropic.RateLimitError):
        return "Claude is busy or the rate limit was hit. Wait a minute and press the button again."
    if isinstance(exc, anthropic.BadRequestError):
        msg = str(exc)
        if "credit balance" in msg.lower():
            return "Your Claude API balance is empty. Add credits at console.anthropic.com (Plans & Billing), then try again."
        return f"Claude could not process these notes: {msg[:300]}"
    if isinstance(exc, anthropic.APIConnectionError):
        return "Could not reach Claude (network problem). Check your internet and try again."
    if isinstance(exc, anthropic.APIStatusError):
        return f"Claude returned an error ({exc.status_code}). Try again in a moment."
    return f"Unexpected error: {type(exc).__name__}: {exc}"


class LLMService:
    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None):
        self.settings = settings
        self.client = client or anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        self.system = build_system_blocks(settings.examples_dir)

    async def generate_homework(
        self,
        *,
        student: Student,
        mode: str,
        notes: list[NoteItem],
        instructions: list[str],
        history: list[dict],
        pictures_available: bool,
        previous: Homework | None = None,
        feedback: str | None = None,
        model: str | None = None,
        size: str = "normal",
    ) -> tuple[Homework, Usage]:
        content = build_content(notes)
        content.append({
            "type": "text",
            "text": build_user_text(
                student=student, mode=mode, history=history, instructions=instructions,
                pictures_available=pictures_available, previous=previous, feedback=feedback, size=size,
            ),
        })

        usage = Usage()
        last_problem = ""
        for attempt in range(2):  # one retry if the answer comes back malformed
            resp = await self.client.messages.create(
                model=model or self.settings.model,
                max_tokens=self.settings.max_output_tokens,
                system=self.system,
                tools=[HOMEWORK_TOOL],
                # Newer models (Sonnet 5.5, Opus 5.5...) reject a forced tool_choice, so Claude
                # picks the tool itself; the prompt tells it to, and strict mode keeps the format exact.
                tool_choice={"type": "auto", "disable_parallel_tool_use": True},
                messages=[{"role": "user", "content": content}],
            )
            u = resp.usage
            usage.input_tokens += u.input_tokens or 0
            usage.output_tokens += u.output_tokens or 0
            usage.cache_write_tokens += getattr(u, "cache_creation_input_tokens", 0) or 0
            usage.cache_read_tokens += getattr(u, "cache_read_input_tokens", 0) or 0

            if resp.stop_reason == "max_tokens":
                last_problem = "The homework was cut off because it got too long."
                continue
            block = next((b for b in resp.content if b.type == "tool_use" and b.name == HOMEWORK_TOOL["name"]), None)
            if block is None:
                last_problem = "Claude did not return a homework."
                continue
            try:
                hw = parse_homework(block.input)
            except ValidationError as e:
                log.warning("Malformed homework from model: %s", e)
                last_problem = "Claude returned the homework in an unexpected format."
                continue
            if not hw.sections:
                last_problem = "Claude returned an empty homework."
                continue
            return hw, usage

        raise HomeworkGenerationError(last_problem + " Please press the button to try again.")
