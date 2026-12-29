# IMPEX Authentication — Step 1

This milestone implements IMPEX-owned email/password identity. The account entity remains `User` (physical table `impex_user`); Saleor identities are not used as IMPEX primary keys.

## Endpoints

All endpoints are JSON under `/api/auth/`. Unsafe requests must include the CSRF token returned by `GET /api/auth/csrf` in the `X-CSRFToken` header. The session cookie is HttpOnly, SameSite=Lax and Secure outside development.

| Method | Path | Purpose |
|---|---|---|
| GET | `csrf` | Issue/read CSRF cookie and token |
| POST | `register` | Create pending user and queue verification email |
| POST | `verify-email` | Consume a single-use email verification token |
| POST | `resend-verification` | Reissue verification email without account enumeration |
| POST | `login` | Verify password and create opaque server-side session |
| POST | `logout` | Revoke current session |
| GET | `me` | Return current authenticated identity |
| POST | `password-reset/request` | Queue password-reset email with generic response |
| POST | `password-reset/confirm` | Consume reset token, change password and revoke sessions |

## Security controls

- Passwords use Django's Argon2id password hasher; plaintext passwords are never stored.
- Verification/reset/session tokens are generated with a cryptographically secure random generator. Only SHA-256 token hashes are stored in their respective tables.
- Verification and reset tokens are single-use, expiring and invalidated when replaced.
- Sessions are opaque random cookies; only their hashes are stored. Sessions expire server-side and are revocable.
- Password reset revokes all active sessions for the account.
- Registration and password-reset responses avoid disclosing whether an email address is registered.
- Authentication endpoints use database-backed IP rate limits.
- Verification/reset email payloads are encrypted in a durable PostgreSQL outbox. The outbox worker retries delivery with bounded exponential backoff.
- CSRF protection applies to cookie-authenticated unsafe requests. Production cookies must use HTTPS.
- Audit events record registration, verification, login, logout and password-reset actions without storing credentials or tokens.

## Run locally

1. Create a disposable PostgreSQL database and apply the canonical schema:
   `DATABASE_URL=postgresql://... python database/schema/apply.py`
2. Install dependencies: `pip install -r requirements.txt`
3. Set the environment variables in `.env.example` (especially `DJANGO_SECRET_KEY`, `DATABASE_URL` and `IMPEX_EMAIL_ENCRYPTION_KEY`).
4. Start the API: `python manage.py runserver`
5. Deliver queued verification/reset emails: `python manage.py process_email_outbox`

The default local email backend writes messages to the console. Production must configure a real authenticated email relay and a protected Fernet encryption key. Never use the console backend in production.

## Verification

Run the integration suite against a disposable PostgreSQL database after applying migrations:

`python -m unittest identity.tests -v`

Do not run tests against a production database. The frontend must obtain a CSRF token and send it on unsafe requests; it must never read or store the HttpOnly session token.
