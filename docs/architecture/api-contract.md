# API-контракт — версия 2.0

**Base URL локально:** `http://127.0.0.1:8000`  
**Префикс:** `/api/v1`  
**Формат:** JSON UTF-8; изображение передаётся multipart/form-data.

## 1. Общие правила

- Frontend и API по умолчанию работают с одного origin.
- Auth endpoints создают HttpOnly cookie `bestiary_session` (имя настраивается). Cookie не читается JavaScript.
- `GET /auth/me` возвращает пользовательский профиль и CSRF token. Для POST/PATCH/DELETE frontend передаёт `X-CSRF-Token`.
- Роль и owner ID никогда не принимаются из браузера: backend читает их из проверенной сессии.
- LLM/Pl@ntNet keys хранятся только в backend `.env`.
- `score` BM25 — ranking signal, не вероятность. `GET /` отдаёт приложение только аутентифицированной сессии; unauthenticated запрос перенаправляется на `/login.html`. `/admin.html` дополнительно проверяет роль `admin`. Страницы приложения отдаются с `Cache-Control: no-store`.

## 2. Public endpoints

### `GET /health`

Состояние сервиса, version, corpus stats и отметка SQLite account store.

### `GET /config`

Публичные feature flags: `llm_configured`, `llm_provider`, `llm_model` (если configured), agentic limits, `identification_configured`, provider label, retrieval method, corpus stats и flags `authentication_enabled`/`server_chat_history`. Флаги `*_configured` означают наличие конфигурации, а не проверенную доступность провайдера. Секреты не возвращаются.

### `GET /search?q=...&limit=5`

Публичный диагностический поиск BM25. `q`: 1–1000 символов, `limit`: 1–10. Возвращает `document_id`, `chunk_id`, title/scientific name, snippet, source metadata, `record_status` и score.

### `GET /plants/{document_id}`

Публичная source-backed карточка. `404 PLANT_NOT_FOUND`, если записи нет.

## 3. Authentication endpoints

### `POST /auth/register`

```json
{"username":"botanist","password":"Strong_password_123","display_name":"Plant Lover"}
```

Успех: `{ "user": {...}, "csrf_token": "..." }` + session cookie. Username: 3–32 латинских букв/цифр/`_.-`; password: 10–128; display name: 2–60. Повторный username: `409`; rate limit: `429`.

### `POST /auth/login`

```json
{"username":"botanist","password":"Strong_password_123"}
```

Успех: user, csrf token и новая session cookie. Неверные credentials/неактивный user: `401`.

### `GET /auth/me`

Требует session cookie. Возвращает `{ "user": {"id", "username", "display_name", "role", "is_active"}, "csrf_token": "..." }`.

### `POST /auth/logout`

Требует session + `X-CSRF-Token`; удаляет серверную session и очищает cookie.

## 4. Server-side chats

Все chat endpoints требуют аутентификацию. Мутации — также CSRF.

| Method | Path | Назначение |
|---|---|---|
| GET | `/chats` | Список собственных чатов и message counts |
| POST | `/chats` | Создать чат; body `{"title":"Новый чат"}` |
| GET | `/chats/{chat_id}` | Получить чат и полную историю сообщений |
| PATCH | `/chats/{chat_id}` | Переименовать; body `{"title":"..."}` |
| DELETE | `/chats/{chat_id}` | Удалить свой чат и сообщения |
| POST | `/chats/{chat_id}/messages` | Добавить вопрос, выполнить BM25/RAG, сохранить exchange |
| POST | `/chats/{chat_id}/identify` | Идентифицировать фото и сохранить result event |

Пример сообщения:

```json
{
  "query":"Как венерина мухоловка захватывает добычу?",
  "limit":5,
  "agentic":null,
  "use_llm":true
}
```

`use_llm=false` отключает вызов модели именно для этого сообщения. `agentic` переопределяет общую конфигурацию на запрос; backend сохраняет hard caps tool calls/context. При LLM-off результат имеет `generation_mode=retrieval_only`.

`GET /chats/{id}` возвращает `chat.messages[]`, где каждый элемент содержит `id`, `role`, `kind`, `content`, `payload` и `created_at`. Assistant `payload` содержит текущие source refs, retrieval metadata или image candidates. До 8 owner-scoped реплик могут передаваться модели только при распознанном уточнении с местоимением; новая самостоятельная тема не наследует историю. Без прямых совпадений или найденной предыдущей темы уточнение получает `insufficient_data`. Citation refs для нового ответа выдаются заново; неизвестная ссылка вида `[S999]` вызывает fallback. API-схема не изменена.

Чужой или несуществующий chat id возвращает одинаковый `404 CHAT_NOT_FOUND`, чтобы не раскрывать наличие чужого ресурса.

## 5. Image identification

### `POST /chats/{chat_id}/identify`

Multipart form: поле `image` (JPEG/PNG), поле `organ` (`auto|leaf|flower|fruit|bark`). Требует session, CSRF и ownership chat. Backend проверяет content type, magic bytes и размер (default 10 MiB), отправляет Pl@ntNet и сохраняет только candidates/result event; raw image не сохраняется.

Ответ: `{ "chat": {...}, "result": {"status":"identified|no_match", "provider":"Pl@ntNet", "candidates":[...] } }`. Ответ Pl@ntNet HTTP 404 означает `no_match`, а не сбой сервера. Каждый аккаунт ограничен 20 запросами идентификации в час; при превышении возвращается `429 IDENTIFICATION_RATE_LIMITED`.

### `POST /identify`

Совместимый защищённый endpoint без сохранения события в чат; использует те же auth/CSRF/file rules.

## 6. Administrator endpoints

Каждый endpoint требует валидную сессию с ролью `admin`:

| Method | Path | Назначение |
|---|---|---|
| GET | `/admin/stats` | Счётчики пользователей/чатов/сообщений, corpus и provider flags |
| GET | `/admin/users` | Список аккаунтов без password/session hashes |
| PATCH | `/admin/users/{user_id}` | Блокировка/разблокировка; body `{"active":false}` |
| DELETE | `/admin/users/{user_id}` | Удаление аккаунта и его данных |
| GET | `/admin/chats?limit=100` | Только chat metadata, не тексты |
| GET | `/admin/plants?q=` | Source-backed записи корпуса |

Последнего активного администратора нельзя заблокировать или удалить (`409 LAST_ADMIN`). Блокировка пользователя отзывает все его сессии. Самостоятельная блокировка/удаление собственной учётной записи администратора запрещена.

## 7. Error codes

Ошибки оформляются через `detail.code` и `detail.message`. Основные значения: `AUTH_REQUIRED`, `INVALID_CREDENTIALS`, `CSRF_VALIDATION_FAILED`, `RATE_LIMITED`, `ADMIN_REQUIRED`, `CHAT_NOT_FOUND`, `LAST_ADMIN`, `UNSUPPORTED_IMAGE`, `INVALID_IMAGE_CONTENT`, `IMAGE_TOO_LARGE`, `IDENTIFICATION_NOT_CONFIGURED`, `IDENTIFICATION_QUOTA_EXCEEDED`, `IDENTIFICATION_PROVIDER_UNAVAILABLE`, `IDENTIFICATION_PROVIDER_ERROR`, `IDENTIFICATION_RATE_LIMITED`, `INVALID_IDENTIFICATION_RESPONSE`, `INSUFFICIENT_DATA`.

Основные HTTP статусы: `400` invalid input, `401` auth, `403` CSRF/role, `404` resource missing/not owned, `409` duplicate username/last admin, `413` image too large, `415` wrong file type, `422` Pydantic validation, `429` local/provider quota, `502` provider failure, `503` missing provider configuration.

## 8. LLM configuration

`LLM_PROVIDER=none|ollama|openai_compatible`. Endpoint задаётся только сервером. В браузере не принимается произвольный model URL. Модель может делать tool calls только к двум allowlisted tools; максимум 10 tool calls на запрос.

## 9. Deployment

Для HTTPS production включить `AUTH_COOKIE_SECURE=true`; задавать точные CORS origins, если frontend отделён от API. Защищать `data/app.sqlite3` и backups. Не публиковать inference/Pl@ntNet secrets.
