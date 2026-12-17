# Контекст проекта для AI-агентов

## Продукт

«Бестиарий растений» — образовательный web-справочник с самостоятельным BM25, RAG/Agentic RAG, переключаемым LLM, фотоидентификацией Pl@ntNet, настоящими аккаунтами и серверной историей чатов.

## Технологии

- Frontend: HTML/CSS/JS (`index.html`, `css/style.css`, `js/app.js`, `admin.html`, `js/admin.js`).
- Backend: FastAPI/Python в `backend/app/`.
- Search: BM25 from scratch, JSONL/SQLite corpus.
- Accounts/history: SQLite `APP_DB_PATH` via `AccountStore`.
- LLM: Ollama/OpenAI-compatible; user can disable per request.
- Photo ID: Pl@ntNet API; only API key stored server-side.
- Tests: pytest in `backend/tests/`.

## Key implementation

- `retrieval.py`: inverted index, term frequencies, IDF, length normalization.
- `service.py`: retrieval-only, RAG, Agentic RAG, conversation context and insufficient-data abstention.
- `main.py`: API endpoints, auth dependency helpers, chat endpoints, PlantNet adapter and admin routes.
- `accounts.py`: scrypt hashes, hashed session tokens, CSRF, SQLite history, rate limiting, owner scope.
- `data/plants.jsonl`: 30 educational source-reported records.
- `data/benchmark.json`: 10 answerable queries with 3 relevant IDs each + 5 traps.

## Current delivery facts

The project version 2.0 implements account registration/login/logout, server sessions, CSRF, per-user chat storage, contextual follow-up turns, server-backed admin functions and Pl@ntNet integration. The LLM model/endpoint and PlantNet API key are configured by the operator in `.env`; no secrets are committed. The UI toggle chooses RAG generation or BM25 retrieval-only per message. A compact model recommendation is documented in README and `architecture/local-gguf.md`.

Tests exercise external providers through fakes; never claim an external provider was live-verified unless a real API call was executed. Benchmark metrics are retrieval metrics, not answer accuracy. The course ZIP did not include a `.git` directory; changes must be committed to the team's repository by the team.

## Safety and data handling

- RAG facts must come from current retrieved sources, not previous assistant output or model memory.
- BM25 score is not a probability.
- Image candidates are provisional and require manual selection.
- No medical advice, edibility verdicts or dangerous-use instructions.
- Never commit `.env`, sqlite runtime databases or API keys.
