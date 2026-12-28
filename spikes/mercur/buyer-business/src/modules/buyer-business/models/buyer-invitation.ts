import { model } from "@medusajs/framework/utils";

const BuyerInvitation = model.define("impex_buyer_invitation", {
  id: model.id({ prefix: "ibinv" }).primaryKey(),
  business_id: model.text().searchable(),
  email: model.text().searchable(),
  role: model.enum([
    "procurement_manager",
    "buyer",
    "finance",
    "viewer",
  ]),
  token_hash: model.text().unique(),
  status: model.enum(["pending", "accepted", "revoked"]).default("pending"),
  expires_at: model.dateTime(),
  accepted_by_actor_id: model.text().nullable(),
  accepted_at: model.dateTime().nullable(),
  revoked_at: model.dateTime().nullable(),
  created_by_actor_id: model.text(),
});

export default BuyerInvitation;
