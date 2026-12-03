"""Start the bot."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from .app import App
from .config import load_settings
from .handlers import AccessMiddleware, router
from .llm import LLMService
from .storage import open_store
from .unsplash import Unsplash

COMMANDS = [
    BotCommand(command="students", description="Your students"),
    BotCommand(command="addstudent", description="Add or edit a student"),
    BotCommand(command="removestudent", description="Remove a student"),
    BotCommand(command="history", description="What each student has covered"),
    BotCommand(command="model", description="Choose the Claude model"),
    BotCommand(command="size", description="Choose the homework size"),
    BotCommand(command="usage", description="Claude usage this month"),
    BotCommand(command="new", description="Clear the current notes"),
    BotCommand(command="help", description="How it works"),
]


def build_dispatcher(app: App) -> Dispatcher:
    dp = Dispatcher(app=app)
    access = AccessMiddleware(app.settings.allowed_user_ids)
    dp.message.outer_middleware(access)
    dp.callback_query.outer_middleware(access)
    dp.include_router(router)
    return dp


async def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    store = open_store(settings.data_dir)
    unsplash = Unsplash(settings.unsplash_key)
    app = App(settings, store, LLMService(settings), unsplash)

    bot = Bot(settings.telegram_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(app)

    me = await bot.get_me()
    await bot.set_my_commands(COMMANDS)
    print(f"Bot @{me.username} is running. Model: {app.model()} (change it in Telegram with /model). "
          f"Pictures: {'on' if unsplash.enabled else 'off (no UNSPLASH_ACCESS_KEY)'}.")
    if not settings.allowed_user_ids:
        print("NOTE: ALLOWED_USER_IDS is empty, so the bot answers nobody yet. "
              f"Message @{me.username} on Telegram: it will tell you your ID. Put it into .env and restart.")
    else:
        print(f"Allowed Telegram IDs: {sorted(settings.allowed_user_ids)}. Press Ctrl+C to stop.")
    try:
        await dp.start_polling(bot)
    finally:
        await unsplash.aclose()
        await bot.session.close()


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nStopped.")
