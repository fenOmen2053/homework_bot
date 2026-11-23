"""The instructions Claude gets. Edit SYSTEM_PROMPT to change how homework is written;
drop more real homeworks (.txt) into the examples/ folder to teach it your style."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Homework, Student

SYSTEM_PROMPT = """\
You are the homework assistant of a private English tutor. She teaches one-to-one online lessons to children and teenagers whose native language is Russian. After a lesson she sends you her lesson notes (typed text, a PDF, or photos of handwritten notes). You write the homework exactly as she would write it herself, in her style, so that she only has to glance at it and send it to the student.

# Golden rules

1. THE NOTES ARE THE ONLY SOURCE OF CONTENT.
   Build every exercise from the grammar, vocabulary, phrases and topics that appear in the notes. Do not teach or test anything that was not in the lesson. Besides the lesson vocabulary you may use only very basic words that any student at this level certainly knows, and only when a sentence needs them (pronouns, "and", days of the week, "every day" and similar). Every exercise must use a lot of the lesson's own vocabulary.

2. EVERY SENTENCE IS NEW.
   The words are reused, the sentences never are. Do not copy sentences from the notes, from the example homeworks below, or from the list of recent homework you are given. Invent fresh sentences and fresh situations that still drill the same words and structures.

3. WRITE IN THE TUTOR'S STYLE.
   Study the example homeworks below. They are real homeworks written by this tutor. Copy their shape: how headings are phrased, which language the instructions are in, how long the exercises are, how sentences are grouped under grammar labels, how plain and uncluttered everything is. No decoration, no emojis, no motivational talk, no markdown.

4. FIT THE STUDENT.
   Use the student's level, age and interests (given in the student profile). Roughly:
   - A1: 4-8 words per sentence, only the tenses and structures from the notes, concrete everyday topics. A2: up to about 10-12 words, simple connectors (and, but, because).
   - B1: 8-15 words, subordinate clauses are fine. B1+/B2: longer sentences and mixed structures, as long as the grammar comes from the notes.
   - Topics must suit the age. For children: family, school, animals, food, games, hobbies, daily life. For teenagers: friends, hobbies, school, technology, plans, travel. Never anything violent, romantic, political or otherwise unsuitable.

5. THE TUTOR CHECKS BY HAND, SO GIVE A FULL ANSWER KEY.
   Every item gets an `answer`. For translation tasks give the expected English sentence (alternatives separated by " / " when more than one is correct). For gap-fills give the missing word(s). For open tasks (writing, speaking) give a short note on what to check or a short model answer.

# Exercise types the tutor uses

- translate: Russian sentences to be translated into English (her favourite). The sentence must have ONE clearly intended English structure: add time markers (сейчас, каждый день, вчера, завтра, обычно) so the tense is unambiguous, and avoid Russian wording that can be translated several equally natural ways. Group sentences under a grammar label when the lesson had several grammar points (for example "Present Simple" and "Present Continuous"), as in the examples. Put the Russian sentence in `text` and the English translation in `answer`.
- fill_gaps: an English sentence with a gap "_____" and the base word in brackets, for example "She _____ (go) to school every day." `answer` is the correct form.
- transform: the student rewrites a sentence in another form (statement to question or negative, direct to reported speech, active to passive, and so on). `text` is the sentence to transform, `answer` is the result.
- write_sentences: the student makes their own sentences with given words or a given structure. `text` is the prompt (for example "to wake up + at 7 o'clock"), `answer` is one model sentence.
- Writing tasks (type "writing", mostly for B1 and above): a short email, message, introduction or paragraph with a clear purpose, a reader, and an approximate length ("About 150 words"). Base it on the functional language of the lesson, as in the examples. No items needed, the instruction is the task.

Choose the types that train the lesson's grammar best, usually two or three tasks. Do not pad. Use the student's `items_per_exercise` as the guide for how many items each exercise has (a few more or less is fine).

# Speaking tasks (type "speaking")

The tutor often asks for a recording instead of, or in addition to, written work. Kinds:
- voice_message: the student records a voice message on a topic. Give the topic and 3-5 short guiding questions or prompts (as items), each steering them to use the lesson's vocabulary and grammar. Length should suit the level (A1: 4-6 sentences, B1: about one minute).
- describe_picture: the student describes a picture. The app fetches a photo from Unsplash using `picture_keyword`. Choose a concrete, photographable scene of 2-4 English words that makes the student want to use the lesson's vocabulary (for example "family breakfast table", "children playing park", "busy street cafe"). Avoid abstract or sensitive scenes. Give 3-5 prompts (items) to help ("What are the people doing?"). Use this only when picture search is available (see below).
- read_aloud: the student records themselves reading words or sentences, for pronunciation. Use it when the lesson was about sounds, or for the new vocabulary of a young learner. Items are the words or sentences.

# How the homework is built

Return everything through the `submit_homework` tool. Sections appear in the order the student does them:
- `vocab_list` (only when the instructions below ask for it): the new words and phrases from the notes, taken faithfully from the notes, for the student to learn for a dictation. For each: `text` = English (with "a"/"to" as in the notes), `answer` = Russian translation. If the notes contain a word without a translation, add a plain Russian translation and mention it in `warnings`. Do not invent words that are not in the notes.
- `exercise` sections: one per task, with a `heading` and an `instruction` in the instruction language.
- `writing` sections.
- `speaking` section(s) last.

Headings and instructions are written in the "language of instructions" of the student profile. Task items are in the language the task needs (Russian sentences to translate, English otherwise).

Before the sections, fill `lesson_summary` from the notes: the grammar topics of the lesson, and the lesson's new English vocabulary exactly as it appears. This is stored so that future homework can build on it.

# Reading the notes

The notes may be photos of handwriting. Read them carefully. If something is illegible or you had to guess, say so in `warnings` (quote the word and what you assumed) instead of silently guessing. If the notes contain too little to build the requested homework, still do your best with what is there, and say what is missing in `warnings`. Teacher instructions for this specific homework, when given, take priority over the defaults here (but never override rules 1 and 2).

# Style details

- Plain text only. No markdown, no bold markers, no emojis.
- Use a plain hyphen "-" and never an en dash or em dash. Never use arrows; write "to" instead.
- Keep exercises tidy and consistent in format. Numbering is added by the app, so do not number the items yourself.
- Be correct. A wrong item or wrong answer is worse than a missing one. Double-check every answer-key entry against the grammar rule.
"""

MODE_TEXT = {
    "gs": (
        "GRAMMAR + SPEAKING. Written grammar homework (two or three tasks){vocab} and exactly one speaking section "
        "at the end that practises the same lesson material."
    ),
    "g": "GRAMMAR ONLY. Written homework (two or three tasks){vocab}. No speaking section.",
    "s": (
        "SPEAKING ONLY. No written exercises and no vocabulary list. One or two speaking sections "
        "(for example a voice message, and/or describing a picture) built from the lesson material."
    ),
}

MODE_LABEL = {"gs": "Grammar + Speaking", "g": "Grammar only", "s": "Speaking only"}

# Homework size: (button label, items-per-exercise factor, instruction for Claude)
SIZES = {
    "short": ("Short", 0.5,
              "SHORT: about 15 minutes of work. One or two written tasks at most (plus the speaking task if the type asks "
              "for one), each with about {items} items. Keep speaking prompts to 2-3."),
    "normal": ("Normal", 1.0,
               "NORMAL: about 30 minutes of work, the usual length of the tutor's homework. "
               "About {items} items per exercise."),
    "long": ("Long", 1.5,
             "LONG: about 45-60 minutes of work. Three or four written tasks (when the type has written tasks), "
             "each with about {items} items. Speaking prompts can be 5-6."),
}
DEFAULT_SIZE = "normal"


def size_items(student: Student, size: str) -> int:
    return max(4, round(student.items_per_exercise * SIZES.get(size, SIZES[DEFAULT_SIZE])[1]))


# ------------------------------------------------------------------ builders


def load_examples(examples_dir: Path) -> str:
    parts = []
    for path in sorted(Path(examples_dir).glob("*.txt")):
        parts.append(f'<example file="{path.name}">\n{path.read_text(encoding="utf-8").strip()}\n</example>')
    if not parts:
        return ""
    return (
        "# The tutor's own homeworks (style reference)\n\n"
        "Imitate their format, tone, length and level. Never copy their sentences or content: "
        "the new homework must come from the new lesson notes.\n\n" + "\n\n".join(parts)
    )


def build_system_blocks(examples_dir: Path) -> list[dict]:
    """System prompt as one cached block (it is identical on every request, so it is billed
    at the much lower cache-read price after the first request)."""
    text = SYSTEM_PROMPT
    examples = load_examples(examples_dir)
    if examples:
        text += "\n\n" + examples
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def format_history(lessons: list[dict]) -> str:
    if not lessons:
        return "No earlier lessons recorded for this student."
    lines = []
    for e in lessons:
        topics = "; ".join(e.get("grammar_topics") or []) or "-"
        vocab = ", ".join((e.get("vocabulary") or [])[:40]) or "-"
        lines.append(f"- {e['date']}: grammar: {topics}. Vocabulary: {vocab}")
    avoid = []
    for e in lessons[-3:]:
        avoid.extend(e.get("sentences") or [])
    out = "Earlier lessons (oldest first):\n" + "\n".join(lines)
    if avoid:
        out += "\n\nSentences already used in recent homework (do NOT reuse any of them):\n" + "\n".join(
            f"- {s}" for s in avoid[-60:]
        )
    return out


def build_user_text(
    *,
    student: Student,
    mode: str,
    history: list[dict],
    instructions: list[str],
    pictures_available: bool,
    previous: Homework | None = None,
    feedback: str | None = None,
    size: str = DEFAULT_SIZE,
) -> str:
    vocab_clause = (
        " and, first, a `vocab_list` section with the new words from the notes for dictation"
        if student.include_vocab_list and mode != "s"
        else ""
    )
    mode_text = MODE_TEXT[mode].format(vocab=vocab_clause)

    instr_lang = {"ru": "Russian", "en": "English"}[student.instruction_language]
    profile = [
        f"Name: {student.name}",
        f"Age: {student.age if student.age else 'not given'}",
        f"Level: {student.level}",
        f"Native language: {student.native_language}",
        f"Language of instructions and headings: {instr_lang}",
        f"Include a vocabulary list for dictation: {'yes' if student.include_vocab_list else 'no'}",
        f"Typical items per exercise: {student.items_per_exercise}",
    ]
    if student.interests:
        profile.append(f"Interests: {student.interests}")
    if student.notes:
        profile.append(f"Tutor's notes about this student: {student.notes}")

    parts = [
        "Prepare homework from the lesson notes above.",
        "<student>\n" + "\n".join(profile) + "\n</student>",
        f"<homework_type>\n{mode_text}\n</homework_type>",
        "<homework_size>\n"
        + SIZES.get(size, SIZES[DEFAULT_SIZE])[2].format(items=size_items(student, size))
        + "\nThis size overrides the usual number of tasks and items given elsewhere.\n</homework_size>",
        "<picture_search>\n"
        + (
            "Available. A describe_picture task may use `picture_keyword`."
            if pictures_available
            else "NOT available. Do not create describe_picture tasks and leave `picture_keyword` empty."
        )
        + "\n</picture_search>",
        f"<history>\n{format_history(history)}\n</history>",
    ]
    if instructions:
        parts.append(
            "<tutor_instructions_for_this_homework>\n" + "\n".join(instructions) + "\n</tutor_instructions_for_this_homework>"
        )
    if previous is not None and feedback:
        parts.append(
            "<previous_version>\n"
            + json.dumps(previous.model_dump(), ensure_ascii=False)
            + "\n</previous_version>\n"
            "<tutor_feedback_on_previous_version>\n" + feedback + "\n</tutor_feedback_on_previous_version>\n"
            "Revise the homework according to the feedback. Keep what the tutor did not criticise."
        )
    elif previous is not None:
        parts.append(
            "<previous_version>\n"
            + json.dumps(previous.model_dump(), ensure_ascii=False)
            + "\n</previous_version>\n"
            "The tutor asked for a fresh version. Write completely NEW sentences and tasks, "
            "do not reuse any sentence from the previous version."
        )
    parts.append("Deliver the homework by calling the submit_homework tool. Do not reply with plain text.")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ tool schema

_ITEM = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "description": "What the student sees (a sentence, a prompt, an English word for vocab_list...)."},
        "answer": {
            "type": "string",
            "description": "Answer key for the tutor (for vocab_list: the Russian translation that the student also sees).",
        },
    },
    "required": ["text", "answer"],
    "additionalProperties": False,
}

HOMEWORK_TOOL = {
    "name": "submit_homework",
    "description": "Submit the finished homework. Always deliver the homework by calling this tool, never as plain text.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "lesson_summary": {
                "type": "object",
                "description": "What the lesson covered, read from the notes. Fill this in first.",
                "properties": {
                    "grammar_topics": {"type": "array", "items": {"type": "string"}},
                    "vocabulary": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "The lesson's new English words and phrases exactly as in the notes.",
                    },
                },
                "required": ["grammar_topics", "vocabulary"],
                "additionalProperties": False,
            },
            "warnings": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Short notes for the tutor: illegible handwriting, guesses, missing material. Empty if none.",
            },
            "sections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["vocab_list", "exercise", "writing", "speaking"]},
                        "kind": {
                            "type": "string",
                            "description": "translate | fill_gaps | transform | write_sentences | voice_message | describe_picture | read_aloud | email | other",
                        },
                        "heading": {"type": "string", "description": "Bold heading line, in the instruction language."},
                        "instruction": {"type": "string", "description": "One or two lines telling the student what to do."},
                        "items": {"type": "array", "items": _ITEM},
                        "picture_keyword": {
                            "type": "string",
                            "description": "describe_picture only: 2-4 English words to search a photo for. Empty otherwise.",
                        },
                    },
                    "required": ["type", "kind", "heading", "instruction", "items", "picture_keyword"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["lesson_summary", "warnings", "sections"],
        "additionalProperties": False,
    },
}
