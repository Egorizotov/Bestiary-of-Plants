# Claude Code — «Бестиарий растений»

Перед изменениями прочитай `AGENTS.md`, `docs/ai/PROJECT_CONTEXT.md`, `docs/ai/WORKFLOW.md` и `docs/ai/DEFINITION_OF_DONE.md`.

Текущий стек: HTML/CSS/JS frontend + Python/FastAPI + SQLite. Самостоятельный BM25, RAG/Agentic RAG, переключатель LLM, Pl@ntNet photo-ID adapter, серверные аккаунты/сессии/история и role-checked admin panel реализованы. LLM endpoint и PlantNet key задаются оператором через `.env`. Корпус содержит 30 source-reported учебных документов, benchmark — 10 answerable queries и 5 traps. Сохраняй достоверность источников, owner-scoped history, безопасность cookie/CSRF и актуальность SDD; запускай реальные тесты.
