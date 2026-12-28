import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import path from "node:path";

const databaseUrl = process.env.DATABASE_URL;
if (!databaseUrl) {
  throw new Error("DATABASE_URL is required. Point it at exactly one IMPEX database.");
}

const migrationPath = fileURLToPath(
  new URL("./migrations/0001_buyer_business.ts", import.meta.url)
);
const source = await readFile(migrationPath, "utf8");
const match = source.match(
  /export const IMPEX_BUYER_BUSINESS_UP_SQL = String\.raw`([\s\S]*?)`;/
);
if (!match) {
  throw new Error(`Could not extract canonical SQL from ${migrationPath}`);
}

const sql = match[1];
const checksum = createHash("sha256").update(sql, "utf8").digest("hex");
const version = "0001_buyer_business";

const guardAndRecord = `
DO $impex_migration_guard$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM "impex_schema_migrations"
    WHERE "version" = '${version}'
      AND "checksum" <> '${checksum}'
  ) THEN
    RAISE EXCEPTION 'Applied IMPEX migration % has a different checksum; refusing to mutate an immutable migration', '${version}';
  END IF;
END
$impex_migration_guard$;

INSERT INTO "impex_schema_migrations" ("version", "checksum")
VALUES ('${version}', '${checksum}')
ON CONFLICT ("version") DO NOTHING;
`;

const result = spawnSync(
  process.env.PSQL_BIN || "psql",
  [databaseUrl, "-v", "ON_ERROR_STOP=1", "--single-transaction"],
  {
    input: `${sql}\n${guardAndRecord}`,
    encoding: "utf8",
    stdio: ["pipe", "inherit", "inherit"],
  }
);

if (result.error) {
  throw result.error;
}
if (result.status !== 0) {
  process.exit(result.status ?? 1);
}

console.log(`Applied/verified ${version} on the selected database (SHA-256 ${checksum}).`);
