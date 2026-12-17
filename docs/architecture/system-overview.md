# Архитектура системы

## 1. Компоненты

- **Frontend:** `index.html`, `login.html`, `register.html`, `admin.html`, `css/style.css`, `js/app.js`, `js/admin.js`.
- **API:** FastAPI `backend/app/main.py`.
- **Knowledge service:** `corpus.py`, `retrieval.py`, `service.py`, `llm.py`.
- **Account store:** `accounts.py` + SQLite `APP_DB_PATH`.
- **Knowledge data:** JSONL (default) либо пользовательская SQLite по `DATA_SOURCE=sqlite`.
- **External services:** Ollama/OpenAI-compatible LLM и Pl@ntNet image identification.

## 2. Основной путь

```mermaid
flowchart TD
  B[Browser] -->|session cookie + CSRF| API[FastAPI]
  API --> AUTH[AccountStore / SQLite]
  API --> CHATS[Owner-scoped chat history]
  API --> BM[Own BM25 inverted index]
  BM --> CTX[Retrieved chunks + source metadata]
  CTX -->|LLM toggle ON| LLM[Ollama / OpenAI-compatible]
  CTX -->|LLM toggle OFF| EX[Retrieval-only excerpts]
  LLM --> TOOLS[Allowlisted search/profile tools]
  TOOLS --> BM
  LLM --> OUT[Grounded answer + current citations]
  EX --> OUT
  OUT --> CHATS
  OUT --> B
  B -->|JPEG/PNG| API
  API --> PN[Pl@ntNet REST API]
  PN --> CAND[Candidates + confidence]
  CAND --> CHATS
```

## 3. BM25 и RAG

BM25 реализован вручную: инвертированный индекс хранит postings, частоты терминов, document length, IDF, среднюю длину корпуса; ranking использует `k1=1.2`, `b=0.75`. Стандартный поиск лексический; он не является dense/vector semantic retrieval. Документы разбиваются на chunks, у каждого сохраняются document/chunk ID, source title/URL и признаки качества.

`PlantKnowledgeService.ask()` сначала выполняет BM25. Если LLM отключена (`use_llm=false`) или не настроена, сервис возвращает retrieval-only excerpts. При включении LLM модель получает retrieved context, recent conversation turns и актуальные source refs. Agentic RAG может запрашивать дополнительные chunks только allowlist tools; backend контролирует budgets.

## 4. Аккаунты/чаты

SQLite account DB отдельно от knowledge corpus. Пароли хешируются scrypt; session token генерируется случайно и хранится в DB только как hash. HttpOnly SameSite cookie и CSRF header защищают изменяющие операции. `owner_id` берётся из проверенной сессии, а не из тела запроса. История и фото-ID result events сохраняются; сами фотографии не сохраняются.

## 5. LLM и фото-ID

LLM endpoint задаётся на сервере и не может быть передан произвольным browser request. UI toggle включает или отключает генерацию для каждого сообщения. Фото-ID идёт через официальный Pl@ntNet REST API; этот удалённый сервис не требует загружать локальную большую vision-модель.

## 6. Администрирование и безопасность

Admin API проверяет роль для каждого вызова. Панель видит пользователей, corpus metadata и chat metadata, но не тексты приватных сообщений. Rate limits применяются к login/register. Upload ограничен типом/сигнатурой/размером. Подробный контракт — `api-contract.md`, `authentication-and-history.md`, `image-identification.md`.
