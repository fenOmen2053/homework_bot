"""Shared application state (one tutor, one process)."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field

from .config import Settings
from .llm import LLMService
from .models import Homework, NoteItem, Usage
from .prompts import DEFAULT_SIZE, SIZES
from .storage import Store
from .unsplash import Photo, Unsplash

MAX_NOTES = 20  # parts per lesson (photos, PDFs, text messages)
MAX_CONTEXTS = 30  # finished homeworks kept in memory for the "new version / change / picture" buttons


@dataclass
class Session:
    """What the tutor is currently preparing: notes collected so far, student chosen, etc."""

    notes: list[NoteItem] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)
    student_id: str | None = None
    panel_message_id: int | None = None
    awaiting: str | None = None  # "instruction" or "tweak:<context id>"
    refresh_gen: int = 0

    def reset(self) -> None:
        self.notes.clear()
        self.instructions.clear()
        self.student_id = None
        self.awaiting = None


@dataclass
class GenContext:
    """A finished homework plus everything needed to make a new version of it."""

    id: str
    lesson_id: str
    student_id: str
    mode: str
    notes: list[NoteItem]
    instructions: list[str]
    homework: Homework
    pictures: list[Photo] = field(default_factory=list)
    pic_index: int = 0
    photo: Photo | None = None
    notices: list[str] = field(default_factory=list)  # tutor-facing remarks added by the app (not by Claude)
    model: str = ""
    size: str = DEFAULT_SIZE
    usage: Usage = field(default_factory=Usage)


class App:
    def __init__(self, settings: Settings, store: Store, llm: LLMService, unsplash: Unsplash):
        self.settings = settings
        self.store = store
        self.llm = llm
        self.unsplash = unsplash
        self.sessions: dict[int, Session] = {}
        self.locks: dict[int, asyncio.Lock] = {}
        self.contexts: OrderedDict[str, GenContext] = OrderedDict()

    def model(self) -> str:
        """The Claude model chosen with /model, or CLAUDE_MODEL from .env."""
        return self.store.prefs().get("model") or self.settings.model

    def size(self) -> str:
        size = self.store.prefs().get("size")
        return size if size in SIZES else DEFAULT_SIZE

    def session(self, chat_id: int) -> Session:
        return self.sessions.setdefault(chat_id, Session())

    def lock(self, chat_id: int) -> asyncio.Lock:
        return self.locks.setdefault(chat_id, asyncio.Lock())

    def remember(self, ctx: GenContext) -> None:
        self.contexts[ctx.id] = ctx
        self.contexts.move_to_end(ctx.id)
        while len(self.contexts) > MAX_CONTEXTS:
            self.contexts.popitem(last=False)
