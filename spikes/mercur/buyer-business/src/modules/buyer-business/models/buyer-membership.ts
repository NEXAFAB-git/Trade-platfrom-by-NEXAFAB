import { model } from "@medusajs/framework/utils";

const BuyerMembership = model
  .define("impex_buyer_membership", {
    id: model.id({ prefix: "ibmem" }).primaryKey(),
    business_id: model.text().searchable(),
    actor_id: model.text().searchable(),
    role: model.text(),
    status: model.text().default("active"),
  })
  .indexes([
    {
      on: ["business_id", "actor_id"],
      unique: true,
      where: { status: "active" },
    },
  ]);

export default BuyerMembership;
