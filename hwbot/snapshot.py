"""Export the four legacy data files for a private, one-time cloud import."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_local(directory: Path) -> dict:
    def read_json(name: str, default):
        path = directory / name
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default

    if not (directory / "students.json").is_file():
        raise ValueError(f"No students.json in {directory}. Choose the original data directory.")
    usage_file = directory / "usage.jsonl"
    usage = []
    if usage_file.exists():
        usage = [json.loads(line) for line in usage_file.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    state = {
        "version": 1, "students": read_json("students.json", None),
        "history": read_json("history.json", []), "prefs": read_json("prefs.json", {}), "usage": usage,
    }
    validate(state)
    return state


def validate(state: dict) -> None:
    if not isinstance(state, dict) or state.get("version") != 1:
        raise ValueError("Unsupported homework snapshot version.")
    for key, kind in (("students", list), ("history", list), ("prefs", dict), ("usage", list)):
        if not isinstance(state.get(key), kind):
            raise ValueError(f"Invalid or missing {key} in snapshot.")
    for key, fields in (("students", ("id", "name")), ("history", ("lesson_id", "student_id")),
                        ("usage", ("ts", "model", "in", "out"))):
        if any(not isinstance(row, dict) or not all(field in row for field in fields) for row in state[key]):
            raise ValueError(f"Invalid record in snapshot section {key}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    state = read_local(args.data_dir)
    # A mistaken output path must never overwrite a file in the source dataset.
    with args.output.open("x", encoding="utf-8") as destination:
        json.dump(state, destination, ensure_ascii=False)
    print(f"Exported {len(state['students'])} students, {len(state['history'])} lessons, "
          f"{len(state['usage'])} usage entries and {len(state['prefs'])} settings.")


if __name__ == "__main__":
    main()
