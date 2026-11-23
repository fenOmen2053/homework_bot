"""Tiny file-based storage: students.json (editable by hand), history.json, usage.jsonl."""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Student, Usage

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


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())
    return slug[:20] or "s" + uuid.uuid4().hex[:6]


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.students_path = self.dir / "students.json"
        self.history_path = self.dir / "history.json"
        self.usage_path = self.dir / "usage.jsonl"
        self.prefs_path = self.dir / "prefs.json"
        if not self.students_path.exists():
            self._save_students(DEFAULT_STUDENTS)

    # ------------------------------------------------------------ students

    def _save_students(self, students: list[Student]) -> None:
        _atomic_write(
            self.students_path,
            json.dumps([s.model_dump() for s in students], ensure_ascii=False, indent=2),
        )

    def students(self) -> list[Student]:
        data = json.loads(self.students_path.read_text(encoding="utf-8"))
        return [Student.model_validate(d) for d in data]

    def get_student(self, student_id: str) -> Student | None:
        return next((s for s in self.students() if s.id == student_id), None)

    def find_student(self, name: str) -> Student | None:
        name = name.strip().lower()
        return next((s for s in self.students() if s.name.lower() == name), None)

    def upsert_student(self, student: Student) -> bool:
        """Add or update (matched by name). Returns True if it was an update."""
        students = self.students()
        for i, s in enumerate(students):
            if s.name.lower() == student.name.lower():
                student.id = s.id
                students[i] = student
                self._save_students(students)
                return True
        taken = {s.id for s in students}
        sid = slugify(student.name)
        while sid in taken:
            sid += uuid.uuid4().hex[:2]
        student.id = sid
        students.append(student)
        self._save_students(students)
        return False

    def remove_student(self, name: str) -> bool:
        students = self.students()
        kept = [s for s in students if s.name.lower() != name.strip().lower()]
        if len(kept) == len(students):
            return False
        self._save_students(kept)
        return True

    # ------------------------------------------------------------ history

    def _history(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        return json.loads(self.history_path.read_text(encoding="utf-8"))

    def save_lesson(self, *, lesson_id: str, student_id: str, mode: str, hw, picture_id: str = "") -> None:
        """Remember what a lesson covered. Called again for the same lesson_id when the
        homework is regenerated, so a lesson is never counted twice."""
        entries = [e for e in self._history() if e["lesson_id"] != lesson_id]
        entries.append({
            "lesson_id": lesson_id,
            "student_id": student_id,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "mode": mode,
            "grammar_topics": hw.lesson_summary.grammar_topics,
            "vocabulary": hw.lesson_summary.vocabulary,
            "sentences": hw.sentences(),
            "picture_id": picture_id,
        })
        _atomic_write(self.history_path, json.dumps(entries, ensure_ascii=False, indent=1))

    def recent_lessons(self, student_id: str, n: int = 5) -> list[dict[str, Any]]:
        return [e for e in self._history() if e["student_id"] == student_id][-n:]

    def used_picture_ids(self, student_id: str) -> set[str]:
        return {e["picture_id"] for e in self._history() if e["student_id"] == student_id and e.get("picture_id")}

    # ------------------------------------------------------------ preferences (model, size)

    def prefs(self) -> dict[str, Any]:
        if not self.prefs_path.exists():
            return {}
        try:
            return json.loads(self.prefs_path.read_text(encoding="utf-8"))
        except ValueError:
            return {}

    def set_pref(self, key: str, value: Any) -> None:
        prefs = self.prefs()
        prefs[key] = value
        _atomic_write(self.prefs_path, json.dumps(prefs, ensure_ascii=False, indent=2))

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
        with self.usage_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def usage_this_month(self) -> list[dict[str, Any]]:
        if not self.usage_path.exists():
            return []
        prefix = datetime.now().strftime("%Y-%m")
        rows = [json.loads(x) for x in self.usage_path.read_text(encoding="utf-8").splitlines() if x.strip()]
        return [r for r in rows if r["ts"].startswith(prefix)]
