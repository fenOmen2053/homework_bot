"""Test doubles: a fake Telegram server, a fake Claude, a fake Unsplash."""
from __future__ import annotations

import asyncio
import io
from datetime import datetime
from pathlib import Path

import httpx
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery, DeleteMessage, EditMessageText, GetFile, GetMe, SendChatAction, SendDocument,
    SendMessage, SendPhoto, SetMyCommands,
)
from aiogram.types import Chat, Document, File, Message, PhotoSize, Update, User
from PIL import Image

from hwbot.app import App
from hwbot.config import Settings
from hwbot.handlers import AccessMiddleware, router
from hwbot.models import Usage, parse_homework
from hwbot.storage import Store
from hwbot.unsplash import Unsplash
from tests.sample import SAMPLE_RAW

ROOT = Path(__file__).resolve().parent.parent
TUTOR_ID = 111


def jpeg(color=(120, 160, 200), size=(640, 480)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls: list = []
        self.files: dict[str, bytes] = {}
        self._mid = 100

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        self._mid += 1
        if isinstance(method, (SendMessage, SendPhoto, SendDocument)):
            return Message(message_id=self._mid, date=datetime.now(), chat=Chat(id=method.chat_id, type="private"),
                           text=getattr(method, "text", None)).as_(bot)
        if isinstance(method, EditMessageText):
            return Message(message_id=method.message_id, date=datetime.now(), chat=Chat(id=method.chat_id, type="private"),
                           text=method.text).as_(bot)
        if isinstance(method, GetFile):
            return File(file_id=method.file_id, file_unique_id="u" + method.file_id, file_path=f"files/{method.file_id}")
        if isinstance(method, GetMe):
            return User(id=999, is_bot=True, first_name="HW", username="hw_bot")
        if isinstance(method, (DeleteMessage, SendChatAction, AnswerCallbackQuery, SetMyCommands)):
            return True
        raise AssertionError(f"unexpected Telegram method {type(method).__name__}")

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        yield self.files[url.rsplit("/", 1)[-1]]

    # -- helpers for assertions
    def of(self, cls) -> list:
        return [c for c in self.calls if isinstance(c, cls)]

    def texts(self) -> list[str]:
        return [c.text for c in self.of(SendMessage)] + [c.text for c in self.of(EditMessageText)]

    def buttons(self, method) -> list[str]:
        kb = getattr(method, "reply_markup", None)
        return [b.callback_data for row in kb.inline_keyboard for b in row] if kb else []

    def last_buttons(self, prefix: str = "") -> list[str]:
        for c in reversed(self.calls):
            if isinstance(c, (SendMessage, EditMessageText)):
                b = [x for x in self.buttons(c) if x.startswith(prefix)]
                if b:
                    return b
        return []


class FakeLLM:
    def __init__(self):
        self.calls: list[dict] = []
        self.error: Exception | None = None
        self.raw = SAMPLE_RAW

    async def generate_homework(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return parse_homework(self.raw), Usage(input_tokens=9000, output_tokens=1500, cache_read_tokens=5000)


def fake_unsplash(photo_count: int = 3, fail_search: bool = False) -> Unsplash:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search/photos":
            if fail_search:
                return httpx.Response(500)
            results = [{
                "id": f"ph{i}", "urls": {"regular": f"https://img.test/ph{i}.jpg"},
                "user": {"name": f"Photographer {i}"},
                "links": {"html": f"https://unsplash.com/photos/ph{i}", "download_location": f"https://api.unsplash.com/photos/ph{i}/download"},
            } for i in range(photo_count)]
            return httpx.Response(200, json={"results": results})
        if request.url.host == "img.test":
            return httpx.Response(200, content=jpeg((30 * int(request.url.path[-5]), 100, 100)))
        return httpx.Response(200, json={"url": "x"})

    return Unsplash("test-key", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


class Env:
    def __init__(self, tmp_path: Path, *, unsplash: Unsplash | None, allowed=frozenset({TUTOR_ID})):
        from aiogram import Dispatcher

        self.session = FakeSession()
        self.bot = Bot("123456:TEST", session=self.session)
        self.llm = FakeLLM()
        settings = Settings(
            telegram_token="x", anthropic_api_key="x", unsplash_key="k" if unsplash else "", allowed_user_ids=allowed,
            model="claude-sonnet-5-5", max_output_tokens=8000, data_dir=tmp_path / "data",
            examples_dir=ROOT / "examples", fonts_dir=ROOT / "fonts",
        )
        self.store = Store(settings.data_dir)
        self.app = App(settings, self.store, self.llm, unsplash or Unsplash(""))
        self.dp = Dispatcher(app=self.app)
        mw = AccessMiddleware(allowed)
        self.dp.message.outer_middleware(mw)
        self.dp.callback_query.outer_middleware(mw)
        router._parent_router = None  # the router is module-level; tests build many dispatchers
        self.dp.include_router(router)
        self._uid = 0

    # -- feeding updates
    async def feed(self, **fields):
        self._uid += 1
        update = Update.model_validate({"update_id": self._uid, **fields}, context={"bot": self.bot})
        await self.dp.feed_update(self.bot, update)

    def _msg(self, user_id=TUTOR_ID, **extra):
        self._uid += 1
        return {"message_id": 5000 + self._uid, "date": 1_700_000_000, "chat": {"id": user_id, "type": "private"},
                "from": {"id": user_id, "is_bot": False, "first_name": "Faina"}, **extra}

    async def say(self, text: str, user_id=TUTOR_ID):
        await self.feed(message=self._msg(user_id, text=text))

    async def send_pdf(self, data: bytes, name="notes.pdf", caption=None):
        fid = f"doc{self._uid}"
        self.session.files[fid] = data
        extra = {"document": {"file_id": fid, "file_unique_id": "u" + fid, "file_name": name,
                              "mime_type": "application/pdf", "file_size": len(data)}}
        if caption:
            extra["caption"] = caption
        await self.feed(message=self._msg(**extra))

    async def send_photo(self, data: bytes | None = None):
        fid = f"ph{self._uid}"
        self.session.files[fid] = data or jpeg()
        await self.feed(message=self._msg(photo=[{"file_id": fid, "file_unique_id": "u" + fid, "width": 640, "height": 480}]))

    async def press(self, data: str, user_id=TUTOR_ID):
        self._uid += 1
        await self.feed(callback_query={
            "id": str(self._uid), "chat_instance": "ci", "data": data,
            "from": {"id": user_id, "is_bot": False, "first_name": "Faina"},
            "message": {"message_id": 7000 + self._uid, "date": 1_700_000_000, "chat": {"id": user_id, "type": "private"},
                        "from": {"id": 999, "is_bot": True, "first_name": "HW"}, "text": "panel"},
        })

    async def settle(self, seconds=0.25):
        await asyncio.sleep(seconds)
