"""Data models: students, the homework Claude returns, and cleanup of its text."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------- students


class Student(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    age: int | None = None
    level: str = "A1"
    instruction_language: Literal["en", "ru"] = "en"  # language of the task instructions
    native_language: str = "Russian"  # language that translation tasks start from
    include_vocab_list: bool = False  # add a "words to learn for dictation" list
    items_per_exercise: int = 12
    interests: str = ""
    notes: str = ""  # free-text: anything the tutor wants Claude to know about this student

    def label(self) -> str:
        return f"{self.name} ({self.level})"


# ---------------------------------------------------------------- homework

SectionType = Literal["vocab_list", "exercise", "writing", "speaking"]


class Item(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""
    answer: str = ""  # tutor-only answer key (for vocab_list: the translation shown to the student)


class Section(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: SectionType
    kind: str = ""
    heading: str = ""
    instruction: str = ""
    items: list[Item] = Field(default_factory=list)
    picture_keyword: str = ""

    @field_validator("items", mode="before")
    @classmethod
    def _items_from_strings(cls, v: Any) -> Any:
        # be forgiving if the model returns plain strings instead of {text, answer}
        if isinstance(v, list):
            return [{"text": x} if isinstance(x, str) else x for x in v]
        return v or []


class LessonSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    grammar_topics: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)


class Homework(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lesson_summary: LessonSummary = Field(default_factory=LessonSummary)
    warnings: list[str] = Field(default_factory=list)
    sections: list[Section]

    def picture_section(self) -> Section | None:
        for s in self.sections:
            if s.type == "speaking" and s.picture_keyword.strip():
                return s
        return None

    def sentences(self) -> list[str]:
        """Texts of all exercise items - remembered so they are never reused."""
        return [i.text for s in self.sections if s.type == "exercise" for i in s.items if i.text]


# ---------------------------------------------------------------- text cleanup

_ZERO_WIDTH = re.compile("[​‌‍⁠﻿­]")


def clean_str(s: str) -> str:
    """Plain hyphens instead of en/em dashes, 'to' instead of arrows, no invisible characters."""
    s = _ZERO_WIDTH.sub("", s)
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = re.sub(r"\s*(?:→|->|=>)\s*", " to ", s)
    return s.strip()


def clean_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return clean_str(obj)
    if isinstance(obj, list):
        return [clean_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: clean_obj(v) for k, v in obj.items()}
    return obj


def parse_homework(raw: dict) -> Homework:
    return Homework.model_validate(clean_obj(raw))


# ---------------------------------------------------------------- runtime objects


@dataclass
class NoteItem:
    """One piece of lesson notes the tutor sent."""

    kind: Literal["pdf", "image", "text"]
    name: str
    media_type: str = ""
    data: bytes = b""
    text: str = ""

    def short(self) -> str:
        return {"pdf": "PDF", "image": "photo", "text": "text"}[self.kind]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
