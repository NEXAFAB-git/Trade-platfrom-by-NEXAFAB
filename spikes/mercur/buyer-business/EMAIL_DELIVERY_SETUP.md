# IMPEX buyer invitation email delivery

Status: provider adapter prototype added to the isolated Mercur spike. It is not wired to a running IMPEX API because this repository currently contains architecture documents and spike modules, not the deployable Medusa application. No email has been sent by this code.

## Agreed sender

All buyer-business invitations are sent centrally by IMPEX:

- From: `IMPEX by NEXAFAB <contact@nexafab.pk>`
- Provider: Resend, using the NEXAFAB-owned Resend account.
- Recipient: the invited business member's email address.
- The recipient's own company mailbox is never used as the sender.

## Runtime configuration

Configure these variables in the IMPEX API deployment environment (not in Git):

| Variable | Required | Purpose |
|---|---:|---|
| `RESEND_API_KEY` | Yes | Secret API key for the NEXAFAB Resend account |
| `IMPEX_APP_URL` | Yes | Public HTTPS base URL of the IMPEX application |

The sender is deliberately fixed in the adapter to `IMPEX by NEXAFAB <contact@nexafab.pk>`. The Resend account currently reports `nexafab.pk` as verified with sending enabled. A dedicated domain-scoped `sending_access` key named `IMPEX Invitations - send only` has been created. Its one-time secret must be added to the IMPEX backend deployment as `RESEND_API_KEY`; it has not been written to GitHub. Do not add API keys to source, frontend variables, logs, or invitation records.

The Resend ChatGPT connector authorization is not automatically available to a separately deployed IMPEX backend. The backend needs its own runtime API key configured through the deployment's secret manager.

## Adapter

`src/modules/buyer-business/invitation-email.ts` contains a provider-specific send function. It:
- uses the Resend email API from the backend only;
- sends both HTML and plain-text content;
- uses a stable invitation-specific idempotency key;
- returns the provider message ID for audit;
- never logs or persists the raw token or acceptance URL;
- fails closed when the API key or HTTPS app URL is missing.

The raw invitation token is held only in memory while composing the email. Only its SHA-256 digest belongs in the invitation database row.

## Required orchestration before production

The HTTP route/workflow must:
1. Authenticate the inviter and resolve the buyer business from trusted server context.
2. Confirm the inviter is an active owner of that exact business.
3. Validate the recipient and non-owner role.
4. Create the invitation and obtain the one-time raw token.
5. Send the email through this adapter.
6. Record the provider message ID and delivery outcome in an audit/delivery record.
7. If provider submission fails, revoke the invitation and return a failure response; never return a successful invitation response.
8. Support a safe resend operation with a fresh token, revoking the previous pending invitation first.

A crash between database creation and provider submission must be handled before production. The preferred final design is a transactional outbox with an encrypted short-lived delivery payload, or a durable delivery workflow that can safely reconcile/revoke undelivered pending invitations. Never persist a plaintext raw token in an ordinary outbox row.

## Monitoring

Record only:
- invitation ID;
- business ID;
- normalized recipient email;
- role;
- inviter actor ID;
- provider name and provider message ID;
- send attempt time and delivery state;
- accepted/revoked/expired timestamps.

Do not log the raw invitation token, full invitation URL, API key, or message body. Provider acceptance is not the same as inbox delivery; expose separate states such as submitted, delivered (only when a verified provider event exists), bounced, failed, accepted, and expired.

## Not yet complete / release blockers

- Medusa HTTP routes and middleware integration are not present in this repository.
- The deployable IMPEX API and its existing Resend runtime configuration are not present here, so the adapter cannot yet be connected to the actual deployment.
- Domain authentication and sender verification have not been checked from the NEXAFAB Resend account.
- Provider webhook signature verification and delivery-event persistence are not implemented.
- PostgreSQL migrations, transactional outbox/retry handling, route authorization tests, and live end-to-end email tests remain required.
