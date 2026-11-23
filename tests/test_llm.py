"""The Claude request: built correctly, answer parsed, failures handled. Uses the real SDK over a fake HTTP layer."""
import asyncio
import base64
import io
import json

import anthropic
import httpx2 as httpx  # the Anthropic SDK talks HTTP through httpx2
import pytest
from PIL import Image

from hwbot import prompts
from hwbot.config import Settings
from hwbot.llm import HomeworkGenerationError, LLMService, build_content, friendly_error, prepare_image
from hwbot.models import NoteItem, Student
from tests.fakes import ROOT, jpeg
from tests.sample import SAMPLE_RAW

NASTYA = Student(id="nastya", name="Nastya", age=11, level="A1-A2", instruction_language="ru", include_vocab_list=True)
SASHA = Student(id="sasha", name="Sasha", age=15, level="B1", instruction_language="en", interests="football")


def reply(content, stop="tool_use"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": content,
            "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 50}}


def tool_use(inp):
    return [{"type": "tool_use", "id": "toolu_1", "name": "submit_homework", "input": inp}]


def service(responses, seen):
    it = iter(responses)

    def handler(request: httpx.Request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=next(it))

    client = anthropic.AsyncAnthropic(api_key="k", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), max_retries=0)
    settings = Settings("x", "k", "", frozenset(), "claude-sonnet-5-5", 8000, ROOT / "data", ROOT / "examples", ROOT / "fonts")
    return LLMService(settings, client=client)


def gen(svc, **kw):
    args = dict(student=NASTYA, mode="gs", notes=[NoteItem(kind="text", name="t", text="to wake up - просыпаться")],
                instructions=[], history=[], pictures_available=True)
    args.update(kw)
    return asyncio.run(svc.generate_homework(**args))


def test_request_shape_and_parsing():
    seen = []
    svc = service([reply(tool_use(SAMPLE_RAW))], seen)
    notes = [
        NoteItem(kind="pdf", name="n.pdf", media_type="application/pdf", data=b"%PDF-1.4 x"),
        NoteItem(kind="image", name="p.jpg", media_type="image/jpeg", data=jpeg()),
        NoteItem(kind="text", name="t", text="typed"),
    ]
    hw, usage = gen(svc, notes=notes, instructions=["focus on negatives"])
    req = seen[0]
    assert req["model"] == "claude-sonnet-5-5" and req["tool_choice"]["type"] == "auto"
    assert req["tools"][0]["name"] == "submit_homework"
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "Nastya (age 11" in req["system"][0]["text"] or "STUDENT: Nastya" in req["system"][0]["text"]  # examples are in the prompt
    kinds = [b["type"] for b in req["messages"][0]["content"]]
    assert kinds == ["text", "document", "text", "image", "text", "text", "text"]
    doc = req["messages"][0]["content"][1]["source"]
    assert doc["media_type"] == "application/pdf" and base64.b64decode(doc["data"]).startswith(b"%PDF")
    last = req["messages"][0]["content"][-1]["text"]
    assert "Name: Nastya" in last and "focus on negatives" in last and "GRAMMAR + SPEAKING" in last
    assert len(hw.sections) == 4
    assert (usage.input_tokens, usage.output_tokens, usage.cache_write_tokens, usage.cache_read_tokens) == (1000, 200, 300, 50)


def test_one_retry_on_malformed_answer_then_success():
    seen = []
    svc = service([reply(tool_use({"oops": 1})), reply(tool_use(SAMPLE_RAW))], seen)
    hw, usage = gen(svc)
    assert len(seen) == 2 and hw.sections and usage.input_tokens == 2000


def test_gives_up_after_two_bad_answers():
    svc = service([reply(tool_use({"sections": []})), reply(tool_use({"sections": []}))], [])
    with pytest.raises(HomeworkGenerationError) as e:
        gen(svc)
    assert "try again" in str(e.value).lower()


def test_cut_off_answer_is_reported():
    svc = service([reply(tool_use(SAMPLE_RAW), stop="max_tokens"), reply(tool_use(SAMPLE_RAW), stop="max_tokens")], [])
    with pytest.raises(HomeworkGenerationError) as e:
        gen(svc)
    assert "too long" in str(e.value)


def test_user_text_per_mode():
    base = dict(history=[], instructions=[], pictures_available=True)
    gs = prompts.build_user_text(student=NASTYA, mode="gs", **base)
    g = prompts.build_user_text(student=SASHA, mode="g", **base)
    s = prompts.build_user_text(student=NASTYA, mode="s", **base)
    assert "vocab_list" in gs and "Language of instructions and headings: Russian" in gs
    assert "No speaking section" in g and "vocab_list" not in g and "Interests: football" in g
    assert "SPEAKING ONLY" in s and "no vocabulary list" in s
    no_pic = prompts.build_user_text(student=NASTYA, mode="gs", history=[], instructions=[], pictures_available=False)
    assert "NOT available" in no_pic


def test_history_block_lists_old_sentences_to_avoid():
    hist = [{"date": "2026-11-01", "grammar_topics": ["Present Simple"], "vocabulary": ["a book"], "sentences": ["She reads a book."]}]
    text = prompts.build_user_text(student=NASTYA, mode="g", history=hist, instructions=[], pictures_available=False)
    assert "Present Simple" in text and "do NOT reuse" in text and "She reads a book." in text


def test_system_prompt_contains_all_examples():
    system = prompts.build_system_blocks(ROOT / "examples")[0]["text"]
    for needle in ("Мой брат" if False else "Если бы она взяла зонт", "Rat, thin, think", "reported speech", "Write an email to Emily"):
        assert needle in system


def test_note_blocks_are_labelled():
    blocks = build_content([NoteItem(kind="text", name="t", text="a"), NoteItem(kind="text", name="t", text="b")])
    assert blocks[0]["text"] == "Lesson notes, part 1 of 2 (text):" and blocks[2]["text"].startswith("Lesson notes, part 2")


def test_prepare_image_rotates_and_shrinks():
    big = Image.new("RGB", (5000, 3000), (10, 200, 30))
    exif = Image.Exif()
    exif[274] = 6  # "rotate 90 degrees": phone photo taken in portrait
    buf = io.BytesIO()
    big.save(buf, "JPEG", exif=exif)
    out, mt = prepare_image(buf.getvalue())
    img = Image.open(io.BytesIO(out))
    assert mt == "image/jpeg" and max(img.size) <= 2400
    assert img.size[1] > img.size[0], "EXIF rotation must be applied (landscape file shown upright as portrait)"


def test_friendly_errors():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    def err(cls, status, msg):
        return cls(msg, response=httpx.Response(status, request=req, json={"error": {"message": msg}}), body=None)
    assert "balance is empty" in friendly_error(err(anthropic.BadRequestError, 400, "Your credit balance is too low"))
    assert "API key" in friendly_error(err(anthropic.AuthenticationError, 401, "bad key"))
    assert "busy" in friendly_error(err(anthropic.RateLimitError, 429, "slow down"))
