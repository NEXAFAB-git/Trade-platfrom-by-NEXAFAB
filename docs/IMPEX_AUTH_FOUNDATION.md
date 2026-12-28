# IMPEX User Authentication Foundation

## Identity boundary

- The IMPEX domain account is named `User`; its physical table is `impex_user`.
- Medusa's technical actor type is `impex_user`, separate from the reserved Medusa Admin `user` actor.
- Medusa Auth owns credential verification, password hashing, auth identities, verification tokens, and reset tokens. The IMPEX User table never stores plaintext passwords or a duplicate password hash.
- The User record is associated to the Medusa auth identity through `app_metadata.impex_user_id`.

## Initial authentication contract

- Email/password only through Medusa's EmailPass provider.
- Email addresses are normalized to lowercase for the IMPEX User record.
- Email verification is required for the `impex_user` actor before normal login.
- Password recovery/reset uses Medusa's EmailPass reset-password flow.
- API authorization uses the validated `impex_user` actor context; client-supplied actor IDs are never trusted.
- Business access is granted only through active buyer-business membership records.

## API flow

1. Register credentials through `POST /auth/impex_user/emailpass/register`.
2. Complete IMPEX profile association through `POST /impex/users` using the registration authorization context.
3. Verify the email through Medusa's auth verification flow.
4. Login through `POST /auth/impex_user/emailpass`.
5. Read the current profile through authenticated `GET /impex/users/me`.
6. Use Medusa's EmailPass reset-password endpoint for recovery.

## Important delivery gate

The auth provider's verification and password-reset notifications must be delivered through the configured transactional email provider. Do not enable public production registration until the verification/reset notification subscriber, Resend delivery, webhook verification, retry/outbox, and end-to-end integration tests are in place. The current branch is an implementation branch, not a production deployment.
