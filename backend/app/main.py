"""FastAPI entry point: BM25/RAG, secure accounts, server-side chat history and PlantNet."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import requests
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .accounts import AccountStore
from .config import PROJECT_ROOT, Settings
from .service import PlantKnowledgeService

settings = Settings.from_env()
service = PlantKnowledgeService(settings)
account_store = AccountStore(settings.app_db_path)
account_store.ensure_bootstrap_admin(settings.bootstrap_admin_username, settings.bootstrap_admin_password)

app = FastAPI(
    title="Бестиарий растений API",
    description="Самостоятельный BM25, RAG, серверные аккаунты/чаты и фотоидентификация Pl@ntNet.",
    version="2.0.0",
)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

for mount_name in ("css", "js", "img"):
    mount_path = PROJECT_ROOT / mount_name
    if mount_path.exists():
        app.mount(f"/{mount_name}", StaticFiles(directory=mount_path), name=mount_name)


# ---- Request models ---------------------------------------------------------------
class AskRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=5, ge=1, le=10)
    agentic: bool | None = None
    use_llm: bool = True


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=10, max_length=128)
    display_name: str = Field(min_length=2, max_length=60)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class ChatCreateRequest(BaseModel):
    title: str = Field(default="Новый чат", min_length=1, max_length=80)


class ChatRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class ChatMessageRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=5, ge=1, le=10)
    agentic: bool | None = None
    use_llm: bool = True


class UserActiveRequest(BaseModel):
    active: bool


def _public_user(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": session.get("id"),
        "username": session.get("username"),
        "display_name": session.get("display_name"),
        "role": session.get("role"),
        "is_active": bool(session.get("is_active")),
    }


def _current_session(request: Request) -> dict[str, Any]:
    token = request.cookies.get(settings.auth_cookie_name)
    session = account_store.get_session(token)
    if not session:
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Войдите в аккаунт, чтобы продолжить."})
    return session


def _require_csrf(request: Request, session: dict[str, Any]) -> None:
    token = request.headers.get("X-CSRF-Token", "")
    if not account_store.verify_csrf(session, token, request.cookies.get(settings.auth_cookie_name)):
        raise HTTPException(status_code=403, detail={"code": "CSRF_VALIDATION_FAILED", "message": "Проверка безопасности запроса не пройдена. Обновите страницу."})


def _require_admin(session: dict[str, Any]) -> None:
    if session.get("role") != "admin":
        raise HTTPException(status_code=403, detail={"code": "ADMIN_REQUIRED", "message": "Доступ разрешён только администраторам."})


def _client_address(request: Request) -> str:
    # Do not trust X-Forwarded-For unless a trusted reverse proxy is configured.
    return request.client.host if request.client else "unknown"


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_ttl_hours * 3600,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.auth_cookie_name, httponly=True,
                           secure=settings.auth_cookie_secure, samesite="lax", path="/")


# ---- Public health/config and read-only knowledge endpoints -----------------------
@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "bestiary-of-plants", "version": app.version,
            "corpus": service.stats(), "account_store": "sqlite"}


@app.get("/api/v1/config")
def public_config() -> dict[str, Any]:
    """Return safe feature flags; secrets and internal key material are never exposed."""
    return {
        "llm_configured": settings.llm_configured,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model if settings.llm_configured else None,
        "agentic_enabled": settings.agentic_enabled,
        "agent_max_tool_calls": settings.agent_max_tool_calls,
        "agent_max_context_chunks": settings.agent_max_context_chunks,
        "identification_configured": settings.identification_configured,
        "identification_provider": "Pl@ntNet" if settings.identification_configured else None,
        "retrieval_method": "bm25",
        "data_source": settings.data_source,
        "corpus": service.stats(),
        "authentication_enabled": True,
        "server_chat_history": True,
    }


@app.get("/api/v1/search")
def search(q: str = Query(min_length=1, max_length=1000), limit: int = Query(default=5, ge=1, le=10)) -> dict[str, Any]:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail={"code": "INVALID_QUERY", "message": "Поисковый запрос не должен быть пустым."})
    results = service.search(query, limit)
    return {"query": query, "method": "bm25", "results": [
        {
            "document_id": item.get("document_id"), "chunk_id": item.get("chunk_id"),
            "title": item.get("plant_name"), "scientific_name": item.get("scientific_name"),
            "snippet": item.get("content"), "source_title": item.get("source_title"),
            "source_url": item.get("source_url"), "record_status": item.get("record_status"),
            "score": item.get("score"),
        } for item in results
    ]}


@app.get("/api/v1/plants/{document_id}")
def get_plant(document_id: str) -> dict[str, Any]:
    document = service.get_document(document_id)
    if not document:
        raise HTTPException(status_code=404, detail={"code": "PLANT_NOT_FOUND", "message": "Растение не найдено в корпусе."})
    record = document.as_dict()
    record.pop("content", None)
    record["content"] = document.content
    return record


# ---- Real account/session API ------------------------------------------------------
@app.post("/api/v1/auth/register")
def register(body: RegisterRequest, request: Request, response: Response) -> dict[str, Any]:
    if not account_store.allow_auth_attempt(_client_address(request), "register", 5, 3600):
        raise HTTPException(status_code=429, detail={"code": "RATE_LIMITED", "message": "Слишком много попыток регистрации. Повторите позже."})
    try:
        user = account_store.create_user(body.username, body.password, body.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=422 if "Пароль" in str(exc) or "Имя" in str(exc) or "Логин:" in str(exc) else 409,
                            detail={"code": "REGISTRATION_FAILED", "message": str(exc)}) from exc
    token, csrf = account_store.create_session(user["id"], settings.auth_session_ttl_hours * 3600)
    _set_session_cookie(response, token)
    return {"user": user, "csrf_token": csrf}


@app.post("/api/v1/auth/login")
def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    if not account_store.allow_auth_attempt(_client_address(request), "login", 10, 900):
        raise HTTPException(status_code=429, detail={"code": "RATE_LIMITED", "message": "Слишком много попыток входа. Повторите через 15 минут."})
    user = account_store.authenticate(body.username, body.password)
    if not user:
        raise HTTPException(status_code=401, detail={"code": "INVALID_CREDENTIALS", "message": "Неверный логин или пароль, либо аккаунт заблокирован."})
    token, csrf = account_store.create_session(user["id"], settings.auth_session_ttl_hours * 3600)
    _set_session_cookie(response, token)
    return {"user": user, "csrf_token": csrf}


@app.get("/api/v1/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    session = _current_session(request)
    # A stable token derived from the opaque session cookie works in multiple tabs.
    csrf = account_store.csrf_token_for_session(request.cookies.get(settings.auth_cookie_name))
    return {"user": _public_user(session), "csrf_token": csrf}


@app.post("/api/v1/auth/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    session = _current_session(request)
    _require_csrf(request, session)
    account_store.revoke_session(request.cookies.get(settings.auth_cookie_name))
    _clear_session_cookie(response)
    return {"status": "logged_out"}


# ---- Server-side chat history ------------------------------------------------------
@app.get("/api/v1/chats")
def list_chats(request: Request) -> dict[str, Any]:
    session = _current_session(request)
    return {"chats": account_store.list_chats(session["id"])}


@app.post("/api/v1/chats")
def create_chat(body: ChatCreateRequest, request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_csrf(request, session)
    chat = account_store.create_chat(session["id"], body.title)
    return {"chat": chat}


@app.get("/api/v1/chats/{chat_id}")
def get_chat(chat_id: str, request: Request) -> dict[str, Any]:
    session = _current_session(request)
    chat = account_store.get_chat(session["id"], chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail={"code": "CHAT_NOT_FOUND", "message": "Чат не найден."})
    return {"chat": chat}


@app.patch("/api/v1/chats/{chat_id}")
def rename_chat(chat_id: str, body: ChatRenameRequest, request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_csrf(request, session)
    if not account_store.rename_chat(session["id"], chat_id, body.title):
        raise HTTPException(status_code=404, detail={"code": "CHAT_NOT_FOUND", "message": "Чат не найден."})
    return {"chat": account_store.get_chat(session["id"], chat_id)}


@app.delete("/api/v1/chats/{chat_id}")
def delete_chat(chat_id: str, request: Request) -> dict[str, str]:
    session = _current_session(request)
    _require_csrf(request, session)
    if not account_store.delete_chat(session["id"], chat_id):
        raise HTTPException(status_code=404, detail={"code": "CHAT_NOT_FOUND", "message": "Чат не найден."})
    return {"status": "deleted"}


@app.post("/api/v1/chats/{chat_id}/messages")
def send_chat_message(chat_id: str, body: ChatMessageRequest, request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_csrf(request, session)
    query = body.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail={"code": "INVALID_QUERY", "message": "Введите вопрос о растении."})
    if not account_store.get_chat(session["id"], chat_id):
        raise HTTPException(status_code=404, detail={"code": "CHAT_NOT_FOUND", "message": "Чат не найден."})
    conversation = account_store.get_conversation_context(session["id"], chat_id, limit=8)
    result = service.ask(query, limit=body.limit, agentic=body.agentic, use_llm=body.use_llm,
                         conversation_history=conversation)
    chat = account_store.save_exchange(session["id"], chat_id, query, result)
    return {"chat": chat, "result": result}


# ---- Pl@ntNet image identification (remote inference; photos are not persisted) ----
async def _identify_uploaded_image(image: UploadFile, organ: str) -> dict[str, Any]:
    if not settings.identification_configured:
        raise HTTPException(status_code=503, detail={"code": "IDENTIFICATION_NOT_CONFIGURED", "message": "Фотоидентификация не настроена: укажите PLANTNET_API_KEY на сервере."})
    allowed = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
    if image.content_type not in allowed:
        raise HTTPException(status_code=415, detail={"code": "UNSUPPORTED_IMAGE", "message": "Поддерживаются только JPEG и PNG."})
    payload = await image.read(settings.max_upload_bytes + 1)
    if not payload:
        raise HTTPException(status_code=400, detail={"code": "EMPTY_IMAGE", "message": "Файл изображения пуст."})
    if len(payload) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail={"code": "IMAGE_TOO_LARGE", "message": "Размер изображения превышает допустимый лимит."})
    if not payload.startswith(allowed[image.content_type]):
        raise HTTPException(status_code=415, detail={"code": "INVALID_IMAGE_CONTENT", "message": "Содержимое файла не соответствует формату JPEG/PNG."})
    filename = Path(image.filename or "plant-image").name[:120]
    try:
        response = await run_in_threadpool(
            requests.post,
            settings.plantnet_api_url,
            params={"api-key": settings.plantnet_api_key, "include-related-images": "false", "lang": "ru"},
            files={"images": (filename, payload, image.content_type)},
            data={"organs": organ},
            timeout=45,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail={"code": "IDENTIFICATION_PROVIDER_UNAVAILABLE", "message": "Сервис распознавания временно недоступен."}) from exc
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail={"code": "IDENTIFICATION_QUOTA_EXCEEDED", "message": "Дневная квота сервиса распознавания исчерпана. Попробуйте позже."})
    if response.status_code == 404:
        # Pl@ntNet documents 404 when no plant species can be predicted.
        return {
            "status": "no_match",
            "message": "Сервис не смог определить растение на этом изображении. Попробуйте более чёткое фото листа, цветка или плода.",
            "candidates": [],
            "provider": "Pl@ntNet",
            "model_version": None,
            "remaining_requests": None,
            "predicted_organs": [],
        }
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=503, detail={"code": "IDENTIFICATION_PROVIDER_AUTH", "message": "Серверный ключ Pl@ntNet недействителен или не имеет доступа."})
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail={"code": "IDENTIFICATION_PROVIDER_ERROR", "message": f"Сервис распознавания вернул HTTP {response.status_code}."})
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail={"code": "INVALID_IDENTIFICATION_RESPONSE", "message": "Сервис распознавания вернул некорректный ответ."}) from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail={"code": "INVALID_IDENTIFICATION_RESPONSE", "message": "Сервис распознавания вернул неожиданный формат данных."})
    candidates = []
    raw_results = data.get("results")
    if not isinstance(raw_results, list):
        raw_results = []
    for item in raw_results[:5]:
        if not isinstance(item, dict):
            continue
        species = item.get("species") or {}
        if not isinstance(species, dict):
            continue
        scientific_name = species.get("scientificNameWithoutAuthor") or species.get("scientificName")
        if not isinstance(scientific_name, str) or not scientific_name.strip():
            continue
        raw_names = species.get("commonNames")
        common_names = [name for name in raw_names if isinstance(name, str)][:5] if isinstance(raw_names, list) else []
        raw_family = species.get("family")
        family = raw_family.get("scientificName") if isinstance(raw_family, dict) else None
        candidates.append({
            "scientific_name": scientific_name,
            "common_names": common_names,
            "family": family,
            "score": item.get("score") if isinstance(item.get("score"), (int, float)) else None,
        })
    return {
        "status": "identified" if candidates else "no_match",
        "message": "Предполагаемые варианты вида по фото. Проверьте несколько признаков и подтвердите выбор вручную.",
        "candidates": candidates,
        "provider": "Pl@ntNet",
        "model_version": data.get("version"),
        "remaining_requests": data.get("remainingIdentificationRequests"),
        "predicted_organs": data.get("predictedOrgans") or [],
    }


@app.post("/api/v1/chats/{chat_id}/identify")
async def identify_in_chat(
    chat_id: str,
    request: Request,
    image: UploadFile = File(...),
    organ: str = Form(default="auto", pattern="^(auto|leaf|flower|fruit|bark)$"),
) -> dict[str, Any]:
    session = _current_session(request)
    _require_csrf(request, session)
    if not account_store.get_chat(session["id"], chat_id):
        raise HTTPException(status_code=404, detail={"code": "CHAT_NOT_FOUND", "message": "Чат не найден."})
    if not account_store.allow_auth_attempt(session["id"], "identify", 20, 3600):
        raise HTTPException(status_code=429, detail={"code": "IDENTIFICATION_RATE_LIMITED", "message": "Слишком много запросов фотоидентификации для аккаунта. Повторите позже."})
    result = await _identify_uploaded_image(image, organ)
    chat = account_store.save_assistant_event(session["id"], chat_id, "identify", result["message"], result)
    # Deliberately do not save or retain the uploaded image.
    return {"chat": chat, "result": result}


# Backwards-compatible protected endpoint for API clients that do not use chat history.
@app.post("/api/v1/identify")
async def identify_plant(
    request: Request,
    image: UploadFile = File(...),
    organ: str = Query(default="auto", pattern="^(auto|leaf|flower|fruit|bark)$"),
) -> dict[str, Any]:
    session = _current_session(request)
    _require_csrf(request, session)
    if not account_store.allow_auth_attempt(session["id"], "identify", 20, 3600):
        raise HTTPException(status_code=429, detail={"code": "IDENTIFICATION_RATE_LIMITED", "message": "Слишком много запросов фотоидентификации для аккаунта. Повторите позже."})
    return await _identify_uploaded_image(image, organ)


@app.post("/api/v1/ask")
def ask(request: AskRequest, http_request: Request) -> dict[str, Any]:
    session = _current_session(http_request)
    _require_csrf(http_request, session)
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail={"code": "INVALID_QUERY", "message": "Введите название растения или вопрос."})
    return service.ask(query, limit=request.limit, agentic=request.agentic, use_llm=request.use_llm)


# ---- Administrator API; every operation is role-checked on the server --------------
@app.get("/api/v1/admin/stats")
def admin_stats(request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_admin(session)
    return {"stats": account_store.admin_stats(), "corpus": service.stats(),
            "llm_configured": settings.llm_configured, "identification_configured": settings.identification_configured}


@app.get("/api/v1/admin/users")
def admin_users(request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_admin(session)
    return {"users": account_store.admin_users()}


@app.patch("/api/v1/admin/users/{user_id}")
def admin_set_user_active(user_id: str, body: UserActiveRequest, request: Request) -> dict[str, Any]:
    session = _current_session(request)
    _require_admin(session)
    if user_id == session["id"] and not body.active:
        raise HTTPException(status_code=400, detail={"code": "CANNOT_DISABLE_SELF", "message": "Нельзя заблокировать собственную активную сессию."})
    try:
        if not account_store.set_user_active(user_id, body.active):
            raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Пользователь не найден."})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "LAST_ADMIN", "message": str(exc)}) from exc
    return {"status": "updated"}


@app.delete("/api/v1/admin/users/{user_id}")
def admin_delete_user(user_id: str, request: Request) -> dict[str, str]:
    session = _current_session(request)
    _require_admin(session)
    if user_id == session["id"]:
        raise HTTPException(status_code=400, detail={"code": "CANNOT_DELETE_SELF", "message": "Нельзя удалить собственную учётную запись."})
    try:
        if not account_store.delete_user(user_id):
            raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Пользователь не найден."})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "LAST_ADMIN", "message": str(exc)}) from exc
    return {"status": "deleted"}


@app.get("/api/v1/admin/chats")
def admin_chats(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    session = _current_session(request)
    _require_admin(session)
    # Metadata only: administrators do not see private message contents.
    return {"chats": account_store.admin_chat_summaries(limit)}

@app.get("/api/v1/admin/plants")
def admin_plants(request: Request, q: str = Query(default="", max_length=100)) -> dict[str, Any]:
    session = _current_session(request)
    _require_admin(session)
    query = q.strip().casefold()
    records = []
    for document in service.documents:
        fields = [document.plant_name or "", document.scientific_name or "", document.family or "", document.genus or ""]
        if query and not any(query in field.casefold() for field in fields):
            continue
        records.append({"document_id": document.document_id, "plant_name": document.plant_name,
                        "scientific_name": document.scientific_name, "family": document.family,
                        "genus": document.genus, "source_title": document.source_title,
                        "source_url": document.source_url, "record_status": document.record_status})
    return {"plants": records[:200]}


# ---- Static frontend ----------------------------------------------------------------
@app.get("/", include_in_schema=False)
def frontend(request: Request):
    session = account_store.get_session(request.cookies.get(settings.auth_cookie_name))
    if not session:
        return RedirectResponse("/login.html", status_code=303)
    response = FileResponse(PROJECT_ROOT / "index.html")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin.html", include_in_schema=False)
def admin_frontend(request: Request):
    session = account_store.get_session(request.cookies.get(settings.auth_cookie_name))
    if not session:
        return RedirectResponse("/login.html", status_code=303)
    if session.get("role") != "admin":
        return RedirectResponse("/", status_code=303)
    response = FileResponse(PROJECT_ROOT / "admin.html")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/{page_name}.html", include_in_schema=False)
def static_page(page_name: str, request: Request):
    if page_name not in {"login", "register"}:
        raise HTTPException(status_code=404)
    if account_store.get_session(request.cookies.get(settings.auth_cookie_name)):
        return RedirectResponse("/", status_code=303)
    response = FileResponse(PROJECT_ROOT / f"{page_name}.html")
    response.headers["Cache-Control"] = "no-store"
    return response
