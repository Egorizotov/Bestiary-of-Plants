# GitHub Copilot instructions — «Бестиарий растений»

Перед изменениями прочитай `AGENTS.md`, `docs/ai/PROJECT_CONTEXT.md` и профильную спецификацию.

- Стек: HTML/CSS/JS и Python/FastAPI; не вводи frontend framework без требования.
- BM25 реализован вручную в `backend/app/retrieval.py`; RAG — `service.py`; API/auth/chats/admin — `main.py`; persistence/security — `accounts.py`.
- Сохраняй scrypt password hashing, HttpOnly session cookie, CSRF, role checks, owner-scoped SQL и last-admin protection.
- Server-side history — источник chat persistence; localStorage хранит только UI preferences и active chat id.
- Предыдущие реплики — conversational context, но текущие источники и citations всегда должны быть свежими.
- Photo ID uses Pl@ntNet adapter; никогда не сохраняй raw uploads и не называй score гарантией.
- Корпус содержит 30 source-reported educational records, benchmark — 10 answerable/5 traps. Не добавляй неподтверждённые источники/факты.
- LLM выключается через per-request `use_llm=false`; этот режим не должен вызывать клиент модели.
- Запускай `python -m compileall -q backend`, `python -m pytest -q`, corpus validator, benchmark runner и JS syntax checks; live provider не утверждай без реального запроса.
- Обновляй документацию, если меняется API, схема, env или UI behavior. Секреты и runtime DB не коммить.
