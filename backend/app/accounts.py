"""SQLite-backed accounts, opaque sessions and per-user chat storage.

Passwords use scrypt. Session tokens are random, HttpOnly-cookie values; only
SHA-256 digests are persisted. Chat history is scoped by owner_id at every query.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_SCRYPT_N = 1 << 14
_SCRYPT_R = 8
_SCRYPT_P = 1


class AccountStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.path), timeout=15, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 15000")
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    username_norm TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    csrf_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);
                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    title TEXT NOT NULL DEFAULT 'Новый чат',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chats_owner_updated ON chats(owner_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id TEXT PRIMARY KEY,
                    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    kind TEXT NOT NULL DEFAULT 'text',
                    content TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_chat_created ON chat_messages(chat_id, created_at);
                CREATE TABLE IF NOT EXISTS auth_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    address_hash TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_attempts ON auth_attempts(address_hash, purpose, created_at);
            """)
            con.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _hash_password(password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N,
                                r=_SCRYPT_R, p=_SCRYPT_P, dklen=64,
                                maxmem=64 * 1024 * 1024)
        return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"

    @staticmethod
    def _verify_password(password: str, encoded: str) -> bool:
        try:
            algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
            if algorithm != "scrypt":
                return False
            expected = bytes.fromhex(digest_hex)
            actual = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
                                    n=int(n), r=int(r), p=int(p), dklen=len(expected),
                                    maxmem=64 * 1024 * 1024)
            return hmac.compare_digest(actual, expected)
        except (ValueError, TypeError, MemoryError):
            return False

    @staticmethod
    def validate_registration(username: str, password: str, display_name: str) -> tuple[str, str, str]:
        username = (username or "").strip()
        display_name = " ".join((display_name or "").split())
        if not _USERNAME_RE.fullmatch(username):
            raise ValueError("Логин: 3–32 символа, только латинские буквы, цифры, точка, дефис и подчёркивание.")
        if len(password or "") < 10 or len(password or "") > 128:
            raise ValueError("Пароль должен содержать от 10 до 128 символов.")
        if len(display_name) < 2 or len(display_name) > 60:
            raise ValueError("Имя должно содержать от 2 до 60 символов.")
        return username, password, display_name

    def create_user(self, username: str, password: str, display_name: str, role: str = "user") -> dict[str, Any]:
        username, password, display_name = self.validate_registration(username, password, display_name)
        user_id, now = str(uuid.uuid4()), time.time()
        with self._connect() as con:
            try:
                con.execute("""INSERT INTO users(id,username,username_norm,display_name,password_hash,role,is_active,created_at)
                               VALUES(?,?,?,?,?,?,1,?)""",
                            (user_id, username, username.casefold(), display_name,
                             self._hash_password(password), role if role in {"user", "admin"} else "user", now))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Пользователь с таким логином уже существует.") from exc
        return self.get_user(user_id) or {}

    def ensure_bootstrap_admin(self, username: str, password: str) -> None:
        if not username or not password:
            return
        username = username.strip()
        if not _USERNAME_RE.fullmatch(username) or len(password) < 12:
            raise RuntimeError("BOOTSTRAP_ADMIN_USERNAME должен быть допустимым логином, а BOOTSTRAP_ADMIN_PASSWORD — не короче 12 символов.")
        with self._connect() as con:
            row = con.execute("SELECT id, password_hash, role FROM users WHERE username_norm=?", (username.casefold(),)).fetchone()
            if row:
                if not self._verify_password(password, row["password_hash"]):
                    raise RuntimeError("Bootstrap admin уже существует с другим паролем; не перезаписываю учётную запись.")
                con.execute("UPDATE users SET role='admin', is_active=1 WHERE id=?", (row["id"],))
                return
        self.create_user(username, password, "Администратор", role="admin")

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT id,username,display_name,role,is_active,created_at FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        normalized = (username or "").strip().casefold()
        with self._connect() as con:
            row = con.execute("SELECT * FROM users WHERE username_norm=?", (normalized,)).fetchone()
        if not row or not row["is_active"] or not self._verify_password(password or "", row["password_hash"]):
            return None
        return {key: row[key] for key in ("id", "username", "display_name", "role", "is_active", "created_at")}

    @staticmethod
    def csrf_token_for_session(session_token: str | None) -> str:
        if not session_token:
            return ""
        return hmac.new(session_token.encode("utf-8"), b"bestiary-session-csrf-v1", hashlib.sha256).hexdigest()

    def create_session(self, user_id: str, ttl_seconds: int) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        csrf = self.csrf_token_for_session(token)
        now = time.time()
        with self._connect() as con:
            con.execute("INSERT INTO sessions(id,token_hash,csrf_hash,user_id,created_at,expires_at,last_seen_at) VALUES(?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), self._hash_token(token), self._hash_token(csrf), user_id,
                         now, now + ttl_seconds, now))
        return token, csrf

    def get_session(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        now = time.time()
        with self._connect() as con:
            row = con.execute("""SELECT s.id AS session_id, s.csrf_hash, s.expires_at,
                                      u.id, u.username, u.display_name, u.role, u.is_active
                               FROM sessions s JOIN users u ON u.id=s.user_id
                               WHERE s.token_hash=? AND s.expires_at>?""",
                              (self._hash_token(token), now)).fetchone()
            if not row or not row["is_active"]:
                return None
            con.execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (now, row["session_id"]))
        return dict(row)

    def verify_csrf(self, session: dict[str, Any], token: str | None, session_token: str | None) -> bool:
        """Verify a stable per-session CSRF token; safe across multiple browser tabs."""
        expected = self.csrf_token_for_session(session_token)
        return bool(token and expected) and hmac.compare_digest(expected, token) and hmac.compare_digest(
            session["csrf_hash"], self._hash_token(token)
        )

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (self._hash_token(token),))

    def allow_auth_attempt(self, address: str, purpose: str, limit: int, window_seconds: int) -> bool:
        now = time.time()
        address_hash = hashlib.sha256((address or "unknown").encode("utf-8")).hexdigest()
        with self._connect() as con:
            con.execute("DELETE FROM auth_attempts WHERE created_at<?", (now - window_seconds * 2,))
            count = con.execute("SELECT COUNT(*) FROM auth_attempts WHERE address_hash=? AND purpose=? AND created_at>=?",
                                (address_hash, purpose, now - window_seconds)).fetchone()[0]
            if count >= limit:
                return False
            con.execute("INSERT INTO auth_attempts(address_hash,purpose,created_at) VALUES(?,?,?)",
                        (address_hash, purpose, now))
            return True

    # ---- Server-side chat history -------------------------------------------------
    def create_chat(self, owner_id: str, title: str = "Новый чат") -> dict[str, Any]:
        chat_id, now = str(uuid.uuid4()), time.time()
        with self._connect() as con:
            con.execute("INSERT INTO chats(id,owner_id,title,created_at,updated_at) VALUES(?,?,?,?,?)",
                        (chat_id, owner_id, title[:80], now, now))
        return self.get_chat(owner_id, chat_id) or {}

    def list_chats(self, owner_id: str) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("""SELECT c.id,c.title,c.created_at,c.updated_at,
                                         COUNT(m.id) AS message_count
                                  FROM chats c LEFT JOIN chat_messages m ON m.chat_id=c.id
                                  WHERE c.owner_id=? GROUP BY c.id ORDER BY c.updated_at DESC""", (owner_id,)).fetchall()
        return [dict(row) for row in rows]

    def get_chat(self, owner_id: str, chat_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT id,title,created_at,updated_at FROM chats WHERE id=? AND owner_id=?",
                              (chat_id, owner_id)).fetchone()
            if not row:
                return None
            messages = con.execute("SELECT id,role,kind,content,payload_json,created_at FROM chat_messages WHERE chat_id=? ORDER BY created_at,id",
                                   (chat_id,)).fetchall()
        result = dict(row)
        result["messages"] = [{"id": m["id"], "role": m["role"], "kind": m["kind"],
                                "content": m["content"], "payload": json.loads(m["payload_json"] or "{}"),
                                "created_at": m["created_at"]} for m in messages]
        return result

    def get_conversation_context(self, owner_id: str, chat_id: str, limit: int = 8) -> list[dict[str, str]]:
        """Return recent plain-text turns for contextual follow-ups (never other users' turns)."""
        limit = max(0, min(int(limit), 20))
        if limit == 0:
            return []
        with self._connect() as con:
            rows = con.execute(
                """SELECT m.role,m.kind,m.content FROM chat_messages m
                   JOIN chats c ON c.id=m.chat_id
                   WHERE c.id=? AND c.owner_id=?
                   ORDER BY m.created_at DESC,m.id DESC LIMIT ?""",
                (chat_id, owner_id, limit),
            ).fetchall()
        return [
            {"role": row["role"], "content": str(row["content"] or "")[:4000]}
            for row in reversed(rows)
            if row["kind"] in {"text", "identify"} and row["content"]
        ]

    def save_exchange(self, owner_id: str, chat_id: str, query: str, result: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._connect() as con:
            chat = con.execute("SELECT id,title FROM chats WHERE id=? AND owner_id=?", (chat_id, owner_id)).fetchone()
            if not chat:
                raise KeyError("chat_not_found")
            if chat["title"] == "Новый чат":
                title = query.strip().replace("\n", " ")[:56]
                if len(query.strip()) > 56:
                    title += "…"
                con.execute("UPDATE chats SET title=?,updated_at=? WHERE id=?", (title or "Новый чат", now, chat_id))
            else:
                con.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, chat_id))
            con.execute("INSERT INTO chat_messages(id,chat_id,role,kind,content,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), chat_id, "user", "text", query, "{}", now))
            assistant_kind = "identify" if result.get("kind") == "identify" else "text"
            content = str(result.get("answer") or result.get("message") or "")
            payload = {k: v for k, v in result.items() if k not in {"answer", "message"}}
            con.execute("INSERT INTO chat_messages(id,chat_id,role,kind,content,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), chat_id, "assistant", assistant_kind, content,
                         json.dumps(payload, ensure_ascii=False), now + 0.000001))
        return self.get_chat(owner_id, chat_id) or {}

    def save_assistant_event(self, owner_id: str, chat_id: str, kind: str, content: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._connect() as con:
            if not con.execute("SELECT 1 FROM chats WHERE id=? AND owner_id=?", (chat_id, owner_id)).fetchone():
                raise KeyError("chat_not_found")
            con.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, chat_id))
            con.execute("INSERT INTO chat_messages(id,chat_id,role,kind,content,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), chat_id, "assistant", kind, content,
                         json.dumps(payload, ensure_ascii=False), now))
        return self.get_chat(owner_id, chat_id) or {}

    def rename_chat(self, owner_id: str, chat_id: str, title: str) -> bool:
        with self._connect() as con:
            cur = con.execute("UPDATE chats SET title=?,updated_at=? WHERE id=? AND owner_id=?",
                              (title.strip()[:80], time.time(), chat_id, owner_id))
        return cur.rowcount > 0

    def delete_chat(self, owner_id: str, chat_id: str) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM chats WHERE id=? AND owner_id=?", (chat_id, owner_id))
        return cur.rowcount > 0

    # ---- Minimal, server-enforced administration --------------------------------
    def admin_stats(self) -> dict[str, int]:
        with self._connect() as con:
            users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            active = con.execute("SELECT COUNT(*) FROM users WHERE is_active=1").fetchone()[0]
            chats = con.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
            messages = con.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
        return {"users": users, "active_users": active, "chats": chats, "messages": messages}

    def admin_users(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("SELECT id,username,display_name,role,is_active,created_at FROM users ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    def admin_chat_summaries(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute("""SELECT c.id,c.title,c.created_at,c.updated_at,u.username,u.display_name,
                                         COUNT(m.id) AS message_count
                                  FROM chats c JOIN users u ON u.id=c.owner_id
                                  LEFT JOIN chat_messages m ON m.chat_id=c.id
                                  GROUP BY c.id ORDER BY c.updated_at DESC LIMIT ?""", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def set_user_active(self, user_id: str, active: bool) -> bool:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT role,is_active FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                return False
            if not active and row["role"] == "admin" and row["is_active"]:
                admins = con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
                if admins <= 1:
                    raise ValueError("Нельзя заблокировать последнего активного администратора.")
            cur = con.execute("UPDATE users SET is_active=? WHERE id=?", (1 if active else 0, user_id))
            if cur.rowcount and not active:
                # Blocking an account also revokes all its sessions immediately.
                con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        return cur.rowcount > 0

    def delete_user(self, user_id: str) -> bool:
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT role,is_active FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                return False
            if row["role"] == "admin" and row["is_active"]:
                admins = con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
                if admins <= 1:
                    raise ValueError("Нельзя удалить последнего активного администратора.")
            cur = con.execute("DELETE FROM users WHERE id=?", (user_id,))
        return cur.rowcount > 0
