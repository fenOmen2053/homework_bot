import re
from pathlib import Path

from hwbot.models import clean_str, parse_homework
from hwbot.render_pdf import render_pdf
from hwbot.render_text import homework_messages, key_messages
from tests.sample import SAMPLE_RAW

FONTS = Path(__file__).resolve().parent.parent / "fonts"


def long_homework(n_items=60):
    return parse_homework({"sections": [{
        "type": "exercise", "kind": "translate", "heading": "TASK 1. Translate sentences (Conditionals)", "instruction": "",
        "items": [{"text": f"Если бы я знал ответ номер {i}, я бы сказал тебе об этом сразу, не дожидаясь вопроса от учителя.",
                   "answer": f"If I had known answer number {i}, I would have told you immediately."} for i in range(1, n_items + 1)],
    }]})


def test_long_homework_splits_into_valid_telegram_messages():
    hw = long_homework()
    for chunks in (homework_messages(hw), key_messages(hw)):
        assert len(chunks) > 1
        assert all(len(c) <= 4096 for c in chunks)
    # nothing lost, nothing duplicated
    body = "\n".join(homework_messages(hw))
    assert all(f"\n{i}. " in "\n" + body for i in range(1, 61))


def test_pdf_flows_onto_several_pages_and_is_valid():
    pdf = render_pdf(long_homework(), student_name="Sasha", fonts_dir=FONTS)
    assert pdf.startswith(b"%PDF") and len(re.findall(rb"/Type\s*/Page\b", pdf)) >= 2


def test_special_characters_do_not_break_pdf_or_telegram_html():
    hw = parse_homework({"sections": [{"type": "exercise", "heading": "A & B <task>", "instruction": "Use <b>this</b> & that",
                                       "items": [{"text": "Tom's \"quote\" 5 < 6 & 7 > 3", "answer": "x < y"}]}]})
    assert render_pdf(hw, student_name="Тест", fonts_dir=FONTS).startswith(b"%PDF")
    msg = homework_messages(hw)[0]
    assert "<b>A &amp; B &lt;task&gt;</b>" in msg and "&lt;b&gt;this&lt;/b&gt;" in msg


def test_text_cleanup_follows_tutor_preferences():
    assert clean_str("one – two — three") == "one - two - three"
    assert clean_str("Active → Passive") == "Active to Passive"
    assert clean_str("a​b") == "ab"


def test_strings_instead_of_item_objects_are_tolerated():
    hw = parse_homework({"sections": [{"type": "speaking", "heading": "H", "items": ["Who is there?", "What do they do?"]}]})
    assert [i.text for i in hw.sections[0].items] == ["Who is there?", "What do they do?"]


def test_sample_pdf_without_picture_still_renders():
    assert render_pdf(parse_homework(SAMPLE_RAW), student_name="Nastya", fonts_dir=FONTS).startswith(b"%PDF")
