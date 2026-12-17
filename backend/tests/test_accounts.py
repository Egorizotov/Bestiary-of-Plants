from backend.app.accounts import AccountStore


def test_passwords_are_hashed_and_sessions_store_only_token_hashes(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite3")
    user = store.create_user("botanist", "Strong_password_123", "Plant Lover")
    assert store.authenticate("BOTANIST", "Strong_password_123")["id"] == user["id"]
    assert store.authenticate("botanist", "wrong-password") is None
    token, csrf = store.create_session(user["id"], 3600)
    session = store.get_session(token)
    assert session["id"] == user["id"]
    assert store.verify_csrf(session, csrf, token)
    assert not store.verify_csrf(session, "not-the-token", token)
    assert store.csrf_token_for_session(token) == csrf
    with store._connect() as con:
        assert con.execute("SELECT 1 FROM sessions WHERE token_hash=?", (token,)).fetchone() is None


def test_user_chat_scoping_and_cascade_delete(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite3")
    first = store.create_user("firstuser", "Strong_password_123", "First User")
    second = store.create_user("seconduser", "Strong_password_123", "Second User")
    chat = store.create_chat(first["id"])
    assert store.get_chat(second["id"], chat["id"]) is None
    assert store.delete_user(first["id"])
    assert store.get_chat(first["id"], chat["id"]) is None


def test_last_active_admin_cannot_be_deleted(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite3")
    admin = store.create_user("adminuser", "Strong_password_123", "Admin", role="admin")
    try:
        store.delete_user(admin["id"])
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_last_active_admin_cannot_be_disabled_and_blocking_revokes_sessions(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite3")
    first = store.create_user("adminfirst", "Strong_password_123", "Admin One", role="admin")
    with __import__("pytest").raises(ValueError):
        store.set_user_active(first["id"], False)

    second = store.create_user("admintwo", "Strong_password_123", "Admin Two", role="admin")
    token, _ = store.create_session(second["id"], 3600)
    assert store.get_session(token)
    assert store.set_user_active(second["id"], False)
    assert store.get_session(token) is None
    assert store.authenticate("admintwo", "Strong_password_123") is None


def test_conversation_context_is_limited_to_chat_owner(tmp_path):
    store = AccountStore(tmp_path / "accounts.sqlite3")
    first = store.create_user("ownerone", "Strong_password_123", "Owner One")
    second = store.create_user("ownertwo", "Strong_password_123", "Owner Two")
    chat = store.create_chat(first["id"])
    store.save_exchange(first["id"], chat["id"], "Расскажи о росянке", {
        "answer": "Росянка ловит насекомых [S1]", "status": "answered",
        "sources": [{"source_ref": "S1"}], "generation_mode": "rag"
    })
    context = store.get_conversation_context(first["id"], chat["id"])
    assert [turn["role"] for turn in context] == ["user", "assistant"]
    assert "росянке" in context[0]["content"].casefold()
    assert store.get_conversation_context(second["id"], chat["id"]) == []
