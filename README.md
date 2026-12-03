# Homework bot

For 24/7 hosting on Northflank Sandbox with PostgreSQL and a one-time import of existing students and lessons, follow [the deployment guide (Russian)](DEPLOY_RU.md). The setup below runs the bot locally.

A private Telegram bot for an English tutor. You send it the notes of a lesson (PDF, photos of handwriting, or typed text), pick the student and the type of homework, and it sends back homework written in **your** style: a Telegram message, a PDF, a picture to describe, and an answer key for you.

```
You:   [photo of notebook page] [photo] [PDF]
Bot:   Notes: 2 photos, 1 PDF. Choose the student:  [Nastya (A1-A2)] [Sasha (B1-B1+)]
You:   (tap Nastya)  ->  (tap "Grammar + Speaking")
Bot:   Homework for Nastya...   (text, picture, PDF)
       Answer key (tap to reveal)    [New version] [Change something] [Another picture]
```

## What it does for you

- **Reads your notes directly**, including handwriting. If a word is hard to read, it tells you instead of guessing.
- **Writes in your style.** The `examples/` folder holds your six real homeworks; the bot imitates their format, tone and level.
- **Only uses your lesson.** Exercises are built from the grammar and vocabulary in the notes, with brand-new sentences every time (it remembers what each student has already had).
- **Knows each student** (age, level, language of instructions, whether to include a dictation word list).
- **Three kinds of homework:** Grammar + Speaking, Grammar only, Speaking only.
- **Exercise types:** translation RU to EN, fill the gaps, transform sentences, write your own sentences, writing tasks (emails etc.). Speaking: voice message, describe a picture (from Unsplash), read aloud.
- **Gives you an answer key** (hidden behind spoilers) so checking is fast.
- **Lets you steer it:** "New version", "Change something" (type e.g. "make it easier"), "Another picture", or add an instruction before generating.

## Setup (about 20 minutes, once)

You need Python 3.10 or newer (check with `python3 --version`; get it from python.org if needed).

### 1. Create the Telegram bot
In Telegram, open **@BotFather**, send `/newbot`, choose a name and a username (must end in `bot`). It gives you a **token**. Copy it.

### 2. Get a Claude API key
Go to **console.anthropic.com**, sign in, open **API keys**, create a key and copy it.
Important: the API is billed separately from your Claude chat subscription. Open **Plans & Billing** and add a few dollars of credit (it is prepaid; leave auto-reload off if you want a hard limit). See "Cost" below.

### 3. Get an Unsplash key (optional, for pictures)
Go to **unsplash.com/developers**, create a free account, **New Application**, accept the terms, and copy the **Access Key**. Skip this and the bot just won't make picture tasks.

### 4. Install
Open a terminal in this folder, then:

```
# Mac / Linux
python3 -m venv venv
source venv/bin/activate

# Windows
python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and paste your token and keys into it.

### 5. Check everything
```
python check_setup.py
```
It tests Telegram, Claude and Unsplash one by one and tells you what to fix.

### 6. Start the bot
```
python run.py
```
Message your bot on Telegram. The first time it answers "private bot" and shows **your Telegram ID**. Put that number into `ALLOWED_USER_IDS` in `.env` (so nobody else can spend your credit), stop the bot with Ctrl+C and start it again. Done.

In local mode the bot works while `run.py` is running on your computer.

## Everyday use

1. Send the lesson notes: PDF, photos, or typed text (several messages are fine, a caption counts as a note too).
2. Tap the student, then the type of homework. Wait 20-40 seconds.
3. Forward the text and/or PDF to the student. The answer key is for you only.

Before generating, **Add instruction** lets you say things like "focus on negatives", "use the topic of football" or "make it easier".

| Command | What it does |
|---|---|
| `/students` | list your students |
| `/addstudent Masha \| 13 \| A2 \| ru \| loves cats` | add or edit a student (name, age, level, `ru`/`en` language of instructions, optional notes) |
| `/removestudent Masha` | remove a student |
| `/history` | what each student has covered recently |
| `/model` | choose which Claude model writes the homework (Haiku, Sonnet or Opus); stays chosen after a restart. Also on the panel after you pick a student |
| `/size` | choose the homework length: Short (~15 min), Normal (~30 min), Long (45-60 min). Also on the panel after you pick a student |
| `/usage` | tokens and estimated cost this month |
| `/new` | clear the current notes |

## Making it sound even more like you

- **Add examples.** Drop more of your real homeworks into `examples/` as `.txt` files (copy the format of the existing ones: a short header, then the homework). The more good examples, the closer the style. Restart the bot afterwards.
- **Describe your students.** Use the notes field in `/addstudent` ("this student hates long texts", "preparing for an exam", "loves Minecraft"). You can also edit `data/students.json` by hand.
- **Change the rules.** `hwbot/prompts.py` starts with the instructions Claude follows, in plain English. Edit them freely.

## Cost

Claude is the only part that costs money. At current prices a homework is about **5-6 cents** with the default model (Sonnet 5.5: $2 per million input tokens, $10 per million output), or **well under 1 cent** with `claude-haiku-5-5` (set `CLAUDE_MODEL` in `.env`). Photos of handwriting and long PDFs cost a little more. The long instructions are cached, which makes repeat requests cheaper. After every homework the bot shows the tokens used and its cost in cents; `/usage` shows your month so far. Switch models any time with `/model`. Telegram and Unsplash are free.

## Good to know

- Lesson notes and student details are sent to Claude's API to write the homework. The bot stores its own records in `data/` locally or in the configured PostgreSQL database when hosted.
- The bot remembers the last 30 homeworks for the buttons. After a restart, old "New version" buttons ask you to resend the notes.
- Word/Google docs: export them as PDF first.
- Pictures come from Unsplash with the photographer's credit printed under them.
- In local mode, putting the computer to sleep or closing the terminal stops the bot. The hosted service runs independently.

## Troubleshooting

| You see | Do this |
|---|---|
| "private bot" and a number | put that number in `ALLOWED_USER_IDS`, restart |
| "Your Claude API balance is empty" | add credit at console.anthropic.com, Plans & Billing |
| "Claude rejected the API key" | re-copy the key into `.env`, no spaces or quotes |
| Nothing happens when you send notes | wait a second (it waits for more photos), check that `python run.py` is still running |
| Homework is off-topic or too hard | tap **Change something** and say what to fix; if it happens often, improve the student's notes or add examples |
| A word in the answer key looks wrong | always glance at the key; tell the bot via **Change something** |

## Project map (if you want to learn from the code)

```
run.py                 starts the bot
check_setup.py         tests your keys
hwbot/prompts.py       the instructions to Claude (start reading here)
hwbot/handlers.py      Telegram: notes, buttons, commands
hwbot/service.py       the pipeline: notes -> Claude -> picture -> homework
hwbot/llm.py           the call to Claude
hwbot/render_pdf.py    the PDF       hwbot/render_text.py   the Telegram text
hwbot/storage.py       students + history in data/
examples/              your real homeworks (style reference)
tests/                 automatic tests: python -m pytest   (pip install -r requirements-dev.txt)
```
