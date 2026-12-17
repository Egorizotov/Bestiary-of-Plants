from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.accounts import AccountStore
from backend.app.main import app


@pytest.fixture

def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "account_store", AccountStore(tmp_path / "app.sqlite3"))
    with TestClient(app) as test_client:
        yield test_client


def register(test_client, username="tester", password="Strong_pass123", display_name="Test User"):
    response = test_client.post("/api/v1/auth/register", json={
        "username": username, "password": password, "display_name": display_name
    })
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"], response.json()["user"]


def test_health_endpoint(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_public_config_exposes_flags_but_not_secrets(client):
    response = client.get("/api/v1/config")
    assert response.status_code == 200
    data = response.json()
    assert data["authentication_enabled"] is True
    assert data["server_chat_history"] is True
    assert "plantnet_api_key" not in data


def test_search_endpoint(client):
    response = client.get("/api/v1/search", params={"q": "Dionaea muscipula", "limit": 3})
    assert response.status_code == 200
    assert response.json()["results"]
    assert response.json()["results"][0]["document_id"] == "D05"


def test_ask_endpoint_requires_login_and_csrf(client):
    unauthenticated = client.post("/api/v1/ask", json={"query": "Что такое росянка?"})
    assert unauthenticated.status_code == 401
    csrf, _ = register(client)
    forbidden = client.post("/api/v1/ask", json={"query": "Что такое росянка?"})
    assert forbidden.status_code == 403
    response = client.post("/api/v1/ask", headers={"X-CSRF-Token": csrf}, json={"query": "Что такое росянка?", "limit": 5})
    assert response.status_code == 200
    assert response.json()["sources"]


def test_empty_query_is_rejected(client):
    csrf, _ = register(client)
    response = client.post("/api/v1/ask", headers={"X-CSRF-Token": csrf}, json={"query": "   "})
    assert response.status_code == 422


def test_whitespace_search_query_is_rejected(client):
    response = client.get("/api/v1/search", params={"q": "   "})
    assert response.status_code == 422


def test_plant_profile_endpoint(client):
    response = client.get("/api/v1/plants/D04")
    assert response.status_code == 200
    assert response.json()["plant_name"] == "Венерина мухоловка"


def test_register_login_and_logout(client):
    csrf, user = register(client)
    assert user["role"] == "user"
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    # /auth/me returns the same session-bound token so multiple tabs remain valid.
    assert me.json()["csrf_token"] == csrf
    logout = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    login = client.post("/api/v1/auth/login", json={"username": "tester", "password": "Strong_pass123"})
    assert login.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


def test_duplicate_registration_and_wrong_password(client):
    register(client)
    duplicate = client.post("/api/v1/auth/register", json={"username": "TESTER", "password": "Strong_pass123", "display_name": "Test User"})
    assert duplicate.status_code == 409
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": client.get("/api/v1/auth/me").json()["csrf_token"]})
    bad = client.post("/api/v1/auth/login", json={"username": "tester", "password": "Wrong_pass123"})
    assert bad.status_code == 401


def test_server_chat_history_is_persistent_and_private(client, tmp_path, monkeypatch):
    csrf, user = register(client)
    created = client.post("/api/v1/chats", headers={"X-CSRF-Token": csrf}, json={"title": "Новый чат"})
    assert created.status_code == 200
    chat_id = created.json()["chat"]["id"]
    sent = client.post(f"/api/v1/chats/{chat_id}/messages", headers={"X-CSRF-Token": csrf},
                       json={"query": "Что такое росянка?", "use_llm": False})
    assert sent.status_code == 200
    assert len(sent.json()["chat"]["messages"]) == 2
    # A second account cannot read another user's chat, even with its ID.
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": client.get("/api/v1/auth/me").json()["csrf_token"]})
    other_csrf, _ = register(client, username="second", display_name="Second User")
    denied = client.get(f"/api/v1/chats/{chat_id}")
    assert denied.status_code == 404
    own = client.post("/api/v1/chats", headers={"X-CSRF-Token": other_csrf}, json={"title": "Личный чат"})
    assert own.status_code == 200
    assert own.json()["chat"]["id"] != chat_id


def test_chat_history_survives_new_browser_session(client, tmp_path, monkeypatch):
    csrf, _ = register(client)
    chat = client.post("/api/v1/chats", headers={"X-CSRF-Token": csrf}, json={}).json()["chat"]
    client.post(f"/api/v1/chats/{chat['id']}/messages", headers={"X-CSRF-Token": csrf},
                json={"query": "Расскажи о росянке", "use_llm": False})
    token = client.cookies.get(main.settings.auth_cookie_name)
    new_client = TestClient(app)
    new_client.cookies.set(main.settings.auth_cookie_name, token)
    restored = new_client.get(f"/api/v1/chats/{chat['id']}")
    assert restored.status_code == 200
    assert len(restored.json()["chat"]["messages"]) == 2


def test_admin_api_is_role_protected(client):
    store = main.account_store
    store.create_user("adminuser", "Admin_pass12345", "Admin User", role="admin")
    denied = client.get("/api/v1/admin/stats")
    assert denied.status_code == 401
    login = client.post("/api/v1/auth/login", json={"username": "adminuser", "password": "Admin_pass12345"})
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]
    allowed = client.get("/api/v1/admin/stats")
    assert allowed.status_code == 200
    assert allowed.json()["stats"]["users"] == 1
    assert client.get("/admin.html").status_code == 200


def test_identification_reports_missing_api_configuration(client):
    csrf, _ = register(client)
    response = client.post("/api/v1/identify", headers={"X-CSRF-Token": csrf}, files={"image": ("plant.jpg", b"not-an-image", "image/jpeg")})
    assert response.status_code == 503


def test_identification_rejects_mime_spoofed_image_before_provider_call(client, monkeypatch):
    csrf, _ = register(client)
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))
    response = client.post("/api/v1/identify", headers={"X-CSRF-Token": csrf}, files={"image": ("plant.jpg", b"not-a-jpeg", "image/jpeg")})
    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "INVALID_IMAGE_CONTENT"


def test_plantnet_identification_persists_candidates_but_not_uploaded_photo(client, monkeypatch):
    csrf, _ = register(client)
    chat = client.post("/api/v1/chats", headers={"X-CSRF-Token": csrf}, json={}).json()["chat"]
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))

    class FakeResponse:
        status_code = 200
        def json(self):
            return {"version": "test-model", "remainingIdentificationRequests": 499,
                    "predictedOrgans": [{"organ": "leaf"}],
                    "results": [{"score": 0.91, "species": {
                        "scientificNameWithoutAuthor": "Dionaea muscipula",
                        "commonNames": ["Венерина мухоловка"], "family": {"scientificName": "Droseraceae"}
                    }}]}

    calls = []
    def fake_post(*args, **kwargs):
        calls.append(kwargs)
        return FakeResponse()
    monkeypatch.setattr(main.requests, "post", fake_post)
    photo = b"\xff\xd8\xff" + b"fake-jpeg-data"
    response = client.post(f"/api/v1/chats/{chat['id']}/identify", headers={"X-CSRF-Token": csrf},
                           data={"organ": "leaf"}, files={"image": ("plant.jpg", photo, "image/jpeg")})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["candidates"][0]["scientific_name"] == "Dionaea muscipula"
    assert calls and calls[0]["data"]["organs"] == "leaf"
    history = response.json()["chat"]["messages"]
    assert history[-1]["kind"] == "identify"
    assert photo.decode("latin1") not in str(history)


def test_plantnet_quota_exceeded_is_mapped_to_429(client, monkeypatch):
    csrf, _ = register(client)
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))
    class FakeResponse:
        status_code = 429
        def json(self): return {}
    monkeypatch.setattr(main.requests, "post", lambda *a, **k: FakeResponse())
    response = client.post("/api/v1/identify", headers={"X-CSRF-Token": csrf},
                           files={"image": ("plant.jpg", b"\xff\xd8\xfffake", "image/jpeg")})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "IDENTIFICATION_QUOTA_EXCEEDED"


def test_user_can_rename_and_delete_only_owned_chat(client):
    csrf, _ = register(client)
    chat = client.post("/api/v1/chats", headers={"X-CSRF-Token": csrf}, json={}).json()["chat"]
    renamed = client.patch(f"/api/v1/chats/{chat['id']}", headers={"X-CSRF-Token": csrf},
                           json={"title": "Наблюдения за росянкой"})
    assert renamed.status_code == 200
    assert renamed.json()["chat"]["title"] == "Наблюдения за росянкой"
    deleted = client.delete(f"/api/v1/chats/{chat['id']}", headers={"X-CSRF-Token": csrf})
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/chats/{chat['id']}").status_code == 404


def test_photo_identification_is_rate_limited_per_account(client, monkeypatch):
    csrf, user = register(client)
    chat = client.post("/api/v1/chats", headers={"X-CSRF-Token": csrf}, json={}).json()["chat"]
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))
    original = main.account_store.allow_auth_attempt
    def limited(address, purpose, limit, window_seconds):
        if purpose == "identify":
            return False
        return original(address, purpose, limit, window_seconds)
    monkeypatch.setattr(main.account_store, "allow_auth_attempt", limited)
    response = client.post(f"/api/v1/chats/{chat['id']}/identify", headers={"X-CSRF-Token": csrf},
                           files={"image": ("plant.jpg", b"\xff\xd8\xfffake", "image/jpeg")})
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "IDENTIFICATION_RATE_LIMITED"


def test_plantnet_invalid_json_shape_returns_gateway_error(client, monkeypatch):
    csrf, _ = register(client)
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))
    class FakeResponse:
        status_code = 200
        def json(self): return ["unexpected", "array"]
    monkeypatch.setattr(main.requests, "post", lambda *a, **k: FakeResponse())
    response = client.post("/api/v1/identify", headers={"X-CSRF-Token": csrf},
                           files={"image": ("plant.jpg", b"\xff\xd8\xfffake", "image/jpeg")})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "INVALID_IDENTIFICATION_RESPONSE"


def test_plantnet_no_species_result_is_returned_as_no_match(client, monkeypatch):
    csrf, _ = register(client)
    monkeypatch.setattr(main, "settings", replace(main.settings, plantnet_api_key="test-key"))
    class FakeResponse:
        status_code = 404
        def json(self): return {}
    monkeypatch.setattr(main.requests, "post", lambda *a, **k: FakeResponse())
    response = client.post("/api/v1/identify", headers={"X-CSRF-Token": csrf},
                           files={"image": ("plant.jpg", b"\xff\xd8\xfffake", "image/jpeg")})
    assert response.status_code == 200
    assert response.json()["status"] == "no_match"
    assert response.json()["candidates"] == []


def test_frontend_and_admin_pages_are_server_side_protected(client):
    assert client.get("/", follow_redirects=False).status_code == 303
    assert client.get("/admin.html", follow_redirects=False).status_code == 303
    csrf, _ = register(client)
    page = client.get("/", follow_redirects=False)
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    denied = client.get("/admin.html", follow_redirects=False)
    assert denied.status_code == 303
    assert denied.headers["location"] == "/"


def test_chat_topic_switch_and_follow_up_regression(client):
    csrf, _ = register(client)
    headers = {"X-CSRF-Token": csrf}
    chat_id = client.post("/api/v1/chats", headers=headers, json={}).json()["chat"]["id"]
    def send(query):
        response = client.post(f"/api/v1/chats/{chat_id}/messages", headers=headers,
                               json={"query": query, "use_llm": False})
        assert response.status_code == 200
        return response.json()["result"]
    first = send("Как венерина мухоловка захватывает добычу?")
    assert first["status"] == "answered"
    follow_up = send("А какой у неё ареал?")
    assert follow_up["sources"][0]["scientific_name"] == "Dionaea muscipula"
    trap = send("Как пересаживать Phalaenopsis?")
    assert trap["status"] == "insufficient_data"
    assert trap["sources"] == []
    chat = client.get(f"/api/v1/chats/{chat_id}").json()["chat"]
    assert len(chat["messages"]) == 6
