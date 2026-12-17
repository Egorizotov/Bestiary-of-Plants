"""Run Flora against a real temporary local HTTP server, without external APIs.

Usage: python -m backend.scripts.smoke_http
No existing application database or .env file is modified.
"""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix="flora-smoke-") as temp:
        env = dict(os.environ, APP_DB_PATH=str(Path(temp) / "app.sqlite3"),
                   DATA_SOURCE="jsonl", DATA_FILE=str(ROOT / "data/plants.jsonl"),
                   LLM_PROVIDER="none", PLANTNET_API_KEY="", AUTH_COOKIE_SECURE="false",
                   BOOTSTRAP_ADMIN_USERNAME="smoke_admin", BOOTSTRAP_ADMIN_PASSWORD=password)
        with open(Path(temp) / "server.log", "w", encoding="utf-8") as log:
            proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app",
                                     "--host", "127.0.0.1", "--port", str(port)],
                                    cwd=ROOT, env=env, stdout=log, stderr=log)
            session = requests.Session()
            session.trust_env = False
            try:
                for _ in range(80):
                    if proc.poll() is not None:
                        raise RuntimeError("FastAPI stopped during startup")
                    try:
                        response = session.get(base + "/api/v1/health", timeout=0.5)
                        if response.ok:
                            break
                    except requests.RequestException:
                        pass
                    time.sleep(0.25)
                else:
                    raise RuntimeError("FastAPI startup timed out")
                assert response.json()["corpus"]["documents"] == 30
                print("PASS health: 30 documents")

                def request(method, path, status=200, **kwargs):
                    result = session.request(method, base + path, timeout=15, **kwargs)
                    assert result.status_code == status, (path, result.status_code, status)
                    return result

                for path in ("/login.html", "/register.html", "/css/style.css", "/js/app.js", "/js/admin.js", "/docs"):
                    request("GET", path)
                print("PASS login/register, CSS, JS and OpenAPI routes")
                csrf = request("POST", "/api/v1/auth/register", json={"username": "smoke_user",
                               "display_name": "Smoke User", "password": password}).json()["csrf_token"]
                headers = {"X-CSRF-Token": csrf}
                request("GET", "/")
                request("GET", "/api/v1/admin/stats", status=403)
                request("POST", "/api/v1/chats", status=403, json={})
                chat_id = request("POST", "/api/v1/chats", headers=headers, json={}).json()["chat"]["id"]
                print("PASS registration, session, CSRF, admin access denied for user")

                def ask(query):
                    return request("POST", f"/api/v1/chats/{chat_id}/messages", headers=headers,
                                   json={"query": query, "use_llm": False}).json()["result"]

                first = ask("Как венерина мухоловка захватывает добычу?")
                assert first["status"] == "answered" and first["sources"][0]["document_id"] == "D05"
                assert all(s["source_url"] for s in first["sources"])
                follow = ask("А какой у неё ареал?")
                assert follow["status"] == "answered" and follow["sources"][0]["document_id"] == "D06"
                trap = ask("Как пересаживать Phalaenopsis?")
                assert trap["status"] == "insufficient_data" and not trap["sources"]
                print("PASS BM25 sources, follow-up, topic switch abstention in same chat")
                request("POST", "/api/v1/auth/logout", headers=headers)
                csrf = request("POST", "/api/v1/auth/login", json={"username": "smoke_user", "password": password}).json()["csrf_token"]
                assert len(request("GET", f"/api/v1/chats/{chat_id}").json()["chat"]["messages"]) == 6
                request("POST", "/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
                print("PASS logout, login, restored persistent history")
                csrf = request("POST", "/api/v1/auth/register", json={"username": "smoke_second",
                               "display_name": "Second User", "password": password}).json()["csrf_token"]
                request("GET", f"/api/v1/chats/{chat_id}", status=404)
                request("POST", "/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
                print("PASS owner isolation")
                request("POST", "/api/v1/auth/login", json={"username": "smoke_admin", "password": password})
                request("GET", "/admin.html")
                stats = request("GET", "/api/v1/admin/stats").json()["stats"]
                assert stats["users"] == 3 and stats["chats"] == 1 and stats["messages"] == 6
                print("PASS admin panel and real statistics")
                print("HTTP smoke test passed; no real LLM/Pl@ntNet calls")
            finally:
                session.close()
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
