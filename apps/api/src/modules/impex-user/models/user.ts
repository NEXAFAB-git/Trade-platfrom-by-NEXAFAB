import { model } from "@medusajs/framework/utils"

const User = model
  .define("impex_user", {
    id: model.id({ prefix: "imusr" }).primaryKey(),
    email: model.text().searchable(),
    first_name: model.text().nullable(),
    last_name: model.text().nullable(),
    status: model.enum(["pending", "active", "suspended"]).default("pending"),
    email_verified_at: model.dateTime().nullable(),
  })
  .indexes([
    // Match the canonical PostgreSQL index: deleted accounts release their
    // email address, while every non-deleted account remains unique.
    { on: ["email"], unique: true, where: { deleted_at: null } },
  ])

export default User
