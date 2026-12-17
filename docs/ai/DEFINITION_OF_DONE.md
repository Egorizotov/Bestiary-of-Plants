# Definition of Done

## Product/API

- [ ] Change maps to an FR/UC and acceptance criterion.
- [ ] API schemas and UI states are updated together.
- [ ] All mutable API routes enforce session + CSRF.
- [ ] Every chat query enforces owner scope.
- [ ] Admin APIs enforce role checks server-side.
- [ ] Login/logout, blocked-session revocation and last-admin protection stay covered by tests.

## Search and RAG

- [ ] BM25 remains the project's own lexical implementation.
- [ ] Retrieval changes are measured on the fixed benchmark.
- [ ] BM25 score is not described as probability.
- [ ] Current citations only point to current retrieved chunks.
- [ ] Conversation history is context, not evidence.
- [ ] Insufficient context returns `insufficient_data`.

## LLM

- [ ] `use_llm=false` never invokes the model.
- [ ] Model/provider/timeout configuration is documented.
- [ ] Tool calling stays on allowlist and within hard budgets.
- [ ] Real provider is not claimed live-tested unless it was.

## Photo identification

- [ ] JPEG/PNG MIME, signature and size are checked.
- [ ] Provider call does not block the event loop.
- [ ] Candidates remain provisional and user-selected.
- [ ] Raw image bytes are not persisted by the application.
- [ ] API key is backend-only.

## Accounts and privacy

- [ ] Passwords use a salted strong KDF; session token is random and stored as hash.
- [ ] CSRF works in multiple tabs for the same session.
- [ ] Cookies are HttpOnly/SameSite; Secure is required in HTTPS deployment.
- [ ] Chat history is persistent and owner-scoped.
- [ ] Admin chat view contains metadata only.
- [ ] Runtime DB and `.env` are Git-ignored.

## Docs and verification

- [ ] README, SDD, API, UI, architecture and test docs match actual code.
- [ ] `python -m compileall -q backend`, `python -m pytest -q`, corpus validation and benchmark run.
- [ ] `node --check` passes for edited JS.
