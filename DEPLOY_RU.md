# Как запустить Homework Bot на Northflank

Бот работает на одном сервисе Northflank Sandbox и получает сообщения через Telegram long polling. PostgreSQL в том же проекте хранит учеников, историю занятий, выбранные модель и размер задания, а также расход токенов. Компьютер после переноса можно выключить.

## 1. Подготовь код и данные

Если у тебя уже есть подготовленная рабочая копия с веткой `hosting/northflank`, открой PowerShell в её папке и выполни:

```powershell
git push -u origin hosting/northflank
```

Если используешь ZIP, распакуй его и загрузи содержимое в свой приватный GitHub-репозиторий. В корне ветки должны лежать `Dockerfile`, `requirements.txt` и `run.py`. Для следующих шагов выбери именно эту ветку. В папке `examples` лежат примеры домашних заданий, которые нужны боту для сохранения стиля.

Останови локального бота перед переключением. Для переноса используй отдельный файл `homework-import.json`. Если после его создания у тебя появились новые занятия, сделай свежий снимок. Эту команду выполняй из папки с подготовленным кодом:

```powershell
$snapshot = Join-Path $env:TEMP ("homework-import-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".json")
python .\hwbot\snapshot.py --data-dir "C:\homework_bot\data" --output $snapshot
Write-Output $snapshot
```

Для экспорта нужен только Python. Файл переноса содержит личные данные и предназначен для загрузки в секреты Northflank. Ключи бота хранятся отдельно в исходном `C:\homework_bot\.env`.

## 2. Создай проект и базу

1. Войди в [Northflank](https://app.northflank.com/), выбери **Sandbox**, создай проект. По возможности выбери регион в ЕС. На странице тарифа указана проверка способа оплаты. При создании ресурсов выбери бесплатные варианты Sandbox и проверь, что ожидаемая плата для тебя равна $0.
2. В проекте выбери **Create new → Addon → PostgreSQL**. Дай базе имя `homework-db`, выбери бесплатную конфигурацию Sandbox с одним экземпляром. Оставь публичный доступ выключенным. Дождись статуса готовности.
3. Создай **Secret group** типа **Runtime**. В разделе **Linked addons** выбери созданную базу, затем её внутренний `POSTGRES_URI`. В поле **Alias** укажи `DATABASE_URL`. Для бота нужна строка подключения к базе, где его пользователь может создавать таблицы.
4. Добавь в ту же группу значения из своего исходного `.env` по таблице ниже. Закрытую группу нужно подключить к сервису бота.

| Переменная | Значение |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Токен существующего бота из `.env`. В Telegram останутся его прежнее имя и чат. |
| `ANTHROPIC_API_KEY` | Ключ Claude из `.env`. |
| `ALLOWED_USER_IDS` | Твой Telegram ID или текущий список ID из `.env`. |
| `UNSPLASH_ACCESS_KEY` | Текущий ключ, если нужны фотографии. |
| `CLAUDE_MODEL` | Перенеси, если задавал модель в `.env`. Сохранённый выбор из `/model` имеет приоритет. |

5. В **Runtime → Secret files → Add file** загрузи `homework-import.json`. Укажи точный путь **`/run/secrets/homework-import.json`**. Сохрани изменения. Снимок импортируется в пустую базу один раз, в одной транзакции.

## 3. Запусти бота

1. Подключи GitHub в Northflank. В проекте выбери **Create new → Service → Combined**. Укажи репозиторий и подготовленную ветку, тип сборки **Dockerfile**, контекст сборки — корень репозитория.
2. Подключи созданную **Runtime secret group**. Выбери **1 instance** и бесплатный размер Sandbox. Оставь список публичных портов пустым. Команда запуска уже задана в Dockerfile.
3. Запусти сборку и деплой. В **Logs** дождись строки `Bot @… is running`. Открой старый чат бота и отправь `/students`, затем `/history`. Команды `/model` и `/size` покажут сохранённые настройки. Команда `/usage` показывает расходы только за текущий месяц.
4. Перезапусти **сервис бота** в Northflank и повтори `/students` и `/history`. После проверки можешь удалить исходный снимок из **Runtime secret files** и хранить его у себя. Для следующих обновлений достаточно отправить код в ту же ветку. Сохраняй тот же PostgreSQL addon и строку подключения.

## Если что-то пошло не так

| Что видно | Что сделать |
|---|---|
| `Set the private PostgreSQL connection string in DATABASE_URL` | Проверь alias `DATABASE_URL` и привязку Runtime secret group к сервису. |
| `New database: mount the private homework snapshot` | Проверь путь и загрузку файла в **Runtime secret files**, затем перезапусти сервис. При первом запуске без снимка бот ждёт переноса. Для намеренного запуска с демонстрационными учениками можно задать `HWBOT_START_FRESH=1`. |
| `TelegramConflictError` или `terminated by other getUpdates request` | Закрой локальное окно с `run.py` и оставь один облачный экземпляр для этого токена. |
| Ответ `This is a private bot` | Добавь показанный Telegram ID в `ALLOWED_USER_IDS` и примени обновление. |
| Ученики видны, но задание не генерируется | Проверь ошибку в чате, права ключа Claude, доступ к выбранной модели и баланс Anthropic. |

После перезапуска сохраняются ученики и записи о завершённых занятиях. Черновики, вложения незаконченного занятия и контекст кнопки «Новая версия» живут в оперативной памяти. Для этих кнопок после перезапуска пришли конспект ещё раз.

Плата за генерацию заданий идёт с отдельного аккаунта Anthropic. Снимок для первого переноса фиксирует состояние на момент экспорта. Для сохранения последующих изменений при удалении самой базы используй свежий резервный дамп PostgreSQL.

Официальные страницы: [тариф Sandbox](https://northflank.com/pricing), [PostgreSQL](https://northflank.com/docs/v1/application/databases-and-persistence/deploy-databases-on-northflank/deploy-postgresql-on-northflank), [секретные файлы](https://northflank.com/docs/v1/application/secure/upload-secret-files), [сборка из Git](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code), [цены Claude API](https://platform.claude.com/docs/en/about-claude/pricing).
