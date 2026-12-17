# Flora — Бестиарий растений

**Тип продукта:** образовательный веб-справочник с самостоятельным BM25, RAG/Agentic RAG, фотоидентификацией и персональной серверной историей.  
**Версия:** 2.0 (исправленная сборка от 10.12.2026)  
**Стек:** HTML/CSS/JavaScript · Python/FastAPI · SQLite · Ollama/OpenAI-compatible · Pl@ntNet REST API.

## 1. Возможности

- **Поиск:** BM25 реализован в проекте вручную: инвертированный индекс, TF/IDF и нормализация длины документа. Готовый поисковый движок не используется.
- **Ответы:** retrieval-only и RAG. Пользователь включает/выключает LLM переключателем в чате для каждого сообщения.
- **Agentic RAG:** модель может запросить дополнительный поиск по двум backend tools в установленных лимитах.
- **Источники:** найденные фрагменты показываются со ссылками на первоисточники; при недостатке данных система возвращает `insufficient_data`.
- **Фото-ID:** Pl@ntNet возвращает кандидатов растения; пользователь подтверждает вариант и ищет информацию в локальном корпусе.
- **Аккаунты:** регистрация, login/logout, salted password hashes, HttpOnly sessions, CSRF и rate limiting.
- **История:** чаты и сообщения хранятся сервером в SQLite, привязаны к владельцу и доступны после повторного входа.
- **Панель администратора:** управление пользователями, обзор корпуса и агрегированные метаданные чатов; приватный текст сообщений не раскрывается.

В корпусе 30 учебных записей с URL первоисточников; это не исчерпывающая и не peer-reviewed ботаническая база. Продукт не предназначен для медицинских рекомендаций или определения съедобности.

**Исправления 10.12.2026:** новая самостоятельная тема не наследует предыдущий вопрос, явные уточнения используют консервативную лексическую эвристику, неизвестные ссылки LLM вызывают fallback. BM25 и фиксированный benchmark сохранены; 64 автоматических теста и реальный локальный HTTP smoke test пройдены. Подробнее: `docs/testing/verification-2026-12-10.md`.

## 2. Запуск приложения

Требуется Python 3.10+.

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

Создайте `.env` из шаблона и задайте первоначального администратора:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

В `.env` укажите уникальные значения:

```dotenv
BOOTSTRAP_ADMIN_USERNAME=flora_admin
BOOTSTRAP_ADMIN_PASSWORD=replace_with_a_unique_password_12_chars_or_more
```

При старте backend создаст или подтвердит этот аккаунт с ролью `admin`. Секрет не добавлять в Git.

Запуск:

```bash
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Откройте:

- Приложение: http://127.0.0.1:8000/
- Вход: http://127.0.0.1:8000/login.html
- Регистрация: http://127.0.0.1:8000/register.html
- Админ-панель (только admin): http://127.0.0.1:8000/admin.html
- OpenAPI: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/v1/health

Не используйте `python -m http.server` как полный режим: он не подключает API, авторизацию, историю, BM25 или внешние интеграции.

## 3. Переключаемая локальная нейросеть

Приложение работает без модели. Для локального inference на компьютере с ограниченной RAM начните с Ollama и `qwen2.5:3b`:

```bash
ollama pull qwen2.5:3b
ollama serve
```

Шаблон `.env.example` уже задаёт `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5:3b` и локальный endpoint `http://localhost:11434/v1`. После `ollama pull` убедитесь, что эти значения сохранены в `.env`, и запустите Ollama до запуска FastAPI. В интерфейсе доступен переключатель «Ответ нейросетью» для каждого сообщения. Чтобы работать только на BM25, задайте `LLM_PROVIDER=none` и перезапустите backend. Выключенное состояние гарантирует `use_llm=false` и не вызывает модель; backend показывает BM25-выдержки. Включённое состояние использует RAG. Ollama публикует Q4_K_M артефакт Qwen2.5 3B около 1.9 GB; фактическое потребление RAM выше размера файла и зависит от context/KV cache/процессов. На 16 GB это разумная стартовая конфигурация, но её нужно проверить на конкретной машине. Модель не входит в архив проекта.

Для OpenAI-compatible endpoint задайте:

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://provider.example/v1
LLM_MODEL=provider-model-id
LLM_API_KEY=your_secret_key
```

Ключ хранится только на backend. Для локальных loopback endpoints ключ может оставаться пустым. Полный контракт — `docs/architecture/local-gguf.md`.

## 4. Фотоидентификация Pl@ntNet

1. Создайте аккаунт и получите API key на https://my.plantnet.org/.
2. В `.env` укажите `PLANTNET_API_KEY=...`.
3. Перезапустите backend и используйте кнопку фото в чате.

Приложение принимает JPEG/PNG до 10 MiB (значение настраивается `MAX_UPLOAD_BYTES`), проверяет MIME и сигнатуру, передаёт файл внешнему Pl@ntNet и сохраняет только результат-кандидатов. Изображение в истории приложения не хранится. Pl@ntNet указывает, что снимки не сохраняются у провайдера после идентификации, однако для учёта использования сохраняет историю запросов (дата/время и URL изображений). Бесплатный уровень — до 500 identification requests/day; применяются текущие условия и квоты провайдера. Условия/документация: https://my.plantnet.org/terms_of_use и https://my.plantnet.org/doc/api/identify.

Для Google Lens не используется неофициальный scraping: документированный публичный Lens API для такой интеграции отсутствует в официальной документации. Pl@ntNet — профильный REST API для идентификации растений.

## 5. Аккаунты, история и администрирование

- Регистрация открывает роль `user`; первоначальный admin создаётся через `BOOTSTRAP_ADMIN_*`.
- Пароли хешируются `scrypt`; session token случаен и хранится в БД только как hash.
- Session cookie: HttpOnly, SameSite=Lax; меняющие API запросы защищены CSRF.
- Чаты/messages находятся в `data/app.sqlite3` по умолчанию; переменная `APP_DB_PATH` меняет путь.
- В `localStorage` остаются только тема и ID последнего чата.
- Админ может блокировать/удалять пользователя; блокировка отзывает сессии. Последний активный администратор защищён от блокировки/удаления.
- Админ видит chat metadata, но не содержание приватных сообщений.

## 6. Production deployment

Для публичного запуска:

- используйте HTTPS и задайте `AUTH_COOKIE_SECURE=true`;
- храните `.env`, `data/app.sqlite3` и backups вне публичного web-root и с ограниченными правами;
- ограничьте CORS точным origin, если frontend и API разнесены;
- не публикуйте Ollama/llama.cpp endpoints и API keys;
- используйте firewall/reverse proxy и корректно настройте доверенные proxy headers в Uvicorn;
- регулярно делайте backup SQLite и тестируйте восстановление.

Локальный default `AUTH_COOKIE_SECURE=false` предназначен только для HTTP localhost.

## 7. Проверки

```bash
python -m compileall -q backend
python -m pytest -q
python -m backend.scripts.validate_corpus --strict
python -m backend.scripts.run_benchmark --k 5
python -m backend.scripts.smoke_http
node --check js/app.js
node --check js/admin.js
```

Тесты покрывают BM25, RAG, auth/session/CSRF, owner-scoped history, admin, fake Pl@ntNet provider, upload validation и corpus loaders. Для live проверки модели и Pl@ntNet используйте собственные credentials; тестовая среда не должна содержать production secrets.

`smoke_http` поднимает временный FastAPI-сервер с отдельной SQLite-базой, отключёнными внешними провайдерами и случайными тестовыми данными, проверяет HTTP-сценарии и останавливает сервер. Для проверки внешних провайдеров и браузера: `docs/testing/live-check.md`.

## 8. Структура

```text
backend/app/             FastAPI, account store, BM25, corpus, RAG, LLM
backend/tests/           pytest suite
data/plants.jsonl        30 source-reported educational documents
data/benchmark.json      10 answerable queries + 5 traps
css/                     styles
js/                      chat/auth/admin frontend logic
docs/                    SDD, requirements, architecture, test plan, defense
.env.example              safe configuration template
```

## 9. Основная документация

- `docs/SDD.md` — актуальная спецификация и трассировка требований.
- `docs/product/requirements.md` — функциональные и нефункциональные требования.
- `docs/architecture/api-contract.md` — API v2 contract.
- `docs/architecture/authentication-and-history.md` — sessions/accounts/chat storage.
- `docs/architecture/image-identification.md` — Pl@ntNet integration.
- `docs/retrieval/benchmark.md` — методика оценки retrieval.
- `docs/testing/test-plan.md` — проверка системы.
