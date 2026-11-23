"""Telegram handlers: collecting notes, the student / homework-type panel, buttons, commands."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .app import MAX_NOTES, App, GenContext
from .llm import friendly_error, prepare_image
from .models import NoteItem, Student, Usage
from .pricing import MODELS, cost_usd, format_cost
from .pricing import label as model_label
from .prompts import MODE_LABEL, SIZES, size_items
from .render_pdf import render_pdf
from .render_text import escape, homework_messages, key_messages
from .service import produce, save_lesson, select_picture

log = logging.getLogger(__name__)
router = Router()

MAX_FILE_BYTES = 20 * 1024 * 1024  # Telegram bots cannot download bigger files
PANEL_DELAY = 1.2  # seconds to wait for more notes before showing the panel
TEXT_TYPES = ("text/plain", "text/markdown")
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")

WELCOME = (
    "\U0001F44B <b>Hi! I turn your lesson notes into homework.</b>\n\n"
    "1. Send me the notes: a PDF, photos (handwriting is fine) or just type them. "
    "You can send several messages.\n"
    "2. Pick the student and the type of homework.\n"
    "3. I send the homework as a message and as a PDF, plus an answer key for you.\n\n"
    "Tip: a caption on a photo or PDF counts as a note too.\n\n"
    "/students - your students\n"
    "/addstudent - add or edit a student\n"
    "/removestudent - remove one\n"
    "/history - what each student has covered\n"
    "/model - choose which Claude model writes the homework\n"
    "/size - choose how long the homework is\n"
    "/usage - how much Claude you have used this month\n"
    "/new - clear the current notes\n"
    "/help - this message"
)

ADDSTUDENT_HELP = (
    "<b>Add or edit a student</b>\n"
    "<code>/addstudent Name | age | level | ru or en | notes</code>\n\n"
    "- <b>ru or en</b>: language of the instructions in their homework (optional)\n"
    "- <b>notes</b>: anything I should know, e.g. interests or how you teach this student (optional)\n\n"
    "Example:\n"
    "<code>/addstudent Masha | 13 | A2 | ru | loves cats and drawing</code>\n\n"
    "Using an existing name updates that student."
)


# ------------------------------------------------------------------ access control


class AccessMiddleware(BaseMiddleware):
    """Only the tutor may use the bot (otherwise strangers could spend her Claude credit)."""

    def __init__(self, allowed: frozenset[int]):
        self.allowed = allowed

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user is not None and user.id in self.allowed:
            return await handler(event, data)
        uid = user.id if user else "unknown"
        if isinstance(event, Message):
            await event.answer(
                f"\U0001F512 This is a private bot.\nYour Telegram ID: <code>{uid}</code>\n"
                "If you are the owner, put this number into ALLOWED_USER_IDS in the .env file and restart the bot."
            )
        elif isinstance(event, CallbackQuery):
            await event.answer("Private bot", show_alert=True)
        return None


# ------------------------------------------------------------------ helpers


@asynccontextmanager
async def typing(bot: Bot, chat_id: int):
    async def loop():
        while True:
            try:
                await bot.send_chat_action(chat_id, ChatAction.TYPING)
            except Exception:
                pass
            await asyncio.sleep(4)

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()


def _students_kb_rows(app: App) -> list[tuple[str, str]]:
    return [(s.label(), f"stu:{s.id}") for s in app.store.students()]


def _notes_summary(notes) -> str:
    if not notes:
        return "nothing yet"
    counts: dict[str, int] = {}
    for n in notes:
        counts[n.short()] = counts.get(n.short(), 0) + 1
    return ", ".join(f"{c} {k}{'s' if c > 1 and k != 'text' else ''}" for k, c in counts.items())


def panel(app: App, chat_id: int) -> tuple[str, InlineKeyboardMarkup]:
    """Text and buttons of the control panel for the current stage."""
    s = app.session(chat_id)
    lines = [f"\U0001F4CE <b>Notes:</b> {_notes_summary(s.notes)}"]
    lines.append(f"⚙️ <b>Model:</b> {escape(model_label(app.model()))} · <b>Size:</b> {SIZES[app.size()][0]}")
    if s.instructions:
        shown = " / ".join(s.instructions)
        lines.append(f"✍️ <b>Your instructions:</b> {escape(shown[:200])}")
    kb = InlineKeyboardBuilder()
    student = app.store.get_student(s.student_id) if s.student_id else None
    if student is None:
        lines.append("\nSend more notes, or choose the student:")
        for label, data in _students_kb_rows(app):
            kb.button(text=label, callback_data=data)
        kb.adjust(2)
    else:
        lines.append(f"\n\U0001F464 <b>{escape(student.label())}</b>\nWhat kind of homework?")
        kb.button(text="\U0001F4DD Grammar + \U0001F3A4 Speaking", callback_data="mode:gs")
        kb.button(text="\U0001F4DD Grammar only", callback_data="mode:g")
        kb.button(text="\U0001F3A4 Speaking only", callback_data="mode:s")
        kb.adjust(1)
        sizes = InlineKeyboardBuilder()
        for key, (name, _, _) in SIZES.items():
            mark = "✓ " if key == app.size() else ""
            sizes.button(text=f"{mark}{name}", callback_data=f"psize:{key}")
        sizes.adjust(3)
        kb.attach(sizes)
        models = InlineKeyboardBuilder()
        for m in MODELS.values():
            mark = "✓ " if m.id == app.model() else ""
            models.button(text=f"{mark}{m.label}", callback_data=f"pmodel:{m.id}")
        models.adjust(3)
        kb.attach(models)
    extra = InlineKeyboardBuilder()
    if student is not None:
        extra.button(text="← Change student", callback_data="back")
    extra.button(text="✍️ Add instruction", callback_data="instr")
    extra.button(text="\U0001F5D1 Clear", callback_data="clear")
    extra.adjust(2)
    kb.attach(extra)
    return "\n".join(lines), kb.as_markup()


async def _edit(msg: Message, text: str, kb: InlineKeyboardMarkup | None = None) -> None:
    try:
        await msg.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            raise


async def send_fresh_panel(app: App, bot: Bot, chat_id: int) -> None:
    """Put the panel at the bottom of the chat (delete the old one, send a new one)."""
    s = app.session(chat_id)
    if s.panel_message_id:
        try:
            await bot.delete_message(chat_id, s.panel_message_id)
        except Exception:
            pass
    text, kb = panel(app, chat_id)
    msg = await bot.send_message(chat_id, text, reply_markup=kb)
    s.panel_message_id = msg.message_id


_tasks: set[asyncio.Task] = set()  # keeps background tasks alive until they finish


async def _debounced_panel(app: App, bot: Bot, chat_id: int, gen: int) -> None:
    await asyncio.sleep(PANEL_DELAY)  # an album of 5 photos arrives as 5 messages: show the panel once
    try:
        if app.session(chat_id).refresh_gen == gen:
            await send_fresh_panel(app, bot, chat_id)
    except Exception:
        log.exception("Could not show the panel")


def schedule_panel(app: App, bot: Bot, chat_id: int) -> None:
    s = app.session(chat_id)
    s.refresh_gen += 1
    task = asyncio.create_task(_debounced_panel(app, bot, chat_id, s.refresh_gen))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def add_note(app: App, bot: Bot, chat_id: int, note: NoteItem) -> bool:
    s = app.session(chat_id)
    if len(s.notes) >= MAX_NOTES:
        return False
    s.notes.append(note)
    schedule_panel(app, bot, chat_id)
    return True


# ------------------------------------------------------------------ commands


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_help(m: Message):
    await m.answer(WELCOME)


@router.message(Command("new"))
async def cmd_new(m: Message, app: App):
    app.session(m.chat.id).reset()
    await m.answer("\U0001F9F9 Cleared. Send the notes of the next lesson.")


@router.message(Command("students"))
async def cmd_students(m: Message, app: App):
    students = app.store.students()
    if not students:
        await m.answer("No students yet.\n\n" + ADDSTUDENT_HELP)
        return
    lines = ["<b>Your students</b>"]
    for s in students:
        age = f", {s.age} y.o." if s.age else ""
        lang = "Russian" if s.instruction_language == "ru" else "English"
        vocab = ", with word list" if s.include_vocab_list else ""
        lines.append(f"• <b>{escape(s.name)}</b> - {escape(s.level)}{age}. Instructions in {lang}{vocab}.")
        if s.notes:
            lines.append(f"   <i>{escape(s.notes)}</i>")
    lines.append("\n/addstudent to add or edit, /removestudent to remove.")
    await m.answer("\n".join(lines))


def parse_student(arg: str) -> Student | str:
    parts = [p.strip() for p in arg.split("|")]
    if len(parts) < 3 or not parts[0] or not parts[2]:
        return "I need at least a name, an age and a level."
    name, age_s, level = parts[0], parts[1], parts[2].upper()
    if age_s in ("", "-"):
        age = None
    elif age_s.isdigit() and 3 <= int(age_s) <= 99:
        age = int(age_s)
    else:
        return f"'{age_s}' is not a valid age."
    rest = parts[3:]
    young = level.startswith(("A1", "A2"))
    lang = "ru" if young else "en"
    if rest and rest[0].lower() in ("ru", "en"):
        lang = rest[0].lower()
        rest = rest[1:]
    return Student(
        id="", name=name, age=age, level=level, instruction_language=lang,
        include_vocab_list=young,
        items_per_exercise=10 if level.startswith("A1") else 12 if level.startswith("A2") else 14,
        notes=" | ".join(rest),
    )


@router.message(Command("addstudent"))
async def cmd_addstudent(m: Message, command: CommandObject, app: App):
    result = parse_student(command.args or "")
    if isinstance(result, str):
        await m.answer(f"⚠️ {result}\n\n" + ADDSTUDENT_HELP)
        return
    updated = app.store.upsert_student(result)
    await m.answer(f"✅ {'Updated' if updated else 'Added'}: <b>{escape(result.label())}</b>")


@router.message(Command("removestudent"))
async def cmd_removestudent(m: Message, command: CommandObject, app: App):
    name = (command.args or "").strip()
    if not name:
        await m.answer("Tell me who: <code>/removestudent Masha</code>")
        return
    ok = app.store.remove_student(name)
    await m.answer("✅ Removed." if ok else f"I don't have a student called {escape(name)}.")


@router.message(Command("history"))
async def cmd_history(m: Message, app: App):
    lines = []
    for s in app.store.students():
        lessons = app.store.recent_lessons(s.id, 5)
        if not lessons:
            continue
        lines.append(f"<b>{escape(s.name)}</b>")
        for e in reversed(lessons):
            topics = "; ".join(e["grammar_topics"]) or "-"
            lines.append(f"• {e['date']}: {escape(topics)} ({len(e['vocabulary'])} words)")
        lines.append("")
    await m.answer("\n".join(lines).strip() or "No lessons recorded yet.")


def _model_kb(app: App) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for m in MODELS.values():
        mark = "✓ " if m.id == app.model() else ""
        kb.button(text=f"{mark}{m.label}", callback_data=f"model:{m.id}")
    kb.adjust(1)
    return kb.as_markup()


def _model_text(app: App) -> str:
    lines = [f"\U0001F916 <b>Model:</b> {escape(model_label(app.model()))}\n"]
    for m in MODELS.values():
        lines.append(f"• <b>{m.label}</b> - {m.blurb}")
    lines.append("\nTap to switch. It applies to the next homework, including \"New version\". You can also switch it on the panel after choosing a student.")
    return "\n".join(lines)


@router.message(Command("model"))
async def cmd_model(m: Message, app: App):
    await m.answer(_model_text(app), reply_markup=_model_kb(app))


@router.callback_query(F.data.startswith("model:"))
async def cb_model(cb: CallbackQuery, app: App):
    model = cb.data.split(":", 1)[1]
    if model not in MODELS:
        await cb.answer("Unknown model", show_alert=True)
        return
    app.store.set_pref("model", model)
    await _edit(cb.message, _model_text(app), _model_kb(app))
    await cb.answer(f"Now using {model_label(model)}")


def _size_kb(app: App) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for key, (name, _, _) in SIZES.items():
        mark = "✓ " if key == app.size() else ""
        kb.button(text=f"{mark}{name}", callback_data=f"size:{key}")
    kb.adjust(3)
    return kb.as_markup()


def _size_text(app: App) -> str:
    return (
        f"\U0001F4CF <b>Homework size:</b> {SIZES[app.size()][0]}\n\n"
        "• <b>Short</b> - about 15 minutes: 1-2 tasks, half the usual sentences\n"
        "• <b>Normal</b> - about 30 minutes, like your usual homework\n"
        "• <b>Long</b> - 45-60 minutes: 3-4 tasks, 1.5 times the sentences\n\n"
        "It stays until you change it. You can also switch it on the panel after choosing a student."
    )


@router.message(Command("size"))
async def cmd_size(m: Message, app: App):
    await m.answer(_size_text(app), reply_markup=_size_kb(app))


@router.callback_query(F.data.startswith("size:"))
async def cb_size(cb: CallbackQuery, app: App):
    size = cb.data.split(":", 1)[1]
    if size not in SIZES:
        await cb.answer()
        return
    app.store.set_pref("size", size)
    await _edit(cb.message, _size_text(app), _size_kb(app))
    await cb.answer(f"Size: {SIZES[size][0]}")


@router.callback_query(F.data.startswith("psize:"))
async def cb_panel_size(cb: CallbackQuery, app: App):
    size = cb.data.split(":", 1)[1]
    if size in SIZES:
        app.store.set_pref("size", size)
    text, kb = panel(app, cb.message.chat.id)
    await _edit(cb.message, text, kb)
    await cb.answer(f"Size: {SIZES[app.size()][0]}")


@router.callback_query(F.data.startswith("pmodel:"))
async def cb_panel_model(cb: CallbackQuery, app: App):
    model = cb.data.split(":", 1)[1]
    if model in MODELS:
        app.store.set_pref("model", model)
    text, kb = panel(app, cb.message.chat.id)
    await _edit(cb.message, text, kb)
    await cb.answer(f"Model: {model_label(app.model())}")


@router.message(Command("usage"))
async def cmd_usage(m: Message, app: App):
    rows = app.store.usage_this_month()
    if not rows:
        await m.answer("No Claude usage recorded this month yet.")
        return
    tin = sum(r["in"] for r in rows)
    tout = sum(r["out"] for r in rows)
    tcw = sum(r.get("cache_write", 0) for r in rows)
    tcr = sum(r.get("cache_read", 0) for r in rows)
    cost, priced = 0.0, True
    for r in rows:
        usd = cost_usd(r["model"], Usage(r["in"], r["out"], r.get("cache_write", 0), r.get("cache_read", 0)))
        if usd is None:
            priced = False
            continue
        cost += usd
    text = (
        f"<b>This month ({datetime.now():%B})</b>\n"
        f"Homeworks generated: {len(rows)}\n"
        f"Tokens: {tin + tcw + tcr:,} in, {tout:,} out\n"
    )
    text += f"Estimated cost: about ${cost:.2f}" if priced else "Cost: check console.anthropic.com (unknown model)."
    await m.answer(text)


# ------------------------------------------------------------------ receiving notes


@router.message(F.document)
async def on_document(m: Message, bot: Bot, app: App):
    doc = m.document
    mime = (doc.mime_type or "").lower()
    name = doc.file_name or "file"
    if doc.file_size and doc.file_size > MAX_FILE_BYTES:
        await m.answer("⚠️ That file is over 20 MB, which Telegram does not let bots download. Please send a smaller one.")
        return
    is_pdf = mime == "application/pdf" or name.lower().endswith(".pdf")
    is_image = mime in IMAGE_TYPES
    is_text = mime in TEXT_TYPES or name.lower().endswith((".txt", ".md"))
    if not (is_pdf or is_image or is_text):
        await m.answer(
            "⚠️ I can read PDFs, photos and text files. "
            "For a Word or Google doc, export it as PDF first (File, Download, PDF)."
        )
        return
    buf = await bot.download(doc, timeout=120)
    data = buf.getvalue()
    try:
        if is_pdf:
            note = NoteItem(kind="pdf", name=name, media_type="application/pdf", data=data)
        elif is_image:
            img, mt = prepare_image(data)
            note = NoteItem(kind="image", name=name, media_type=mt, data=img)
        else:
            note = NoteItem(kind="text", name=name, text=data.decode("utf-8", errors="replace"))
    except Exception:
        await m.answer("⚠️ I could not open that file. Is it damaged?")
        return
    await _accept(m, bot, app, note)


@router.message(F.photo)
async def on_photo(m: Message, bot: Bot, app: App):
    buf = await bot.download(m.photo[-1], timeout=120)
    try:
        img, mt = prepare_image(buf.getvalue())
    except Exception:
        await m.answer("⚠️ I could not open that photo.")
        return
    await _accept(m, bot, app, NoteItem(kind="image", name="photo.jpg", media_type=mt, data=img))


async def _accept(m: Message, bot: Bot, app: App, note: NoteItem) -> None:
    ok = add_note(app, bot, m.chat.id, note)
    if not ok:
        await m.answer(f"⚠️ That is already {MAX_NOTES} parts. Press Clear or generate the homework first.")
        return
    if m.caption and m.caption.strip():
        add_note(app, bot, m.chat.id, NoteItem(kind="text", name="caption", text=m.caption.strip()))


@router.message(F.text & ~F.text.startswith("/"))
async def on_text(m: Message, bot: Bot, app: App):
    s = app.session(m.chat.id)
    text = m.text.strip()

    if s.awaiting == "instruction":
        s.awaiting = None
        s.instructions.append(text)
        await send_fresh_panel(app, bot, m.chat.id)
        return

    if s.awaiting and s.awaiting.startswith("tweak:"):
        ctx_id = s.awaiting.split(":", 1)[1]
        s.awaiting = None
        ctx = app.contexts.get(ctx_id)
        if ctx is None:
            await m.answer("⚠️ That homework is no longer in memory (the bot was restarted). Please send the notes again.")
            return
        await regenerate(app, bot, m.chat.id, ctx, feedback=text)
        return

    # anything else is typed lesson notes
    add_note(app, bot, m.chat.id, NoteItem(kind="text", name="typed notes", text=text))


@router.message(F.text.startswith("/"))
async def on_unknown_command(m: Message):
    await m.answer("I don't know that command. Try /help.")


@router.message()
async def on_other(m: Message):
    await m.answer("I can read PDFs, photos and text. Send me the lesson notes in one of those.")


# ------------------------------------------------------------------ panel buttons


@router.callback_query(F.data.startswith("stu:"))
async def cb_student(cb: CallbackQuery, app: App):
    s = app.session(cb.message.chat.id)
    if not s.notes:
        await cb.answer("Send the lesson notes first.", show_alert=True)
        return
    s.student_id = cb.data.split(":", 1)[1]
    s.panel_message_id = cb.message.message_id
    text, kb = panel(app, cb.message.chat.id)
    await _edit(cb.message, text, kb)
    await cb.answer()


@router.callback_query(F.data == "back")
async def cb_back(cb: CallbackQuery, app: App):
    s = app.session(cb.message.chat.id)
    s.student_id = None
    text, kb = panel(app, cb.message.chat.id)
    await _edit(cb.message, text, kb)
    await cb.answer()


@router.callback_query(F.data == "instr")
async def cb_instruction(cb: CallbackQuery, app: App):
    app.session(cb.message.chat.id).awaiting = "instruction"
    await cb.message.answer(
        "✍️ Type your instruction for this homework as the next message.\n"
        "<i>Example: focus on negatives; make it easier; use the topic of football.</i>"
    )
    await cb.answer()


@router.callback_query(F.data == "clear")
async def cb_clear(cb: CallbackQuery, app: App):
    app.session(cb.message.chat.id).reset()
    await _edit(cb.message, "\U0001F9F9 Cleared. Send the notes of the next lesson.")
    await cb.answer()


@router.callback_query(F.data.startswith("mode:"))
async def cb_mode(cb: CallbackQuery, bot: Bot, app: App):
    chat_id = cb.message.chat.id
    s = app.session(chat_id)
    student = app.store.get_student(s.student_id) if s.student_id else None
    if student is None or not s.notes:
        await cb.answer("Send notes and choose a student first.", show_alert=True)
        return
    lock = app.lock(chat_id)
    if lock.locked():
        await cb.answer("Still working on the previous homework...")
        return
    mode = cb.data.split(":", 1)[1]
    await cb.answer()
    async with lock:
        await _edit(cb.message, f"⏳ Making <b>{escape(MODE_LABEL[mode])}</b> homework for <b>{escape(student.name)}</b>...\nThis takes about 20-40 seconds.")
        notes, instructions = list(s.notes), list(s.instructions)
        try:
            async with typing(bot, chat_id):
                ctx = await produce(app, student=student, mode=mode, notes=notes, instructions=instructions)
        except Exception as e:
            log.exception("Generation failed")
            await _edit(cb.message, f"⚠️ {escape(friendly_error(e))}", _retry_kb(app, chat_id))
            return
        # Remove only what was used: notes sent while we were generating belong to the next lesson.
        # (On a failure above we returned early, so the notes stay and the buttons can be pressed again.)
        del s.notes[: len(notes)]
        del s.instructions[: len(instructions)]
        s.student_id = None
        s.awaiting = None
        try:
            await cb.message.delete()
        except Exception:
            pass
        await deliver(app, bot, chat_id, ctx)


def _retry_kb(app: App, chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    s = app.session(chat_id)
    if s.student_id and s.notes:
        for label, d in (("\U0001F4DD Grammar + \U0001F3A4 Speaking", "mode:gs"), ("\U0001F4DD Grammar only", "mode:g"), ("\U0001F3A4 Speaking only", "mode:s")):
            kb.button(text=label, callback_data=d)
        kb.adjust(1)
    return kb.as_markup()


# ------------------------------------------------------------------ delivering the result


def _result_kb(ctx: GenContext) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="\U0001F504 New version", callback_data=f"regen:{ctx.id}")
    kb.button(text="✏️ Change something", callback_data=f"tweak:{ctx.id}")
    if len(ctx.pictures) > 1:
        kb.button(text="\U0001F5BC Another picture", callback_data=f"pic:{ctx.id}")
    kb.button(text="➕ Next lesson", callback_data="newlesson")
    kb.adjust(2)
    return kb.as_markup()


def _pdf_name(student: Student) -> str:
    safe = "".join(c if c.isalnum() else "_" for c in student.name).strip("_") or "student"
    return f"{safe}_homework_{datetime.now():%Y-%m-%d}.pdf"


async def _send_photo_and_pdf(app: App, bot: Bot, chat_id: int, ctx: GenContext, student: Student) -> None:
    if ctx.photo and ctx.photo.image:
        await bot.send_photo(
            chat_id, BufferedInputFile(ctx.photo.image, "picture.jpg"), caption=escape(ctx.photo.credit),
        )
    pdf = await asyncio.to_thread(
        render_pdf, ctx.homework, student_name=student.name, fonts_dir=app.settings.fonts_dir, photo=ctx.photo,
    )
    await bot.send_document(chat_id, BufferedInputFile(pdf, _pdf_name(student)), caption="\U0001F4C4 PDF for the student")


async def deliver(app: App, bot: Bot, chat_id: int, ctx: GenContext) -> None:
    student = app.store.get_student(ctx.student_id)
    if student is None:
        await bot.send_message(chat_id, "⚠️ That student no longer exists.")
        return

    # 1. note to the tutor (not for forwarding)
    head = [f"✅ <b>Homework for {escape(student.label())}</b> - {escape(MODE_LABEL[ctx.mode])}"]
    remarks = list(ctx.homework.warnings) + ctx.notices
    if remarks:
        head.append("\n⚠️ <b>Please check:</b>")
        head += [f"• {escape(w)}" for w in remarks]
    head.append("\n<i>The messages below are for the student (no answers).</i>")
    await bot.send_message(chat_id, "\n".join(head))

    # 2. the homework as text, then picture + PDF
    for chunk in homework_messages(ctx.homework):
        await bot.send_message(chat_id, chunk)
    await _send_photo_and_pdf(app, bot, chat_id, ctx, student)

    # 3. answer key + buttons
    keys = key_messages(ctx.homework)
    for chunk in keys:
        await bot.send_message(chat_id, chunk)
    footer = [] if keys else ["No answer key for this one."]
    items = size_items(student, ctx.size)
    footer.append(f"\U0001F4CF Size: {SIZES[ctx.size][0]} (about {items} items per exercise)")
    footer.append(f"\U0001F4B0 {escape(format_cost(ctx.model, ctx.usage))}")
    await bot.send_message(chat_id, "\n".join(footer), reply_markup=_result_kb(ctx))


async def regenerate(app: App, bot: Bot, chat_id: int, ctx: GenContext, feedback: str | None) -> None:
    student = app.store.get_student(ctx.student_id)
    if student is None:
        await bot.send_message(chat_id, "⚠️ That student no longer exists.")
        return
    lock = app.lock(chat_id)
    if lock.locked():
        await bot.send_message(chat_id, "Still working on the previous homework...")
        return
    async with lock:
        status = await bot.send_message(chat_id, "⏳ Working on a new version... (about 20-40 seconds)")
        try:
            async with typing(bot, chat_id):
                new = await produce(
                    app, student=student, mode=ctx.mode, notes=ctx.notes, instructions=ctx.instructions,
                    lesson_id=ctx.lesson_id, previous=ctx.homework, feedback=feedback,
                )
        except Exception as e:
            log.exception("Regeneration failed")
            await status.edit_text(f"⚠️ {escape(friendly_error(e))}", reply_markup=_result_kb(ctx))
            return
        try:
            await status.delete()
        except Exception:
            pass
        await deliver(app, bot, chat_id, new)


# ------------------------------------------------------------------ result buttons


def _ctx_or_none(app: App, cb: CallbackQuery) -> GenContext | None:
    return app.contexts.get(cb.data.split(":", 1)[1])


_EXPIRED = "That homework is no longer in memory (the bot was restarted). Please send the notes again."


@router.callback_query(F.data.startswith("regen:"))
async def cb_regen(cb: CallbackQuery, bot: Bot, app: App):
    ctx = _ctx_or_none(app, cb)
    if ctx is None:
        await cb.answer(_EXPIRED, show_alert=True)
        return
    await cb.answer()
    await regenerate(app, bot, cb.message.chat.id, ctx, feedback=None)


@router.callback_query(F.data.startswith("tweak:"))
async def cb_tweak(cb: CallbackQuery, app: App):
    ctx = _ctx_or_none(app, cb)
    if ctx is None:
        await cb.answer(_EXPIRED, show_alert=True)
        return
    app.session(cb.message.chat.id).awaiting = f"tweak:{ctx.id}"
    await cb.message.answer(
        "✏️ What should I change? Type it as the next message.\n"
        "<i>Examples: make the sentences easier; more questions; replace task 2 with fill-in-the-gaps; "
        "use the word 'bottle' more.</i>"
    )
    await cb.answer()


@router.callback_query(F.data.startswith("pic:"))
async def cb_picture(cb: CallbackQuery, bot: Bot, app: App):
    ctx = _ctx_or_none(app, cb)
    if ctx is None:
        await cb.answer(_EXPIRED, show_alert=True)
        return
    student = app.store.get_student(ctx.student_id)
    if student is None or len(ctx.pictures) < 2:
        await cb.answer("No other pictures found.", show_alert=True)
        return
    chat_id = cb.message.chat.id
    lock = app.lock(chat_id)
    if lock.locked():
        await cb.answer("Still working...")
        return
    await cb.answer()
    async with lock:
        if not await select_picture(app, ctx, ctx.pic_index + 1):
            await bot.send_message(chat_id, "⚠️ Could not download another picture.")
            return
        save_lesson(app, ctx)
        await _send_photo_and_pdf(app, bot, chat_id, ctx, student)
        await bot.send_message(chat_id, "\U0001F5BC Picture changed. The PDF above has the new one.", reply_markup=_result_kb(ctx))


@router.callback_query(F.data == "newlesson")
async def cb_new_lesson(cb: CallbackQuery, app: App):
    app.session(cb.message.chat.id).reset()
    await cb.message.answer("Send the notes of the next lesson.")
    await cb.answer()
