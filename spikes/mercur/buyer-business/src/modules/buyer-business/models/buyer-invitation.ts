import { model } from "@medusajs/framework/utils";

const BuyerInvitation = model
  .define("impex_buyer_invitation", {
    id: model.id({ prefix: "ibinv" }).primaryKey(),
    business_id: model.text(),
    email: model.text(),
    role: model.text(),
    token_hash: model.text().unique(),
    status: model.text().default("pending"),
    expires_at: model.dateTime(),
    accepted_by_actor_id: model.text().nullable(),
    accepted_at: model.dateTime().nullable(),
    revoked_at: model.dateTime().nullable(),
    created_by_actor_id: model.text(),
  })
  .indexes([
    {
      on: ["business_id", "status"],
    },
    {
      on: ["email"],
    },
  ]);

export default BuyerInvitation;
