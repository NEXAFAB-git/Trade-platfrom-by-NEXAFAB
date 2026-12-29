# IMPEX × Saleor isolated commerce POC

This is an isolated experiment on `spike/saleor-commerce-poc`. It is not production code and does not implement user registration, authentication, invitations, OIDC, roles, or a real authorization system. All actors and business records are synthetic.

## What this proves
- Two suppliers can own separate offers for the same IMPEX product.
- A buyer can create an RFQ and compare supplier quotes.
- Accepting a quote stores an immutable commercial snapshot.
- Each accepted supplier quote maps to its own Saleor draft order, grouped under one IMPEX buyer-facing trade order group. This is the safer first model to test; it avoids assuming Saleor natively splits a multi-vendor cart.
- Raw Saleor webhook payloads can be parsed and duplicate byte-identical deliveries recorded once. Production signature verification and asynchronous processing are explicitly not implemented.

## Prerequisites
- Python 3.12+
- PostgreSQL 18 (disposable database only)
- A disposable Saleor 3.23.56 local instance for live GraphQL smoke tests (optional for unit/integration tests).

Install and test on Bash:

```bash
python -m venv .venv
# activate the environment
pip install -r poc/saleor/requirements.txt
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/impex_poc
python database/schema/apply.py
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f poc/saleor/schema/0001_saleor_commerce_poc.sql
python -m python -m pytest -q poc/saleor/tests
```

On PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r poc/saleor/requirements.txt
$env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/impex_poc"
python database/schema/apply.py
psql $env:DATABASE_URL -v ON_ERROR_STOP=1 -f poc/saleor/schema/0001_saleor_commerce_poc.sql
pytest -q poc/saleor/tests
```

The Saleor POC SQL is deliberately separate from the canonical IMPEX migration chain. Apply it only to a disposable POC database, never staging or production.

## Monetary precision contract

All POC monetary values use the centralized `poc.saleor.money` module. It validates currency codes against ISO 4217 currency data (PyCountry) and obtains minor-unit precision from Babel's CLDR currency data. Settlement amounts use `format_money` and must match the currency's minor-unit precision. Negotiated commodity unit rates use `format_unit_price`: the currency precision is the minimum display scale, while additional agreed precision is retained up to the POC's six-decimal storage limit. No formatter silently rounds a non-zero excess digit. Monetary inputs must be `Decimal`, never binary floats.

## RFQ lifecycle and order creation safety

RFQ quote submission requires an open RFQ, an active POC supplier fixture, a targeted supplier, matching product/unit/quantity/currency and a non-expired validity date. Awarding a quote locks the parent RFQ, marks it awarded, and is protected by a partial unique database index so concurrent requests cannot award two quotes for one RFQ.

Saleor order creation first commits a durable operation row with a stable `externalReference`. If the remote request has an ambiguous outcome (for example, a timeout after Saleor may have created the order), the operation is marked `reconciliation_required` and automatic retries are blocked. An operator must reconcile the stable external reference in Saleor before any retry. This is an at-most-once safety barrier, not automatic remote reconciliation or a production outbox.

## Saleor local runtime
Use Saleor's official local-development platform, not a production deployment:
https://github.com/saleor/saleor-platform
https://docs.saleor.io/setup/docker-compose

The official platform is local-development-only. Use Saleor Core image `ghcr.io/saleor/saleor:3.23.56`; use the matching 3.23 Dashboard line and record its exact resolved image digest during the run. The platform repository's compose stack supplies PostgreSQL, Valkey, worker, Mailpit and tracing.

Set `SALEOR_GRAPHQL_URL` and `SALEOR_APP_TOKEN` only in the local environment. Never commit tokens. Create a dedicated Saleor App with the minimum permissions required by the operations under test (`MANAGE_ORDERS`; additional permissions only if a live test proves they are required).

## Start and stop Saleor on Windows

From the repository root, run the following once to initialize the disposable local sample dataset:

```powershell
.\poc\saleor\start-saleor.ps1 -InitializeSampleData
```

For later starts, omit `-InitializeSampleData`. Stop the stack with:

```powershell
.\poc\saleor\stop-saleor.ps1
```

The helper clones the official Saleor Platform repository into an ignored local folder and overrides the Core API/worker image to 3.23.56. It does not copy Saleor source into IMPEX.

## Live smoke test
After Saleor is running and a channel plus product variants exist:

```bash
python -m poc.saleor.live_smoke
```

This checks GraphQL reachability and queries the channel/product variants. It does not create orders or mutate Saleor data. Order creation is enabled only through the explicit workflow function after a quote has been accepted.

## Important design boundary
IMPEX's PostgreSQL database and Saleor's database remain physically separate. IMPEX communicates with Saleor only through GraphQL and signed webhooks. No Saleor internal table is read or written.

The POC uses an explicit synthetic `supplier_business_id` context to test data scoping. This is a test seam, not authentication. A later, separate PR must implement identity, business membership, authorization, invitation processing, OIDC decision and end-to-end IDOR tests before any user-facing workflow is enabled.
