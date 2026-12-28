import { model } from "@medusajs/framework/utils";

const BuyerMembership = model
  .define("impex_buyer_membership", {
    id: model.id({ prefix: "ibmem" }).primaryKey(),
    business_id: model.text(),
    actor_id: model.text(),
    role: model.text(),
    status: model.text().default("active"),
  })
  .indexes([
    {
      on: ["business_id", "actor_id"],
      unique: true,
      where: { status: "active" },
    },
    {
      on: ["actor_id", "business_id"],
    },
  ]);

export default BuyerMembership;
