"""Homework as Telegram messages (HTML): the student version, and the tutor's answer key."""
from __future__ import annotations

from html import escape as _escape

from .models import Homework, Section

def escape(s: str) -> str:
    return _escape(s, quote=False)


LIMIT = 3800  # Telegram allows 4096 characters per message; keep a margin


def _chunk(blocks: list[list[str]]) -> list[str]:
    """Join blocks of lines into messages, never splitting a block unless it is itself too long."""
    messages: list[str] = []
    current = ""
    for block in blocks:
        text = "\n".join(block)
        if len(text) > LIMIT:  # a very long block: split by lines
            if current:
                messages.append(current)
                current = ""
            buf = ""
            for line in block:
                if len(buf) + len(line) + 1 > LIMIT:
                    messages.append(buf)
                    buf = ""
                buf += ("\n" if buf else "") + line
            current = buf
            continue
        if current and len(current) + len(text) + 2 > LIMIT:
            messages.append(current)
            current = ""
        current += ("\n\n" if current else "") + text
    if current:
        messages.append(current)
    return messages


def _student_block(s: Section) -> list[str]:
    lines: list[str] = []
    if s.heading:
        lines.append(f"<b>{escape(s.heading)}</b>")
    if s.instruction:
        lines.append(escape(s.instruction))
    if s.type == "vocab_list":
        for it in s.items:
            lines.append(f"{escape(it.text)} - {escape(it.answer)}" if it.answer else escape(it.text))
    elif s.type == "exercise":
        for n, it in enumerate(s.items, 1):
            lines.append(f"{n}. {escape(it.text)}")
    else:  # speaking / writing prompts
        for it in s.items:
            lines.append(f"• {escape(it.text)}")
    return lines


def homework_messages(hw: Homework) -> list[str]:
    """What the student reads. Safe to forward as it is (no answers)."""
    return _chunk([_student_block(s) for s in hw.sections])


def key_messages(hw: Homework) -> list[str]:
    """Answer key for the tutor. Answers are hidden behind spoilers (tap to reveal)."""
    blocks: list[list[str]] = []
    for s in hw.sections:
        if s.type == "vocab_list":
            continue
        rows = [(n, it) for n, it in enumerate(s.items, 1) if it.answer.strip()]
        if not rows:
            continue
        lines = [f"<b>{escape(s.heading)}</b>" if s.heading else ""]
        for n, it in rows:
            lines.append(f"{n}. <tg-spoiler>{escape(it.answer)}</tg-spoiler>")
        blocks.append([x for x in lines if x])
    if not blocks:
        return []
    msgs = _chunk(blocks)
    msgs[0] = "<b>\U0001F511 Answer key</b> (tap a line to reveal)\n\n" + msgs[0]
    return msgs
