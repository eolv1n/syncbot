# Syncbot: правила работы агента

## Внешний проектный контекст

Перед планированием или продолжением значимой задачи сверяться с канонической
заметкой проекта:

- `/home/eolv/obsidian/projects/syncbot/syncbot.md`

Для текущего фокуса и результатов дня дополнительно проверять:

- `/home/eolv/obsidian/daily/YYYY-MM-DD.md`

Репозиторий остаётся источником истины для кода, тестов, deploy-конфигурации и
runbook. Obsidian хранит межсессионный статус, решения, backlog и evidence. При
расхождении сначала установить, какой источник устарел; не переписывать один из
них молча.

После значимой завершённой работы обновлять project note и кратко фиксировать
результат с проверками в `Done` сегодняшнего daily. Не переносить в Git или
Obsidian секреты, cookies, токены, полные `.env` и runtime DB.

## Runtime и safety boundary

- Каноничный workspace: `/home/eolv/projects/syncbot`.
- Runtime DB: `/home/eolv/projects/syncbot/data/app.db`; `data/`, `logs/`,
  `artifacts/` и browser auth являются runtime-данными и не коммитятся.
- Основной timer по канонической project note выключен. Не включать scheduler,
  systemd timer или cron без явного запроса пользователя.
- `SOUNDEO_VOTING_ENABLED=false` является безопасным default. Не ставить star,
  vote/like, не скачивать и не очищать историю Soundeo без явного согласования
  конкретного изменяющего прогона.
- Для диагностики сначала использовать tests, `dry-run`, targeted track IDs и
  read-only Playwright MCP. Перед изменяющим массовым прогоном делать backup DB.
- Playwright MCP предназначен для исследования UI. Production automation
  остаётся в `src/app/integrations/soundeo.py`; MCP browser profile не считать
  production auth state.

## Правила matching

- Release year/date не добавлять в Soundeo search query; сравнивать даты только
  после получения candidates.
- `original`, `extended`, `edit`, `radio edit`, `album edit` и `radio mix`
  совместимы как base-версии.
- Named remix/rework/vip/mix нельзя схлопывать с base или другим named variant.
- Artist overlap и title gate обязательны; неоднозначный candidate оставлять на
  manual review/waitlist.
- Успешные `starred` и `downloaded_already` не должны деградировать в waitlist
  из-за временно пустого Soundeo search.

## Рабочая дисциплина

- Перед правками проверять `git status` и сохранять чужие изменения.
- Генерируемые snapshots, screenshots, console/network dumps и временные файлы
  складывать в ignored `artifacts/` либо временную директорию, а не в корень.
- Не оставлять `.playwright-mcp/`, диагностические PNG/MD или другие побочные
  файлы незакоммиченными в worktree.
- Законченную логическую правку проверять и фиксировать отдельным осмысленным
  commit. Не включать в commit чужие или несвязанные изменения.
- Перед завершением показать чистый либо объяснимо dirty `git status`.

## Проверки

Минимум для изменения Python-кода:

```bash
PYTHONPATH=src python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Проверка в целевом Playwright runtime:

```bash
docker compose build app
docker compose run --rm app python -m unittest discover -s tests -v
```

`dry-run` через системный Python допустим только если Playwright действительно
установлен. Иначе запуск переходит в scaffold mode и не является проверкой
Soundeo. Для реальной browser-проверки использовать Docker:

```bash
docker compose run --rm app python -m app dry-run
```
