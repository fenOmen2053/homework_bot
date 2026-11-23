"""A sample of what Claude returns, used by the tests (and handy for previewing the PDF layout)."""
SAMPLE_RAW = {
    "lesson_summary": {
        "grammar_topics": ["Present Simple (routines)", "this/that/these/those"],
        "vocabulary": ["to wake up", "to get up", "to have breakfast", "to brush teeth", "a bag"],
    },
    "warnings": ["Handwriting: 'to rinse my face' was hard to read, I assumed 'to rinse my face'."],
    "sections": [
        {
            "type": "vocab_list", "kind": "other",
            "heading": "Учить фразы устно и письменно, будет диктант:",
            "instruction": "",
            "items": [
                {"text": "To wake up", "answer": "Просыпаться"},
                {"text": "To get up", "answer": "Вставать"},
                {"text": "To have breakfast", "answer": "Завтракать"},
                {"text": "To brush teeth", "answer": "Чистить зубы"},
            ],
            "picture_keyword": "",
        },
        {
            "type": "exercise", "kind": "translate",
            "heading": "Перевести предложения",
            "instruction": "Present Simple",
            "items": [
                {"text": "Мой брат просыпается в семь часов.", "answer": "My brother wakes up at seven o'clock."},
                {"text": "Ты завтракаешь утром?", "answer": "Do you have breakfast in the morning?"},
                {"text": "Они не чистят зубы вечером.", "answer": "They don't brush their teeth in the evening."},
                {"text": "Она встаёт в восемь утра.", "answer": "She gets up at eight in the morning."},
            ],
            "picture_keyword": "",
        },
        {
            "type": "exercise", "kind": "fill_gaps",
            "heading": "Вставить глагол в правильной форме",
            "instruction": "",
            "items": [
                {"text": "He _____ (wake up) at 6 o'clock. — Ёж", "answer": "wakes up"},
                {"text": "We _____ (not / have) breakfast at school.", "answer": "don't have"},
            ],
            "picture_keyword": "",
        },
        {
            "type": "speaking", "kind": "describe_picture",
            "heading": "Устное задание",
            "instruction": "Запиши голосовое сообщение: опиши картинку (5-6 предложений).",
            "items": [
                {"text": "Who is in the picture?", "answer": "Check: 'There is/are...'"},
                {"text": "What are they doing?", "answer": "Present Continuous"},
            ],
            "picture_keyword": "family breakfast table",
        },
    ],
}
