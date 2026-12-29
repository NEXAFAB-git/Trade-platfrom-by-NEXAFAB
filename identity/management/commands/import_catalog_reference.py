from __future__ import annotations

import csv
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Import versioned product categories and HS-code reference data from reviewed CSV files."

    def add_arguments(self, parser):
        parser.add_argument("--categories-csv")
        parser.add_argument("--hs-codes-csv")

    def _rows(self, filename, required):
        path = Path(filename)
        if not path.is_file():
            raise CommandError(f"CSV file not found: {path}")
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = set(required) - set(reader.fieldnames or [])
            if missing:
                raise CommandError(f"{path}: missing required columns: {', '.join(sorted(missing))}")
            return list(reader)

    def _import_categories(self, filename):
        rows = self._rows(filename, {"code", "name"})
        ids = {}
        for row in rows:
            code, name = (row.get("code") or "").strip(), (row.get("name") or "").strip()
            if not code or not name:
                raise CommandError("Category code and name cannot be empty.")
            with connection.cursor() as cursor:
                cursor.execute("SELECT id FROM impex_product_category WHERE code=%s", [code])
                found = cursor.fetchone()
                category_id = found[0] if found else str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO impex_product_category (id,code,name,description,is_active)
                       VALUES (%s,%s,%s,%s,true)
                       ON CONFLICT (code) DO UPDATE SET name=EXCLUDED.name,
                         description=EXCLUDED.description,is_active=true,updated_at=now()""",
                    [category_id, code, name, (row.get("description") or "").strip() or None],
                )
                cursor.execute("SELECT id FROM impex_product_category WHERE code=%s", [code])
                ids[code] = cursor.fetchone()[0]
        for row in rows:
            code = row["code"].strip()
            parent_code = (row.get("parent_code") or "").strip()
            parent_id = ids.get(parent_code)
            if parent_code and not parent_id:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT id FROM impex_product_category WHERE code=%s AND is_active", [parent_code])
                    parent = cursor.fetchone()
                if not parent:
                    raise CommandError(f"Unknown parent category code '{parent_code}' for '{code}'.")
                parent_id = parent[0]
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE impex_product_category SET parent_id=%s,updated_at=now() WHERE id=%s",
                    [parent_id, ids[code]],
                )
        return len(rows)

    def _import_hs_codes(self, filename):
        required = {"nomenclature_version", "code", "description"}
        rows = self._rows(filename, required)
        records = {}
        for row in rows:
            nomenclature = (row.get("nomenclature") or "HS").strip().upper()
            version = (row.get("nomenclature_version") or "").strip()
            code = (row.get("code") or "").strip()
            description = (row.get("description") or "").strip()
            jurisdiction = (row.get("jurisdiction_country") or "").strip().upper() or None
            if not version or not code or not description:
                raise CommandError("HS nomenclature_version, code and description cannot be empty.")
            if jurisdiction and len(jurisdiction) != 2:
                raise CommandError(f"Invalid jurisdiction_country for HS code {code}.")
            key = (nomenclature, version, code, jurisdiction)
            if key in records:
                raise CommandError(f"Duplicate HS-code row in import file: {key}.")
            from datetime import date
            try:
                effective_from = date.fromisoformat(row["effective_from"].strip()) if (row.get("effective_from") or "").strip() else None
                effective_until = date.fromisoformat(row["effective_until"].strip()) if (row.get("effective_until") or "").strip() else None
            except ValueError as exc:
                raise CommandError(f"Invalid effective date for HS code {code}; use YYYY-MM-DD.") from exc
            if effective_from and effective_until and effective_until < effective_from:
                raise CommandError(f"effective_until precedes effective_from for HS code {code}.")
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM impex_hs_code
                       WHERE nomenclature=%s AND nomenclature_version=%s AND code=%s
                         AND jurisdiction_country IS NOT DISTINCT FROM %s""",
                    [nomenclature, version, code, jurisdiction],
                )
                found = cursor.fetchone()
                hs_id = found[0] if found else str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO impex_hs_code
                       (id,nomenclature,nomenclature_version,code,description,jurisdiction_country,
                        source_name,source_url,effective_from,effective_until,is_active)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)
                       ON CONFLICT (id) DO UPDATE SET description=EXCLUDED.description,
                         source_name=EXCLUDED.source_name,source_url=EXCLUDED.source_url,
                         effective_from=EXCLUDED.effective_from,effective_until=EXCLUDED.effective_until,
                         is_active=true,updated_at=now()""",
                    [hs_id,nomenclature,version,code,description,jurisdiction,
                     (row.get("source_name") or "").strip() or None,
                     (row.get("source_url") or "").strip() or None,
                     effective_from,effective_until],
                )
                records[key] = hs_id
        for row in rows:
            parent_code = (row.get("parent_code") or "").strip()
            if not parent_code:
                continue
            nomenclature = (row.get("nomenclature") or "HS").strip().upper()
            version = row["nomenclature_version"].strip()
            jurisdiction = (row.get("jurisdiction_country") or "").strip().upper() or None
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM impex_hs_code
                       WHERE nomenclature=%s AND nomenclature_version=%s AND code=%s
                         AND jurisdiction_country IS NOT DISTINCT FROM %s AND is_active""",
                    [nomenclature,version,parent_code,jurisdiction],
                )
                parent = cursor.fetchone()
                if not parent:
                    raise CommandError(f"Unknown parent HS code '{parent_code}' for '{row['code']}'.")
                cursor.execute(
                    """UPDATE impex_hs_code SET parent_id=%s,updated_at=now()
                       WHERE id=%s""",
                    [parent[0],records[(nomenclature,version,row["code"].strip(),jurisdiction)]],
                )
        return len(rows)

    def handle(self, *args, **options):
        categories_file, hs_file = options.get("categories_csv"), options.get("hs_codes_csv")
        if not categories_file and not hs_file:
            raise CommandError("Provide --categories-csv and/or --hs-codes-csv.")
        with transaction.atomic():
            categories = self._import_categories(categories_file) if categories_file else 0
            hs_codes = self._import_hs_codes(hs_file) if hs_file else 0
        self.stdout.write(self.style.SUCCESS(
            f"Catalog reference import complete: {categories} categories, {hs_codes} HS codes."
        ))
