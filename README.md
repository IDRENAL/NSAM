# NSAM — Network Scanner & Asset Manager

Система мониторинга сети: периодически сканирует подсети (nmap), ведёт базу
устройств, отслеживает изменения (new / disappeared / changed) и рассылает
алерты по e-mail и в Telegram. Текущее состояние доступно через REST API,
дашборд и WebSocket, исторические данные — через экспорт в CSV.

## Стек

- **FastAPI** (async) + SQLAlchemy 2.x async + Alembic
- **PostgreSQL 16** (asyncpg) — инвентарь, история, алерты
- **Redis 7** — кэш дашборда, rate limiting, Pub/Sub для WebSocket, dedup алертов
- **Celery + Beat** — периодические сканы, парсинг результатов, отправка алертов
- **Flower** — мониторинг очередей Celery
- **Docker Compose** — единственный способ запуска

## Требования

- Docker + Docker Compose v2
- GNU Make
- Свободные порты по умолчанию: `8000` (API), `5432` (Postgres), `6379` (Redis), `5555` (Flower)

## Быстрый старт

```bash
cp .env.example .env          # заполнить минимум POSTGRES_*, JWT_SECRET
make up                       # prod-подобный запуск
# или
make dev                      # dev overlay c hot-reload и bind-mount
```

При первом старте контейнер приложения сам применит миграции
(`alembic upgrade head`), после чего поднимет uvicorn.

Проверка:

- http://localhost:8000/health — `{"status":"ok"}`
- http://localhost:8000/docs — Swagger UI
- http://localhost:8000/redoc — ReDoc
- http://localhost:5555 — Flower

## Переменные окружения

Полный список — в `.env.example`. Ключевые группы:

| Группа | Переменные | Назначение |
|---|---|---|
| Postgres | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | БД |
| Auth | `JWT_SECRET`, `JWT_ALG`, `JWT_EXPIRE_MINUTES` | JWT |
| Scan | `NMAP_TIMEOUT_SEC`, `NMAP_DEFAULT_PORTS` | параметры nmap |
| Alerts (SMTP) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_FROM` | e-mail |
| Alerts (Telegram) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram |
| Alerts (policy) | `ALERT_RATE_LIMIT_PER_HOUR`, `ALERT_DEDUP_TTL_SEC` | троттлинг |
| Rate limit | `RATE_LIMIT_ENABLED`, `RATE_LIMIT_LOGIN`, `RATE_LIMIT_REGISTER`, `RATE_LIMIT_SCANS` | slowapi |

Если SMTP / Telegram не сконфигурированы, соответствующий канал тихо
отключается — остальные продолжают работать.

## Команды Makefile

| Цель | Что делает |
|---|---|
| `make up` | поднять prod-стек в фоне |
| `make dev` | поднять dev overlay (reload, bind-mount исходников) |
| `make down` | остановить и удалить контейнеры |
| `make stop` | просто остановить |
| `make logs` | follow логов всех сервисов |
| `make build` / `make rebuild` | собрать образ / без кэша |
| `make migrate` | `alembic upgrade head` внутри app |
| `make revision m='msg'` | сгенерировать миграцию из моделей |
| `make test` | `pytest` внутри app (dev overlay) |
| `make shell` | bash в контейнере app |
| `make psql` / `make redis-cli` | CLI к БД / Redis |

## API, основные эндпоинты

- `POST /auth/register`, `POST /auth/login` — регистрация / JWT
- `GET|POST /networks`, `PATCH /networks/{id}`, `DELETE /networks/{id}` —
  CRUD подсетей, настройки алертов (`alert_email_enabled`,
  `alert_telegram_enabled`, `notify_on_types`)
- `POST /networks/{id}/scan` — ручной запуск скана (rate-limited)
- `GET /networks/{id}/hosts`, `GET /networks/{id}/scans`,
  `GET /networks/{id}/changes` — инвентарь, история скан-задач, изменения
- `GET /networks/{id}/dashboard` — агрегированная сводка (кэш Redis, TTL 60с,
  инвалидируется при завершении скана)
- `GET /networks/{id}/export.csv` — выгрузка хостов + открытых портов
- `WS /ws/networks/{id}?token=...` — события скана / изменений в реальном времени

Полная схема — `/docs` и `/openapi.json`.

## Архитектура (high-level)

```
                ┌─────────────┐
  Browser ───►  │  FastAPI    │  ─── JWT, REST, WebSocket, Swagger
                │  (uvicorn)  │
                └─────┬───────┘
                      │ SQLAlchemy async
                      ▼
                ┌─────────────┐         ┌────────────────────┐
                │ PostgreSQL  │◄────────┤ Celery worker      │ nmap + парсинг
                └─────────────┘         │  scan_tasks        │
                      ▲                 │  alert_tasks       │ SMTP / Telegram
                      │ Pub/Sub         └─────────┬──────────┘
                ┌─────┴───────┐                   │
                │   Redis     │◄──────────────────┘  кэш / dedup / rate-limit
                └─────────────┘
                      ▲
                      │ beat расписание
                ┌─────┴───────┐
                │ Celery beat │
                └─────────────┘
```

### Pipeline скана

1. `POST /networks/{id}/scan` (или Celery beat по расписанию) → создаётся
   `ScanJob(status=queued)` и ставится задача `run_network_scan`.
2. Воркер запускает nmap, пишет `ScanResult` по каждому хосту, обновляет
   `Host`, считает диффы → `ChangeEvent`.
3. По завершении: `commit`, инвалидация `dashboard:{id}`, публикация события
   в Redis Pub/Sub (получают WebSocket-клиенты), постановка
   `send_alerts_task` с id новых `ChangeEvent`.
4. `send_alerts_task` фильтрует события по `notify_on_types`, применяет
   dedup (`SET NX EX`) и почасовой rate limit, рендерит письмо и шлёт в
   email / Telegram.

## Тестирование

```bash
make dev
make test       # pytest внутри контейнера, rate-limit отключается автоматически
```

## Структура репозитория

```
app/
  api/           # FastAPI роутеры (auth, networks, scans, changes,
                 # dashboard, export, websocket)
  models/        # SQLAlchemy модели (User, Network, Host, ScanJob,
                 # ScanResult, ChangeEvent)
  schemas/       # Pydantic DTO
  services/      # бизнес-логика (scanning, diffing, alerting)
  tasks/         # Celery app + scan_tasks + alert_tasks
  utils/         # logger, rate_limit_handler, прочие хелперы
migrations/      # Alembic
tests/           # pytest
docker-compose.yml
docker-compose.dev.yml
Makefile
```
