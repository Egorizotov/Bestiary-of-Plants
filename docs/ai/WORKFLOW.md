# Рабочий процесс AI-агента

## 1. SDD и исследование

- Найди FR/UC в `docs/product/requirements.md` и `docs/product/user-stories.md`.
- Проверь `AGENTS.md`, `docs/ai/PROJECT_CONTEXT.md`, `DEFINITION_OF_DONE.md`.
- Изучи текущие код, тесты, API schemas и Git status перед изменениями.
- При конфликте используй фактический код/тесты и актуальные SDD documents; не скрывай найденные противоречия.

## 2. Реализация

- Frontend: HTML/CSS/JS; не вводи framework без причины.
- Backend: FastAPI; service, retrieval, corpus, accounts разделены.
- BM25: собственная реализация `backend/app/retrieval.py`; не подменяй готовым search engine.
- RAG: текущие source refs относятся только к retrieved chunks текущего ответа; conversation history — контекст, не фактологический источник.
- Account: все изменяющие endpoints требуют CSRF; каждый chat query — owner_id из сессии; admin role проверяется на backend.
- Photo ID: Pl@ntNet adapter, file signature/size checks; не сохраняй байты изображения.
- Secrets: только `.env`, никогда не в Git.

## 3. Проверка

```bash
python -m compileall -q backend
python -m pytest -q
python -m backend.scripts.validate_corpus
python -m backend.scripts.run_benchmark
node --check js/app.js
node --check js/admin.js
```

Реальные LLM/Pl@ntNet provider calls отмечай как live-tested только после фактического запроса с ключом. Не путай retrieval metrics с Answer Accuracy.

## 4. Документация

Синхронизируй README, SDD, requirements, API contract, профильную architecture doc, UI spec и test plan. Старые контрольные точки сохраняй как историю с явной датой.
