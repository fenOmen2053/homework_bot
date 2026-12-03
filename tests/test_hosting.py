import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from hwbot.models import Homework, Student, Usage
from hwbot.snapshot import read_local
from hwbot.storage import DEFAULT_STUDENTS, Store, open_store


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    dsn = os.getenv("HWBOT_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set HWBOT_TEST_DATABASE_URL to run with a test PostgreSQL server.")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    schema = "hwbot_test_" + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            snapshot = tmp_path / "import.json"
            monkeypatch.setenv("HWBOT_STORAGE", "postgres")
            monkeypatch.setenv("DATABASE_URL", make_conninfo(dsn, options=f"-c search_path={schema}"))
            monkeypatch.setenv("HWBOT_IMPORT_FILE", str(snapshot))
            monkeypatch.delenv("HWBOT_START_FRESH", raising=False)
            yield snapshot
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_missing_cloud_database_never_falls_back_to_files(tmp_path, monkeypatch):
    monkeypatch.setenv("HWBOT_STORAGE", "postgres")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        open_store(tmp_path / "data")
    assert not (tmp_path / "data").exists()


def test_import_and_restart(cloud, tmp_path):
    local = Store(tmp_path / "data")
    for student in DEFAULT_STUDENTS:
        local.remove_student(student.name)
    new = Student(id="", name="Тест", level="B2")
    local.upsert_student(new)
    local.set_pref("size", "long")
    local.log_usage("test-model", Usage(input_tokens=42))
    local.save_lesson(lesson_id="001", student_id=new.id, mode="s", hw=Homework(sections=[]), picture_id="img1")
    with pytest.raises(RuntimeError, match="snapshot"):
        open_store(tmp_path)
    cloud.write_text('{"version":1}', encoding="utf-8")
    with pytest.raises(ValueError, match="students"):
        open_store(tmp_path)
    cloud.write_text(json.dumps(read_local(tmp_path / "data")), encoding="utf-8")
    first = open_store(tmp_path)
    assert first.students() == local.students()
    assert first.recent_lessons(new.id) == local.recent_lessons(new.id)
    assert first.usage_this_month() == local.usage_this_month()
    assert first.prefs() == local.prefs()
    first.save_lesson(lesson_id="001", student_id=new.id, mode="g", hw=Homework(sections=[]), picture_id="img2")
    first.remove_student(new.name)
    first.set_pref("size", "short")
    first.log_usage("test-model", Usage(output_tokens=9))
    # Leaving the old snapshot mounted cannot resurrect a removed student or replay usage.
    second = open_store(tmp_path)
    assert second.students() == []
    assert second.prefs()["size"] == "short"
    assert second.used_picture_ids(new.id) == {"img2"}
    assert len(second.recent_lessons(new.id)) == 1
    assert [r["out"] for r in second.usage_this_month()] == [0, 9]
    cloud.unlink()
    assert open_store(tmp_path).students() == []


def test_concurrent_edits(cloud, tmp_path, monkeypatch):
    monkeypatch.setenv("HWBOT_START_FRESH", "1")
    store = open_store(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: store.set_pref(f"key{i}", i), range(12)))
    assert store.prefs() == {f"key{i}": i for i in range(12)}
