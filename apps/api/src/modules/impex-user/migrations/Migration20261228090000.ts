import { Migration } from "@mikro-orm/migrations"
import {
  IMPEX_USER_AUTH_UP_SQL,
  IMPEX_USER_AUTH_DOWN_SQL,
} from "../../../../../../database/schema/migrations/0002_impex_user_auth"

export class Migration20261228090000 extends Migration {
  async up(): Promise<void> {
    this.addSql(IMPEX_USER_AUTH_UP_SQL)
  }

  async down(): Promise<void> {
    this.addSql(IMPEX_USER_AUTH_DOWN_SQL)
  }
}
