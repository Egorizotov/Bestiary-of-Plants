# План тестирования и результаты

**Последний локальный прогон 10.12.2026:** 64 теста pytest; strict corpus validation: 30/30 документов; benchmark: 15 запросов; HTTP smoke test — пройден. Исходная сборка имела 52 теста. Результаты и ограничения — `verification-2026-12-10.md`.

## 1. Автоматические проверки

Из корня репозитория:

```bash
python -m compileall -q backend
python -m pytest -q
python -m backend.scripts.validate_corpus --strict
python -m backend.scripts.run_benchmark --k 5
python -m backend.scripts.smoke_http
node --check js/app.js
node --check js/admin.js
```

Покрытие включает tokenizer/BM25 ranking, JSONL/SQLite loaders, corpus validation, benchmark, RAG/insufficient_data, fake-LLM tool cycle, отключение LLM на запрос, историю диалогов, private owner scope, регистрации/вход, password hash, session cookie/CSRF, rate limiting, logout, блокировку пользователя, защиту последнего admin, role-based admin API, upload MIME/signature/size и fake Pl@ntNet provider, no-match response and per-account identification quota.

Регрессии: смена темы после Dionaea, неизвестное латинское название, явное уточнение с ареалом, цепочка уточнений, отказ без совпадений, отсутствие старого контекста у Agentic RAG, неизвестный source_ref, стоп-слова и точный текст режима BM25.

## 2. Browser acceptance

1. Зарегистрировать пользователя, выйти, войти снова.
2. Создать чат, задать вопрос, обновить страницу и открыть сохранённую историю.
3. Открыть тот же аккаунт во второй вкладке и убедиться, что CSRF действует в обеих вкладках.
4. Создать второй аккаунт и убедиться, что он не может открыть UUID чужого чата.
5. Включить/выключить режим LLM и проверить `use_llm` в запросе.
6. Загрузить JPEG/PNG; UI показывает кандидатов и ручное подтверждение; результат `no_match` для нерелевантного изображения отображается без server error.
7. Переименовать и удалить чат через боковую панель; изменения должны сохраниться на сервере.
8. Открыть страницы приложения без сессии и убедиться в server-side redirect; открыть административную страницу обычным пользователем и убедиться в отказе.
9. Войти admin и проверить server-backed stats/users/plants/chat metadata.
10. Попробовать открыть `/admin.html` и `/api/v1/admin/*` неадминистратором: доступ закрыт.
11. В одном чате при выключенной LLM отправить вопрос о мухоловке, «А какой у неё ареал?», затем «Как пересаживать Phalaenopsis?». Последний ответ должен иметь `insufficient_data` без источников.

Browser E2E в среде контрольного прогона заблокирован политикой Chromium; HTTP smoke test не заменяет проверку кликов и визуального отображения.

## 3. Retrieval benchmark

```bash
python -m backend.scripts.run_benchmark
```

Набор: 10 answerable queries, по 3 релевантных document ID, 5 traps. Основные показатели: Recall@5, Precision@5, MRR@5 и correct abstention. Метрики описывают retrieval/отказ, не Answer Accuracy нейросети.

## 4. Внешние провайдеры

- Для LLM настроить Ollama или OpenAI-compatible endpoint; live tool calling зависит от модели.
- Для фото установить `PLANTNET_API_KEY`; fake-provider tests проверяют контракт и обработку ошибок, а реальный quota/latency/quality проверяются на собственном ключе.

## 5. Безопасность

- секреты не должны попадать в config API;
- `.env` и `data/app.sqlite3` игнорируются Git;
- password hashes должны начинаться с `scrypt$`, raw session tokens не хранятся;
- CSRF token проверяется вместе с текущим session cookie;
- owner_id берётся только из сессии;
- admin не получает chat message contents;
- image file bytes отсутствуют в chat payload;
- provider failure не превращается в фиктивный результат.
