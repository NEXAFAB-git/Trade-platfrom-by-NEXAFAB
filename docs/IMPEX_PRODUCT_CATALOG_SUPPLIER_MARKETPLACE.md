# IMPEX Product Catalog and Supplier Marketplace

## Scope

This milestone provides the normalized IMPEX trade catalog and supplier discovery layer. It does not implement RFQs, quote negotiation, tariffs, landed-cost calculations, orders, payments, or shipment workflows.

## Ownership

- IMPEX PostgreSQL is authoritative for product identity, product categories, HS-code references, supplier profiles, listing publication and commercial offer statements.
- Existing `impex_buyer_business` remains the canonical Business entity. Suppliers are not a separate account or company type.
- Existing business memberships and role authorization govern private supplier management.
- Saleor remains a separate commerce engine/POC. Saleor variant and warehouse IDs are optional external references; this milestone does not connect production traffic or write to Saleor's database.

## Product catalog

- Products are normalized concepts with a name, description, JSON attributes, optional category and optional HS-code reference.
- Categories form a parent/child hierarchy and use stable unique codes.
- HS codes retain nomenclature, nomenclature version, jurisdiction, effective dates and source provenance fields. Do not treat a product's HS classification as universally certain; classification may require expert review.
- Legacy product `category` and `hs_code` text columns are retained for compatibility. New APIs use `category_id` and `hs_code_id`.
- Product listing supports search, category/HS-code filters and bounded pagination.

## Supplier marketplace

- A supplier profile extends a canonical Business. It contains a public name, supplier type, business description, location, declared capabilities and certifications.
- A supplier must have `verification_status='approved'` before publishing a profile or listing.
- A supplier profile must itself be published before any of its listings can be published.
- Listings are supplier-business-owned and reference a shared product. SKU uniqueness remains scoped to the supplier business.
- Each listing is created with an initial offer statement: currency, unit price, unit basis, minimum quantity and optional validity dates.
- Prices are declared supplier statements, not independently verified market prices. Expired offers are excluded from public discovery.
- Saleor variant and warehouse IDs are nullable until a separately approved integration workflow provisions those external records.

## Authorization and visibility

- Product creation and private supplier profile/listing management require an authenticated active business membership with `supplier.manage` (owner or procurement manager).
- Only an approved business may add products to the shared public catalog.
- Buyers, finance users, viewers, non-members and anonymous users cannot manage supplier-owned records.
- Public supplier search, supplier profiles and listings return only active businesses with approved company verification and published supplier profiles/listings.
- Public discovery is filtered server-side. Frontend filtering is not a security boundary.
- Company verification remains a separate workflow and is not changed by supplier publication.

## API routes

### Public catalog
- `GET /api/catalog/products?q=&category_id=&hs_code_id=&page=&page_size=`
- `GET /api/catalog/categories`
- `GET /api/catalog/hs-codes?q=&country=&version=&nomenclature=&page=&page_size=`
- `GET /api/catalog/suppliers?q=&country=&type=&page=&page_size=`
- `GET /api/catalog/suppliers/{business_id}/listings?page=&page_size=`

### Authenticated business management
- `POST /api/catalog/products` — requires `business_id` and `supplier.manage`.
- `PUT /api/businesses/{business_id}/supplier-profile`
- `GET /api/businesses/{business_id}/supplier-listings`
- `POST /api/businesses/{business_id}/supplier-listings`
- `PATCH /api/businesses/{business_id}/supplier-listings/{listing_id}`
- `GET /api/businesses/{business_id}/supplier-listings/{listing_id}/offers`
- `POST /api/businesses/{business_id}/supplier-listings/{listing_id}/offers` — append a new dated offer statement; existing price statements remain historical records.

Supplier listing creation requires an active product and an `offer_price` object containing `currency`, `unit_price`, `unit` and `min_quantity`. New listings default to draft publication.

## Reference-data loading

Migration 0010 creates normalized category and versioned HS-code master tables; it does not fabricate a category taxonomy or tariff dataset. Import reviewed CSV files with the Django management command:

```bash
python manage.py import_catalog_reference --categories-csv categories.csv --hs-codes-csv hs-codes.csv
```

Category CSV headers: `code,name,description,parent_code` (description and parent_code optional). HS-code CSV headers: `nomenclature_version,code,description` (optional: `nomenclature,jurisdiction_country,parent_code,source_name,source_url,effective_from,effective_until`). The importer is transactional and repeatable; it preserves source/version/jurisdiction/effective-date metadata and resolves parent links. Use an authoritative nomenclature source and review its license/terms before importing. No duty or tariff values are stored by this milestone.

## Migration and tests

Apply the forward-only migration with the canonical runner:

```bash
DATABASE_URL=postgresql://... python database/schema/apply.py
```

The PostgreSQL-backed CI applies the same migration chain to isolated main/spike databases, checks schema parity and runs the identity, verification and catalog/marketplace integration suites. Never point CI or a spike at production.
