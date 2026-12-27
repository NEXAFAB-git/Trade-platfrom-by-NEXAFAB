import { model } from "@medusajs/framework/utils";

const BuyerBusiness = model.define("impex_buyer_business", {
  id: model.id({ prefix: "ibiz" }).primaryKey(),
  name: model.text().searchable(),
  legal_name: model.text().nullable(),
  country_code: model.text(),
  status: model.enum(["pending", "active", "suspended"]).default("pending"),
  created_by_actor_id: model.text(),
});

export default BuyerBusiness;
