import { Migration } from "@medusajs/framework/mikro-orm/migrations";
import {
  IMPEX_BUYER_BUSINESS_UP_SQL,
  IMPEX_BUYER_BUSINESS_DOWN_SQL,
} from "../../../../../../database/schema/migrations/0001_buyer_business";

/**
 * Medusa adapter for the canonical IMPEX schema migration on main.
 * Do not duplicate DDL here; database/schema/migrations is authoritative.
 */
export class Migration20261227090000 extends Migration {
  override async up(): Promise<void> {
    this.addSql(IMPEX_BUYER_BUSINESS_UP_SQL);
  }

  override async down(): Promise<void> {
    this.addSql(IMPEX_BUYER_BUSINESS_DOWN_SQL);
  }
}
