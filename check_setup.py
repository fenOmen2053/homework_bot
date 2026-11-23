"""Run this once after filling in .env:  python check_setup.py
It tests each service separately and tells you what to fix."""
import asyncio

import anthropic
import httpx
from aiogram import Bot

from hwbot.config import load_settings
from hwbot.unsplash import Unsplash


def ok(msg):
    print(f"  [OK]    {msg}")


def bad(msg, hint):
    print(f"  [FAIL]  {msg}\n          -> {hint}")


async def main():
    s = load_settings()
    print("Checking your setup...\n")

    print("Telegram")
    try:
        bot = Bot(s.telegram_token)
        me = await bot.get_me()
        ok(f"bot found: @{me.username}")
        await bot.session.close()
    except Exception as e:
        bad(f"{type(e).__name__}", "Check TELEGRAM_BOT_TOKEN (copy it again from @BotFather).")

    print("\nClaude")
    try:
        client = anthropic.AsyncAnthropic(api_key=s.anthropic_api_key)
        r = await client.messages.create(
            model=s.model, max_tokens=20, messages=[{"role": "user", "content": "Reply with the word OK."}]
        )
        ok(f"model {s.model} answered: {r.content[0].text.strip()!r}")
    except anthropic.AuthenticationError:
        bad("API key rejected", "Check ANTHROPIC_API_KEY in .env.")
    except anthropic.BadRequestError as e:
        hint = "Add credits at console.anthropic.com (Plans & Billing)." if "credit" in str(e).lower() else str(e)[:200]
        bad("request refused", hint)
    except anthropic.NotFoundError:
        bad(f"model '{s.model}' not found", "Check CLAUDE_MODEL in .env (claude-sonnet-5-5 or claude-haiku-5-5).")
    except Exception as e:
        bad(f"{type(e).__name__}: {e}", "Check your internet connection.")

    print("\nUnsplash (pictures)")
    if not s.unsplash_key:
        print("  [SKIP]  no UNSPLASH_ACCESS_KEY: pictures are switched off. That is fine.")
    else:
        u = Unsplash(s.unsplash_key)
        try:
            photos = await u.search("kitchen breakfast", count=3)
            ok(f"found {len(photos)} pictures") if photos else bad("no results", "Unexpected; try again later.")
        except httpx.HTTPStatusError as e:
            bad(f"HTTP {e.response.status_code}", "Check UNSPLASH_ACCESS_KEY (the 'Access Key', not the 'Secret Key').")
        except Exception as e:
            bad(type(e).__name__, "Check your internet connection.")
        await u.aclose()

    print("\nAccess")
    if s.allowed_user_ids:
        ok(f"only these Telegram IDs can use the bot: {sorted(s.allowed_user_ids)}")
    else:
        print("  [TODO]  ALLOWED_USER_IDS is empty. Start the bot (python run.py), message it on Telegram,\n"
              "          it will show your ID. Put that number into .env and restart.")
    print("\nIf everything above says OK or SKIP, start the bot with:  python run.py")


if __name__ == "__main__":
    asyncio.run(main())
