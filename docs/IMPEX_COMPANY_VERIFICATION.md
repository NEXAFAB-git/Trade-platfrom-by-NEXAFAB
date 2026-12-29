# IMPEX Company Onboarding & Verification

Status: implementation on branch `feat/company-verification-workflow`; merge and deployment require review and CI.

## Purpose and authority separation

A business account is created by an authenticated, email-verified user. The creator becomes its initial `owner` membership in the same database transaction. The business account retains the existing IMPEX `active` account status; verification is tracked independently by `verification_status`. This preserves the existing business-creation and membership contract.

Business membership roles (owner, procurement manager, buyer, finance, viewer) do not grant platform verification authority. Reviewer access is a separate platform-level grant in `impex_platform_reviewer`. There is deliberately no public API to grant or revoke reviewer access; an authorized database operator provisions or revokes those rows under the platform's privileged-access procedure. Applicants cannot approve themselves. Reviewers cannot review a business where they hold a membership.

## Applicant workflow

1. Create a company profile.
2. Upload a company registration certificate and optional tax certificate, proof of address, identity document, or other supporting document.
3. Submit the company for review. Submission requires at least one registration certificate.
4. View the current status and document review notes.
5. If more information is requested or the application is rejected, upload corrected/new evidence and resubmit.
6. On approval, the verification status becomes `approved`. The business account remains `active`; the approval state is the platform's verified-company signal.

Company verification states:
- `not_submitted`: draft; documents/profile can be updated.
- `submitted`: submitted and awaiting reviewer action.
- `in_review`: reviewer has taken ownership of review.
- `needs_information`: applicant must provide further evidence.
- `approved`: verified; business becomes active.
- `rejected`: not approved; applicant may correct and resubmit.

A rejection or request for information must include a reviewer explanation. All decisions and applicant actions create audit events. This workflow does not automatically block every existing business API while verification is incomplete; any marketplace action that requires a verified company must explicitly check `verification_status='approved'` at its server-side authorization boundary.

## API

All endpoints require an authenticated IMPEX session. Unsafe methods require the existing CSRF protection.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/businesses/` | Create a company account and owner membership using the existing business collection endpoint |
| POST | `/api/businesses/{business_id}/profile/update` | Owner updates the draft company profile |
| GET | `/api/businesses/{business_id}/verification` | Read status and document metadata for a member |
| POST multipart | `/api/businesses/{business_id}/verification/documents` | Owner uploads a supporting document; fields: `file`, `document_type` |
| GET | `/api/businesses/{business_id}/verification/documents/{document_id}` | Owner or platform reviewer downloads a document |
| POST | `/api/businesses/{business_id}/verification/submit` | Owner submits or resubmits |
| GET | `/api/businesses/platform/verification/queue` | Platform reviewer queue |
| POST JSON | `/api/businesses/platform/verification/{business_id}/decision` | Reviewer decision |

Create-company JSON fields: `name` and two-letter `country_code` are required. Optional fields: `legal_name`, `registration_number`, `tax_identifier`, `business_type`, `address_line1`, `address_line2`, `city`, `postal_code`, `website`, `contact_phone`.

Allowed document types: `registration_certificate`, `tax_certificate`, `proof_of_address`, `identity_document`, `other`. Accepted file formats are PDF, JPEG and PNG, validated by file signature, with a 10 MiB per-file limit. The server stores a random storage key, SHA-256 digest, original filename, media type and size; the original file is never exposed through a public media URL.

Decision JSON: `{"decision":"in_review"|"needs_information"|"approved"|"rejected","note":"..."}`. A note is mandatory for `needs_information` and `rejected`.

## Private document storage and deployment

Set `IMPEX_PRIVATE_DOCUMENT_ROOT` to an absolute persistent directory outside the application/web root. The API uses private filesystem storage and serves downloads only after checking the owner membership or platform reviewer grant. Do not expose this directory through Nginx, a static-file server, or a public object-storage bucket. Back it up and restrict OS permissions to the application service account. For multi-instance deployment, mount the same protected persistent volume on every API instance or replace the storage adapter with a private object-storage implementation before scaling. Do not deploy with ephemeral container storage.

Uploads are limited to PDF/JPEG/PNG and 10 MiB. These checks reduce accidental/malformed uploads but do not replace malware scanning. Before accepting real customer documents in production, add an approved malware-scanning step and retention/deletion policy. Do not store identity documents longer than legally and operationally necessary.

## Reviewer provisioning

Reviewer grants are intentionally not self-service. A privileged operator must verify the staff member's identity and authorization, then provision the grant through a controlled database administration process. Example SQL (run only after confirming the target user and recording the privileged-access approval):

```sql
INSERT INTO impex_platform_reviewer (user_id, role, granted_by_user_id)
VALUES ('<reviewer-user-id>', 'reviewer', '<granting-admin-user-id>');

-- Revoke access; do not delete the historical grant.
UPDATE impex_platform_reviewer
SET revoked_at = now()
WHERE user_id = '<reviewer-user-id>' AND revoked_at IS NULL;
```

Set `role='reviewer'` or `'senior_reviewer'`; revocation sets `revoked_at`. Record the operator and change in the platform's privileged-access audit process. Never grant this role through business invitations or business membership APIs.

## Migration

Migration `0009_company_verification_workflow.sql` adds business profile/verification fields, the platform reviewer grant table, and document metadata. It does not alter prior migrations. Apply only through `python database/schema/apply.py` against the intended IMPEX database. Main, spike, staging and production must use the same ordered migration set.
