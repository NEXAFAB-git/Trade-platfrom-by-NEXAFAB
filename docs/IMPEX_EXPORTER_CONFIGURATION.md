# IMPEX Exporter Configuration

## Identity and marketplace model

An Exporter is not a second company identity. It is a Supplier marketplace profile on the canonical Business, classified with `supplier_type='exporter'`. Exporter configuration extends that profile. Existing supplier product listings, HS-code-linked catalog products, offer prices, publication checks, and public supplier discovery remain authoritative.

A Business may operate an Importer profile and an Exporter profile independently. Importer profile lifecycle remains separate from Supplier publication. Suspending the Supplier/Exporter profile must not suspend the Importer profile.

## Export configuration

Authenticated Business members with `supplier.manage` can manage:

- Destination export markets as ISO 3166-1 alpha-2 country codes.
- An annual export volume band.
- Product-specific annual capacity records linked to active catalog products, with decimal quantity, unit and optional notes.
- Preferred Incoterms 2020 trade terms (EXW, FCA, CPT, CIP, DAP, DPU, DDP, FAS, FOB, CFR, CIF).

The server derives readiness:
- `not_configured`: no destination markets, capacity or trade terms configured.
- `in_progress`: some, but not all, of those three sections are configured.
- `ready`: all three are configured.

Readiness is a configuration-completeness signal, not a legal or operational certification and does not override company verification or Supplier publication controls.

## Export credentials and evidence declarations

A Business can declare export licenses, trade registrations, certificates and quality certifications. Credential metadata includes issuing country/authority, credential number, validity dates, and an optional HTTPS evidence URL.

New credentials are always stored as `declared`. A Business member cannot mark their own credential as verified. `verified`, `rejected`, and `pending_review` are reserved for a future controlled review workflow. Deactivation is soft-delete and is audited.

Evidence files can be attached privately through `POST /exporter-credentials/{credential_id}/evidence` and downloaded by authorized Business members through `GET` on the same path. Uploads accept PDF/JPEG/PNG up to 10 MiB, validate file signatures, retain a SHA-256 digest and use the existing private document storage root. Files are never served from a public media URL. A credential and its uploaded file remain `declared` until a controlled reviewer workflow explicitly verifies them; uploading a file is not verification. Production deployment must configure `IMPEX_PRIVATE_DOCUMENT_ROOT` as persistent private storage outside the application/web root and provide malware scanning before accepting customer documents.

## API

All endpoints are under `/api/businesses/{business_id}`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/exporter-profile` | Read exporter configuration and active credential declarations |
| PUT | `/exporter-profile` | Update destination markets, annual volume band, product capacity and Incoterms |
| POST | `/exporter-credentials` | Declare an export credential and optional HTTPS evidence URL |
| DELETE | `/exporter-credentials/{credential_id}` | Deactivate a credential declaration without erasing its record |
| POST | `/exporter-credentials/{credential_id}/evidence` | Upload private PDF/JPEG/PNG evidence (`file` multipart field, max 10 MiB) |
| GET | `/exporter-credentials/{credential_id}/evidence` | Download attached evidence after Business membership authorization |

The Supplier profile must exist and be classified as `exporter` before export configuration or credential declarations can be created. All operations are tenant-scoped and audited.

## Public discovery

- `GET /api/catalog/exporters` lists only approved, published Exporter profiles.
- Optional `market` and `country` filters accept two-letter ISO country codes; `q` searches public name, description and city.
- Public results expose destination markets and the declared annual export volume band, not private credential evidence or detailed production-capacity records.

## Marketplace integration

Existing Supplier listing and offer APIs remain the source of truth for products offered for sale, origins, lead times, minimum quantities and prices. Product records can link to normalized HS codes. Export destination markets are part of the Exporter profile, not copied onto each listing.

Public supplier discovery continues to require an active Business, approved company verification and published Supplier profile. Export readiness does not automatically publish a profile or any listing.
