#!/usr/bin/env python3
"""Apply ordered, immutable IMPEX PostgreSQL SQL migrations to one database."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
DATABASE_URL = os.environ.get("DATABASE_URL")
PSQL = os.environ.get("PSQL_BIN", "psql")


def run_psql(sql: str) -> str:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required; point it at exactly one IMPEX database.")
    result = subprocess.run(
        [PSQL, DATABASE_URL, "-X", "-qAt", "-v", "ON_ERROR_STOP=1"],
        input=sql,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"psql failed with exit code {result.returncode}:\n"
            f"{result.stderr.strip()}\n{result.stdout.strip()}"
        )
    return result.stdout.strip()


def ledger_exists() -> bool:
    return run_psql("SELECT to_regclass('public.impex_schema_migrations') IS NOT NULL;") == "t"


def apply_migration(path: Path) -> None:
    version = path.stem
    sql = path.read_text(encoding="utf-8")
    checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()

    if ledger_exists():
        escaped_version = version.replace("'", "''")
        existing = run_psql(
            "SELECT checksum FROM impex_schema_migrations "
            f"WHERE version = '{escaped_version}';"
        )
        if existing:
            if existing != checksum:
                raise RuntimeError(
                    f"Applied migration {version} has a different checksum; "
                    "refusing to mutate an immutable migration."
                )
            print(f"Already applied: {version}")
            return
    elif version != "0001_buyer_business":
        raise RuntimeError(
            f"Cannot apply {version}: the IMPEX migration ledger is missing. "
            "The initial migration must be applied first."
        )

    record = (
        "\nINSERT INTO impex_schema_migrations (version, checksum) "
        f"VALUES ('{version}', '{checksum}') "
        "ON CONFLICT (version) DO NOTHING;\n"
    )
    run_psql("BEGIN;\n" + sql + record + "COMMIT;\n")
    print(f"Applied: {version} (SHA-256 {checksum})")


def main() -> int:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required; point it at exactly one IMPEX database.")
    migrations = sorted(MIGRATIONS.glob("*.sql"))
    if not migrations:
        raise RuntimeError(f"No SQL migrations found in {MIGRATIONS}")
    for migration in migrations:
        apply_migration(migration)
    print("IMPEX schema is up to date.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"IMPEX migration failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
