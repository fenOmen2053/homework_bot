"""Student, homework and usage operations shared by local and hosted deployments."""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Student, Usage
from .file_records import FileRecords

DEFAULT_STUDENTS = [
    Student(
        id="nastya", name="Nastya", age=11, level="A1-A2",
        instruction_language="ru", include_vocab_list=True, items_per_exercise=12,
        notes="Young learner. Short, simple sentences. Instructions in Russian.",
    ),
    Student(
        id="sasha", name="Sasha", age=15, level="B1-B1+",
        instruction_language="en", include_vocab_list=False, items_per_exercise=14,
        notes="Teenager. Instructions in English. Likes writing tasks (emails) and translation drills.",
    ),
]


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())
    return slug[:20] or "s" + uuid.uuid4().hex[:6]


def open_store(data_dir: Path) -> Store:
    backend = os.getenv("HWBOT_STORAGE", "files").strip().lower()
    if backend == "files":
        return Store(data_dir)
    if backend != "postgres":
        raise ValueError("HWBOT_STORAGE must be files or postgres.")
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise ValueError("Set the private PostgreSQL connection string in DATABASE_URL.")
    from .postgres_records import PostgresRecords
    records = PostgresRecords(
        dsn, Path(os.getenv("HWBOT_IMPORT_FILE", "/run/secrets/homework-import.json")),
        os.getenv("HWBOT_START_FRESH") == "1", [s.model_dump() for s in DEFAULT_STUDENTS],
    )
    return Store(data_dir, records=records)


class Store:
    def __init__(self, data_dir: Path, *, records=None):
        self.records = records if records is not None else FileRecords(data_dir, [s.model_dump() for s in DEFAULT_STUDENTS])

    # ------------------------------------------------------------ students

    def students(self) -> list[Student]:
        return [Student.model_validate(d) for d in self.records.read("students")]

    def get_student(self, student_id: str) -> Student | None:
        return next((s for s in self.students() if s.id == student_id), None)

    def find_student(self, name: str) -> Student | None:
        name = name.strip().lower()
        return next((s for s in self.students() if s.name.lower() == name), None)

    def upsert_student(self, student: Student) -> bool:
        """Add or update (matched by name). Returns True if it was an update."""
        with self.records.edit("students") as students:
            for i, saved in enumerate(students):
                if saved["name"].lower() == student.name.lower():
                    student.id = saved["id"]
                    students[i] = student.model_dump()
                    return True
            taken = {s["id"] for s in students}
            sid = slugify(student.name)
            while sid in taken:
                sid += uuid.uuid4().hex[:2]
            student.id = sid
            students.append(student.model_dump())
            return False

    def remove_student(self, name: str) -> bool:
        with self.records.edit("students") as students:
            kept = [s for s in students if s["name"].lower() != name.strip().lower()]
            changed = len(kept) != len(students)
            students[:] = kept
            return changed

    # ------------------------------------------------------------ history

    def _history(self) -> list[dict[str, Any]]:
        return self.records.read("history")

    def save_lesson(self, *, lesson_id: str, student_id: str, mode: str, hw, picture_id: str = "") -> None:
        """Remember what a lesson covered. Called again for the same lesson_id when the
        homework is regenerated, so a lesson is never counted twice."""
        lesson = {
            "lesson_id": lesson_id,
            "student_id": student_id,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "mode": mode,
            "grammar_topics": hw.lesson_summary.grammar_topics,
            "vocabulary": hw.lesson_summary.vocabulary,
            "sentences": hw.sentences(),
            "picture_id": picture_id,
        }
        with self.records.edit("history") as entries:
            entries[:] = [e for e in entries if e["lesson_id"] != lesson_id]
            entries.append(lesson)

    def recent_lessons(self, student_id: str, n: int = 5) -> list[dict[str, Any]]:
        return [e for e in self._history() if e["student_id"] == student_id][-n:]

    def used_picture_ids(self, student_id: str) -> set[str]:
        return {e["picture_id"] for e in self._history() if e["student_id"] == student_id and e.get("picture_id")}

    # ------------------------------------------------------------ preferences (model, size)

    def prefs(self) -> dict[str, Any]:
        return self.records.read("prefs")

    def set_pref(self, key: str, value: Any) -> None:
        with self.records.edit("prefs") as prefs:
            prefs[key] = value

    # ------------------------------------------------------------ usage

    def log_usage(self, model: str, usage: Usage) -> None:
        line = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "model": model,
            "in": usage.input_tokens,
            "out": usage.output_tokens,
            "cache_write": usage.cache_write_tokens,
            "cache_read": usage.cache_read_tokens,
        }
        self.records.append_usage(line)

    def usage_this_month(self) -> list[dict[str, Any]]:
        prefix = datetime.now().strftime("%Y-%m")
        return self.records.usage(prefix)
