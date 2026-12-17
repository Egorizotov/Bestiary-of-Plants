# SDD — спецификация проекта «Бестиарий растений»

**Версия:** 2.0  
**Дата актуализации:** 10.12.2026  
**Состояние:** функциональная версия с самостоятельным BM25, RAG/Agentic RAG, фотоидентификацией, серверными аккаунтами и историей чатов.

## 1. Назначение

SDD связывает продуктовые требования, сценарии, архитектуру, данные, интерфейс, тесты и решения команды. Требование считается реализованным, когда его поведение присутствует в коде и подтверждено автоматической или описанной ручной проверкой. Внешний провайдер считается проверенным в реальной среде только после успешного запроса с рабочими credentials.

## 2. Продукт

«Бестиарий растений» — образовательный веб-справочник. Пользователь создаёт аккаунт, задаёт вопросы о растениях или загружает фотографию. Backend самостоятельно ранжирует документы BM25, при включённой нейросети формирует ответ RAG по найденному контексту, показывает источники и сохраняет историю на сервере. Фотоидентификация обращается к Pl@ntNet; кандидат подтверждается пользователем, после чего выполняется поиск во внутреннем корпусе.

Приложение не является медицинским сервисом, не определяет съедобность и не гарантирует идентификацию вида по фотографии.

## 3. Нормативные документы

| Область | Источник |
|---|---|
| Цель и пользователь | `product/product-brief.md` |
| Функциональные и нефункциональные требования | `product/requirements.md` |
| Пользовательские сценарии | `product/user-stories.md` |
| Интерфейс | `interface/interface-spec.md`, `interface/current-artifacts.md`, `frontend/current-frontend.md` |
| Backend и API | `architecture/system-overview.md`, `architecture/api-contract.md` |
| Аккаунты и чаты | `architecture/authentication-and-history.md` |
| Фотоидентификация | `architecture/image-identification.md` |
| BM25, корпус, benchmark | `retrieval/corpus-spec.md`, `retrieval/benchmark.md`, `retrieval/benchmark-results.json` |
| Тесты | `testing/test-plan.md` |
| Команда | `team/responsibilities.md`, `team/workflow.md` |
| Решения | `decisions/` |

## 4. Состав и реализация

| Компонент | Реализация | Контроль |
|---|---|---|
| Frontend | HTML/CSS/JavaScript, same-origin API | `index.html`, `js/app.js`, браузерная проверка |
| Backend | FastAPI, Pydantic-валидация | `backend/app/main.py` |
| Поиск | Собственный индекс BM25, TF/IDF и нормализация длины | `backend/app/retrieval.py`, retrieval tests |
| RAG | Контекст из найденных chunks, источники и безопасный отказ | `backend/app/service.py`, service tests |
| Agentic RAG | Allowlist из двух инструментов, лимиты вызовов и контекста | fake-LLM orchestration tests |
| LLM | Ollama или OpenAI-compatible; режим включается/выключается в чате | `backend/app/llm.py`, `.env.example`, UI toggle |
| Корпус | 30 исходно-связанных учебных документов D01–D30 | `data/plants.jsonl`, corpus validation |
| Benchmark | 10 ответных вопросов × 3 relevant IDs и 5 traps | `data/benchmark.json`, benchmark runner |
| Фото-ID | Pl@ntNet REST API, top candidates, ручное подтверждение | `/api/v1/chats/{id}/identify` |
| Аккаунты | Регистрация/вход, scrypt, opaque session cookie, CSRF, rate limits | `backend/app/accounts.py`, account/API tests |
| История | SQLite, owner-scoped chats/messages, conversational context | `/api/v1/chats*`, history tests |
| Администрирование | Role-based API и реальные серверные данные | `/api/v1/admin/*`, `admin.html`, admin tests |

## 5. Ключевые критерии приёмки

1. Приложение запускается командой из README и обслуживает frontend и API с одного origin.
2. Регистрация и вход создают серверную сессию; пароль не хранится в открытом виде; сессия находится в HttpOnly-cookie.
3. Изменяющие состояние запросы проходят CSRF-проверку. Блокировка пользователя отзывает его сессии.
4. Пользователь читает, создаёт, переименовывает, удаляет и продолжает только собственные чаты; данные хранятся в SQLite.
5. В RAG недавние реплики текущего чата используются только для распознанных уточнений с местоимениями. Самостоятельный запрос не наследует старую тему; уточнение без текущих совпадений или разрешённой темы возвращает `insufficient_data`. Факты и ссылки берутся из текущих источников; неизвестные ссылки вида `[S999]` вызывают fallback на фрагменты.
6. BM25 реализован в коде проекта; готовый search engine и SQLite FTS5 bm25 не вызываются.
7. При отсутствии достаточных документов backend возвращает `status=insufficient_data`.
8. Переключатель LLM управляет генерацией на уровне каждого запроса; при выключении используется retrieval-only.
9. Фото проходит проверку MIME, сигнатуры и размера, отправляется провайдеру Pl@ntNet; HTTP 404 преобразуется в корректный `no_match`, приложение сохраняет только результат, а не изображение; действует лимит 20 запросов на аккаунт в час.
10. Защищённые HTML-маршруты проверяют сессию на сервере; административные endpoints проверяют роль; панель показывает реальные данные и не раскрывает текст частных чатов.
11. Benchmark фиксирует retrieval-метрики и корректность отказа; retrieval-метрики не называются точностью ответов LLM.
12. README, SDD, API-контракт и тест-план соответствуют реализации.

## 6. Трассировка требований

| Требования | Реализация | Проверка |
|---|---|---|
| FR-01…FR-12: запрос, поиск, источники, отказ, состояния UI | frontend + API + BM25/RAG | `test_api.py`, `test_service.py`, benchmark |
| FR-13: Agentic RAG | allowlisted tools и бюджеты | `test_service.py` fake-LLM |
| FR-14: конфигурация и переключатель LLM | env provider + `use_llm` per request | service/API tests + UI toggle |
| FR-15: фото-ID | Pl@ntNet adapter и chat event | mocked-provider API tests; live запрос требует API key |
| FR-16/FR-17: аккаунты и серверная история | `AccountStore`, session cookie, owner checks | `test_accounts.py`, `test_api.py` |
| FR-18: приватность чатов | owner-scoped CRUD и история | account/API tests |
| FR-19…FR-21: администрирование | admin role и endpoints | admin API tests |
| NFR-04…NFR-13: безопасность, приватность, ограничения | scrypt, CSRF, rate limits, file validation, owner checks, tool budgets, compact LLM setup, image minimization | security-oriented tests |

## 7. Метод изменения

Для каждого изменения: зафиксировать ID требования и сценарий; изменить реализацию; добавить/изменить тест; выполнить тесты, валидацию корпуса и benchmark; синхронизировать README/API/SDD и документы интерфейса. Git-история ведётся в командном репозитории.

## 8. Внешняя конфигурация

Локальная BM25-ветка работает без внешних API. Генеративная ветка использует настроенную Ollama/OpenAI-compatible модель и может быть выключена в интерфейсе. Фото-ID требует `PLANTNET_API_KEY`. Секреты размещаются только в `.env`; модель не включается в архив проекта.
