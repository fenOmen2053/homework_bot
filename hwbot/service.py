"""The homework pipeline, independent of Telegram: notes in, finished homework out."""
from __future__ import annotations

import logging
import uuid

from .app import App, GenContext
from .models import Homework, NoteItem, Student

log = logging.getLogger(__name__)


async def produce(
    app: App,
    *,
    student: Student,
    mode: str,
    notes: list[NoteItem],
    instructions: list[str],
    lesson_id: str | None = None,
    previous: Homework | None = None,
    feedback: str | None = None,
) -> GenContext:
    lesson_id = lesson_id or uuid.uuid4().hex[:10]
    pictures_available = app.unsplash.enabled and mode in ("gs", "s")
    history = [e for e in app.store.recent_lessons(student.id, 6) if e["lesson_id"] != lesson_id][-5:]
    model, size = app.model(), app.size()

    hw, usage = await app.llm.generate_homework(
        student=student, mode=mode, notes=notes, instructions=instructions, history=history,
        pictures_available=pictures_available, previous=previous, feedback=feedback, model=model, size=size,
    )
    app.store.log_usage(model, usage)

    ctx = GenContext(
        id=uuid.uuid4().hex[:8], lesson_id=lesson_id, student_id=student.id, mode=mode,
        notes=notes, instructions=instructions, homework=hw, model=model, size=size, usage=usage,
    )
    await _attach_picture(app, ctx, student)
    save_lesson(app, ctx)
    app.remember(ctx)
    return ctx


def save_lesson(app: App, ctx: GenContext) -> None:
    app.store.save_lesson(
        lesson_id=ctx.lesson_id, student_id=ctx.student_id, mode=ctx.mode, hw=ctx.homework,
        picture_id=ctx.photo.id if ctx.photo else "",
    )


async def _attach_picture(app: App, ctx: GenContext, student: Student) -> None:
    sec = ctx.homework.picture_section()
    if sec is None:
        return
    if not app.unsplash.enabled:
        ctx.notices.append(
            "The speaking task asks the student to describe a picture, but picture search is off "
            "(no Unsplash key in .env). Attach your own picture when you send it."
        )
        return
    try:
        found = await app.unsplash.search(sec.picture_keyword.strip())
    except Exception as e:  # network, quota, bad key...
        log.warning("Unsplash search failed: %s", e)
        ctx.notices.append(
            f"Could not get a picture (search '{sec.picture_keyword}' failed). Attach your own picture to the speaking task."
        )
        return
    if not found:
        ctx.notices.append(
            f"No pictures found for '{sec.picture_keyword}'. Attach your own picture to the speaking task."
        )
        return
    used = app.store.used_picture_ids(student.id)
    ctx.pictures = [p for p in found if p.id not in used] + [p for p in found if p.id in used]
    await select_picture(app, ctx, 0)


async def select_picture(app: App, ctx: GenContext, index: int) -> bool:
    """Make pictures[index] (or the next one that downloads) the current picture."""
    n = len(ctx.pictures)
    for step in range(min(n, 3)):
        i = (index + step) % n
        try:
            ctx.photo = await app.unsplash.fetch(ctx.pictures[i])
            ctx.pic_index = i
            return True
        except Exception as e:
            log.warning("Picture download failed: %s", e)
    ctx.photo = None
    ctx.notices.append("A picture was found but could not be downloaded. Attach your own picture to the speaking task.")
    return False
