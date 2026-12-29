# Isolated Saleor POC schema

This SQL file is experimental and is not part of the canonical IMPEX database migration chain. Apply it only to a disposable POC database after applying the canonical migrations:

```bash
python database/schema/apply.py
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f poc/saleor/schema/0001_saleor_commerce_poc.sql
```

Never apply this file to staging or production. If the POC is accepted, its tables must be redesigned and promoted through a separately reviewed, forward-only canonical migration PR.
