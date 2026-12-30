# IMPEX Business Contacts

## Domain rule

A Business has one canonical contact directory. Importer and Exporter are business roles, not separate company identities, so contacts are stored once and assigned independently to either role or both. Contact records are not login accounts and do not replace BusinessMembership or User.

A contact may be assigned to multiple responsibilities. Each assignment has its own responsibility, visibility, primary flag and active/inactive state. Importer and Exporter can publish different primary contacts without duplicating the underlying Business or contact records.

## Data model

- `impex_business_contact`: one person/contact record owned by the canonical Business. Includes name, job title, department, email, phone, notes and active/inactive state.
- `impex_business_contact_assignment`: role-specific assignment for `importer` or `exporter`, with responsibility, visibility (`internal`, `business`, `public`), primary flag and active/inactive state.
- A composite foreign key ensures an assignment cannot connect a contact belonging to another Business.
- A partial unique index permits only one active public primary contact per Business role.
- Contacts are deactivated, not hard-deleted, so references and historical records remain stable.

## API

All routes are under `/api/businesses/{business_id}`.

- `GET /contacts` — list the Business contact directory and role assignments; requires an active Business membership.
- `POST /contacts` — create a contact; requires `supplier.manage`.
- `PATCH /contacts/{contact_id}` — update contact information or deactivate it; requires `supplier.manage`.
- `PUT /contacts/{contact_id}/roles/{importer|exporter}` — create/update a role assignment; requires the corresponding Importer profile or Exporter-classified Supplier profile and `supplier.manage`.
- `DELETE /contacts/{contact_id}/roles/{importer|exporter}` — deactivate the assignment without deleting the contact.

At least one email address or phone number is required for a new active contact. Public assignment requires approved company verification. Deactivating a contact also deactivates its active role assignments. Re-activating a contact does not silently re-publish old assignments.

## Public contact behavior

- The public supplier-profile endpoint uses the active, public, primary Exporter contact when an Exporter assignment exists.
- If an Exporter contact assignment exists but is inactive or private, the endpoint does not fall back to the legacy supplier-profile email/phone fields. This prevents a deactivated contact from remaining public through legacy fields.
- Existing supplier profiles that are not classified as exporters retain their legacy supplier contact behavior.
- Existing Exporter supplier contact email/phone values are backfilled into the shared contact directory by migration 0012 and assigned as the initial public Exporter contact.
- Importer public contact assignments can be configured independently. A public importer discovery/profile endpoint is not introduced by this contact-management change.

## Migration and compatibility

Migration `0012_business_contacts.sql` adds the shared contact tables, reconciles role status with actual profile lifecycle, and backfills legacy Exporter contact details. Existing supplier profile columns remain during the compatibility period; new Exporter contact management is authoritative whenever an Exporter assignment exists.

No production database is modified by this change. The canonical migration runner and isolated PostgreSQL CI are required before any deployment.
