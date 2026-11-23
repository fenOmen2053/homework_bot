"""End-to-end tests of the whole conversation, with fake Telegram / Claude / Unsplash."""
import asyncio

import pytest
from aiogram.methods import EditMessageText, SendDocument, SendMessage, SendPhoto

from hwbot import handlers
from hwbot.llm import HomeworkGenerationError
from tests.fakes import TUTOR_ID, Env, fake_unsplash, jpeg

PDF = open(__file__.replace("test_flow.py", "sample_notes.pdf"), "rb").read()


@pytest.fixture(autouse=True)
def fast_panel(monkeypatch):
    monkeypatch.setattr(handlers, "PANEL_DELAY", 0.05)


def run(coro):
    return asyncio.run(coro)


def test_strangers_are_locked_out(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("hello", user_id=555)
        assert any("private bot" in t and "555" in t for t in env.session.texts())
        assert env.llm.calls == []
    run(go())


def test_full_flow_grammar_and_speaking_with_picture(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=fake_unsplash())
        s = env.session

        # notes: a PDF with a caption, then two photos (an album arrives as separate messages)
        await env.send_pdf(PDF, caption="Lesson 12: daily routine")
        await env.send_photo()
        await env.send_photo()
        await env.settle()

        panels = [c for c in s.of(SendMessage) if "Notes:" in c.text]
        assert len(panels) == 1, "album must produce ONE panel, not one per photo"
        assert "1 PDF" in panels[0].text and "2 photos" in panels[0].text and "1 text" in panels[0].text
        assert s.buttons(panels[0])[:2] == ["stu:nastya", "stu:sasha"]

        await env.press("stu:nastya")
        assert s.last_buttons("mode:") == ["mode:gs", "mode:g", "mode:s"]

        await env.press("mode:gs")

        # Claude got everything it needs
        call = env.llm.calls[0]
        assert call["student"].name == "Nastya" and call["student"].include_vocab_list
        assert call["mode"] == "gs" and call["pictures_available"] is True
        assert [n.kind for n in call["notes"]] == ["pdf", "text", "image", "image"]
        assert call["history"] == []

        # the tutor receives: header+warnings, homework text, photo, PDF, key with buttons
        texts = s.texts()
        assert any("Homework for Nastya (A1-A2)" in t and "Please check" in t for t in texts)
        assert any("Перевести предложения" in t and "1. Мой брат" in t for t in texts)
        assert not any("<tg-spoiler>" in t for t in texts if "Перевести предложения" in t and "Answer key" not in t)
        assert len(s.of(SendPhoto)) == 1
        docs = s.of(SendDocument)
        assert len(docs) == 1 and docs[0].document.filename.startswith("Nastya_homework_")
        assert docs[0].document.data.startswith(b"%PDF")
        key = [t for t in texts if "Answer key" in t][0]
        assert "<tg-spoiler>My brother wakes up" in key
        buttons = s.last_buttons()
        assert any(b.startswith("regen:") for b in buttons) and any(b.startswith("tweak:") for b in buttons)
        assert any(b.startswith("pic:") for b in buttons)

        # remembered for the next lessons, and usage logged
        lessons = env.store.recent_lessons("nastya")
        assert len(lessons) == 1 and "Present Simple (routines)" in lessons[0]["grammar_topics"]
        assert lessons[0]["picture_id"].startswith("ph")
        assert len(env.store.usage_this_month()) == 1
        # session cleared, ready for the next lesson
        assert env.app.session(TUTOR_ID).notes == []
    run(go())


def test_second_lesson_gets_history_and_avoids_old_sentences(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        for _ in range(2):
            await env.say("typed lesson notes about daily routine")
            await env.settle()
            await env.press("stu:sasha")
            await env.press("mode:g")
        second = env.llm.calls[1]
        assert len(second["history"]) == 1
        assert "Мой брат просыпается в семь часов." in second["history"][0]["sentences"]
        assert second["pictures_available"] is False  # no Unsplash key, and mode g
    run(go())


def test_no_unsplash_key_warns_tutor_instead_of_breaking(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("notes")
        await env.settle()
        await env.press("stu:nastya")
        await env.press("mode:gs")  # fake Claude still returns a picture task
        assert any("picture search is off" in t for t in env.session.texts())
        assert env.session.of(SendPhoto) == [] and len(env.session.of(SendDocument)) == 1
    run(go())


def test_unsplash_failure_warns_tutor(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=fake_unsplash(fail_search=True))
        await env.say("notes")
        await env.settle()
        await env.press("stu:nastya")
        await env.press("mode:gs")
        assert any("Could not get a picture" in t for t in env.session.texts())
        assert len(env.session.of(SendDocument)) == 1
    run(go())


def test_tweak_sends_feedback_and_previous_version(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("notes")
        await env.settle()
        await env.press("stu:sasha")
        await env.press("mode:g")
        ctx_id = [b for b in env.session.last_buttons("tweak:")][0]
        await env.press(ctx_id)
        assert any("What should I change" in t for t in env.session.texts())
        await env.say("make it easier please")
        assert len(env.llm.calls) == 2
        second = env.llm.calls[1]
        assert second["feedback"] == "make it easier please" and second["previous"] is not None
        # same lesson is updated, not duplicated, in history
        assert len(env.store.recent_lessons("sasha")) == 1
    run(go())


def test_new_version_without_feedback(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("notes")
        await env.settle()
        await env.press("stu:sasha")
        await env.press("mode:g")
        await env.press(env.session.last_buttons("regen:")[0])
        second = env.llm.calls[1]
        assert second["feedback"] is None and second["previous"] is not None
        assert len(env.session.of(SendDocument)) == 2
    run(go())


def test_another_picture_button_swaps_picture(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=fake_unsplash(photo_count=3))
        await env.say("notes")
        await env.settle()
        await env.press("stu:nastya")
        await env.press("mode:gs")
        first_id = env.store.recent_lessons("nastya")[0]["picture_id"]
        await env.press(env.session.last_buttons("pic:")[0])
        assert len(env.session.of(SendPhoto)) == 2 and len(env.session.of(SendDocument)) == 2
        assert env.store.recent_lessons("nastya")[0]["picture_id"] != first_id
    run(go())


def test_instruction_is_passed_to_claude(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("notes")
        await env.settle()
        await env.press("instr")
        await env.say("focus on negatives")
        await env.settle()
        await env.press("stu:sasha")
        await env.press("mode:g")
        assert env.llm.calls[0]["instructions"] == ["focus on negatives"]
    run(go())


def test_error_is_friendly_and_notes_are_kept_for_retry(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        env.llm.error = HomeworkGenerationError("Claude returned an empty homework.")
        await env.say("notes")
        await env.settle()
        await env.press("stu:sasha")
        await env.press("mode:g")
        err = [c for c in env.session.of(EditMessageText) if "empty homework" in c.text]
        assert err, "tutor should see the reason"
        assert env.app.session(TUTOR_ID).notes, "notes must survive a failure"
        env.llm.error = None
        await env.press("mode:g")
        assert len(env.session.of(SendDocument)) == 1
    run(go())


def test_clear_and_unsupported_file(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("notes")
        await env.settle()
        await env.press("clear")
        assert env.app.session(TUTOR_ID).notes == []
        await env.feed(message=env._msg(document={"file_id": "z", "file_unique_id": "z", "file_name": "a.docx",
                                                  "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                                  "file_size": 10}))
        assert any("export it as PDF" in t for t in env.session.texts())
    run(go())


def test_student_commands(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        await env.say("/addstudent Masha | 13 | A2 | ru | loves cats")
        await env.say("/addstudent Bad | x | A2")
        await env.say("/students")
        await env.say("/removestudent masha")
        names = [s.name for s in env.store.students()]
        assert names == ["Nastya", "Sasha"]
        texts = "\n".join(env.session.texts())
        assert "Added: <b>Masha (A2)</b>" in texts and "not a valid age" in texts and "loves cats" in texts
        await env.say("/usage")
        await env.say("/history")
        await env.say("/nonsense")
        assert any("don't know that command" in t for t in env.session.texts())
    run(go())


def test_notes_sent_during_generation_are_kept_for_next_lesson(tmp_path):
    async def go():
        env = Env(tmp_path, unsplash=None)
        original = env.llm.generate_homework

        async def slow(**kw):
            await env.say("notes of the NEXT lesson")  # arrives while Claude is working
            return await original(**kw)

        env.llm.generate_homework = slow
        await env.say("notes")
        await env.settle()
        await env.press("stu:sasha")
        await env.press("mode:g")
        await env.settle()
        assert [n.text for n in env.app.session(TUTOR_ID).notes] == ["notes of the NEXT lesson"]
    run(go())
