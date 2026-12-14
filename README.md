# SkillFolio API

An async FastAPI backend using PostgreSQL, SQLAlchemy 2, and Alembic. The code lives in `src/` and is split by responsibility so API routes, configuration, persistence, and future domain features can evolve independently.

## Requirements

- Python 3.12+
- A reachable PostgreSQL database with the `pgvector` extension available

## Run locally

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e '.[dev]'
alembic upgrade head
uvicorn skillfolio_api.main:app --reload
```

Set `DATABASE_URL` in `.env` to point to your PostgreSQL database. For the provided default, create a local database named `skillfolio` and a PostgreSQL user named `skillfolio`, or change the URL to match your existing database. The first migration enables the `vector` extension, so pgvector must be installed on the PostgreSQL server.

The API is available at <http://localhost:8000>, interactive API docs at <http://localhost:8000/docs>, and the readiness probe at <http://localhost:8000/api/v1/health/ready>.

## Authentication and LLM keys

- `POST /api/v1/register` creates a user. Usernames must be 4-64 characters, contain no spaces, and not start with a digit. First and last names must each contain at least two letters and no spaces or punctuation. Passwords must contain at least 8 characters.
- `POST /api/v1/login` accepts `user_name` and `password`, and returns a bearer `accessToken` with a one-week expiry.
- `GET /api/v1/auth/check-username?username=adarsh` checks username availability and returns `{"username":"adarsh","exists":false}` when it is available. It applies the username rules above and ignores case.
- `GET /api/v1/users/public/{user_name}` does not require a bearer token. It returns the public profile fields `user_name`, `first_name`, `last_name`, and `profile_pic`; the profile picture value is a signed URL valid for one hour, or `null` if there is no picture. Username lookup ignores case.
- `PUT /api/v1/users` requires a bearer token and accepts multipart form data. Send any of `user_name`, `first_name`, `last_name`, and `profile_pic` (JPEG, PNG, or WebP, up to 5 MB). Set `remove_profile_pic=true` to remove the current picture. Profile fields use the same validation as registration; duplicate usernames return `409 Conflict`.
- `PUT /api/v1/llmkey` requires `Authorization: Bearer <access_token>`. Provide `provider` (defaults to `openai`) and `api_key`. `provider` can be `openai` or `groq`. An empty `api_key` clears that provider's saved key. The API never returns the secret.
- `POST /api/v1/knowledge/sources/upload` accepts multipart form field `file` containing a PDF or DOCX up to 20 MB. It stores the original in Supabase Storage and returns a source ID with `uploaded` status; parsing and extraction run asynchronously. Poll `GET /api/v1/knowledge/sources/{source_id}` for `in_progress`, `success`, or `failed` status. Retry a failed source with `POST /api/v1/knowledge/sources/{source_id}/retry`. Successful extraction creates or reuses per-user knowledge types, saves knowledge items, and generates normalized 768-dimensional embeddings with Jina `jina-embeddings-v5-omni-small`.
- `GET /api/v1/knowledge/sources` requires a bearer token and returns all sources owned by the signed-in user, including inactive sources.
- `PATCH /api/v1/knowledge/sources/{source_id}` requires a bearer token and accepts `{"is_active":false}` or `{"is_active":true}`. Inactive sources are excluded from candidate knowledge queries; their items remain stored and become available again when reactivated.
- `DELETE /api/v1/knowledge/sources/{source_id}` requires a bearer token and permanently deletes an owned source, its extracted knowledge items, and its stored document. It returns `204 No Content`.
- `POST /api/v1/knowledge/query` is public and does not require a bearer token. Send `user_name` and `query`; the LangGraph workflow resolves the username case-insensitively, then routes greetings/platform-help messages to a short conversational response, rejects unrelated requests, or classifies candidate questions against that candidate's knowledge types and generates a grounded answer from matching active items. If no knowledge type matches (or matching types have no active rows), the API embeds the query with Jina `jina-embeddings-v5-omni-small` and sends the five nearest active rows to the answer model. No matching evidence returns `I have no such information in this candidate's knowledge base.` The target candidate must have an OpenAI or Groq key configured. Example body: `{"user_name":"adarsh","query":"What roles has this candidate held?"}`.

Passwords are hashed with Argon2. LLM keys are encrypted at rest; set `LLM_ENCRYPTION_KEY` to a Fernet key before saving one. Keep that key and `JWT_SECRET_KEY` in the deployment secret manager, and use unique, random values outside local development. LLM keys remain unconfigured until the endpoint receives a non-empty value.

Knowledge embeddings use Jina's `jina-embeddings-v5-omni-small` API at 768 dimensions. Set `JINA_EMBEDDEING_API_KEY` (the existing environment variable spelling) or `JINA_EMBEDDING_API_KEY` in the backend environment. After switching from the previous local model, run `uv run python scripts/reembed_knowledge_items.py` once to replace saved vectors; this updates vector data without a schema migration. Keep the Jina key in the backend secret manager.

Profile pictures are uploaded to the configured Supabase Storage bucket through its S3-compatible endpoint. Set `SUPABASE_ACCESS_KEY_ID`, `SUPABASE_SECRET_ACCESS_KEY`, `SUPABASE_ENDPOINT`, `SUPABASE_REGION`, and `SUPABASE_BUCKET_NAME`. The endpoint value should be the S3 endpoint shown in the Supabase Storage S3 configuration.

## Error responses

Errors use the same JSON envelope throughout the API. Validation errors include field-level details, while other errors return a stable machine-readable code and a readable message. For example, an empty profile update returns:

```json
{
  "error": {
    "code": "empty_profile_update",
    "message": "Provide at least one profile field to update.",
    "details": null
  }
}
```

Shared error codes and messages live in `src/skillfolio_api/core/error_messages.py`; the response schema and exception handlers are in `schemas/errors.py` and `core/api_errors.py`.

## Database migrations

Create a migration after adding or changing SQLAlchemy models:

```bash
alembic revision --autogenerate -m "describe the schema change"
alembic upgrade head
```

Review autogenerated migrations before applying them. Production schema changes should be deployed as an explicit migration step, not generated at application startup.

The schema migrations create:

- `users` for account identity and password hashes.
- `llm_credentials` for encrypted provider keys (the API must encrypt keys before writing them).
- `knowledge_sources` for each uploaded file or manual text source, including active state and source content.
- `knowledge_types` for per-user knowledge categories and their cardinality.
- `knowledge_items` for typed JSONB knowledge values, labels, active state, and optional pgvector embeddings.

For uploaded files, save a stable object-storage key in `s3_object_key`; create short-lived download URLs when needed instead of storing presigned URLs. Knowledge items use an unbounded pgvector column containing normalized 768-dimensional Jina vectors; semantic fallback currently ranks the candidate’s active rows by cosine distance.

## Project layout

```text
.
├── migrations/              # Alembic environment and versioned schema changes
├── src/skillfolio_api/
│   ├── api/v1/endpoints/     # Versioned HTTP routes
│   ├── core/                 # Settings and application-wide concerns
│   ├── db/                   # SQLAlchemy base, engine, and session dependency
│   ├── models/               # SQLAlchemy models
│   ├── schemas/              # Request/response data contracts
│   ├── services/             # Business logic
│   └── main.py               # Application factory and ASGI app
├── .env.example
└── pyproject.toml
```

Do not commit `.env` files or production credentials. Set secrets through the deployment platform's secret manager. In production, set `APP_ENV=production`, `DEBUG=false`, provide a secure `DATABASE_URL`, and configure `CORS_ORIGINS` for the deployed frontend.
