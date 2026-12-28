import { model } from "@medusajs/framework/utils";

const BuyerMembership = model
  .define("impex_buyer_membership", {
    id: model.id({ prefix: "ibmem" }).primaryKey(),
    business_id: model.text().searchable(),
    member_number: model.text(),
    actor_id: model.text().searchable(),
    role: model.enum([
      "owner",
      "procurement_manager",
      "buyer",
      "finance",
      "viewer",
    ]),
    status: model.enum(["active", "revoked"]).default("active"),
  })
  .indexes([
    {
      on: ["business_id", "actor_id"],
      unique: true,
      where: { status: "active" },
    },
    {
      on: ["business_id", "member_number"],
      unique: true,
      where: { deleted_at: null },
    },
    {
      on: ["actor_id", "business_id"],
    },
  ]);

export default BuyerMembership;
