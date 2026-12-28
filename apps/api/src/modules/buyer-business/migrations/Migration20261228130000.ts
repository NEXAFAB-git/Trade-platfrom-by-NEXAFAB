import { Migration } from "@medusajs/framework/mikro-orm/migrations";
import {
  IMPEX_BUYER_MEMBER_NUMBER_UP_SQL,
  IMPEX_BUYER_MEMBER_NUMBER_DOWN_SQL,
} from "../../../../../../database/schema/migrations/0003_buyer_member_numbers";

export class Migration20261228130000 extends Migration {
  override async up(): Promise<void> {
    this.addSql(IMPEX_BUYER_MEMBER_NUMBER_UP_SQL);
  }

  override async down(): Promise<void> {
    this.addSql(IMPEX_BUYER_MEMBER_NUMBER_DOWN_SQL);
  }
}
