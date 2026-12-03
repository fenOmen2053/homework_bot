"""Local, single-process storage compatible with the original data directory."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path


class FileRecords:
    def __init__(self, directory: Path, students: list[dict]):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        if not (self.dir / "students.json").exists():
            self.write("students", students)

    def read(self, name):
        path = self.dir / f"{name}.json"
        if not path.exists():
            return {} if name == "prefs" else []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            if name == "prefs":
                return {}
            raise

    def write(self, name, value):
        path = self.dir / f"{name}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    @contextmanager
    def edit(self, name):
        value = self.read(name)
        yield value
        self.write(name, value)

    def append_usage(self, entry):
        with (self.dir / "usage.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")

    def usage(self, month):
        path = self.dir / "usage.jsonl"
        if not path.exists():
            return []
        with path.open(encoding="utf-8") as file:
            rows = (json.loads(line) for line in file if line.strip())
            return [row for row in rows if row["ts"].startswith(month)]
