# Ashang backend

A Django modular monolith for the shared `/api/v1` REST contract, backed by PostgreSQL. It contains account/profile, discovery, mutual-connection, messaging, and trust-and-safety modules. The backend deliberately does not implement photos, payments, bookings, encounter arrangements, or commercial endpoints.

The specification references a companion `openapi.yaml`, but none was included with the supplied files. To satisfy its explicit terms-acceptance and privacy-export requirements, this backend adds shared `/me/terms-consent` and `/me/export` routes plus `termsAccepted` and candidate-token-expiry response fields. Review and version these additions in the canonical OpenAPI contract with both frontend owners before integration.

## Local setup

Requirements: Python 3.11+, Docker Compose, PostgreSQL 13+, and Redis 7+ (the supplied Compose file uses PostgreSQL 16 and Redis 7).

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
docker compose up -d db redis
set -a; . ./.env; set +a
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8080
```

For a production WSGI server, run `gunicorn config.wsgi:application --bind 0.0.0.0:8080 --workers 3 --timeout 30` behind a TLS-terminating reverse proxy. Size workers and database connections for the deployment rather than copying the example blindly.

The development secret and database password in `.env.example` must be replaced for any shared environment. Production requires `DJANGO_DEBUG=false`, a strong `DJANGO_SECRET_KEY`, a restricted `DJANGO_ALLOWED_HOSTS`, PostgreSQL credentials, a shared Redis cache on a private network (with TLS/authentication where supported), HTTPS termination, encrypted database storage and backups, and a deployment process that runs migrations before serving traffic. Set `DJANGO_TRUSTED_PROXY_TLS=true` only when a trusted reverse proxy terminates TLS, overwrites `X-Forwarded-Proto`, and prevents direct untrusted access to Gunicorn.

For quick local tests without a PostgreSQL service:

```sh
DJANGO_DEBUG=true DB_ENGINE=django.db.backends.sqlite3 DB_NAME=:memory: python manage.py test
```

## Authentication and account provisioning

Authentication uses Django's account store plus short-lived JWT bearer access tokens:

- `POST /api/token/` — obtain access and refresh tokens with Django username/password credentials.
- `POST /api/token/refresh/` — rotate a refresh token; rotated tokens are blacklisted.
- `GET /admin/` — restricted Django administration for account and safety operations.

Do not store long-lived tokens in browser `localStorage`; web clients should use a secure BFF/session design. Mobile clients should use OS-protected storage. No public registration endpoint is included: the specification requires independently verified adult status and an approved identity provider before real user onboarding. Provisioning must be integrated with the selected identity provider before launch. Django admin cannot mark an account adult-verified, and the API never accepts a client-supplied verification result.

`POST /api/v1/me/verification-session` currently returns `503 VERIFICATION_PROVIDER_UNAVAILABLE`. This is intentional fail-closed behavior until an approved age-assurance provider, jurisdiction, callback-signature validation, and retention policy are selected and implemented. The read-only verification admin does not create or alter provider evidence.

## API routes

All application API routes require a bearer access token unless stated otherwise. IDs are UUIDs; error responses use `{ "code", "message", "requestId" }`; list responses use `{ "results", "nextCursor" }`.

| Method | Route | Description |
|---|---|---|
| GET | `/api/v1/me` | Own account and profile state |
| GET | `/api/v1/me/export` | Stream a no-store JSON export of the requesting user's account and authored data |
| DELETE | `/api/v1/me` | Immediately hide and deactivate the account; starts deletion workflow |
| POST | `/api/v1/me/terms-consent` | Record explicit acceptance of the current service-terms version |
| POST | `/api/v1/me/verification-session` | Fail-closed until provider integration is configured |
| PUT | `/api/v1/me/profile` | Save age, optional height/weight, and discovery choice |
| GET | `/api/v1/discovery` | Anonymous cards with short-lived viewer-bound candidate tokens |
| POST, GET | `/api/v1/connection-requests` | Request a connection; list own inbound/outbound requests |
| POST | `/api/v1/connection-requests/{requestId}/decision` | Recipient explicitly accepts or declines |
| GET | `/api/v1/connections` | List own connections |
| POST | `/api/v1/connections/{connectionId}/close` | Close a connection |
| GET, POST | `/api/v1/connections/{connectionId}/messages` | Page or send text-only messages |
| POST | `/api/v1/safety/blocks` | Block an account using an authorized interaction context |
| POST | `/api/v1/safety/reports` | File a restricted report using an authorized interaction context |

Discovery accepts optional `ageMin` and `ageMax` integer filters, and `pageSize`/`cursor` pagination. Requested age ranges narrower than ten years are rejected. The default minimum discovery cohort is five; it can only be raised or lowered to a value of at least five via `DISCOVERY_MIN_COHORT`. Candidate tokens are random, hashed at rest, viewer-scoped, expire after ten minutes by default, and cannot be used to look up an account directly.

Per-account and per-network request throttles are configurable through the `RATE_LIMIT_*` environment variables in `.env.example`; tune them with abuse-monitoring data before launch. Production uses Redis so counters are shared across Gunicorn workers and replicas; local tests use an in-memory cache.

Terms acceptance uses `{"termsVersion":"<current TERMS_VERSION>"}`. Connection request bodies use `{"candidateToken":"..."}`. Decision bodies use `{"decision":"ACCEPT"}` or `{"decision":"DECLINE"}`. Message bodies use `{"clientMessageId":"<uuid>","body":"..."}`. Block/report requests must identify exactly one context: `targetCandidateToken`, `connectionId`, or `requestId`. Reports accept the reason codes `MINOR_SAFETY`, `COERCION`, `HARASSMENT`, `IMPERSONATION`, `DOXXING`, and `OTHER`.

## Safety and privacy implementation notes

- Every discovery, connection, and message action rechecks account, profile, current terms acceptance, authoritative unexpired verification evidence, block, and connection state server-side.
- Profiles are hidden by default. Discovery requires an ACTIVE account, verified-adult evidence, an approved profile, explicit discovery opt-in, and the minimum cohort.
- A request is not a connection. Only the recipient's explicit acceptance creates an active connection, transactionally.
- Connection and message IDs are opaque. Message creation is idempotent per sender and client message ID.
- Blocking immediately closes active connections and declines pending requests in both directions. Blocked users cannot continue reading the connection's messages.
- Reports, moderation state changes, account state changes, consent transitions, and security-relevant actions produce audit events. Message bodies, candidate tokens, passwords, and verification documents are not written to audit logs.
- The streamed privacy export includes the account's own profile, consent history, request/connection metadata, authored messages, and filed reports; it omits other users' account identifiers and messages they authored. Confirm the final export scope with privacy counsel before launch.
- Admin verification records are read-only and superuser-restricted. Reports and message content are separately restricted; give moderator roles only the specific Django permissions they need.
- Deletion currently hides/deactivates an account and records a deletion request; hard-delete, retention windows, backup expiry, and legal holds need a reviewed retention policy before implementation.
- No production launch is appropriate until the spec's legal, age-assurance, privacy/DPIA, safety-staffing, payment, and distribution decision gates are closed.

## Operational checks

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Set up production monitoring for request IDs, database health, elevated 4xx/5xx and rate-limit rates, moderation queue age, and backup/restore drills. Keep logs free of credentials, message contents, identity evidence, and exact location data.

Schedule `python manage.py purge_expired_candidate_tokens` and Django's `python manage.py flushexpiredtokens` regularly. The first removes expired discovery-token mappings; the second cleans up blacklisted/expired refresh-token records.
