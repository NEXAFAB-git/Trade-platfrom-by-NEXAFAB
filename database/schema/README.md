# Canonical IMPEX PostgreSQL schema

The canonical IMPEX schema is defined only by the ordered SQL migrations in `database/schema/migrations/`. The migration runner at `database/schema/apply.py` is the only supported way to apply them. Python backend services and experiments must use this migration runner; do not maintain a second independently authored schema.

## Database ownership
- IMPEX owns its application database and migration history.
- Saleor owns a separate PostgreSQL database for its commerce engine.
- Do not share tables or database ownership between IMPEX and Saleor.
- Main and spike environments use separate physical IMPEX databases with the exact same migration files and runner.
- Never point CI or a spike at production.

## Applying migrations
Set `DATABASE_URL` to exactly one IMPEX database and run:

    python database/schema/apply.py

The runner applies ordered SQL files, records SHA-256 checksums in `impex_schema_migrations`, skips matching migrations and refuses to silently rewrite an applied migration.

## Migration rules
1. Add a new, monotonically numbered SQL migration for every schema change.
2. Never edit an applied migration; add a forward-only migration.
3. Apply the exact same migration files to main, spike, staging and production databases.
4. Test migrations against disposable PostgreSQL before production.
5. Inspect actual columns, indexes, constraints and foreign keys.
6. Keep credentials and production data out of Git.
7. Do not create another top-level schema directory; `database/schema/` is the sole canonical location.

## Current migrations
- `0001_buyer_business.sql` — canonical Business (legacy physical name), memberships, invitations and migration ledger.
- `0002_impex_user_auth.sql` — IMPEX User identity profile.
- `0003_buyer_member_numbers.sql` — business-scoped membership numbers and concurrent allocation counter.
- `0004_saleor_trade_workflows.sql` — Product, SupplierListing, OfferPrice, RFQ, RFQItem, RFQInvitation, SupplierQuote, SupplierQuoteItem, TradeOrderGroup, TradeOrder and Saleor webhook event intake.
- `0005_identity_credentials_sessions_tokens.sql` — password credential hashes, validated sessions, single-purpose authentication tokens and audit events.
- `0006_auth_outbox_and_rate_limits.sql` — encrypted transactional email outbox and database-backed authentication rate limits.
- `0007_business_membership_authorization.sql` — creator-owner membership backfill and membership authorization foundation.
- `0008_business_invitation_lifecycle.sql` — explicit expired invitation state and database-enforced uniqueness for pending invitations per business/email.
- `0009_company_verification_workflow.sql` — company profile fields, separate platform reviewer grants, and private document metadata.
- `0010_product_catalog_supplier_marketplace.sql` — normalized product categories and versioned HS codes, supplier profiles, listing publication controls and optional Saleor external references.
- `0011_importer_entity.sql` — business-level importer/supplier role capability records, importer profiles and importer sourcing requirements.
- `0012_business_contacts.sql` — shared business contact directory, independent importer/exporter assignments, public-contact controls, legacy exporter contact backfill and role lifecycle reconciliation.
- `0013_exporter_configuration.sql` — exporter destination markets, annual capacity, Incoterms preferences, readiness state, and declared export credentials.
- `0014_supplier_discovery_qualification.sql` — buyer-private, requirement-linked supplier qualification pipeline with match snapshots and auditability.
- `0015_trade_intelligence_statistics.sql` — business-scoped Trade Intelligence searches and source-provenanced annual trade observations.
- `0016_trade_country_reference.sql` — cached UN Comtrade reporter/partner country and area reference.
- `0017_trade_statistics_monthly_provider_contract.sql` — monthly periods, provider-native country codes, source revisions and suppression metadata.
- `0018_trade_duty_benchmarks.sql` — optional historical duty, CIF and charges benchmarks; not statutory tariff rates.
- `0019_supplier_discovery_candidates.sql` — buyer-private external supplier candidates, source registry and append-only review events.

Supplier Discovery and qualification are documented in `docs/IMPEX_SUPPLIER_DISCOVERY.md`; external directory intake is documented in `docs/IMPEX_EXTERNAL_SUPPLIER_DISCOVERY.md`; Trade Intelligence is documented in `docs/IMPEX_TRADE_INTELLIGENCE.md` and `docs/IMPEX_PROVIDER_CONFIGURATION.md`.

- 0020_trade_orders_and_events.sql — supplier-specific accepted order snapshots and append-only trade-order events.
- 0021_shipment_tracking.sql — provider-neutral shipments, containers, append-only shipment milestones, subscriptions and webhook deliveries.
- 0022_supplier_quote_revisions.sql — immutable numbered quote revisions and supersession history.
- 0023_landed_cost_engine.sql — versioned landed-cost scenarios, component snapshots and calculation provenance.
- 0024_official_tariff_engine.sql — reviewed tariff source registry, effective-dated schedules, duty components and immutable tariff snapshots.

Migrations 0020–0024 were restored and applied only to disposable test databases during local validation. Production database impex_main was not modified.
